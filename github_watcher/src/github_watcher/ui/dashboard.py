"""Live dashboard for displaying PR status."""

from datetime import datetime, timezone
from typing import Optional

from rich.console import Console
from rich.live import Live
from rich.table import Table
from rich.text import Text

from github_watcher.models.pr_state import PRState, PRStatus


class Dashboard:
    """Live-updating dashboard for PR status."""

    def __init__(self, title: str = "GitHub Watcher - PR Status"):
        """Initialize dashboard.

        Args:
            title: Dashboard title
        """
        self.title = title
        self.console = Console()
        self.live: Optional[Live] = None

    def _get_status_text(self, status: str) -> Text:
        """Get colored text for status.

        Args:
            status: Status string

        Returns:
            Rich Text object with appropriate styling
        """
        status_styles = {
            PRStatus.FAILING.value: ("failing", "red"),
            PRStatus.FIXING.value: ("fixing", "yellow"),
            PRStatus.FIXED.value: ("fixed", "green"),
            PRStatus.GAVE_UP.value: ("gave up", "red bold"),
            PRStatus.UNKNOWN.value: ("unknown", "dim"),
        }

        text, style = status_styles.get(status, (status, "default"))
        return Text(text, style=style)

    def _format_time_ago(self, dt: datetime) -> str:
        """Format datetime as 'X time ago'.

        Args:
            dt: Datetime to format

        Returns:
            Formatted string
        """
        now = datetime.now(timezone.utc)
        delta = now - dt

        if delta.total_seconds() < 60:
            return f"{int(delta.total_seconds())}s ago"
        elif delta.total_seconds() < 3600:
            return f"{int(delta.total_seconds() / 60)}m ago"
        elif delta.total_seconds() < 86400:
            return f"{int(delta.total_seconds() / 3600)}h ago"
        else:
            return f"{int(delta.total_seconds() / 86400)}d ago"

    def _truncate_text(self, text: str, max_length: int = 40) -> str:
        """Truncate text to max length.

        Args:
            text: Text to truncate
            max_length: Maximum length

        Returns:
            Truncated text
        """
        if len(text) <= max_length:
            return text
        return text[: max_length - 3] + "..."

    def create_table(self, pr_states: list[PRState]) -> Table:
        """Create Rich table from PR states.

        Args:
            pr_states: List of PR states

        Returns:
            Rich Table object
        """
        table = Table(title=self.title, show_header=True, header_style="bold cyan")

        # Add columns
        table.add_column("PR #", style="cyan", justify="right", width=6)
        table.add_column("Title", style="white", width=40)
        table.add_column("Author", style="blue", width=15)
        table.add_column("Status", width=10)
        table.add_column("Attempt", justify="center", width=8)
        table.add_column("Updated", style="dim", width=12)

        # Sort by status priority (fixing > failing > fixed > gave_up)
        status_priority = {
            PRStatus.FIXING.value: 0,
            PRStatus.FAILING.value: 1,
            PRStatus.FIXED.value: 2,
            PRStatus.GAVE_UP.value: 3,
            PRStatus.UNKNOWN.value: 4,
        }

        sorted_states = sorted(pr_states, key=lambda s: (status_priority.get(s.status, 999), -s.pr_number))

        # Add rows
        for state in sorted_states:
            table.add_row(
                str(state.pr_number),
                self._truncate_text(state.title, 40),
                self._truncate_text(state.author, 15),
                self._get_status_text(state.status),
                f"{state.attempts}/3",
                self._format_time_ago(state.updated_at),
            )

        # Add footer with summary
        total = len(pr_states)
        fixing = sum(1 for s in pr_states if s.status == PRStatus.FIXING.value)
        failing = sum(1 for s in pr_states if s.status == PRStatus.FAILING.value)
        fixed = sum(1 for s in pr_states if s.status == PRStatus.FIXED.value)
        gave_up = sum(1 for s in pr_states if s.status == PRStatus.GAVE_UP.value)

        table.caption = (
            f"Total: {total} | "
            f"[yellow]Fixing: {fixing}[/yellow] | "
            f"[red]Failing: {failing}[/red] | "
            f"[green]Fixed: {fixed}[/green] | "
            f"[red bold]Gave Up: {gave_up}[/red bold]"
        )

        return table

    def render_once(self, pr_states: list[PRState]) -> None:
        """Render table once (not live).

        Args:
            pr_states: List of PR states
        """
        table = self.create_table(pr_states)
        self.console.print(table)

    def start_live(self, pr_states: list[PRState]) -> None:
        """Start live-updating display.

        Args:
            pr_states: Initial PR states
        """
        if self.live is not None:
            return

        table = self.create_table(pr_states)
        self.live = Live(table, console=self.console, refresh_per_second=1)
        self.live.start()

    def update_live(self, pr_states: list[PRState]) -> None:
        """Update live display with new data.

        Args:
            pr_states: Updated PR states
        """
        if self.live is None:
            return

        table = self.create_table(pr_states)
        self.live.update(table)

    def stop_live(self) -> None:
        """Stop live display."""
        if self.live is not None:
            self.live.stop()
            self.live = None

    def print_info(self, message: str, style: str = "blue") -> None:
        """Print info message.

        Args:
            message: Message to print
            style: Rich style
        """
        self.console.print(f"[{style}]ℹ {message}[/{style}]")

    def print_success(self, message: str) -> None:
        """Print success message.

        Args:
            message: Message to print
        """
        self.console.print(f"[green]✓ {message}[/green]")

    def print_error(self, message: str) -> None:
        """Print error message.

        Args:
            message: Message to print
        """
        self.console.print(f"[red]✗ {message}[/red]")

    def print_warning(self, message: str) -> None:
        """Print warning message.

        Args:
            message: Message to print
        """
        self.console.print(f"[yellow]⚠ {message}[/yellow]")
