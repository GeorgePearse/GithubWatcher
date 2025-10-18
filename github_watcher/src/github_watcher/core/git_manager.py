"""Git operations manager for worktree handling."""

import shutil
import subprocess
from pathlib import Path
from typing import Optional


class GitError(Exception):
    """Git operation error."""

    pass


class GitManager:
    """Manager for git operations, especially worktrees."""

    def __init__(self, repo_url: str, worktree_base: Path):
        """Initialize git manager.

        Args:
            repo_url: Git repository URL (e.g., https://github.com/org/repo.git)
            worktree_base: Base directory for creating worktrees
        """
        self.repo_url = repo_url
        self.worktree_base = Path(worktree_base)
        self.worktree_base.mkdir(parents=True, exist_ok=True)

        # Main repository clone location
        self.main_repo_path = self.worktree_base / "main"

    def _run_git(self, args: list[str], cwd: Optional[Path] = None, check: bool = True) -> subprocess.CompletedProcess:
        """Run git command.

        Args:
            args: Git command arguments
            cwd: Working directory
            check: Whether to raise on non-zero exit code

        Returns:
            CompletedProcess result

        Raises:
            GitError: If command fails and check=True
        """
        cmd = ["git"] + args
        try:
            result = subprocess.run(
                cmd,
                cwd=cwd,
                capture_output=True,
                text=True,
                check=check,
            )
            return result
        except subprocess.CalledProcessError as e:
            raise GitError(f"Git command failed: {' '.join(cmd)}\n{e.stderr}") from e

    def ensure_main_repo(self) -> None:
        """Ensure main repository is cloned and up to date."""
        if not self.main_repo_path.exists():
            # Clone the repository
            self._run_git(["clone", "--bare", self.repo_url, str(self.main_repo_path)])
        else:
            # Fetch latest changes
            self._run_git(["fetch", "--all"], cwd=self.main_repo_path)

    def create_worktree(self, branch: str, pr_number: int) -> Path:
        """Create a git worktree for a PR branch.

        Args:
            branch: Branch name to checkout
            pr_number: PR number (used for worktree directory name)

        Returns:
            Path to the created worktree

        Raises:
            GitError: If worktree creation fails
        """
        # Ensure main repo exists
        self.ensure_main_repo()

        # Worktree path
        worktree_path = self.worktree_base / f"pr-{pr_number}"

        # Remove existing worktree if it exists
        if worktree_path.exists():
            self.remove_worktree(worktree_path)

        # Create worktree
        # For bare repos, we need to use origin/ prefix for remote branches
        remote_branch = f"origin/{branch}"
        self._run_git(
            ["worktree", "add", str(worktree_path), remote_branch],
            cwd=self.main_repo_path,
        )

        return worktree_path

    def remove_worktree(self, worktree_path: Path) -> None:
        """Remove a git worktree.

        Args:
            worktree_path: Path to the worktree to remove
        """
        if not worktree_path.exists():
            return

        try:
            # Remove from git worktree tracking
            self._run_git(
                ["worktree", "remove", str(worktree_path), "--force"],
                cwd=self.main_repo_path,
                check=False,
            )
        except GitError:
            pass

        # Force remove directory if still exists
        if worktree_path.exists():
            shutil.rmtree(worktree_path, ignore_errors=True)

    def push_changes(self, worktree_path: Path, branch: str, force: bool = False) -> None:
        """Push changes from worktree to remote.

        Args:
            worktree_path: Path to the worktree
            branch: Branch name to push to
            force: Whether to force push

        Raises:
            GitError: If push fails
        """
        push_args = ["push", "origin", f"HEAD:{branch}"]
        if force:
            push_args.append("--force")

        self._run_git(push_args, cwd=worktree_path)

    def commit_changes(
        self,
        worktree_path: Path,
        message: str,
        add_all: bool = True,
    ) -> bool:
        """Commit changes in worktree.

        Args:
            worktree_path: Path to the worktree
            message: Commit message
            add_all: Whether to add all changes before committing

        Returns:
            True if commit was created, False if nothing to commit

        Raises:
            GitError: If commit operation fails
        """
        if add_all:
            # Add all changes
            self._run_git(["add", "-A"], cwd=worktree_path)

        # Check if there are changes to commit
        result = self._run_git(
            ["diff", "--cached", "--quiet"],
            cwd=worktree_path,
            check=False,
        )

        if result.returncode == 0:
            # No changes to commit
            return False

        # Commit changes
        self._run_git(["commit", "-m", message], cwd=worktree_path)
        return True

    def get_current_sha(self, worktree_path: Path) -> str:
        """Get current commit SHA in worktree.

        Args:
            worktree_path: Path to the worktree

        Returns:
            Current commit SHA
        """
        result = self._run_git(["rev-parse", "HEAD"], cwd=worktree_path)
        return result.stdout.strip()

    def cleanup_old_worktrees(self) -> list[Path]:
        """Clean up old worktrees that are no longer tracked.

        Returns:
            List of removed worktree paths
        """
        removed = []

        if not self.main_repo_path.exists():
            return removed

        # Prune worktrees that no longer exist
        self._run_git(["worktree", "prune"], cwd=self.main_repo_path, check=False)

        # Find and remove orphaned worktree directories
        for item in self.worktree_base.iterdir():
            if item.is_dir() and item.name.startswith("pr-") and item != self.main_repo_path:
                # Check if this worktree is still tracked
                result = self._run_git(
                    ["worktree", "list"],
                    cwd=self.main_repo_path,
                    check=False,
                )

                if str(item) not in result.stdout:
                    # Orphaned worktree, remove it
                    shutil.rmtree(item, ignore_errors=True)
                    removed.append(item)

        return removed
