"""PR state data model."""

from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class PRStatus(str, Enum):
    """PR status enumeration."""

    FAILING = "failing"
    FIXING = "fixing"
    FIXED = "fixed"
    GAVE_UP = "gave_up"
    UNKNOWN = "unknown"


class Base(DeclarativeBase):
    """Base class for all models."""

    pass


class PRState(Base):
    """PR state tracking model."""

    __tablename__ = "pr_states"

    # Primary key
    pr_number: Mapped[int] = mapped_column(Integer, primary_key=True)

    # PR metadata
    branch: Mapped[str] = mapped_column(String(255), nullable=False)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    author: Mapped[str] = mapped_column(String(255), nullable=False)

    # Status tracking
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=PRStatus.UNKNOWN.value)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # Error tracking
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    last_check_sha: Mapped[str] = mapped_column(String(40), nullable=False)

    # Worktree path
    worktree_path: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    def __repr__(self) -> str:
        """String representation."""
        return (
            f"PRState(pr_number={self.pr_number}, "
            f"status={self.status}, "
            f"attempts={self.attempts}/{3})"
        )

    @property
    def is_exhausted(self) -> bool:
        """Check if all retry attempts are exhausted."""
        return self.attempts >= 3

    @property
    def should_retry(self) -> bool:
        """Check if should retry fixing this PR."""
        return not self.is_exhausted and self.status in [PRStatus.FAILING.value, PRStatus.UNKNOWN.value]

    def to_dict(self) -> dict:
        """Convert to dictionary for display."""
        return {
            "pr_number": self.pr_number,
            "branch": self.branch,
            "title": self.title,
            "author": self.author,
            "status": self.status,
            "attempts": f"{self.attempts}/3",
            "last_error": self.last_error[:100] if self.last_error else None,
            "updated_at": self.updated_at.strftime("%Y-%m-%d %H:%M:%S"),
        }
