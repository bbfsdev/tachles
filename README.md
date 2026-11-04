# auto-claude

A 02:00 (local time) background Claude run that reads Slack + GitHub + Gmail + Calendar, writes a morning digest, files tasks
by priority (kept fresh by an hourly inbox run and a 15-min GitHub refresh), and pre-prepares each task with sub-agents (clone, local branch, review/fix draft, summary)
— **with no external side effects**. You review and send.

## Setup (fresh server)
1. Prereqs: `claude` logged in with the claude.ai Slack, Gmail and Google Calendar connectors authorised, the GitHub MCP server, `git jq uuidgen`.
2. `git clone <this repo> ~/auto-claude && chmod +x ~/auto-claude/bin/auto-claude && ~/auto-claude/bin/auto-claude init`
   — creates `~/.config/auto-claude/owner.env` from `owner.env.example` (fill in your name, accounts, org, timezone; never committed), enables linger, installs and starts the systemd user timers `auto-claude` (02:00 digest), `auto-claude-inbox` (hourly 07–23, Sonnet: Slack/Gmail/Calendar → task updates) and `auto-claude-refresh` (every 15 min, shell only: live PR state, auto-close merged/closed/reviewed, GitHub notifications → task stubs).
3. Set `HOME_SESSION` in `~/.config/auto-claude/owner.env` to the Claude session that should get the "digest ready" message
   (names via `ListAgents` / `claude agents`). For the phone, run that session with `--remote-control`
   and enable pushes in it once: `/config agentPushNotifEnabled=true`.

## Use
| Command | What |
|---|---|
| `bin/auto-claude morning` | digest → tasks → prepare queued tasks → notify (`NOTIFY=0` to skip) |
| `bin/auto-claude inbox` | hourly: new Slack/Gmail/Calendar items + `state/changes` → task updates, notify on P0/P1 |
| `bin/auto-claude refresh` | 15-min: `gh` only, no Claude — `live:` PR state, auto-close, new review requests/mentions → stubs |
| `bin/auto-claude prepare <project>/<task>` | (re)prepare one task |
| `bin/auto-claude status` | regenerate and print `TASKS.md` (open) and `ARCHIVE.md` (closed, with reason) |
| `journalctl --user -u 'auto-claude*'` | logs of timer runs |

Outputs (git-ignored): `digest/<date>.md`, `TASKS.md`, `ARCHIVE.md`, `tasks/<project>/<task>/{task.md,summary.md,session}`,
clones `~/auto-claude/<repo>-<task>`. Resume any run: `claude --resume <session>`.

## Files
- `CLAUDE.md` — rules every run follows (no side effects, production read-only, task id, priority, task file)
- `prompts/digest.md` — the morning prompt; `prompts/inbox.md` — the hourly prompt
- `state/` (git-ignored): `changes` (refresh log), `inbox.log`, `inbox-since`, `gh-since`, queues
- `.claude/settings.json` — guardrails: Slack/GitHub/Gmail/Calendar/Drive write tools, GitLab, `git push`, `gh` are denied
