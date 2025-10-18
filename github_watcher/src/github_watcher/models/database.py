"""Database operations for PR state management."""

from pathlib import Path
from typing import Optional

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from github_watcher.models.pr_state import Base, PRState, PRStatus


class Database:
    """Database manager for PR states."""

    def __init__(self, db_path: Path):
        """Initialize database connection.

        Args:
            db_path: Path to SQLite database file
        """
        self.db_path = db_path
        self.engine = create_engine(f"sqlite:///{db_path}", echo=False)
        self.SessionLocal = sessionmaker(bind=self.engine)

        # Create tables if they don't exist
        Base.metadata.create_all(self.engine)

    def get_session(self) -> Session:
        """Get a new database session.

        Returns:
            SQLAlchemy session
        """
        return self.SessionLocal()

    def get_or_create_pr_state(
        self,
        pr_number: int,
        branch: str,
        title: str,
        author: str,
        last_check_sha: str,
    ) -> PRState:
        """Get existing PR state or create new one.

        Args:
            pr_number: PR number
            branch: Branch name
            title: PR title
            author: PR author
            last_check_sha: Latest commit SHA

        Returns:
            PRState instance
        """
        with self.get_session() as session:
            state = session.get(PRState, pr_number)

            if state is None:
                # Create new state
                state = PRState(
                    pr_number=pr_number,
                    branch=branch,
                    title=title,
                    author=author,
                    last_check_sha=last_check_sha,
                    status=PRStatus.UNKNOWN.value,
                    attempts=0,
                )
                session.add(state)
                session.commit()
                session.refresh(state)
            else:
                # Update metadata if changed
                state.branch = branch
                state.title = title
                state.last_check_sha = last_check_sha
                session.commit()
                session.refresh(state)

            # Return detached instance
            session.expunge(state)
            return state

    def update_pr_state(self, state: PRState) -> None:
        """Update PR state in database.

        Args:
            state: PRState instance to update
        """
        with self.get_session() as session:
            session.merge(state)
            session.commit()

    def get_pr_state(self, pr_number: int) -> Optional[PRState]:
        """Get PR state by number.

        Args:
            pr_number: PR number

        Returns:
            PRState instance or None if not found
        """
        with self.get_session() as session:
            state = session.get(PRState, pr_number)
            if state:
                session.expunge(state)
            return state

    def get_all_pr_states(self) -> list[PRState]:
        """Get all PR states ordered by updated_at descending.

        Returns:
            List of PRState instances
        """
        with self.get_session() as session:
            stmt = select(PRState).order_by(PRState.updated_at.desc())
            states = list(session.execute(stmt).scalars().all())
            # Expunge all states so they can be used outside session
            for state in states:
                session.expunge(state)
            return states

    def get_active_pr_states(self) -> list[PRState]:
        """Get PR states that are actively being worked on.

        Returns:
            List of PRState instances with status fixing
        """
        with self.get_session() as session:
            stmt = (
                select(PRState)
                .where(PRState.status == PRStatus.FIXING.value)
                .order_by(PRState.updated_at.desc())
            )
            states = list(session.execute(stmt).scalars().all())
            for state in states:
                session.expunge(state)
            return states

    def cleanup_old_worktrees(self, keep_active: bool = True) -> list[str]:
        """Clean up worktree paths for completed PRs.

        Args:
            keep_active: If True, keep worktree paths for active (fixing) PRs

        Returns:
            List of worktree paths that were cleared
        """
        cleared_paths = []
        with self.get_session() as session:
            stmt = select(PRState).where(PRState.worktree_path.isnot(None))

            if keep_active:
                stmt = stmt.where(PRState.status != PRStatus.FIXING.value)

            states = session.execute(stmt).scalars().all()

            for state in states:
                if state.worktree_path:
                    cleared_paths.append(state.worktree_path)
                    state.worktree_path = None

            session.commit()

        return cleared_paths
