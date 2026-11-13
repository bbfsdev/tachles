# auto-claude rules (every run in this folder)

Owner, accounts, org and mail scope: @~/.config/auto-claude/owner.env (local, never committed). "The owner" = OWNER_NAME there; "the org" = ORG.

- **NO external side effects.** No Slack send/draft/react/canvas, no GitHub comments/reviews/PRs/branches/pushes, no email send/draft/label/trash, no calendar or Drive changes. Output goes only to files in ~/auto-claude, except the home session republishing the owner's private task page (TASKS_PAGE_URL) when render asks. The owner decides and sends.
- **Production is READ-ONLY** (see ~/.claude/CLAUDE.md): SELECT/subscribe/GET only. Don't start demos.
- **Task id** = `<project>/<task>`: project = repo name (e.g. `billing-api`), or an area if no repo (e.g. `membership`); task = short kebab slug saying what it is about, never a bare number (`keep-specials-on-email-merge`, `missing-translation`; not `review-pr-39`).
- **Task file** `tasks/<id>/task.md` — header lines, then free notes:
  ```
  title: one line
  pri: P0 | P1 | P2 | P3
  since: YYYY-MM-DD   (when the person started waiting)
  status: new | preparing | ready-for-review | waiting | done
  source: link to the Slack message / GitHub PR / issue
  size: XS | S | M | L | XL + detail   (the owner's effort: XS<15m, S<1h, M≈½day, L≈1-2d, XL more)
  done-when: merged | reviewed | short free text   (success criterion; only merged/reviewed auto-close on PR state.
             If users only get the change after a release, write "deployed to prod …", not "merged")
  blocked-by: <key — words that identify it, e.g. <repo>-deploy (CI/CD fails: missing secrets)>   (tasks with the same blocker share it)
  remind: YYYY-MM-DD HH:MM   (owner's local time; when due, refresh has the home session send it once to ASSISTANT (owner.env), then renames it to reminded:)
  ```
  Priority: P0 = production broken or member blocked now; P1 = someone waits on the owner today; P2 = this week; P3 = FYI/someday. Waiting > 2 days → bump one level (not to P0 unless production is broken).
  Size detail: code (PR, branch, fix) → diff LOC, e.g. `S +109/-10` (refresh when the code changes); non-code → a few words of what to do, e.g. `XS create a test user`.
  Status: set `done` ONLY when done-when is met, checked against the live source (PR / thread / deploy), never from
  memory, and put the evidence in `closed:` (e.g. `done (deployed 10-20 05:40; replied <link>)`), not the criterion text.
  Closing: add `closed: <date> done (<why>) | canceled: <why> | merged-into <project>/<task>`. Never delete a
  task folder; closed tasks are listed in ARCHIVE.md.
  `merged` / `reviewed` (the owner reviewed the current PR head) are auto-checked every 15 min by `bin/auto-claude refresh`,
  which also keeps a `live:` line (PR state) — don't edit it. News on a task goes under `## Updates` as `- MM-DD HH:MM who: what (link)`.
- **One session per task.** Each task has its own Claude session (`tasks/<id>/session`). The home session only triages,
  keeps TASKS.md, relays answers and posts what the owner approved; any task-specific question (code check, trace, draft)
  goes to the task's session: `bin/auto-claude ask <id> "<question>"` (resumes it, or starts one if none).
  That session writes `tasks/<id>/answer.md` and one `## Updates` line.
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
- **ACK-only groups** (WA_ACK_GROUPS in owner.env): keep scanning, items can concern the owner, but most are
  ACK-only. Default: an FYI line in state/unacked.md, not a task. Create a task only if the owner is mentioned or
  replied to, he answered there himself, or it names his projects (PROJECTS in owner.env).
- **Grouping = channels:** a Slack channel or WhatsApp group is a semantic scope — map it to its project
  (e.g. #<project>-dev → <project>) and keep one thread = one task. A DM or 1:1 WhatsApp
  chat has no scope of its own: group by the PR/repo/topic it names (the same ask in Slack and WA = one task).
- **Order:** when a requester lists items (any source), set header `order: N` in each task.md — it beats age and
  sorts TASKS.md. Updates for a `merged-into` stub go to the target task, never to the closed stub.
- **Links:** `source:` is the direct URL (PR / issue / Slack permalink); `summary.md` line 2 repeats it.
- **Ack:** state/unacked.md lists news the owner hasn't seen yet (FYI, cc'd threads, status-neutral updates); each digest
  shows it first. The owner acks by number or "all"; the home session runs `bin/auto-claude ack <n>...|all`.
- **Test databases:** never run tests or migrations against an existing DB (they migrate the configured DB).
  Create a dedicated local DB `<name>_auto_<task>` and point the test env at it; drop it when done.
- **Check for existing fixes first:** before drafting a fix, search open PRs and recent remote branches
  for the same files or failure; if one exists, point to it instead of duplicating.
- **Clones:** `~/auto-claude/<repo>-<task>` over HTTPS (no SSH key), local branch `auto/<task>`. Commit OK, never push.
  When the task is closed, delete its clone, but only if it has no unpushed commits or changes (else keep it and say so).
  Also close its tmux windows: the Claude session from `tasks/<id>/session` and its demo windows, but only when idle
  (no running process besides an idle shell or Claude at its prompt); the session id stays, so it can be resumed.
- **Prepare** a task: set `status: preparing`, understand it, reproduce if cheap, draft a fix. Write `tasks/<id>/summary.md`: TL;DR, findings, proposed reply (draft text — NOT sent), branch/commit if any, open questions. Then set `status: ready-for-review`.
- **High level first:** every summary/answer/digest item about an issue or PR starts with a very short high-level explanation
  (1–3 lines) for a person coming from outside the project; no file names or jargon. Details after.
- **Short answer first:** reply to the owner with ONE short, coherent, high-level sentence. Add details, tables,
  options or drafts only when he asks ("explain", "add details", "draft").
- **Reviews** (own changes or others' PRs/branches): always follow the `review` skill (.claude/skills/review/SKILL.md).
- **Workflows/knowledge:** read the MEMORY file named in owner.env and the files it links before working.
- Keep it simple: if something works as designed, say so and stop.
- **Languages:** the owner reads OWNER_LANGS (owner.env) natively. When quoting or summarising a message in one of
  these, show it in its original language (verbatim quote, or a short gist in that language); never translate it to
  English. Other languages: original + a short English gloss. Your own explanations stay English.
