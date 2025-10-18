# Deployment Guide

Guide for deploying GitHub Watcher to production environments.

## Prerequisites

- Linux server with Python 3.12+
- `uv` package manager installed
- Claude Code CLI installed and configured
- GitHub Personal Access Token with `repo` and `read:org` permissions
- Git configured with credentials for pushing to BinItAI/core

## Installation

### 1. Clone and Install

```bash
# Clone the repository
cd /opt/
git clone <your-repo-url> github_watcher
cd github_watcher

# Install dependencies
uv sync

# Install the CLI globally
uv pip install -e .
```

### 2. Configure Environment

```bash
# Copy example environment file
cp .env.example .env

# Edit with your settings
nano .env
```

Required settings:
```bash
GITHUB_TOKEN=ghp_your_token_here
```

### 3. Test Installation

```bash
# Run tests
uv run pytest tests/ -v

# Test CLI
gh-watcher --help

# Test GitHub connection (will fail if token is invalid)
gh-watcher status
```

## Running as a Service

### systemd Service (Recommended)

Create `/etc/systemd/system/github-watcher.service`:

```ini
[Unit]
Description=GitHub Watcher - Automated PR Fixing
After=network.target

[Service]
Type=simple
User=github-watcher
Group=github-watcher
WorkingDirectory=/opt/github_watcher
Environment="PATH=/opt/github_watcher/.venv/bin:/usr/local/bin:/usr/bin:/bin"
EnvironmentFile=/opt/github_watcher/.env
ExecStart=/opt/github_watcher/.venv/bin/gh-watcher watch
Restart=always
RestartSec=10
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
```

Enable and start:

```bash
# Create dedicated user
sudo useradd -r -s /bin/bash github-watcher
sudo chown -R github-watcher:github-watcher /opt/github_watcher

# Enable service
sudo systemctl daemon-reload
sudo systemctl enable github-watcher
sudo systemctl start github-watcher

# Check status
sudo systemctl status github-watcher

# View logs
sudo journalctl -u github-watcher -f
```

### Docker (Alternative)

Create `Dockerfile`:

```dockerfile
FROM python:3.12-slim

# Install uv
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

# Set working directory
WORKDIR /app

# Copy project files
COPY . .

# Install dependencies
RUN uv sync

# Create directories
RUN mkdir -p /data/.github_watcher

# Set environment
ENV GH_WATCHER_DB_PATH=/data/.github_watcher/pr_states.db
ENV GH_WATCHER_WORKTREE_BASE=/data/.github_watcher/worktrees
ENV GH_WATCHER_LOG_DIR=/data/.github_watcher/logs

# Run the watcher
CMD ["uv", "run", "gh-watcher", "watch"]
```

Build and run:

```bash
# Build
docker build -t github-watcher .

# Run
docker run -d \
  --name github-watcher \
  -e GITHUB_TOKEN=ghp_your_token \
  -v github-watcher-data:/data \
  --restart unless-stopped \
  github-watcher
```

## Monitoring

### Check Service Health

```bash
# systemd
sudo systemctl status github-watcher

# Docker
docker logs -f github-watcher
```

### Check PR Status

```bash
gh-watcher status
```

### View Database

```bash
sqlite3 ~/.github_watcher/pr_states.db "SELECT * FROM pr_states ORDER BY updated_at DESC LIMIT 10;"
```

### Check Logs

Claude interaction logs are stored in `~/.github_watcher/logs/`:

```bash
ls -lt ~/.github_watcher/logs/
tail -f ~/.github_watcher/logs/pr_123_*.log
```

## Maintenance

### Regular Cleanup

Run weekly to clean up old worktrees:

```bash
gh-watcher cleanup
```

Add to crontab:
```bash
0 0 * * 0 /opt/github_watcher/.venv/bin/gh-watcher cleanup
```

### Backup Database

```bash
# Backup database
cp ~/.github_watcher/pr_states.db ~/.github_watcher/pr_states.db.backup.$(date +%Y%m%d)

# Restore
cp ~/.github_watcher/pr_states.db.backup.20241018 ~/.github_watcher/pr_states.db
```

### Update

```bash
cd /opt/github_watcher
git pull
uv sync
sudo systemctl restart github-watcher
```

## Troubleshooting

### Service Won't Start

Check logs:
```bash
sudo journalctl -u github-watcher -n 50
```

Common issues:
- GitHub token expired/invalid
- Claude CLI not in PATH
- Database permissions

### High CPU Usage

GitHub Watcher uses multiprocessing for checking PRs. This is normal during active fixing.

To reduce:
```bash
# Reduce concurrent fixes
export GH_WATCHER_MAX_CONCURRENT_FIXES=1

# Increase poll interval
export GH_WATCHER_POLL_INTERVAL=120
```

### Disk Space

Clean up old:
- Worktrees: `gh-watcher cleanup`
- Logs: `rm ~/.github_watcher/logs/pr_*.log`
- Database: No cleanup needed, it's small

### GitHub Rate Limits

With authenticated requests, you get 5000 req/hour.

Monitor usage:
```bash
curl -H "Authorization: token $GITHUB_TOKEN" https://api.github.com/rate_limit
```

## Security

### Token Security

- Never commit `.env` file
- Use environment variables in production
- Rotate tokens regularly
- Use tokens with minimal required permissions

### Worktree Isolation

Each PR gets its own worktree, preventing:
- Cross-contamination between fixes
- Conflicts from concurrent operations
- Security issues from malicious PRs

### Audit Trail

All actions are logged:
- Database tracks all attempts and errors
- Claude logs stored per PR
- Git commits have clear attribution

## Performance Tuning

### For High PR Volume

```bash
# Increase concurrent fixes
export GH_WATCHER_MAX_CONCURRENT_FIXES=5

# Decrease poll interval
export GH_WATCHER_POLL_INTERVAL=30
```

### For Resource-Constrained Environments

```bash
# Reduce concurrent fixes
export GH_WATCHER_MAX_CONCURRENT_FIXES=1

# Increase poll interval
export GH_WATCHER_POLL_INTERVAL=120

# Reduce CI timeout
export GH_WATCHER_CI_TIMEOUT=300
```

## Alerting (Optional)

### Email Notifications

Add to `pr_fixer.py` after successful fix:

```python
import smtplib
from email.message import EmailMessage

def send_notification(pr_number, status):
    msg = EmailMessage()
    msg.set_content(f"PR #{pr_number} status: {status}")
    msg['Subject'] = f'GitHub Watcher: PR #{pr_number}'
    msg['From'] = 'watcher@example.com'
    msg['To'] = 'team@example.com'

    with smtplib.SMTP('localhost') as s:
        s.send_message(msg)
```

### Slack Integration

Install `slack_sdk` and add webhook:

```python
from slack_sdk.webhook import WebhookClient

webhook = WebhookClient("https://hooks.slack.com/services/YOUR/WEBHOOK/URL")

def notify_slack(pr_number, status):
    webhook.send(text=f"PR #{pr_number}: {status}")
```

## Support

For issues:
1. Check logs: `sudo journalctl -u github-watcher -n 100`
2. Verify config: `gh-watcher status`
3. Test manually: `gh-watcher fix <pr-number>`
4. Check GitHub token: `curl -H "Authorization: token $GITHUB_TOKEN" https://api.github.com/user`
