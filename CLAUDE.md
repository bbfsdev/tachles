# auto-claude rules (every run in this folder)

User: the owner — Slack `owner-slack` (workspace workspace), GitHub `OWNER_GITHUB`, org ORG_GITHUB.

- **NO external side effects.** No Slack send/draft/react/canvas, no GitHub comments/reviews/PRs/branches/pushes, no emails. Output goes only to files in ~/auto-claude. the owner decides and sends.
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
- **Clones:** `~/auto-claude/<repo>-<task>` over HTTPS (no SSH key), local branch `auto/<task>`. Commit OK, never push.
- **Prepare** a task: set `status: preparing`, understand it, reproduce if cheap, draft a fix or review. Write `tasks/<id>/summary.md`: TL;DR, findings, proposed reply (draft text — NOT sent), branch/commit if any, open questions. Then set `status: ready-for-review`.
- **Workflows/knowledge:** read `~/.claude/projects/-home-user/memory/MEMORY.md` and the files it links before working.
- Keep it simple: if something works as designed, say so and stop.
