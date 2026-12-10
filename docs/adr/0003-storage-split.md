# 0003. Split storage: SQLite for investigation state, PostgreSQL for public guidance

- **Status:** Accepted
- **Date:** 2026-12-09
- **Roadmap PR:** #1 (SQLite); PostgreSQL arrives in #3

## Context

The app stores two very different kinds of data. Investigation state (reviews, notes, conversations, document metadata, assessment snapshots) is small, local and case-specific. Public guidance needs keyword and vector search. Mixing them risks case data leaking into a shared search index, and running a database server just for local review state adds setup for reviewers.

## Decision

- **SQLite** holds investigation state. Each schema change is one SQL file applied once, in version order, inside a transaction, and recorded with a checksum. Editing an applied migration, or opening a database created by another branch, fails with a clear message. Parallel PRs use separate version ranges.
- **PostgreSQL with pgvector** holds only approved public passages, cards and embeddings. The knowledge package owns its DDL and loads a versioned bundle without a model call. Case data, uploads, notes and chat never enter it.
- Original uploads live in a local document store behind a `DocumentStore` interface, outside any public static folder.

## Consequences

- Reviewers can browse saved work with SQLite alone; retrieval needs a PostgreSQL instance with pgvector.
- Two persistence mechanisms to maintain, each with a narrow purpose.
- If investigation state must be shared between users, revisit moving it to a server database behind the same service interfaces.
