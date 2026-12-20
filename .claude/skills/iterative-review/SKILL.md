---
name: iterative-review
description: Iterative code review with a contextless sub-agent per round. Use for self-review of our own changes and for reviewing external PRs/branches. Splits findings into blocking/optional, fixes, re-reviews.
---
# Review

For a review with the owner, use `chunk-review` (chunk by chunk) or `table-review` (one table, one answer).

Roles: a NEW contextless sub-agent does the code review each round (and proposes severities); the task's own
session classifies (confirms or overrides severity), fixes, commits, and writes the output.

## Setup (in the task's own session)
- External PR: task.md has `name: (R)<repo>#<N>/<task>` (CLAUDE.md); add it if missing and tell the owner to `/rename` to its session name (CLAUDE.md).
- Work in the task-local clone `~/tachles/<repo>-<task>`. Record BASE (merge-base with the target
  branch) and H0 (head as received) in summary.md.
- External PR/branch: create temp branch `auto/review-<task>` at H0; all fixes go there, never to theirs.
- Read ALL discussion (description, comments, reviews, inline threads, the Slack ask) — in this session only.

## Round N (repeat)
1. Build + tests (dedicated DB per CLAUDE.md). Record results.
2. Spawn a NEW contextless sub-agent (Agent tool, never a resumed one). Give it ONLY: clone path, the range
   `BASE..HEAD`, the checklist below, and the output format. Forbid reading the PR/issue text, comments,
   Slack, tasks/, memory, and earlier rounds. It verifies each finding against the code before listing it
   and proposes a severity.
3. This session classifies every finding: **blocking** (wrong behaviour, data loss, security, broken build or
   tests, a regression vs BASE) or **optional** (robustness, clarity, style, pre-existing issues). Double-check
   each against the code and the discussion; drop false ones with a one-line reason.
   External PR: also tag each blocking finding **trivial** (a small fix, or a large but obvious one) or **non-trivial**.
   **Simplify** findings (a smaller, shorter or more readable version that does the same) are reported as
   optional, but they keep the loop going like blocking ones.
4. If there are no blocking and no simplify findings → stop (external PR: no blocking → stop). Else fix ALL
   findings (blocking and optional; external PR: blocking only),
   add or adjust tests, commit `review round N: <summary>`, go to round N+1.
5. Stop after 5 rounds even if blocking findings remain; report them as unresolved.

## Checklist for the sub-agent
Correctness and edge cases · regressions vs BASE · security (injection, authz, leaks) · data and migrations
(locking, reversibility, data loss) · concurrency · error handling · API/event contracts with other services ·
tests (cover the change? would they fail without it?) · simplicity: ALWAYS look for smaller, shorter, more
readable code doing the same, and give the shorter version as the suggested fix.
Output per finding: proposed severity, file:line, concrete failure scenario, suggested fix.

## Visual showcase (change visible in a UI, or run by a UI action, even if backend-only)
Goal: the owner understands the code from what it does on screen. Done by the review's own session, never a
sub-agent. Timing: iterative-review after round 1 (later rounds: new H0 findings only); chunk-review: features before
chunk 1, a comment when approved; table-review: before the table; comments-review: per item.
- Run each side in its own worktree `<repo>-<task>-<side>` at its commit (side = base, h0, fix; fix = H0 + the
  suggested diff, uncommitted), DB `<name>_<side>_auto_<task>` with the same seed, containers `*_<side>_<task>`, separate
  ports, servers in a split pane; demo dependency table. Features compare base | h0; findings and comments h0 | fix;
  same steps and data.
  Log in with a local/test user; a prod Keycloak login needs the owner's OK: he logs in once in a headed browser
  and the script reuses that session (storageState).
- Drive the use case with `tasks/<id>/shots/drive.js` (Playwright + Chromium installed once in
  `~/tachles/tools/node_modules`; run with `NODE_PATH` there; CommonJS `require('playwright')`) and screenshot each feature and each finding with a
  visible effect.
- Mark up with numbered red callouts (PIL) and a 1-line caption per number next to the shot.
- Save `tasks/<id>/shots/NN-<what>.png`; in summary.md, review-draft.md and replies-draft.md put it on its own
  `shot:` line under the item, never inside comment text (`shot:` lines are never posted). Send the shots to the
  owner (SendUserFile) when available, else list the paths. No demo possible → say why in one line.
- When the review ends: stop the servers, drop the DBs, remove the worktrees.

## Output
- summary.md starts with a header: **`org/repo#N — title`** (bold, with the PR link), **Author** (login and known
  name), and **Earlier discussion** in ONE short sentence (whether any, and who). Then a rounds table (round, sha, blocking/optional counts, verdict), final verdict, and remaining
  findings.
- **Self-review:** the commits stay on the task branch. Push or open a PR only with the owner's approval.
- **External review:** the draft review comments must match the ORIGINAL code (H0), not our final iteration:
  - Anchor every comment to file:line **at H0**, quoting code that exists at H0 (check with `git show H0:<file>`).
  - Round-1 findings map directly. Later-round findings: keep only if the issue exists at H0; drop any that
    only concern our own fix commits.
  - Write each fix as a suggestion ("consider …" or a small diff against H0), not as "I changed".
  - Draft only **Blocking** comments, prefixed "must fix" (trivial) or "blocking" (non-trivial); verdict per Closing
    summary. Optional findings are listed to the owner (summary.md, closing summary), never drafted or posted unless
    he asks for that one. Address every existing reviewer comment
    (agree / disagree / follow-up).
  - Keep `auto/review-<task>` local as a reference fix. Never push it without approval.

## Closing summary (every review ends with it: review, chunk-review, table-review, comments-review)
Short, in this order:
- **Header** as at the start of a chunk review: `org/repo#N — title` (link), author, earlier discussion (one sentence).
- **Size:** `+A/−D LOC, F files` (tests/generated counted apart).
- **Core idea:** what it changes and why, 1–2 plain lines; **how:** the approach in 1–2 lines (main types/flow).
- **Blocking:** numbered, one line each: file:line, trivial / non-trivial on an external PR (or "none").
- **Optional:** numbered, one line each (or "none"); for the owner only, not posted.
- **Showcase:** links to `shots/` (or why none).
- **Verdict:** approve / request changes / comment; external PR: request changes if any non-trivial blocking,
  approve with "must fix" comments if trivial only.
