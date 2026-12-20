---
name: chunk-review
description: Interactive PR review with the owner, one diff chunk at a time — plain explanation + assessment per chunk, the owner approves or comments, approved comments go to a local draft, posted only at the end.
---
# Chunk review
Use when the owner wants to go through a PR's diff with you ("show me the diffs one by one").
0. **Header first**, before anything else:
   - **GitHub project and PR**, bold, as `org/repo#N — title` with the PR link.
   - **Author** (GitHub login and known name).
   - **Earlier discussion**: ONE short sentence, only whether there was any and who (e.g. "2 comments: <reviewer>, author").
   - **Session scope**: if this task/session covers more than one PR, say so up front as a list, one line each:
     `org/repo#N — title · head · state · review: done/drafted/not started`, mark **▶ the one reviewed now**,
     and the order to go through the rest. Never review a PR the owner didn't pick from that list.
   Someone else's PR: task.md has `name: (R)<repo>#<N>/<task>` (CLAUDE.md); add it if missing and tell the owner to `/rename` to its session name (CLAUDE.md).
   Then the PR in 2–3 plain lines (what it does for users, why) and whether its description matches the code.
   Always add: total LOC (+/−) and the number of changed files, and related PRs (linked in the description or
   touching the same code/topic) as `#N state — title`.
1. Split the diff at H0 into chunks and **start where the meaning changes**: first the chunk that defines what the
   change is (data structures/types, schema or migration, interfaces/headers e.g. C++ `.h`, API contracts), then the
   code that implements it, then callers, handlers and wiring, so each chunk reads as a consequence of earlier ones.
   Group tiny related files. Skip tests and generated files unless asked, and say what was skipped. Label "chunk k of N".
2. Per chunk (~40 lines): 1–2 plain lines on what it does, the code, then ✅ fine / ⚠️ blocking (someone else's PR: trivial / non-trivial, iterative-review step 3) /
   💡 optional (always offer shorter or more readable code) / ❓ question, and a recommendation. Wait for the owner.
   **Code is the chunk's diff, as a ```diff block**: the hunk copied from `git diff BASE..H0` with its `-` removed,
   `+` added and ` ` context lines, NEVER changed (no inlined constants, renamed or merged lines, paraphrased calls
   or pseudo-code). Head each block with its file and the hunk's H0 start line (e.g. `ai_tools.go:1186`).
   To shorten, skip whole lines only and mark the gap with `  ✂ … N lines skipped (what they do)`.
   Reviewer notes go only on separate lines or after the code as `// ◀ NOTE: …`, so it's clear they're not in the code.
   Proposed code (fixes, shorter versions) goes in a separate ```diff block against H0, labelled "suggested, not in the PR".
   If the chunk has a visible or UI-triggered effect, show its marked-up screenshot (BASE | H0 when it changes
   behaviour) right after the code: **Visual showcase**, iterative-review skill. Shoot each feature before chunk 1;
   shoot a comment's effect when the owner approves it.
3. Answer the owner's questions plainly. Record only the blocking comments they approve in `tasks/<id>/review-draft.md`
   (an optional one only if the owner asks for it by name),
   anchored file:line at H0 (check with `git show H0:<file>`); on someone else's PR prefixed "must fix" (trivial) or "blocking" (non-trivial).
4. At the end: the **Closing summary** (iterative-review skill), a table of all comments, the proposed verdict and the exact Slack note. Post (pending review →
   inline comments → submit) only after the owner approves that verdict and text verbatim.
