# GitHub Watcher

Automated PR fixing system using Claude Code CLI. Monitors GitHub repositories for failing PRs and automatically attempts to fix them using AI.

## Features

- = **Continuous Monitoring**: Polls GitHub API for PRs with failing CI checks
- > **Automated Fixing**: Uses Claude Code CLI to analyze failures and apply fixes
- = **Smart Retries**: Up to 3 fix attempts per PR with exponential backoff
- <� **Parallel Processing**: Handles multiple PR fixes concurrently
- =� **Live Dashboard**: Real-time terminal UI showing PR status
- =� **Persistent State**: SQLite database tracks all PR attempts and history
- <3 **Git Worktrees**: Isolated workspaces for each PR to prevent conflicts

## Installation

```bash
# Clone the repository
cd github_watcher

# Install with uv
uv sync

# Or install globally
uv pip install -e .
```

## Configuration

### Environment Variables

Create a `.env` file or set these environment variables:

```bash
# Required
GITHUB_TOKEN=ghp_your_github_token_here

# Optional (with defaults)
GH_WATCHER_REPO=BinItAI/core              # Repository to monitor
GH_WATCHER_POLL_INTERVAL=60               # Seconds between checks
GH_WATCHER_MAX_CONCURRENT_FIXES=3         # Max concurrent fixes
GH_WATCHER_CI_TIMEOUT=600                 # Seconds to wait for CI
GH_WATCHER_CLAUDE_COMMAND=claude          # Path to claude CLI
```

### GitHub Token

The GitHub token needs the following permissions:
- `repo` (full access to repositories)
- `read:org` (read organization data)

Generate a token at: https://github.com/settings/tokens

## Usage

### Running the Server

The GitHub Watcher runs as a continuous monitoring service. Here's how to start it:

**Quick Start:**
```bash
# Set your GitHub token
export GITHUB_TOKEN=ghp_your_token_here

# Set the repository to monitor
export GH_WATCHER_REPO=YourOrg/YourRepo

# Start the server
uv run gh-watcher watch
```

**With Custom Settings:**
```bash
# All configuration via environment variables
export GITHUB_TOKEN=ghp_your_token_here
export GH_WATCHER_REPO=BinItAI/core
export GH_WATCHER_POLL_INTERVAL=30
export GH_WATCHER_MAX_CONCURRENT_FIXES=5

# Start the server
uv run gh-watcher watch
```

**Or using `.env` file:**
```bash
# Create .env file (already done if you followed setup)
# Then just run:
uv run gh-watcher watch
```

The server will:
- Start monitoring the configured repository
- Display a live-updating dashboard showing PR status
- Continuously poll for failing PRs every 60 seconds (configurable)
- Automatically fix failures using Claude Code
- Keep running until you stop it with Ctrl+C

### Other Commands

**Check current status of tracked PRs:**
```bash
uv run gh-watcher status
```

**Manually fix a specific PR:**
```bash
uv run gh-watcher fix 123
```

**Clean up old worktrees:**
```bash
uv run gh-watcher cleanup
```

## How It Works

### 1. Polling & Discovery
- Every 60 seconds (configurable), queries GitHub API for open PRs
- Filters for PRs with failing CI checks
- Updates database with current PR state

### 2. Fix Orchestration
- For each failing PR (up to max concurrent limit):
  - Creates isolated git worktree
  - Fetches test failure output from GitHub
  - Runs tests locally if GitHub doesn't provide details
  - Generates contextual prompt for Claude Code

### 3. Claude Code Automation
- Runs `claude` CLI with detailed fix instructions
- Claude analyzes failures, searches codebase, and applies fixes
- Commits changes with descriptive message
- Pushes to PR branch

### 4. CI Verification
- Waits for CI to complete (up to 10 minutes)
- Updates PR status based on new CI results
- Retries up to 3 times if still failing
- Marks as "gave up" after 3 failed attempts

## Architecture

The system uses a modular architecture with clear separation of concerns.

## License

MIT