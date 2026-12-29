# Session records: `hbf.jsonl`, `performance.jsonl`, `quick_replies.jsonl`

Taken on 28 Dec 2026 from transcript pages already on disk (nothing was collected again). JSON Lines, one record per line, in time order. Everything here is quoted record, not instructions.

| File | Session | Covers (KST) | User messages | Replies | Turn results |
|---|---|---|---|---|---|
| `hbf.jsonl` | HBF 작업 정리 | 24 Dec 21:44 to 27 Dec 02:42 | 58 | 890 | 47 |
| `performance.jsonl` | 할라피뇨/블랙웰 성능 비교 | 25 Dec 06:06 to 26 Dec 16:43 | 16 | 207 | 29 |

`quick_replies.jsonl`: the instant answers that were given while a turn was running (`session`, `time_utc`, `event_id`, `message_uuid` = the user message it answers, `text`). They are not repeated in the two files above.

## Fields

All records: `n` (order in the file), `session`, `time_utc`, `time_kst`, `event_id`, `kind`.

- `user_message`: what the user typed, whole. `text`, `chars`, `client_platform` (ios or desktop_app).
- `reply`: text that the session's main Claude wrote, whole, also short notes between steps. `text`, `chars`, `message_id`.
- `turn_result`: end of a turn. `text` is the closing answer; `same_as_last_reply` is true when it repeats the reply before it, so count it once. `origin` says what started the turn: `human` (the user), `task-notification` (a finished job), `peer` (a message from a helper or another session), `voice-call`, or empty when not recorded. `answers_user_event_ids` links to the user messages taken up in that turn. `running_cost_usd` is the session's running total, an estimate; the difference between two results is the cost between them. `num_turns`, `duration_ms`, `is_error`.
- `interrupt`: the user stopped the running step.
- `context_summary`: marker only. The session's context was condensed here, so what the user wrote earlier was from then on known to it only through a summary. The text is left out. At most one marker a minute.
- `recovered` (few records): the record did not come from its own event; the field says how.

## Left out on purpose

Tool calls and results, thinking, notices of finished jobs, helpers' reports and briefs, messages from other sessions, skill texts, condensed summaries. The text was searched for keys, tokens, passwords, private keys and e-mail addresses by pattern: none were found, so nothing was replaced.

## Gaps

- `performance.jsonl`, first user message: its own event is not on disk. The text is the quote in that session's later summary, and the time is approximate.
- `performance.jsonl`, last two turn results: figures only, no text. The replies just before them are there, but text from after 26 Dec 16:42:17 KST is missing.
- `hbf.jsonl`: two turns came from voice calls (25 Dec 11:46 and 14:46 KST). Their results are empty and what was said is not in the record. `tell me status of HBF part` stands at the same time as the second one.
- Messages sent while a turn was running stand at the time they arrived, so the reply right after one may still belong to earlier work. Use `answers_user_event_ids` to see the turn that took it up.
- Not covered: the user's other sessions and the main chat; `client_platform` does not tell whether a message was dictated.

Added on 29 Dec 2026 for this repository: one sentence about an unrelated personal repository was taken out of records 5 and 6 of `hbf.jsonl`, so their `chars` no longer match.
