"""PR fixing orchestration."""

import asyncio
import subprocess
from pathlib import Path
from typing import Optional

from github_watcher.config import Config
from github_watcher.core.claude_runner import ClaudeRunner
from github_watcher.core.git_manager import GitManager
from github_watcher.core.github_client import GitHubClient
from github_watcher.models.database import Database
from github_watcher.models.pr_state import PRState, PRStatus


class PRFixerError(Exception):
    """PR fixer error."""

    pass


class PRFixer:
    """Orchestrates the process of fixing a failing PR."""

    def __init__(self, config: Config):
        """Initialize PR fixer.

        Args:
            config: Application configuration
        """
        self.config = config
        self.github_client = GitHubClient(
            token=config.get_github_token(),
            repo_name=config.repo,
        )
        self.database = Database(config.db_path)

        # Initialize git manager
        # Convert repo name to GitHub URL
        repo_url = f"https://github.com/{config.repo}.git"
        self.git_manager = GitManager(
            repo_url=repo_url,
            worktree_base=config.worktree_base,
        )

        # Initialize Claude runner
        self.claude_runner = ClaudeRunner(
            claude_command=config.claude_command,
            log_dir=config.log_dir,
        )

    def detect_test_command(self, worktree_path: Path) -> Optional[str]:
        """Auto-detect test command for the repository.

        Args:
            worktree_path: Path to worktree

        Returns:
            Test command string or None if not detected
        """
        # Check for common test indicators
        for indicator, command in self.config.test_commands.items():
            if indicator == "pytest":
                if (worktree_path / "pytest.ini").exists() or (worktree_path / "pyproject.toml").exists():
                    return command
            elif indicator == "npm":
                if (worktree_path / "package.json").exists():
                    return command
            elif indicator == "cargo":
                if (worktree_path / "Cargo.toml").exists():
                    return command
            elif indicator == "go":
                if (worktree_path / "go.mod").exists():
                    return command
            elif indicator == "maven":
                if (worktree_path / "pom.xml").exists():
                    return command

        # Default to pytest if nothing else found
        return "pytest -v"

    def run_tests(self, worktree_path: Path) -> tuple[bool, str]:
        """Run tests in worktree.

        Args:
            worktree_path: Path to worktree

        Returns:
            Tuple of (success, output)
        """
        test_command = self.detect_test_command(worktree_path)

        if not test_command:
            return False, "Could not detect test command"

        try:
            result = subprocess.run(
                test_command.split(),
                cwd=worktree_path,
                capture_output=True,
                text=True,
                timeout=300,  # 5 minute timeout for tests
            )

            output = f"STDOUT:\n{result.stdout}\n\nSTDERR:\n{result.stderr}"
            success = result.returncode == 0

            return success, output

        except subprocess.TimeoutExpired:
            return False, "Tests timed out after 5 minutes"
        except Exception as e:
            return False, f"Error running tests: {str(e)}"

    async def wait_for_ci(self, pr_number: int, timeout: int = 600) -> bool:
        """Wait for CI to complete for a PR.

        Args:
            pr_number: PR number
            timeout: Maximum time to wait in seconds

        Returns:
            True if CI passed, False otherwise
        """
        start_time = asyncio.get_event_loop().time()
        check_interval = 30  # Check every 30 seconds

        while True:
            elapsed = asyncio.get_event_loop().time() - start_time

            if elapsed >= timeout:
                return False

            # Check PR status
            pr_info = self.github_client.get_pr_info(pr_number)

            if pr_info is None:
                return False

            if pr_info.ci_status == "success":
                return True

            if pr_info.ci_status in ["failure", "error"]:
                return False

            # Wait before checking again
            await asyncio.sleep(check_interval)

    async def fix_pr(self, pr_number: int) -> bool:
        """Attempt to fix a failing PR.

        Args:
            pr_number: PR number to fix

        Returns:
            True if fix was successful, False otherwise
        """
        # Get PR state
        state = self.database.get_pr_state(pr_number)

        if state is None:
            # Create new state
            pr_info = self.github_client.get_pr_info(pr_number)
            if pr_info is None:
                raise PRFixerError(f"PR #{pr_number} not found")

            state = self.database.get_or_create_pr_state(
                pr_number=pr_info.number,
                branch=pr_info.branch,
                title=pr_info.title,
                author=pr_info.author,
                last_check_sha=pr_info.head_sha,
            )

        # Check if should retry
        if not state.should_retry:
            print(f"PR #{pr_number} has exhausted retry attempts or is not in failing state")
            return False

        # Mark as fixing
        state.status = PRStatus.FIXING.value
        state.attempts += 1
        self.database.update_pr_state(state)

        try:
            # Get PR info
            pr_info = self.github_client.get_pr_info(pr_number)
            if pr_info is None:
                raise PRFixerError(f"PR #{pr_number} not found")

            # Create worktree
            print(f"Creating worktree for PR #{pr_number}...")
            worktree_path = self.git_manager.create_worktree(pr_info.branch, pr_number)
            state.worktree_path = str(worktree_path)
            self.database.update_pr_state(state)

            # Get test failures from GitHub
            print(f"Fetching test failures for PR #{pr_number}...")
            test_output = self.github_client.get_pr_test_output(pr_number)

            # If GitHub doesn't have detailed output, run tests locally
            if "No detailed failure information" in test_output:
                print(f"Running tests locally for PR #{pr_number}...")
                success, local_output = self.run_tests(worktree_path)
                if not success:
                    test_output = local_output

            # Generate prompt
            prompt = self.claude_runner.generate_fix_prompt(
                pr_info=pr_info,
                test_output=test_output,
                attempt_number=state.attempts,
            )

            # Run Claude Code
            print(f"Running Claude Code for PR #{pr_number} (attempt {state.attempts}/3)...")
            success, log_path = self.claude_runner.run_fix_session(
                worktree_path=worktree_path,
                prompt=prompt,
                pr_number=pr_number,
                timeout=self.config.ci_timeout,
            )

            if not success:
                state.status = PRStatus.FAILING.value
                state.last_error = f"Claude Code session failed. See log: {log_path}"
                self.database.update_pr_state(state)
                return False

            # Check if there are changes to push
            has_changes = self.git_manager.commit_changes(
                worktree_path=worktree_path,
                message=f"fix: automated CI failure fix (attempt {state.attempts}/3)",
                add_all=True,
            )

            if has_changes:
                # Push changes
                print(f"Pushing fixes for PR #{pr_number}...")
                self.git_manager.push_changes(worktree_path, pr_info.branch)

                # Wait for CI
                print(f"Waiting for CI to complete for PR #{pr_number}...")
                ci_passed = await self.wait_for_ci(pr_number, timeout=self.config.ci_timeout)

                if ci_passed:
                    state.status = PRStatus.FIXED.value
                    state.last_error = None
                    print(f"✓ PR #{pr_number} fixed successfully!")
                else:
                    state.status = PRStatus.FAILING.value
                    state.last_error = "CI still failing after fix attempt"
                    print(f"✗ PR #{pr_number} CI still failing after fix")

            else:
                # No changes made
                state.status = PRStatus.FAILING.value
                state.last_error = "No changes were made by Claude"
                print(f"✗ PR #{pr_number} - No changes made")

            self.database.update_pr_state(state)
            return state.status == PRStatus.FIXED.value

        except Exception as e:
            state.status = PRStatus.FAILING.value
            state.last_error = str(e)
            self.database.update_pr_state(state)
            print(f"✗ Error fixing PR #{pr_number}: {e}")
            return False

        finally:
            # Clean up worktree if fix completed or failed
            if state.worktree_path and state.status != PRStatus.FIXING.value:
                try:
                    self.git_manager.remove_worktree(Path(state.worktree_path))
                    state.worktree_path = None
                    self.database.update_pr_state(state)
                except Exception as e:
                    print(f"Warning: Could not remove worktree: {e}")

    def close(self) -> None:
        """Close connections and clean up."""
        self.github_client.close()
