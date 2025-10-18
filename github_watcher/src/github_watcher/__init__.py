"""GitHub Watcher - Automated PR fixing system."""

__version__ = "0.1.0"

from github_watcher.config import Config
from github_watcher.main import Application

__all__ = ["Config", "Application", "__version__"]
