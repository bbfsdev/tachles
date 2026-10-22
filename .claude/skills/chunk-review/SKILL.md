---
name: chunk-review
description: Interactive PR review with the owner, one diff chunk at a time — plain explanation + assessment per chunk, the owner approves or comments, approved comments go to a local draft, posted only at the end.
---
# Chunk review
Use when the owner wants to go through a PR's diff with you ("show me the diffs one by one").
0. Start with the PR in 2–3 plain lines (what it does for users, why) and whether its description matches the code.
   Always add: total LOC (+/−) and the number of changed files, and related PRs (linked in the description or
   touching the same code/topic) as `#N state — title`.
1. Split the diff at H0 into chunks and **start where the meaning changes**: first the chunk that defines what the
   change is (data structures/types, schema or migration, interfaces/headers e.g. C++ `.h`, API contracts), then the
   code that implements it, then callers, handlers and wiring, so each chunk reads as a consequence of earlier ones.
   Group tiny related files. Skip tests and generated files unless asked, and say what was skipped. Label "chunk k of N".
2. Per chunk (~40 lines): 1–2 plain lines on what it does, the real code (trimmed), then ✅ fine / ⚠️ blocking /
   💡 optional (always offer shorter or more readable code) / ❓ question, and a recommendation. Wait for the owner.
3. Answer the owner's questions plainly. Record only the comments they approve in `tasks/<id>/review-draft.md`,
   anchored file:line at H0 (check with `git show H0:<file>`), with their severity.
4. At the end: a table of all comments, the proposed verdict and the exact Slack note. Post (pending review →
   inline comments → submit) only after the owner approves that verdict and text verbatim.
