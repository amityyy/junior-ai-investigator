# 0002. Make the API contract-first

- **Status:** Accepted
- **Date:** 2026-12-09
- **Roadmap PR:** #1

## Context

Several PRs change the backend and the frontend in parallel. Hand-written TypeScript types drift from the Python models, and drift shows up only at runtime in front of an investigator.

## Decision

- Pydantic models in `investigator.contracts` are the single source of truth. They subclass `ContractModel`, which forbids unknown fields and marks serialized defaults as required, so generated types are not needlessly optional.
- `python -m investigator export-openapi` writes `contracts/openapi.json`. It is committed, rendered deterministically without reading the environment, and a test fails when it is stale.
- The frontend generates `schema.gen.ts` from that file with `openapi-typescript` before `dev`, `build`, `typecheck` and `test`. The generated file is not committed.
- Example responses in `contracts/examples` are validated against the models in backend tests and imported by frontend tests.
- Contract models encode invariants the UI relies on: citations belong to the open case, a held case cannot be in Quick review, a missing value is `null` rather than `0`, and assessment IDs are derived from case, version and digest.

## Consequences

- A contract change fails the build on whichever side has not caught up.
- Every API change also touches `contracts/openapi.json` and usually an example. That is intentional review surface.
- Validation inside contract models means invalid data cannot be served even if a service has a bug.
