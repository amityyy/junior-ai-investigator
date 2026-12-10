# SQLite migrations

The local SQLite database holds investigation state: review decisions, notes, conversations and uploaded-document metadata. It never holds public knowledge, which lives in PostgreSQL. Each schema change is one `.sql` file in this directory. The app applies pending migrations at startup, and you can also run `python -m investigator migrate`.

## Rules

- **Name:** `NNNN_short_description.sql`, using lowercase letters, digits and underscores. For example, `0601_review_decisions.sql`.
- **Add, never edit.** Each applied file is recorded with a checksum, so editing one stops the app with an error. Make a new migration to change the schema.
- **One transaction per file.** The runner wraps each file in its own transaction, so do not add `BEGIN` or `COMMIT`. Trigger bodies may still use `BEGIN ... END`.
- **Own your tables.** A migration creates or alters only tables that belong to its feature. Do not depend on a table from a range that has not merged yet.

## Version ranges

Parallel PRs use separate ranges so they never claim the same number:

| Range | Owner |
|---|---|
| `0100`–`0199` | PR #1 foundation (none needed yet) |
| `0200`–`0299` | PR #2 case evidence |
| `0300`–`0399` | PR #3 public knowledge (normally PostgreSQL, not SQLite) |
| `0400`–`0499` | PR #4 uploaded documents |
| `0500`–`0599` | PR #5 assessment snapshots |
| `0600`–`0699` | PR #6 human review |
| `0700`–`0799` | PR #7 case conversation and reassessment |
| `0800`–`0899` | PR #8 reviewer release fixes |
| `0900`+ | Follow-up work after the core PRs |

If you switch branches and the app reports migrations it does not know about, delete `.local/investigator.sqlite3`. It holds only local demo state.
