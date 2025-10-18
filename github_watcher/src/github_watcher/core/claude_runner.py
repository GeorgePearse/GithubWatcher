"""Claude Code CLI automation."""

import subprocess
import time
from pathlib import Path
from typing import Optional

from github_watcher.core.github_client import PRInfo


class ClaudeRunnerError(Exception):
    """Claude runner error."""

    pass


class ClaudeRunner:
    """Runner for automating Claude Code CLI interactions."""

    def __init__(self, claude_command: str = "claude", log_dir: Optional[Path] = None):
        """Initialize Claude runner.

        Args:
            claude_command: Path to claude-code CLI executable
            log_dir: Directory to store Claude interaction logs
        """
        self.claude_command = claude_command
        self.log_dir = Path(log_dir) if log_dir else None

        if self.log_dir:
            self.log_dir.mkdir(parents=True, exist_ok=True)

    def generate_fix_prompt(
        self,
        pr_info: PRInfo,
        test_output: str,
        attempt_number: int,
    ) -> str:
        """Generate prompt for Claude to fix PR failures.

        Args:
            pr_info: PR information
            test_output: Test failure output
            attempt_number: Current attempt number (1-3)

        Returns:
            Formatted prompt string
        """
        prompt = f"""You are fixing a failing CI check for PR #{pr_info.number}: {pr_info.title}

## PR Information
- **Author**: {pr_info.author}
- **Branch**: {pr_info.branch}
- **Commit**: {pr_info.head_sha[:8]}
- **Attempt**: {attempt_number}/3

## PR Description
{pr_info.body if pr_info.body else "No description provided."}

## Test Failures
```
{test_output}
```

## Instructions
1. Carefully read the test output above and identify the root cause of the failure
2. Search the codebase to understand the context and locate the problematic code
3. Fix the failing tests - make sure your changes are minimal and focused on the specific failure
4. Run the tests locally to verify your fix works
5. Once tests pass, commit your changes with the message: "fix: automated CI failure fix (attempt {attempt_number}/3)"

The repository is already checked out at the correct branch in your current working directory.

**Important**:
- Only fix the specific test failures shown above
- Do not make unrelated changes
- Ensure all your changes are committed before finishing
- Run tests to verify the fix before committing

Please fix this issue now.
"""
        return prompt

    def run_fix_session(
        self,
        worktree_path: Path,
        prompt: str,
        pr_number: int,
        timeout: int = 600,
    ) -> tuple[bool, str]:
        """Run Claude Code session to attempt fixing the PR.

        Args:
            worktree_path: Path to git worktree
            prompt: Prompt for Claude
            pr_number: PR number (for logging)
            timeout: Timeout in seconds

        Returns:
            Tuple of (success, output_log_path)
        """
        # Save prompt to file for logging
        prompt_file = worktree_path / ".claude_prompt.txt"
        prompt_file.write_text(prompt)

        # Prepare log file
        log_file = None
        if self.log_dir:
            timestamp = time.strftime("%Y%m%d_%H%M%S")
            log_file = self.log_dir / f"pr_{pr_number}_{timestamp}.log"

        try:
            # Run Claude Code CLI
            # We pipe the prompt and try to auto-approve actions
            # Note: This may need adjustment based on actual claude CLI capabilities
            result = subprocess.run(
                [
                    self.claude_command,
                    "--message",
                    prompt,
                ],
                cwd=worktree_path,
                capture_output=True,
                text=True,
                timeout=timeout,
                input="",  # Auto-confirm any prompts
            )

            # Save output to log
            if log_file:
                log_content = f"=== PROMPT ===\n{prompt}\n\n=== OUTPUT ===\n{result.stdout}\n\n=== ERRORS ===\n{result.stderr}\n"
                log_file.write_text(log_content)

            # Check if successful
            # Claude Code should exit with 0 if successful
            success = result.returncode == 0

            return success, str(log_file) if log_file else ""

        except subprocess.TimeoutExpired:
            error_msg = f"Claude Code session timed out after {timeout} seconds"
            if log_file:
                log_file.write_text(f"=== PROMPT ===\n{prompt}\n\n=== ERROR ===\n{error_msg}\n")
            return False, str(log_file) if log_file else ""

        except Exception as e:
            error_msg = f"Error running Claude Code: {str(e)}"
            if log_file:
                log_file.write_text(f"=== PROMPT ===\n{prompt}\n\n=== ERROR ===\n{error_msg}\n")
            raise ClaudeRunnerError(error_msg) from e

    def test_claude_available(self) -> bool:
        """Test if Claude Code CLI is available.

        Returns:
            True if claude command is available
        """
        try:
            result = subprocess.run(
                [self.claude_command, "--version"],
                capture_output=True,
                timeout=5,
                check=False,
            )
            return result.returncode == 0
        except (subprocess.TimeoutExpired, FileNotFoundError):
            return False
