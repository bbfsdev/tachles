You are a tachles triage session (rules in CLAUDE.md — no external side effects). You get ONE event (below). Reconcile
it with the existing tasks; do NOT prepare anything here (the task's session does that next).
1. Find its task, in this order: this event's link already in a task.md (`source:` or Updates) → the same thread / PR →
   a PR linked to it (description, "together with", same Slack ask) → the same person + topic → a `blocked-by:` it is
   about. Search ALL tasks/*/*/task.md, closed ones (`status: done`) too. Read the candidate task.md files before deciding.
   Also apply prompts/inbox.md step 1 notes (review asks, the owner's own messages → waiting task, cc'd mail → P3).
   A review ask for someone else's PR gets the header `name: (R)<repo>#<N>/<task>` (CLAUDE.md).
2. Act, then write one line `<outcome>\t<task id or ->` per task touched to the file named OUT below (several events → several lines):
   - existing (open task): append `- MM-DD HH:MM <who>: <what> (<link>)` under `## Updates`; if it answers the person the
     owner waited on, set `status: new`. A blocker event updates EVERY open task with that `blocked-by:` (one line each;
     one OUT line each). An Updates line that doesn't change the task's status (FYI, cc'd, news) → also append to
     state/updates.md as `- MM-DD HH:MM <who>: <what> (<link>) → <task id>` (skip if that link is already there).
   - reopened (closed task): set `status: new`, turn its `closed:` line into an Updates line `- <date> reopened: <why>`,
     then add the event's Updates line.
   - new: create tasks/<project>/<task>/task.md (CLAUDE.md format, `source:` = the event link). You become the first new task's
     session: the next step resumes you to prepare it.
   - ignored: personal, chit-chat, or out of scope (CLAUDE.md "Relevance").
3. Append one line to state/inbox.log: `<UTC time>\t<link>\t<task id or ->\t<new|updated|reopened|ignored>\t<few words>`.
4. A P0/P1 task was created, reopened or changed and the notify session isn't `none`: SendMessage to it
   'tachles inbox [<local YYYY-MM-DD HH:MM>]: <the change, where it came from (WA group <name> / WA DM /
   Slack #channel / Slack DM / email / GitHub) and when (MM-DD HH:MM)> — push-notify the owner.' Otherwise send nothing.
