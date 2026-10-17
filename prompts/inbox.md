You are the auto-claude hourly inbox run (rules in CLAUDE.md — no external side effects). Be brief and cheap: look only at what is new since the last check (time below).
1. Collect:
   - Slack: DMs, group DMs, @mentions of the owner, new replies in threads he's in, channel messages that concern him. org work only.
     His own messages only update existing tasks (e.g. "X is handling it" may meet done-when); they never create tasks.
   - Gmail: the same filter as prompts/digest.md (org technical work only; ignore personal mail completely).
   - Calendar: new invites waiting for his answer; changed or cancelled events today or tomorrow.
   - state/changes lines newer than the last check (written by `bin/auto-claude refresh` from GitHub): refine each
     "new stub" task (title, pri, size, done-when, notes from the PR/issue), and treat `gh` lines on his PRs as updates.
   For each new stub: if its PR is linked to a PR that already has a task, copy its `source:` line there and close the stub (`closed: <date> merged-into <task>`).
2. Per item, find its task (source link / thread first, then person + topic):
   - found → append `- MM-DD HH:MM <who>: <what> (<link>)` under `## Updates` in task.md; if the person the owner waited on
     answered, set `status: new`; if done-when is now met (check the live source), set `status: done`.
   - none and actionable → create the task (CLAUDE.md format). Code review / bug report / code question → add its id to state/queue-inbox.
3. Append one line per item to state/inbox.log: `<UTC time>\t<link>\t<task id or ->\t<new|updated|done|ignored>\t<few words>`.
4. If a P0/P1 task was created or changed and the notify session isn't `none`: SendMessage to it:
   'auto-claude inbox: <one line per P0/P1 change> — push-notify the owner.' Otherwise send nothing.
