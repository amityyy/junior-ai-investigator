# API examples

Each JSON file here is an example response from the API contract in [`../openapi.json`](../openapi.json). Backend tests validate every file against its Pydantic model. Frontend tests use the same files, so both sides break when the contract drifts.

**Files ending in `.fixture.json` are hand-written test data, not AI output.** Their batch provenance is `fixture`, their case IDs are in the `C9xxx` range that the supplied referrals do not use, and their text starts with `FIXTURE`. The UI must show fixture data as test data. Do not ship these files as a replay or present them as real assessments.

| File | Contract | Shows |
|---|---|---|
| `runtime.not-ready.json` | `RuntimeInfo` | The state after PR #1: no assessment batch and no live AI |
| `runtime.fixture.json` | `RuntimeInfo` | A loaded fixture batch, for UI development |
| `queue.fixture.json` | `QueueResponse` | All three lanes, safety holds, an AI draft, a rules-only fallback and a version 2 assessment |
| `case-detail.fixture.json` | `CaseDetail` | Evidence with a missing value, both kinds of citation and each source status |
| `error.stale-assessment.json` | `ErrorEnvelope` | The `409` returned when a save targets an outdated assessment |

To add an example, also register it in `tests/unit/test_contract_examples.py`.
