# Quick Start Guide

Get GitHub Watcher up and running in 5 minutes.

## Prerequisites

- Python 3.12+
- `uv` package manager
- Claude Code CLI (`claude` command)
- GitHub personal access token

## Setup

### 1. Install Dependencies

```bash
cd github_watcher
uv sync
```

### 2. Configure GitHub Token

```bash
export GITHUB_TOKEN=ghp_your_token_here
```

Or create a `.env` file:

```bash
echo "GITHUB_TOKEN=ghp_your_token_here" > .env
```

### 3. Test the Installation

```bash
# Check CLI is working
uv run gh-watcher --help

# Run tests
uv run pytest tests/ -v
```

## Usage Examples

### Monitor BinItAI/core (default)

```bash
uv run gh-watcher watch
```

This will:
- Poll GitHub every 60 seconds for failing PRs
- Automatically attempt to fix them using Claude Code
- Display a live dashboard with PR status
- Retry up to 3 times per PR
- Track all state in SQLite database

### Monitor Different Repository

```bash
uv run gh-watcher watch --repo yourorg/yourrepo
```

### Check Status of Tracked PRs

```bash
uv run gh-watcher status
```

### Manually Fix a Specific PR

```bash
uv run gh-watcher fix 123
```

### Clean Up Old Worktrees

```bash
uv run gh-watcher cleanup
```

## Configuration Options

Set via environment variables or `.env` file:

```bash
# Repository to monitor
GH_WATCHER_REPO=BinItAI/core

# Polling interval (seconds)
GH_WATCHER_POLL_INTERVAL=60

# Max concurrent fixes
GH_WATCHER_MAX_CONCURRENT_FIXES=3

# CI timeout (seconds)
GH_WATCHER_CI_TIMEOUT=600

# Claude command path
GH_WATCHER_CLAUDE_COMMAND=claude
```

## What Happens When You Run `watch`?

1. **Initial Sync**: Fetches all open PRs from GitHub
2. **Filtering**: Identifies PRs with failing CI checks
3. **Database Update**: Creates/updates PR state records
4. **Dashboard Display**: Shows live table of PR status
5. **Fix Loop**: For each failing PR (up to max concurrent):
   - Creates isolated git worktree
   - Fetches test failure output
   - Generates detailed prompt for Claude
   - Runs Claude Code CLI to analyze and fix
   - Commits and pushes changes
   - Waits for CI to complete
   - Updates status based on results
6. **Retry Logic**: Attempts up to 3 fixes per PR
7. **Continuous**: Repeats every 60 seconds

## Troubleshooting

### "GitHub token not found"

Set the `GITHUB_TOKEN` environment variable:
```bash
export GITHUB_TOKEN=ghp_your_token_here
```

### "claude: command not found"

Install Claude Code CLI or set custom path:
```bash
export GH_WATCHER_CLAUDE_COMMAND=/path/to/claude
```

### Database locked

Only one instance can run at a time. Check for other running processes:
```bash
ps aux | grep gh-watcher
```

### Worktree errors

Clean up old worktrees:
```bash
uv run gh-watcher cleanup
```

## Next Steps

- Review the full [README.md](README.md) for detailed documentation
- Check the architecture in [src/github_watcher/](src/github_watcher/)
- Run tests: `uv run pytest tests/ -v`
- Customize configuration for your needs

## Support

For issues or questions, check the project documentation or open an issue.
