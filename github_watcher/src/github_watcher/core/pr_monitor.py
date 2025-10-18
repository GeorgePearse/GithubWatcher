"""PR monitoring with multiprocessing and backoff."""

import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from typing import Callable, Optional

import backoff
from github import GithubException

from github_watcher.config import Config
from github_watcher.core.github_client import GitHubClient, PRInfo
from github_watcher.models.database import Database
from github_watcher.models.pr_state import PRState, PRStatus


class PRMonitor:
    """Monitor PRs and update database state."""

    def __init__(self, config: Config):
        """Initialize PR monitor.

        Args:
            config: Application configuration
        """
        self.config = config
        self.github_client = GitHubClient(
            token=config.get_github_token(),
            repo_name=config.repo,
        )
        self.database = Database(config.db_path)

    @backoff.on_exception(
        backoff.expo,
        (GithubException, ConnectionError),
        max_tries=5,
        max_time=300,
    )
    def fetch_failing_prs(self) -> list[PRInfo]:
        """Fetch all failing PRs from GitHub with exponential backoff.

        Returns:
            List of PRInfo objects for failing PRs

        Raises:
            GithubException: If GitHub API fails after retries
        """
        return self.github_client.get_failing_prs()

    @backoff.on_exception(
        backoff.expo,
        (GithubException, ConnectionError),
        max_tries=3,
        max_time=60,
    )
    def check_pr_status(self, pr_number: int) -> Optional[PRInfo]:
        """Check status of a single PR with backoff.

        Args:
            pr_number: PR number to check

        Returns:
            PRInfo object or None if PR not found
        """
        return self.github_client.get_pr_info(pr_number)

    def update_database_with_prs(self, pr_infos: list[PRInfo]) -> list[PRState]:
        """Update database with current PR information.

        Args:
            pr_infos: List of PR information

        Returns:
            List of updated PR states
        """
        states = []

        for pr_info in pr_infos:
            # Get or create PR state
            state = self.database.get_or_create_pr_state(
                pr_number=pr_info.number,
                branch=pr_info.branch,
                title=pr_info.title,
                author=pr_info.author,
                last_check_sha=pr_info.head_sha,
            )

            # Update status based on CI status
            if pr_info.ci_status == "failure":
                # Only update to failing if not currently being fixed
                if state.status != PRStatus.FIXING.value:
                    state.status = PRStatus.FAILING.value

            elif pr_info.ci_status == "success":
                # Mark as fixed if it was previously failing/fixing
                if state.status in [PRStatus.FAILING.value, PRStatus.FIXING.value]:
                    state.status = PRStatus.FIXED.value

            # Save updated state
            self.database.update_pr_state(state)
            states.append(state)

        return states

    def sync_pr_states(self) -> list[PRState]:
        """Synchronize PR states from GitHub to database.

        Returns:
            List of all current PR states
        """
        # Fetch failing PRs
        failing_prs = self.fetch_failing_prs()

        # Update database
        states = self.update_database_with_prs(failing_prs)

        return states

    def monitor_loop(
        self,
        callback: Optional[Callable[[list[PRState]], None]] = None,
        max_iterations: Optional[int] = None,
    ) -> None:
        """Run monitoring loop continuously.

        Args:
            callback: Optional callback function called after each sync
            max_iterations: Maximum iterations to run (None = infinite)
        """
        iteration = 0

        while max_iterations is None or iteration < max_iterations:
            try:
                # Sync PR states
                states = self.sync_pr_states()

                # Call callback if provided
                if callback:
                    callback(states)

                # Sleep before next poll
                time.sleep(self.config.poll_interval)

                iteration += 1

            except KeyboardInterrupt:
                print("\nMonitoring stopped by user")
                break

            except Exception as e:
                print(f"Error in monitoring loop: {e}")
                # Back off on errors
                time.sleep(min(self.config.poll_interval * 2, 300))

    def close(self) -> None:
        """Close connections."""
        self.github_client.close()


def check_pr_in_process(pr_number: int, github_token: str, repo_name: str) -> Optional[PRInfo]:
    """Check a single PR status in a separate process.

    This function is designed to be used with multiprocessing.

    Args:
        pr_number: PR number to check
        github_token: GitHub API token
        repo_name: Repository name

    Returns:
        PRInfo object or None
    """
    client = GitHubClient(token=github_token, repo_name=repo_name)
    try:
        return client.get_pr_info(pr_number)
    finally:
        client.close()


class ParallelPRMonitor(PRMonitor):
    """PR monitor with parallel processing for checking multiple PRs."""

    def __init__(self, config: Config, max_workers: int = 5):
        """Initialize parallel PR monitor.

        Args:
            config: Application configuration
            max_workers: Maximum number of parallel workers
        """
        super().__init__(config)
        self.max_workers = max_workers

    def check_multiple_prs(self, pr_numbers: list[int]) -> dict[int, Optional[PRInfo]]:
        """Check multiple PRs in parallel.

        Args:
            pr_numbers: List of PR numbers to check

        Returns:
            Dictionary mapping PR number to PRInfo (or None if failed)
        """
        results = {}

        with ProcessPoolExecutor(max_workers=self.max_workers) as executor:
            # Submit all tasks
            future_to_pr = {
                executor.submit(
                    check_pr_in_process,
                    pr_num,
                    self.config.get_github_token(),
                    self.config.repo,
                ): pr_num
                for pr_num in pr_numbers
            }

            # Collect results as they complete
            for future in as_completed(future_to_pr):
                pr_num = future_to_pr[future]
                try:
                    pr_info = future.result()
                    results[pr_num] = pr_info
                except Exception as e:
                    print(f"Error checking PR #{pr_num}: {e}")
                    results[pr_num] = None

        return results

    def sync_pr_states_parallel(self) -> list[PRState]:
        """Synchronize PR states using parallel processing for active PRs.

        Returns:
            List of all current PR states
        """
        # First, get all failing PRs from the main scan
        failing_prs = self.fetch_failing_prs()
        states = self.update_database_with_prs(failing_prs)

        # Then, check all currently active (fixing) PRs in parallel
        active_states = self.database.get_active_pr_states()
        if active_states:
            pr_numbers = [state.pr_number for state in active_states]
            pr_infos = self.check_multiple_prs(pr_numbers)

            # Update states for active PRs
            for pr_num, pr_info in pr_infos.items():
                if pr_info:
                    state = self.database.get_pr_state(pr_num)
                    if state and pr_info.ci_status == "success":
                        state.status = PRStatus.FIXED.value
                        self.database.update_pr_state(state)

        return self.database.get_all_pr_states()
