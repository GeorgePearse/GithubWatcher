"""Tests for database operations."""

import tempfile
from pathlib import Path

import pytest

from github_watcher.models.database import Database
from github_watcher.models.pr_state import PRStatus


@pytest.fixture
def db():
    """Create a temporary database for testing."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "test.db"
        yield Database(db_path)


def test_create_pr_state(db: Database):
    """Test creating a new PR state."""
    state = db.get_or_create_pr_state(
        pr_number=123,
        branch="feature/test",
        title="Test PR",
        author="testuser",
        last_check_sha="abc123",
    )

    assert state.pr_number == 123
    assert state.branch == "feature/test"
    assert state.title == "Test PR"
    assert state.author == "testuser"
    assert state.status == PRStatus.UNKNOWN.value
    assert state.attempts == 0


def test_get_or_create_existing(db: Database):
    """Test getting an existing PR state."""
    # Create initial state
    state1 = db.get_or_create_pr_state(
        pr_number=123,
        branch="feature/test",
        title="Test PR",
        author="testuser",
        last_check_sha="abc123",
    )

    # Get same state
    state2 = db.get_or_create_pr_state(
        pr_number=123,
        branch="feature/test-updated",
        title="Test PR Updated",
        author="testuser",
        last_check_sha="def456",
    )

    # Should be the same PR number
    assert state2.pr_number == state1.pr_number
    # But metadata should be updated
    assert state2.branch == "feature/test-updated"
    assert state2.title == "Test PR Updated"


def test_update_pr_state(db: Database):
    """Test updating a PR state."""
    state = db.get_or_create_pr_state(
        pr_number=123,
        branch="feature/test",
        title="Test PR",
        author="testuser",
        last_check_sha="abc123",
    )

    # Update status
    state.status = PRStatus.FIXING.value
    state.attempts = 1
    db.update_pr_state(state)

    # Retrieve and verify
    updated = db.get_pr_state(123)
    assert updated is not None
    assert updated.status == PRStatus.FIXING.value
    assert updated.attempts == 1


def test_get_all_pr_states(db: Database):
    """Test getting all PR states."""
    # Create multiple states
    for i in range(5):
        db.get_or_create_pr_state(
            pr_number=100 + i,
            branch=f"feature/test-{i}",
            title=f"Test PR {i}",
            author="testuser",
            last_check_sha=f"sha{i}",
        )

    states = db.get_all_pr_states()
    assert len(states) == 5


def test_get_active_pr_states(db: Database):
    """Test getting active (fixing) PR states."""
    # Create states with different statuses
    for i in range(3):
        state = db.get_or_create_pr_state(
            pr_number=100 + i,
            branch=f"feature/test-{i}",
            title=f"Test PR {i}",
            author="testuser",
            last_check_sha=f"sha{i}",
        )

        if i == 0:
            state.status = PRStatus.FIXING.value
        elif i == 1:
            state.status = PRStatus.FAILING.value
        else:
            state.status = PRStatus.FIXED.value

        db.update_pr_state(state)

    active = db.get_active_pr_states()
    assert len(active) == 1
    assert active[0].status == PRStatus.FIXING.value


def test_pr_state_properties(db: Database):
    """Test PRState helper properties."""
    state = db.get_or_create_pr_state(
        pr_number=123,
        branch="feature/test",
        title="Test PR",
        author="testuser",
        last_check_sha="abc123",
    )

    # Should retry when failing
    state.status = PRStatus.FAILING.value
    assert state.should_retry is True

    # Should not retry when exhausted
    state.attempts = 3
    assert state.is_exhausted is True
    assert state.should_retry is False

    # Should not retry when fixed
    state.status = PRStatus.FIXED.value
    state.attempts = 1
    assert state.should_retry is False
