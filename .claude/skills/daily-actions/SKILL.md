# /daily-actions

Generate and post today's action items from Granola meeting notes to Slack.

## What this does

Reads today's (or a specified date's) Granola meetings from the local cache,
calls Claude to extract todos, commitments, decisions, and open questions,
then DMs you the results in Slack.

## Usage

```
/daily-actions
/daily-actions 2026-03-23
/daily-actions --dry-run
```

- No args: processes today's meetings
- Date arg (`YYYY-MM-DD`): backfill a specific day
- `--dry-run`: prints the Slack message without posting it

## Steps

1. Verify env vars are set:
   - `ANTHROPIC_API_KEY`
   - `SLACK_BOT_TOKEN`
   - `SLACK_USER_ID`

   If any are missing, check `~/.granola-actions-env` and source it, or prompt
   the user to add them.

2. Run the script:
   ```bash
   python3 ~/granola-sync/generate-daily-actions.py [DATE]
   ```

   For a dry run (preview only, no Slack post):
   ```bash
   python3 ~/granola-sync/generate-daily-actions.py [DATE] --dry-run
   ```

3. Report back what was posted, or show the preview if dry-run.

## Env file format

`~/.granola-actions-env` should contain:

```bash
export ANTHROPIC_API_KEY="sk-ant-..."
export SLACK_BOT_TOKEN="xoxb-..."
export SLACK_USER_ID="U0XXXXXXX"
```

## Slack app setup (if not done yet)

The bot needs these scopes:
- `chat:write`
- `im:write`
- `conversations.open`

Install it to your workspace and get the bot token from the Slack app settings.
Your user ID is in your Slack profile (More > Profile > three dots > Copy member ID).

## Troubleshooting

- **No meetings found**: Granola cache may not have today's data yet. Check
  `~/Library/Application Support/Granola/cache-v*.json` exists and is recent.
- **Slack auth error**: Token likely expired or missing scopes. Regenerate in
  Slack app settings.
- **Claude API error**: Check `ANTHROPIC_API_KEY` is valid.
- **Logs**: `~/granola-sync/granola-actions.log`

