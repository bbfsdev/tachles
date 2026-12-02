---
name: comments-review
description: Interactive pass over reviewer comments on the owner's PR, one item at a time (most prominent first, dependent comments grouped) — comments, code, suggested fix, suggested reply; owner approves; push/replies at the end.
---
# Comments review
Use when the owner wants to go through review comments on their own PR ("go over X's comments").
0. Start with the PR in 2–3 plain lines (what it does for users, why), then how many comments and items. If the
   fixes change what the PR does, propose the updated PR description now; it is posted with the replies at the end.
1. Collect every unresolved review comment, inline thread and review body (`pull_request_read` get_review_comments,
   get_reviews, get_comments). **Order by meaning, most prominent first**: the comments that question the design,
   the data/contract or correctness come before local code issues, and nits come last; file order doesn't matter.
   **Group dependent comments**: if the answer to one changes the answer to another (same root cause, a design choice
   that decides several call sites, a rename used in many places), present them together as one item, the deciding
   comment first, and say what follows for the others. Merge plain duplicates too. Label "item k of N (comments …)".
2. Per item (~40 lines), these parts:
   - **Comment(s):** the reviewer's words verbatim (original language) with file:line, plus 1 plain line on what they mean.
   - **Code:** the lines they point at (trimmed).
   - **Suggested fix:** the smallest change as a regular git diff (```diff block, `-` old / `+` new lines, file:line
     header; offer a shorter or more readable version); or, if you disagree, why and no diff.
     If a fix commit already exists, show the part of it that answers this comment.
   - **Suggested reply:** 1–3 lines for the thread, ready to post.
   - **Showcase:** for a comment with a visible or UI-triggered effect, a marked-up screenshot: PR head | suggested fix,
     side by side (**Visual showcase**, iterative-review skill).
   End with a recommendation and wait for the owner.
3. Apply only the fixes the owner approves, as local commits (tests green, no push). Record each approved reply in
   `tasks/<id>/replies-draft.md` with its comment id.
4. At the end: a table (comment → fix commit / reply), the push command and the re-review request. Push, post the
   replies (in-thread, by comment id) and re-request review only after the owner approves the whole set verbatim.
End with the **Closing summary** (iterative-review skill).
