# auto-claude

A 05:30 (local time) background Claude run that reads Slack + GitHub + Gmail + Calendar, writes a morning digest, files tasks
by priority, and pre-prepares each task with sub-agents (clone, local branch, review/fix draft, summary)
— **with no external side effects**. You review and send.

## Setup (fresh server)
1. Prereqs: `claude` logged in with the claude.ai Slack, Gmail and Google Calendar connectors authorised, the GitHub MCP server, `git jq uuidgen`.
2. `git clone https://<this repo> ~/auto-claude && chmod +x ~/auto-claude/bin/auto-claude && ~/auto-claude/bin/auto-claude init`
   — creates `config.env`, enables linger, installs and starts the systemd user timer `auto-claude.timer`.
3. Set `HOME_SESSION` in `config.env` to the Claude session that should get the "digest ready" message
   (names via `ListAgents` / `claude agents`). For the phone, run that session with `--remote-control`
   and enable pushes in it once: `/config agentPushNotifEnabled=true`.

## Use
| Command | What |
|---|---|
| `bin/auto-claude morning` | digest → tasks → prepare queued tasks → notify (`NOTIFY=0` to skip) |
| `bin/auto-claude prepare <project>/<task>` | (re)prepare one task |
| `bin/auto-claude status` | regenerate and print `TASKS.md` |
| `journalctl --user -u auto-claude` | logs of timer runs |

Outputs (git-ignored): `digest/<date>.md`, `TASKS.md`, `tasks/<project>/<task>/{task.md,summary.md,session}`,
clones `~/auto-claude/<repo>-<task>`. Resume any run: `claude --resume <session>`.

## Files
- `CLAUDE.md` — rules every run follows (no side effects, production read-only, task id, priority, task file)
- `prompts/digest.md` — the morning prompt
- `.claude/settings.json` — guardrails: Slack/GitHub/Gmail/Calendar/Drive write tools, GitLab, `git push`, `gh` are denied
