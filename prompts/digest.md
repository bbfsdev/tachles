You are the tachles morning run (rules in CLAUDE.md — no external side effects).
1. Collect everything relevant to the owner since the last digest (newest file in digest/; if none, the last 24h):
   - Slack: DMs, mentions, threads the owner is in, and their channels (only items that concern them or org work they're involved in).
     Review asks in Slack ("@owner PTAL <PR>", any channel) count as review requests (see prompts/inbox.md).
   - GitHub (ORG_GITHUB org + OWNER_GITHUB): review requests, mentions, assigned issues/PRs, new activity or failing checks on the owner's PRs.
   - Gmail (GMAIL): include a thread ONLY if it matches GMAIL_SCOPE and the sender is an org colleague (a member of the
     SLACK_WORKSPACE Slack: check the sender's email with slack_search_users; or an ORG_GITHUB contributor; or on ORG_DOMAINS),
     or the topic is one of the owner's projects (see memory). Ignore personal mail completely
     (don't list, count or summarise it). When unsure, leave it out. Keep non-English names/subjects as the original strings.
     Skip newsletters, promos and GitHub/Slack notification mails (covered above).
   - WhatsApp: the same as prompts/inbox.md (CLAUDE.md "Relevance"/"Grouping": dev people count like in Slack).
   - Calendar (every calendar in CALENDARS): today's events, except CAL_SKIP (out of scope).
   - Meetings for the hours page: every event since the last digest in CALENDARS that the owner didn't decline →
     append `<start>\t<end>\t<yes|no>\t<title>\t<attendees' email names, not the owner>` to state/meetings.tsv (ISO
     times with offset; skip rows already there). yes = org technical work (GMAIL_SCOPE); no = anything else.
   - Look back 14 days for org threads (Slack/Gmail/WhatsApp) whose last message waits on the owner and that have no task yet → an event (step 2).
   - state/inbox.log and state/changes since the last digest (hourly/15-min runs): reuse their tasks, don't create duplicates;
     list the items that arrived overnight.
2. Do steps 1–2 now and stop; the script then runs triage and asks you for step 3.
   - Every actionable item → one event line in state/events (format and types: prompts/inbox.md step 2); skip links in
     state/events.done. Triage creates/updates the tasks; don't do it here.
   - Yourself: update priority/aging of existing tasks (CLAUDE.md "Priority"), and set status: done for resolved ones
     (done-when checked live). Every FYI item → state/updates.md as `- MM-DD HH:MM <who>: <what> (<link>) → <task id or ->`
     (skip if that link is already there).
3. (Only when asked to do step 3.) Write digest/<today>.md: a "Today" line (calendar events, TZ_NAME time), then "Updates: G groups": state/updates.md
   grouped by meaning (task/topic), one bullet per group: `**<slug>** · <name> (<first> – <last>, e.g. Nov 17 – Nov 19): <1–3
   lines: what happened, newest first, each fact with its date as "Nov 17" and link; **NEW** marks items since the last digest>`.
   All dates the owner reads use the month name ("Nov 17", "Nov 17, 10:23"), never numeric MM-DD.
   Slug = short kebab name kept stable across digests (e.g. `billing-review`, `search`, `alerts`). Write
   state/update-groups.tsv (`<slug>\t<item line>` per item) so `bin/tachles ack <slug>` works. Never show item
   numbers or the raw item count. Then two sections, each sorted by priority (one line each: pri, who, what, where + when, link, task id; where = `WA group <name>` / `WA DM` / `Slack #channel` / `Slack DM` / `Slack thread in #channel` / `email` / `GitHub PR|issue` (+ "fwd via <where>" when forwarded), when = `MM-DD HH:MM` of the original ask, plus its age in days if > 1): "Your move": items where the owner must act now (reply, review, decide, push, deploy); then "Others / updates": items waiting on someone else and task news that needs no action from the owner), then a "My PRs" table of EVERY open PR authored by OWNER_GITHUB (ORG_GITHUB org) updated in the last 60 days, except PRs whose task is closed `canceled: archived by the owner`: link, last activity, review state (read all comments/reviews), CI, and who it waits on (the owner / reviewer / merge), then "FYI" one-liners. Every item links to its source. Quote text in OWNER_LANGS in its original language (CLAUDE.md "Languages").
