# Architecture decision records

Each record captures one significant decision: the context, what we chose, and what follows from it. Records are numbered and never rewritten. To change a decision, add a new record that supersedes the old one and update the old record's status.

| ADR | Decision | Status |
|---|---|---|
| [0001](0001-react-fastapi-single-process.md) | React and FastAPI, served as one process for reviewers | Accepted |
| [0002](0002-contract-first-api.md) | Contract-first API: Pydantic, committed OpenAPI, generated TypeScript | Accepted |
| [0003](0003-storage-split.md) | SQLite for investigation state, PostgreSQL with pgvector for public guidance only | Accepted |
| [0004](0004-extension-by-discovery.md) | Extend by adding files: discovered routes, commands, migrations and features | Accepted |
| [0005](0005-toolchain-pins-and-portable-lockfiles.md) | Toolchain pins and lockfiles without registry URLs | Accepted |
| [0006](0006-provenance-errors-and-logging.md) | Explicit provenance, one error envelope and privacy-safe logs | Accepted |
| [0007](0007-local-document-store-and-pymupdf.md) | Uploads in a local document store, case-scoped IDs, PyMuPDF text extraction | Accepted |
| [0008](0008-knowledge-bundle-and-visible-degradation.md) | Fingerprinted public-guidance bundle, OR-ed keyword terms and visible keyword-only fallback | Accepted |
| [0009](0009-checked-assessment-batch-and-replay.md) | Retrieve-then-assess batch with code checks, labeled fallback, versioned snapshots and a no-key replay | Accepted |
| [0010](0010-human-review-records-and-save-time-safety.md) | Append-only human review records and finding verdicts, stale-write 409s and safety limits enforced at save time | Accepted |
| [0011](0011-checked-case-conversation-and-versioned-reassessment.md) | Case chat with bounded read-only tools and checked replies; reassessment as a new version | Accepted |
| [0012](0012-ai-signal-guide-and-concern-threads.md) | The AI decides which signals matter: a checked signal guide, same-setting positions instead of cutoffs, and concern threads; a checklist only as fallback and evaluation baseline | Accepted |

Start a new record from the [template](template.md). Use the next number and a short, lowercase file name.
