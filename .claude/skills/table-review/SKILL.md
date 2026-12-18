---
name: table-review
description: Same as chunk-review (header, chunking in meaning order, exact diff blocks, draft, post at the end), but each chunk's comments are shown as a table: id, where, type (blocking/optional/question + sub-type), comment, recommendation.
---
# Table review
Use when the owner asks for a "table review" of a PR. Follow the `chunk-review` skill in full (header, chunk order,
"chunk k of N", exact ```diff blocks, visual showcase, review-draft.md, closing summary, posting rules), with one change in step 2:
after each chunk's 1–2 plain lines and its code, show its comments as a table instead of free text, then wait for the owner:

| # | Where (file:line at H0) | Type | Comment | Recommendation |
|---|---|---|---|---|
| 3.1 | `orders.go:212` | ⚠️ blocking · non-trivial | what is wrong, one line | what to do about it (post / drop / ask the author) |
| 3.2 | `orders.go:240` | 💡 optional · shorter | a 3-line version exists | tell the owner only |

Type is always `<type> · <sub-type>`:
- ⚠️ **blocking** · `trivial` (posted as "must fix") | `non-trivial` (posted as "blocking"). On the owner's own PR there is no sub-type.
- 💡 **optional** · `shorter` | `readability` | `other`. Never posted unless the owner names it.
- ❓ **question** · `to owner` | `to author`.
- ✅ **fine**: one row, used only when the chunk has no other comments.

Rows are numbered `<chunk>.<n>`, so the owner can answer by id ("post 3.1, drop 3.2"). Suggested code goes in a
separate ```diff block under the table, labelled "suggested, not in the PR · for 3.2".
