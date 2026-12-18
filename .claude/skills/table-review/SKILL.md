---
name: table-review
description: One-shot PR review: chunk-review's header and chunking, then ALL comments of the PR in ONE table with a chunk column and ONE owner answer. No per-chunk stops.
---
# Table review
Use when the owner asks for a "table review" of a PR. No stops per chunk.
1. Header as `chunk-review` step 0.
2. Chunk the diff as `chunk-review` step 1 and review every chunk at H0 yourself (trivial/non-trivial per
   `iterative-review` step 3). Shoot the **Visual showcase** (iterative-review) now: features base | h0,
   each visible blocking row h0 | fix. No local login → no shots; say why in one line.
3. ONE table, sorted by chunk, then blocking, question, optional; skipped files in one line under it:

| # | Chunk | Where (file:line at H0, linked) | Type | Comment | Recommendation |
|---|---|---|---|---|---|
| 1 | 1 · new date field (schema) | `files.go:212` | ⚠️ blocking · non-trivial | what is wrong, one line | post as "blocking" |
| 2 | 2 · handler wiring | `api.go:240` | 💡 optional · shorter | a 3-line version exists | don't post |
| 3 | 3 · page label | — | ✅ fine | nothing to change | — |

   Chunk = `<k> · <what this group of changes does>`; a chunk with no comments gets one ✅ fine row. Type:
   - ⚠️ **blocking** · `trivial` (posted "must fix") | `non-trivial` (posted "blocking"); no sub-type on the owner's own PR.
   - ❓ **question** · `to reviewer` (the owner answers it in the same reply) | `to author` (posted only if the owner names its #).
   - 💡 **optional** · `shorter` | `readability` | `other`; posted only if the owner names its #.
4. Under the table: the hunk for blocking and question rows (chunk-review step 2's diff rules), suggested code
   labelled "suggested, not in the PR · for #N", the shots, the **Closing summary** (iterative-review; it may cite
   table #s), and the exact text of each comment to post (blocking rows) and the Slack note.
5. ONE ask: "Answer the ❓ rows; post as shown, or change rows (e.g. 'drop 1, post 2')?". "Post as shown" approves that text verbatim. If
   the answer changes what is posted, show the new exact text and verdict once and wait for "post". Record as
   `chunk-review` step 3 in `review-draft.md`, then post (pending review → inline comments → submit).
