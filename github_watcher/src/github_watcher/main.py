"""Main application entry point."""

import asyncio
import sys
from pathlib import Path
from typing import Optional

import typer
from typing_extensions import Annotated

from github_watcher.config import Config
from github_watcher.core.pr_fixer import PRFixer
from github_watcher.core.pr_monitor import PRMonitor
from github_watcher.models.database import Database
from github_watcher.ui.dashboard import Dashboard

app = typer.Typer(help="GitHub Watcher - Automated PR fixing system")


class Application:
    """Main application coordinator."""

    def __init__(self, config: Config):
        """Initialize application.

        Args:
            config: Application configuration
        """
        self.config = config
        self.monitor = PRMonitor(config)
        self.fixer = PRFixer(config)
        self.dashboard = Dashboard(title=f"GitHub Watcher - {config.repo}")
        self.database = Database(config.db_path)

        # Track active fixing tasks
        self.active_tasks: set[asyncio.Task] = set()

    async def fix_pr_with_limit(self, pr_number: int) -> None:
        """Fix a PR and remove from active tasks when done.

        Args:
            pr_number: PR number to fix
        """
        try:
            await self.fixer.fix_pr(pr_number)
        except Exception as e:
            self.dashboard.print_error(f"Error fixing PR #{pr_number}: {e}")
        finally:
            # Remove self from active tasks
            task = asyncio.current_task()
            if task:
                self.active_tasks.discard(task)

    async def process_failing_prs(self) -> None:
        """Process all failing PRs that should be retried."""
        # Get all PR states
        all_states = self.database.get_all_pr_states()

        # Find PRs that should be retried
        for state in all_states:
            # Skip if already at max concurrent
            if len(self.active_tasks) >= self.config.max_concurrent_fixes:
                break

            # Skip if already being fixed or exhausted
            if not state.should_retry:
                continue

            # Create task to fix this PR
            task = asyncio.create_task(self.fix_pr_with_limit(state.pr_number))
            self.active_tasks.add(task)
            self.dashboard.print_info(f"Started fixing PR #{state.pr_number}")

    async def run_loop(self) -> None:
        """Run main event loop."""
        self.dashboard.print_info(f"Starting GitHub Watcher for {self.config.repo}")
        self.dashboard.print_info(f"Polling interval: {self.config.poll_interval}s")
        self.dashboard.print_info(f"Max concurrent fixes: {self.config.max_concurrent_fixes}")

        # Initial sync
        self.dashboard.print_info("Initial PR sync...")
        states = self.monitor.sync_pr_states()

        # Start live dashboard
        self.dashboard.start_live(states)

        try:
            while True:
                # Sync PR states
                states = self.monitor.sync_pr_states()

                # Update dashboard
                self.dashboard.update_live(states)

                # Process failing PRs
                await self.process_failing_prs()

                # Wait for poll interval
                await asyncio.sleep(self.config.poll_interval)

        except KeyboardInterrupt:
            self.dashboard.stop_live()
            self.dashboard.print_info("Shutting down...")

            # Wait for active tasks to complete
            if self.active_tasks:
                self.dashboard.print_info(f"Waiting for {len(self.active_tasks)} active tasks...")
                await asyncio.gather(*self.active_tasks, return_exceptions=True)

        finally:
            self.dashboard.stop_live()
            self.monitor.close()
            self.fixer.close()

    def run(self) -> None:
        """Run the application."""
        asyncio.run(self.run_loop())


@app.command()
def watch(
    repo: Annotated[Optional[str], typer.Option(help="Repository to watch (org/repo)")] = None,
    poll_interval: Annotated[Optional[int], typer.Option(help="Polling interval in seconds")] = None,
    max_concurrent: Annotated[Optional[int], typer.Option(help="Max concurrent PR fixes")] = None,
) -> None:
    """Start watching for failing PRs and automatically fix them."""
    # Create config
    config = Config()

    # Override config with CLI args
    if repo:
        config.repo = repo
    if poll_interval:
        config.poll_interval = poll_interval
    if max_concurrent:
        config.max_concurrent_fixes = max_concurrent

    # Verify GitHub token
    try:
        config.get_github_token()
    except ValueError as e:
        typer.echo(f"Error: {e}", err=True)
        raise typer.Exit(1)

    # Run application
    app_instance = Application(config)
    app_instance.run()


@app.command()
def status(
    repo: Annotated[Optional[str], typer.Option(help="Repository to check")] = None,
) -> None:
    """Show current status of all tracked PRs."""
    config = Config()

    if repo:
        config.repo = repo

    database = Database(config.db_path)
    dashboard = Dashboard(title=f"GitHub Watcher Status - {config.repo}")

    states = database.get_all_pr_states()

    if not states:
        dashboard.print_info("No PRs being tracked")
        return

    dashboard.render_once(states)


@app.command()
def fix(
    pr_number: Annotated[int, typer.Argument(help="PR number to fix")],
    repo: Annotated[Optional[str], typer.Option(help="Repository (org/repo)")] = None,
) -> None:
    """Manually trigger a fix for a specific PR."""
    config = Config()

    if repo:
        config.repo = repo

    try:
        config.get_github_token()
    except ValueError as e:
        typer.echo(f"Error: {e}", err=True)
        raise typer.Exit(1)

    fixer = PRFixer(config)
    dashboard = Dashboard()

    dashboard.print_info(f"Attempting to fix PR #{pr_number}")

    try:
        success = asyncio.run(fixer.fix_pr(pr_number))

        if success:
            dashboard.print_success(f"Successfully fixed PR #{pr_number}")
        else:
            dashboard.print_error(f"Failed to fix PR #{pr_number}")
            raise typer.Exit(1)

    except Exception as e:
        dashboard.print_error(f"Error: {e}")
        raise typer.Exit(1)
    finally:
        fixer.close()


@app.command()
def cleanup() -> None:
    """Clean up old worktrees and database entries."""
    config = Config()
    database = Database(config.db_path)
    dashboard = Dashboard()

    # Clean up database worktree paths
    cleared = database.cleanup_old_worktrees(keep_active=True)
    dashboard.print_info(f"Cleared {len(cleared)} worktree paths from database")

    # Clean up git worktrees
    from github_watcher.core.git_manager import GitManager

    repo_url = f"https://github.com/{config.repo}.git"
    git_manager = GitManager(repo_url, config.worktree_base)

    removed = git_manager.cleanup_old_worktrees()
    dashboard.print_info(f"Removed {len(removed)} orphaned worktrees")

    dashboard.print_success("Cleanup complete")


def main() -> None:
    """Main entry point."""
    app()


if __name__ == "__main__":
    main()
