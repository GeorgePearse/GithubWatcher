"""GitHub API client using PyGithub."""

from dataclasses import dataclass
from typing import Optional

from github import Auth, Github
from github.PullRequest import PullRequest
from github.Repository import Repository


@dataclass
class PRInfo:
    """Pull request information."""

    number: int
    title: str
    branch: str
    author: str
    head_sha: str
    ci_status: str  # "success", "failure", "pending", "error"
    body: str


class GitHubClient:
    """GitHub API client for PR operations."""

    def __init__(self, token: str, repo_name: str):
        """Initialize GitHub client.

        Args:
            token: GitHub API token
            repo_name: Repository name (org/repo format)
        """
        auth = Auth.Token(token)
        self.github = Github(auth=auth)
        self.repo_name = repo_name
        self._repo: Optional[Repository] = None

    @property
    def repo(self) -> Repository:
        """Get repository object.

        Returns:
            GitHub repository object
        """
        if self._repo is None:
            self._repo = self.github.get_repo(self.repo_name)
        return self._repo

    def get_failing_prs(self) -> list[PRInfo]:
        """Get all open PRs with failing CI checks.

        Returns:
            List of PRInfo objects for failing PRs
        """
        failing_prs = []

        # Get all open pull requests
        pulls = self.repo.get_pulls(state="open", sort="updated", direction="desc")

        for pr in pulls:
            pr_info = self._get_pr_info(pr)

            # Only include PRs with failing CI
            if pr_info.ci_status == "failure":
                failing_prs.append(pr_info)

        return failing_prs

    def get_pr_info(self, pr_number: int) -> Optional[PRInfo]:
        """Get information about a specific PR.

        Args:
            pr_number: PR number

        Returns:
            PRInfo object or None if not found
        """
        try:
            pr = self.repo.get_pull(pr_number)
            return self._get_pr_info(pr)
        except Exception:
            return None

    def _get_pr_info(self, pr: PullRequest) -> PRInfo:
        """Convert PyGithub PR to PRInfo.

        Args:
            pr: PyGithub PullRequest object

        Returns:
            PRInfo object
        """
        # Get combined CI status for the latest commit
        head_sha = pr.head.sha
        combined_status = self.repo.get_commit(head_sha).get_combined_status()

        # Map GitHub status to simple status
        # States: success, failure, pending, error
        ci_status = combined_status.state

        return PRInfo(
            number=pr.number,
            title=pr.title,
            branch=pr.head.ref,
            author=pr.user.login,
            head_sha=head_sha,
            ci_status=ci_status,
            body=pr.body or "",
        )

    def get_pr_test_output(self, pr_number: int) -> str:
        """Get test failure output from PR checks.

        Args:
            pr_number: PR number

        Returns:
            Formatted test output string
        """
        try:
            pr = self.repo.get_pull(pr_number)
            head_sha = pr.head.sha
            commit = self.repo.get_commit(head_sha)

            # Collect failure information from check runs
            failures = []

            # Get check runs (GitHub Actions, etc.)
            check_runs = commit.get_check_runs()
            for check in check_runs:
                if check.conclusion == "failure":
                    failures.append(f"\n### Check: {check.name}")
                    failures.append(f"Status: {check.status}")
                    failures.append(f"Conclusion: {check.conclusion}")

                    if check.output and check.output.summary:
                        failures.append(f"\n{check.output.summary}")

                    if check.output and check.output.text:
                        failures.append(f"\n{check.output.text}")

            # Get status checks (older CI systems)
            statuses = commit.get_statuses()
            for status in statuses:
                if status.state == "failure":
                    failures.append(f"\n### Status: {status.context}")
                    failures.append(f"Description: {status.description}")
                    if status.target_url:
                        failures.append(f"URL: {status.target_url}")

            if not failures:
                return "No detailed failure information available from GitHub API."

            return "\n".join(failures)

        except Exception as e:
            return f"Error retrieving test output: {str(e)}"

    def is_pr_ci_passing(self, pr_number: int) -> bool:
        """Check if PR's CI checks are passing.

        Args:
            pr_number: PR number

        Returns:
            True if CI is passing, False otherwise
        """
        pr_info = self.get_pr_info(pr_number)
        if pr_info is None:
            return False
        return pr_info.ci_status == "success"

    def close(self) -> None:
        """Close GitHub client connection."""
        self.github.close()
