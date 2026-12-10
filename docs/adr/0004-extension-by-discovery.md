# 0004. Extend by adding files, not by editing registries

- **Status:** Accepted
- **Date:** 2026-12-09
- **Roadmap PR:** #1

## Context

PRs #2 and #3, #4 and #5, and #6 and #7 are developed in parallel. A central route list, command list, marker list or settings class would make every one of those pairs conflict.

## Decision

- Route modules in `investigator/api/routes/` expose `router`; the app mounts every module under `/api` in name order. A module without a router fails startup.
- CLI modules in `investigator/cli/commands/` expose `register(subparsers)`.
- SQLite migrations use per-PR version ranges.
- Feature settings live in the feature package and read variables with `env_value`. `Settings` holds only app-wide values.
- Test resources (`postgres`, `supplied_data`, `live_model`) are registered once, with fixtures that skip with a reason when the resource is missing.
- Each UI feature owns a folder in `frontend/src/features/`.
- Shared documentation tables are kept sorted so parallel additions land in different places.

## Consequences

- Parallel PRs mostly add files; remaining conflicts are small and in documentation.
- Discovery is implicit, so the architecture guide documents every extension point and tests assert the expected routes are mounted.
