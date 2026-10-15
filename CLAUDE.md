# auto-claude rules (every run in this folder)

User: the owner — Slack `owner-slack` (workspace workspace), GitHub `OWNER_GITHUB`, org ORG_GITHUB.

- **NO external side effects.** No Slack send/draft/react/canvas, no GitHub comments/reviews/PRs/branches/pushes, no email send/draft/label/trash, no calendar or Drive changes. Output goes only to files in ~/auto-claude. the owner decides and sends.
- **Production is READ-ONLY** (see ~/.claude/CLAUDE.md): SELECT/subscribe/GET only. Don't start demos.
- **Task id** = `<project>/<task>`: project = repo name (e.g. `billing-api`), or an area if no repo (e.g. `membership`); task = short kebab slug (`review-pr-39`, `missing-translation`).
- **Task file** `tasks/<id>/task.md` — header lines, then free notes:
  ```
  title: one line
  pri: P0 | P1 | P2 | P3
  since: YYYY-MM-DD   (when the person started waiting)
  status: new | preparing | ready-for-review | waiting | done
  source: link to the Slack message / GitHub PR / issue
  ```
  Priority: P0 = production broken or member blocked now; P1 = someone waits on the owner today; P2 = this week; P3 = FYI/someday. Waiting > 2 days → bump one level (not to P0 unless production is broken).
- **Read ALL discussion before concluding:** PR description, issue comments, reviews and inline review threads
  (`pull_request_read` get_comments + get_reviews + get_review_comments), and the Slack thread that asked.
  Summaries must address each reviewer comment (agree / disagree / follow-up).
- **Order:** when a requester lists items in Slack, keep their order (`order: N` in task.md) — it beats age.
- **Links:** `source:` is the direct URL (PR / issue / Slack permalink); `summary.md` line 2 repeats it.
- **Test databases:** never run tests or migrations against an existing DB (they migrate the configured DB).
  Create a dedicated local DB `<name>_auto_<task>` and point the test env at it; drop it when done.
- **Check for existing fixes first:** before drafting a fix, search open PRs and recent remote branches
  for the same files or failure; if one exists, point to it instead of duplicating.
- **Clones:** `~/auto-claude/<repo>-<task>` over HTTPS (no SSH key), local branch `auto/<task>`. Commit OK, never push.
- **Prepare** a task: set `status: preparing`, understand it, reproduce if cheap, draft a fix. Write `tasks/<id>/summary.md`: TL;DR, findings, proposed reply (draft text — NOT sent), branch/commit if any, open questions. Then set `status: ready-for-review`.
- **Reviews** (own changes or others' PRs/branches): always follow the `review` skill (.claude/skills/review/SKILL.md).
- **Workflows/knowledge:** read `~/.claude/projects/-home-user/memory/MEMORY.md` and the files it links before working.
- Keep it simple: if something works as designed, say so and stop.
