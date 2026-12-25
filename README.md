# tachles (תכלס)

A 02:00 (local time) background Claude run that reads Slack + GitHub + Gmail + Calendar, writes a morning digest, files tasks
by priority (kept fresh by an hourly inbox run and a 15-min GitHub refresh), and pre-prepares each task with sub-agents (clone, local branch, review/fix draft, summary)
— **with no external side effects**. You review and send.

## Setup (fresh server)
1. Prereqs: `claude` logged in with the claude.ai Slack, Gmail and Google Calendar connectors authorised, the GitHub MCP server, `git jq uuidgen`.
2. `git clone <this repo> ~/tachles && chmod +x ~/tachles/bin/tachles && ~/tachles/bin/tachles init`
   — creates `~/.config/tachles/owner.env` from `owner.env.example` (fill in your name, accounts, org, timezone; never committed), enables linger, installs and starts the systemd user timers `tachles` (02:00 digest), `tachles-inbox` (hourly 07–23, Sonnet: Slack/Gmail/Calendar → task updates) and `tachles-refresh` (every 15 min, shell only: live PR state, auto-close merged/closed/reviewed, GitHub notifications → task stubs).
3. Set `HOME_SESSION` in `~/.config/tachles/owner.env` to the Claude session that should get the "digest ready" message
   (names via `ListAgents` / `claude agents`). For the phone, run that session with `--remote-control`
   and enable pushes in it once: `/config agentPushNotifEnabled=true`.

## Use
| Command | What |
|---|---|
| `bin/tachles morning` | digest → tasks → prepare queued tasks → notify (`NOTIFY=0` to skip) |
| `bin/tachles inbox` | hourly: new Slack/Gmail/Calendar items + `state/changes` → task updates, notify on P0/P1 |
| `bin/tachles refresh` | 15-min: `gh` only, no Claude — `live:` PR state, auto-close, new review requests/mentions → stubs |
| `bin/tachles prepare <project>/<task>` | (re)prepare one task |
| `bin/tachles status` | regenerate and print `TASKS.md` (open) and `ARCHIVE.md` (closed, with reason) |
| `journalctl --user -u 'tachles*'` | logs of timer runs |

Outputs (git-ignored): `digest/<date>.md`, `TASKS.md`, `ARCHIVE.md`, `tasks/<project>/<task>/{task.md,summary.md,session}`,
clones `~/tachles/<repo>-<task>`. Resume any run: `claude --resume <session>`.

## Files
- `CLAUDE.md` — rules every run follows (no side effects, production read-only, task id, priority, task file)
- `prompts/digest.md` — the morning prompt; `prompts/inbox.md` — the hourly prompt
- `state/` (git-ignored): `changes` (refresh log), `inbox.log`, `inbox-since`, `gh-since`, queues
- `.claude/settings.json` — guardrails: GitLab and selected Slack/GitHub/Gmail/Calendar/Drive write tools are denied; `git push`, `gh pr`, the GitHub branch/PR/push/comment/review tools and Slack send are `ask`: interactive sessions prompt the owner, unattended `-p` runs are refused (RTK rewrites git/gh to `rtk git …`, so each rule needs both forms; `bin/claude-tachles` holds the pre-approved tools)
