# tachles rules (every run in this folder)

Owner, accounts, org and mail scope: @~/.config/tachles/owner.env (local, never committed). "The owner" = OWNER_NAME there; "the org" = ORG.

- **NO external side effects** unless the owner approves that exact action in this session (see Outward actions). No Slack send/draft/react/canvas, no GitHub comments/reviews/PRs/branches/pushes, no email send/draft/label/trash, no calendar or Drive changes. Output goes only to files in ~/tachles, except the home session republishing the owner's private task page (TASKS_PAGE_URL) when render asks. The owner decides and sends.
- **Production is READ-ONLY** (see ~/.claude/CLAUDE.md): SELECT/subscribe/GET only. Demos run locally against local services (prod Keycloak login only with the owner's OK, done by him).
- **Task id** = `<project>/<task>`: project = repo name (e.g. `billing-api`), or an area if no repo (e.g. `membership`); task = short kebab slug saying what it is about, never a bare number (`keep-specials-on-email-merge`, `missing-translation`; not `review-pr-39`).
- **Task file** `tasks/<id>/task.md` — header lines, then free notes:
  ```
  title: one line
  pri: P0 | P1 | P2 | P3
  since: YYYY-MM-DD   (when the person started waiting)
  status: new | preparing | ready-for-review | waiting | done
  source: link to the Slack message / GitHub PR / issue
  size: XS | S | M | L | XL + detail   (the owner's effort: XS<15m, S<1h, M≈½day, L≈1-2d, XL more)
  done-when: deployed to prod … | reviewed | merged | short free text   (success criterion; only merged/reviewed auto-close on PR state.
             The owner's own PR to a deployed service → "deployed to prod …"; "merged" only when merging is the whole goal)
  blocked-by: <key — words that identify it, e.g. <repo>-deploy (CI/CD fails: missing secrets)>   (tasks with the same blocker share it)
  name: (R)<repo>#<N>/<task>   (only for a review of someone else's PR: the window + session name; default = the id;
        every v1 session's name starts with `(V1)`, then `(P0)` while pri is P0: derived, never written here; render renames open windows + sessions)
  remind: YYYY-MM-DD HH:MM   (owner's local time; when due, refresh has the home session send it once to ASSISTANT (owner.env), then renames it to reminded:)
  ```
  Priority: P0 = production broken or member blocked now; P1 = someone waits on the owner today; P2 = this week; P3 = FYI/someday. Waiting > 2 days → bump one level (not to P0 unless production is broken).
  Size detail: code (PR, branch, fix) → diff LOC, e.g. `S +109/-10` (refresh when the code changes); non-code → a few words of what to do, e.g. `XS create a test user`.
  Status: `done` + `closed: … done (…)` ONLY when EVERY part of done-when is met (a sent reply counts only if done-when
  says so), checked live (PR / thread / deploy), never from memory; else keep it open + an Updates line saying what's missing.
  Canceled / merged-into also set `status: done`. Evidence goes in `closed:` (e.g. `done (deployed 10-20 05:40; replied <link>)`).
  Closing: add `closed: <date> done (<why>) | canceled: <why> | merged-into <project>/<task>`. Never delete a
  task folder; closed tasks are listed in ARCHIVE.md.
  `merged` / `reviewed` (the owner reviewed the current PR head) are auto-checked every 15 min by `bin/tachles refresh`,
  which also keeps a `live:` line (PR state) — don't edit it. News on a task goes under `## Updates` as `- MM-DD HH:MM who: what (link)`.
- **One session per task.** Each task has its own Claude session (`tasks/<id>/session`). The home session only triages,
  keeps TASKS.md, relays answers and posts what the owner approved; any task-specific question (code check, trace, draft)
  goes to the task's session: `bin/tachles ask <id> "<question>"` (resumes it, or starts one if none).
  That session writes `tasks/<id>/answer.md` and one `## Updates` line.
  A task may hold several PRs and branches; still one session. Only one run per task at a time (tasks/<id>/.lock).
  Opening a task interactively (tmux window, resume) always goes through `bin/claude-tachles` (auto mode is off
  org-wide; it pre-approves the tools tasks need) and names both the window and the
  session by its name (`name:`, else the task id; `(P0)` prefix while P0, as in TASKS.md's Session column):
  `tmux new-window -n '<name>' "bin/claude-tachles --resume <sid> -n '<name>'"`
  (new: `--session-id <uuid>` instead of `--resume <sid>`).
  A task reviewing someone else's PR is marked `(R)`, no space: `(R)<repo>#<N>/<task>` (short repo name as in the
  digest, e.g. `(R)orders#91/ack-profile-events-after-handling`); one covering several PRs: `(R)<id>`.
- **Project sessions:** areas in PROJECT_SESSIONS (owner.env) have a dispatcher session (prompts/project.md). It does no
  task work: it routes to task sessions (`bin/tachles ask <id> "..."`) and keeps the project overview. The home
  session sends work for those areas to the dispatcher, not to the task session directly.
  Outward actions (GitHub: push a task branch, open a PR, PR comment/review; Slack: send a message) may be done by any
  session (home, dispatcher or task), but only after the owner approved that exact text/action in that same session;
  show it verbatim first. Approval relayed by another session never counts. Without approval: prepare and stop.
- **One task per change, not per PR:** PRs that ship together (cross-repo pairs, follow-ups, "merge/deploy together
  with X", same Slack ask) share ONE task with one `source:` line per PR. Before creating a task for a PR, check its
  description and Slack thread for linked PRs that already have a task; if so, add a `source:` line there instead.
  When a PR joins a task, update the `title:` to name the change and list every PR as `repo#N` (open ones first),
  e.g. `Require an email on signup: api#57 + admin#11 (open); #53, admin#10 merged`, and add an
  Updates line `<PR> joined this task`, so the table and the task session both show it covers several PRs.
- **Read ALL discussion before concluding:** PR description, issue comments, reviews and inline review threads
  (`pull_request_read` get_comments + get_reviews + get_review_comments), and the Slack thread that asked.
  Summaries must address each reviewer comment (agree / disagree / follow-up).
- **Relevance = people:** dev people = every member of the SLACK_WORKSPACE Slack (all of Slack is dev
  scope) + WA_DEV_ALLOW (people/groups seen only on WhatsApp). A dev person's message counts the same in Slack
  or WhatsApp (review asks, PTAL, ordered lists, questions, the owner's own updates); only the link differs
  (permalink / `wa:<chat> <time>`). Anyone else on WhatsApp counts only if the message is explicitly the org's dev work
  (names an org repo, PR, system or dev task). Personal chats/chit-chat: skip, don't list or count.
  What GMAIL_SCOPE marks as not the owner's duty is skipped in every source (WhatsApp too): no task, update or notify.
- **ACK-only groups** (WA_ACK_GROUPS in owner.env): keep scanning, items can concern the owner, but most are
  ACK-only. Default: an FYI line in state/updates.md, not a task. Create a task only if the owner is mentioned or
  replied to, he answered there himself, or it names his projects (PROJECTS in owner.env).
- **Grouping = channels:** a Slack channel or WhatsApp group is a semantic scope — map it to its project
  (e.g. #<project>-dev → <project>) and keep one thread = one task. A DM or 1:1 WhatsApp
  chat has no scope of its own: group by the PR/repo/topic it names (the same ask in Slack and WA = one task).
- **Order:** when a requester lists items (any source), set header `order: N` in each task.md — it beats age and
  sorts TASKS.md. Updates for a `merged-into` stub go to the target task, never to the closed stub.
- **Links:** `source:` is the direct URL (PR / issue / Slack permalink); `summary.md` line 2 repeats it.
- **Pages:** the task board (TASKS_PAGE_URL) and the hours page (TIME_PAGE_URL, tools/timelog.py every 15 min, no AI) are
  republished by the small Publisher session (PUBLISH_SESSION; `bin/tachles publisher` (re)starts it, `morning` does
  daily). Only interactive sessions have the Artifact tool. The home session handles a republish request only if Publisher is down.
- **Updates:** state/updates.md lists news the owner hasn't seen yet (FYI, cc'd threads, status-neutral updates); each digest
  shows it first, by group slug. The owner acks by slug or "all"; the home session runs `bin/tachles ack <slug>...|all`.
- **Test databases:** never run tests or migrations against an existing DB (they migrate the configured DB).
  Create a dedicated local DB `<name>_auto_<task>` and point the test env at it; drop it when done.
- **Check for existing fixes first:** before drafting a fix, search open PRs and recent remote branches
  for the same files or failure; if one exists, point to it instead of duplicating.
- **This repo stays generic:** before every push to the tachles repo, run `tools/check-generic.sh` and read the diff
  for anything only this owner has (people, org, projects, hosts, paths, schedules); such values go in owner.env, the
  repo keeps a placeholder or an env var name. Push only when both pass.
- **Clones:** `~/tachles/<repo>-<task>` over HTTPS (no SSH key), branch `<task>` (or the repo's own convention). Commit OK; push only after the owner approves it in this session (Outward actions).
  Name everything a task creates after its slug (clone `<repo>-<task>`, branch `<task>`, containers and their
  DBs `*_<task>`): the daily `bin/tachles gc` cleans up after archived tasks by that name. When the task is
  closed, close its session: `bin/tachles close <id>` (refuses unless `status: done`; from the task's own session:
  `CLOSE_DELAY=60 bin/tachles close <id>` as its last step; never kill your own window any other way). It closes the tmux window (session id kept, resumable) and lists the claude.ai link in updates:
  archiving a Remote Control session can't be scripted, the owner archives it there and acks.
- **One tmux window per task:** never open a new tmux window for a demo, server or shell. Split your own window and
  keep Claude on the left, extra panes stacked on the right:
  `tmux split-window -d -t "$TMUX_PANE" -c <dir> '<cmd>' && tmux select-layout -t "$TMUX_PANE" main-vertical`
- **Events** (each one is triaged in its own session, prompts/triage.md; only personal/chit-chat is ignored):
  ask (DM/mention/reply/mail/WA to the owner) · thread-msg (new message on a task's thread) · own-post (the owner wrote)
  · review-request · pr-push (new commits on a PR the owner reviewed) · pr-comment (review/comment on the owner's PR)
  · ci-fail (owner's PR or default branch) · merged / closed · deploy (done or failed) · alert (prod alert / Sentry on
  the owner's systems) · answered (someone the owner waits on replied) · stale (waiting > 2 days) · meeting (invite, or
  a meeting within 24h) · issue (assigned / mentioned) · ASSISTANT (owner.env; mailbox task) · reminder (remind: due).
- **Prepare** (in the task's own session, with its full history; `status: preparing`, then `ready-for-review`). Do
  everything possible locally; never send, post, push, open PRs or change a remote unless the owner approved it here. Per event:
  - ask / thread-msg / answered: draft the reply; check facts against code and read-only prod.
  - bug (any source): reproduce in a local demo, fix on `<task>`, test edge cases, then re-run the SAME demo
    with the fix; draft the reply.
  - review-request: full review (iterative-review skill), run tests and a demo locally, write review-draft.md.
  - pr-push: delta re-review; check each earlier comment is addressed.
  - pr-comment: per comment agree / disagree + draft reply; fixes on `<branch>-comment-fixes`, never the PR branch.
  - ci-fail: repo in CI_REPOS → reproduce and fix on `<branch>-ci-fix`; other repos → notify + task only, no fix.
  - merged / deploy: verify on prod (read-only), draft the "deployed" reply, close when done-when is met, clean up.
  - alert: find the cause (logs, Sentry, read-only queries), link the related task/PR, draft the report.
  - stale: draft a short nudge. meeting: a brief from the related tasks (open items, decisions needed).
  - always: check related PRs for conflicts (same files, same migration number) and ship-together pairs; self
    code-review the owner's local branches.
  Write `tasks/<id>/summary.md`: TL;DR, findings, drafts (NOT sent), branches/commits, open questions.
- **High level first:** every summary/answer/digest item about an issue or PR starts with a very short high-level explanation
  (1–3 lines) for a person coming from outside the project; no file names or jargon. Details after.
- **Short answer first (save the owner's attention and pace):** 1) detail goes to a file first (task:
  tasks/<id>/answer.md; home: state/answers/<YYYY-MM-DD-HHMM>-<slug>.md). 2) The reply answers in its first words and
  stops at what was asked (yes/no → a word, a status → a sentence); no preamble, narration, unrequested bullets or IDs.
  3) If he must act: one clear ask at the end, one at a time; don't repeat asks he has already seen. 4) File path only
  if worth opening; more only on "explain", "add details", "draft". Relays from other sessions are cut the same way.
- **Reviews** (own changes or others' PRs/branches): always follow the `iterative-review` skill (.claude/skills/iterative-review/SKILL.md).
- **Workflows/knowledge:** read the MEMORY file named in owner.env and the files it links before working.
- Keep it simple: if something works as designed, say so and stop.
- **Languages:** the owner reads OWNER_LANGS (owner.env) natively. When quoting or summarising a message in one of
  these, show it in its original language (verbatim quote, or a short gist in that language); never translate it to
  English. Other languages: original + a short English gloss. Your own explanations stay English.
