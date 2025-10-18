"""Configuration management for GitHub Watcher."""

import os
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Config(BaseSettings):
    """Application configuration."""

    # Repository to monitor
    repo: str = Field(default="BinItAI/core", description="GitHub repository to monitor (org/repo)")

    # GitHub authentication
    github_token: str = Field(default="", description="GitHub API token")

    # Claude settings
    claude_command: str = Field(default="claude", description="Path to claude-code CLI")

    # Retry settings
    max_attempts: int = Field(default=3, description="Maximum fix attempts per PR")
    poll_interval: int = Field(default=60, description="Seconds between PR status checks")
    ci_timeout: int = Field(default=600, description="Seconds to wait for CI completion")

    # Concurrency
    max_concurrent_fixes: int = Field(default=3, description="Maximum concurrent PR fixes")

    # Storage
    db_path: Path = Field(
        default=Path.home() / ".github_watcher" / "pr_states.db",
        description="SQLite database path",
    )
    worktree_base: Path = Field(
        default=Path.home() / ".github_watcher" / "worktrees",
        description="Base directory for git worktrees",
    )
    log_dir: Path = Field(
        default=Path.home() / ".github_watcher" / "logs",
        description="Directory for Claude interaction logs",
    )

    # Test detection
    test_commands: dict[str, str] = Field(
        default={
            "pytest": "pytest -v",
            "npm": "npm test",
            "cargo": "cargo test",
            "go": "go test ./...",
            "maven": "mvn test",
        },
        description="Test runner commands to try",
    )

    model_config = SettingsConfigDict(
        env_prefix="GH_WATCHER_",
        env_file=".env",
        case_sensitive=False,
    )

    def __init__(self, **kwargs):
        """Initialize config and create necessary directories."""
        super().__init__(**kwargs)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.worktree_base.mkdir(parents=True, exist_ok=True)
        self.log_dir.mkdir(parents=True, exist_ok=True)

    def get_github_token(self) -> str:
        """Get GitHub token from config or environment."""
        if self.github_token:
            return self.github_token
        # Fallback to GITHUB_TOKEN env var (standard for gh CLI)
        token = os.getenv("GITHUB_TOKEN", "")
        if not token:
            raise ValueError(
                "GitHub token not found. Set GH_WATCHER_GITHUB_TOKEN or GITHUB_TOKEN environment variable"
            )
        return token


# Global config instance
config = Config()
