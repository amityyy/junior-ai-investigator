# Architecture

This guide describes how the code is organized and the rules that keep parallel work safe. The product and its reasoning approach are in the [design plan](design-plan.md); significant decisions are in the [decision records](adr/README.md); the workflow and checks are in [CONTRIBUTING.md](../CONTRIBUTING.md).

## System context

```mermaid
flowchart LR
    Investigator((Investigator)) --> React["React app<br/>frontend/"]
    React -->|"same-origin /api, JSON"| API["FastAPI<br/>investigator.api"]
    API --> Services["Feature services<br/>referrals, rules, knowledge,<br/>assessments, review, conversation"]
    CLI["CLI<br/>python -m investigator"] --> Services
    Services --> SQLite[("SQLite<br/>investigation state")]
    Services --> Postgres[("PostgreSQL + pgvector<br/>public guidance only")]
    Services --> Files[("Local document store<br/>case uploads")]
    Services --> CSV[/"Referral CSV"/]
    Services -.->|"live AI only"| Model["OpenAI API"]
```

The browser talks only to `/api`. It never reaches a database, a file or the model directly. The CLI calls the same services as the API, so batch preparation and the browser see identical results.

## Run modes

| Mode | Processes | Live AI | Use |
|---|---|---|---|
| Reviewer | FastAPI serves the built React app and `/api` from one process | Off unless `OPENAI_API_KEY` and `OPENAI_MODEL` are set | Trying the prototype |
| Development | FastAPI plus the Vite dev server, which forwards `/api` | Same | Changing the UI with live reload |

Saved assessments, evidence and human review work without a key. Live chat and reassessment need one.

## Layers and dependency rules

| Layer | Package | May depend on | Must not |
|---|---|---|---|
| Contracts | `investigator.contracts` | The standard library and Pydantic | Import FastAPI or any other `investigator` package |
| Feature services | `investigator.<feature>`, `investigator.storage`, `investigator.config` | Contracts and other services | Import FastAPI, Starlette or `investigator.api` |
| HTTP API | `investigator.api` | Services and contracts | Contain business rules; routes translate HTTP to service calls |
| CLI | `investigator.cli` | Services, contracts and the app factory | Contain business rules |
| Frontend | `frontend/src` | `ApiClient` and the generated types | Call the model or a database, or duplicate triage rules |

Code review keeps to these rules; there is no automated layering test.

## Repository map

Status is **Implemented** (on `main`) or **Planned** (the roadmap PR that adds it). Keep this table current when your PR adds or changes a folder.

| Path | Contents | Owner | Status |
|---|---|---|---|
| `contracts/openapi.json` | API contract generated from the backend; the frontend generates its types from it | PR #1 | Implemented |
| `contracts/examples/` | Example responses read by frontend tests and some API tests; `.fixture` files are test data | PR #1 | Implemented |
| `src/investigator/contracts/` | Pydantic API shapes: IDs, citations, source status, assessments, queue, case, runtime, errors, public knowledge | PR #1; each PR adds a module | Implemented |
| `src/investigator/config.py` | App-wide settings and the `env_value` helper for feature settings | PR #1 | Implemented |
| `src/investigator/api/` | App factory, error envelope, request IDs, dependencies, static UI serving | PR #1 | Implemented |
| `src/investigator/api/routes/` | One module per feature with `router = APIRouter()`; mounted under `/api` automatically | PR #1; each PR adds a module | Implemented |
| `src/investigator/cli/commands/` | One module per command with `register(subparsers)`; discovered automatically | PR #1; each PR adds a module | Implemented |
| `src/investigator/storage/` | SQLite connection and the checksummed migration runner | PR #1 | Implemented |
| `src/investigator/storage/migrations/` | One SQL file per schema change, in the [version range](../src/investigator/storage/migrations/README.md) of its PR | Each PR | Implemented (`0401` case documents, `0501` assessments, `0601` human review, `0602` finding verdicts, `0701` case conversation, `0702` chat citation snapshots, `0801` signal guides and notes) |
| `src/investigator/assessments/` | Signal facts (`signal_context.py`), the AI-written signal guide and its checks (`signal_guide.py`, `guide_writer.py`, `guide_service.py`), evidence pack, guidance retrieval, prompt, model adapter, draft checks, rules-only fallback, batch triage, run events (`events.py`), SQLite snapshots, replay, golden grading, counterfactuals, the queue's signal rows (`signal_rows.py`) and the snapshot reader the API serves ([ADR 0009](adr/0009-checked-assessment-batch-and-replay.md), [ADR 0012](adr/0012-ai-signal-guide-and-concern-threads.md)) | PR #1, PR #5, follow-up | Implemented |
| `src/investigator/referrals/` | `ReferralReader`, the CSV adapter, validation and the evidence pack | PR #2 | Implemented |
| `src/investigator/rules/` | The counting rule (prototype cutoff table and risk band, used only as the rules-only fallback and an evaluation baseline), safety limits and closure eligibility | PR #2 | Implemented |
| `src/investigator/sources/` | The source registry: which sources exist and whether each is connected | PR #2 | Implemented |
| `src/investigator/knowledge/` | `KnowledgeReader`, PostgreSQL DDL (`schema.sql`), bundle loader and fingerprint, hybrid search with rank fusion, query embedder protocol and OpenAI adapter, retrieval evaluation and calibration ([ADR 0008](adr/0008-knowledge-bundle-and-visible-degradation.md)) | PR #3 | Implemented |
| `data/knowledge/` | Versioned public-guidance bundle: 8 federal sources, 35 passages, 10 signal and 5 scheme cards. `text-embedding-3-small` embeddings and keyword and cosine cutoffs calibrated on the tuning queries; `evaluation/` holds 37 tuning and held-out queries and the latest report | PR #3 | Implemented |
| `src/investigator/documents/` | `DocumentStore`, the local adapter, upload validation, page extraction and case-scoped reads | PR #4 | Implemented |
| `data/evaluation/golden_cases.json`, `counterfactuals.json` | Expected ranges for the design plan's worked cases, and input changes with the direction the call should move, graded by `evaluate-assessments`; `report.md` holds the latest results | PR #5, follow-up | Implemented |
| `data/assessments/replay.json` | The replay of 50 validated AI drafts, loaded by `load-replay` | PR #5 | Committed (the assignment's data is synthetic) |
| `src/investigator/review/` | Finding verdicts, notes, case decisions, Quick review lane moves and the records-request template in append-only SQLite records; stale-write and safety-limit checks at save time; the status overlay on queue and case reads ([ADR 0010](adr/0010-human-review-records-and-save-time-safety.md)) | PR #6 | Implemented |
| `src/investigator/conversation/` | Case thread store, read-only tools, the bounded OpenAI tool loop, reply checks and versioned reassessment ([ADR 0011](adr/0011-checked-case-conversation-and-versioned-reassessment.md)) | PR #7 | Implemented |
| `frontend/src/api/` | Typed `ApiClient` (runtime, queue, case, document, assessment, citation, chat and reassessment calls) and the generated `schema.gen.ts` (not committed) | PR #1, #4, #5, #7 | Implemented |
| `frontend/src/test/` | Shared test helpers: contract examples and `stubApiClient` | PR #1, PR #4 | Implemented |
| `frontend/src/features/` | One folder per UI feature ([ownership](../frontend/src/features/README.md)) | PR #1, #6, #7 | `runtime/` and `workspace/` (briefing, queue, case shell with a conversation slot, citation panel, review forms, Quick review, records request, signal guide) and `conversation/` (Ask this case, mounted in the case shell) implemented |
| `tests/unit/`, `tests/api/` | Unit tests and HTTP tests through FastAPI's test client; `tests/unit/<feature>/` mirrors a feature package | Each PR | Implemented |
| `tests/fixtures/` | Synthetic test inputs; case IDs in the `C9xxx` range. `referrals/edge_cases.csv` has one row per rule edge case; `knowledge/` holds a synthetic bundle with deterministic vectors | Each PR | Implemented |
| `tests/builders.py` | Builders for synthetic referral rows, CSV bytes, PDFs and images | PR #2, PR #4 | Implemented |
| `docs/` | Design plan, PR handoffs, this guide, the feature and command [reference](reference.md) and decision records | Everyone | Implemented |
| `scripts/start.py`, `AGENTS.md`, `.env.example` | Standard-library launcher that sets up, loads the replay and serves the app; run instructions for coding agents; the git-ignored `.env` template for the key | Reviewer start | Implemented |

`data/sample_cases.csv`, the supplied 50-case file, is committed: the assignment states it is synthetic. `data/demo/` holds the SYNTHETIC walkthrough PDFs from `demo-documents`.

## Referral intake and the counting rule

```text
Referral CSV ─ ReferralReader (CsvReferralReader) ─→ ReferralBatch
  ├─ evidence_items(referral) ─→ EvidenceItem list, one E:{case}:{field} citation per column
  ├─ BatchSignals(batch) ─→ facts: per care setting spread and flag rates, correlations,
  │                         and each case's position (median, quartiles, cases lower/higher)
  └─ evaluate_batch(batch) ─→ BaselineReport
        per case: RuleBaseline (counting-rule band for the fallback and evaluation only)
                  safety_holds ─→ lane_for(risk, holds) ─→ check_closure(holds)
```

- **Batch errors stop the load:** a missing, empty or non-UTF-8 file, missing, unknown or repeated headers, a missing or malformed case ID or claim number, or a repeated case ID. `ReferralBatchError` lists every problem at once.
- **Cell errors stay on the case:** a blank cell is `missing` and a bad cell is `invalid` (its text is kept). Neither becomes 0. If a value the rules need is affected, the band is Uncertain and a `missing_required_input` hold is added.
- **Repeated claim numbers** link the referrals without merging them. Each gets a `shared_claim_number` hold, worded for the whole group so every case and the briefing say the same thing.
- **Rules read only supplied referral fields.** Guidance, documents and model output never feed the counting rule, and the AI never sees it. State, claim amount, prior claims and policy changes never change its band.
- **`lane_for` is shared:** triage calls it with the AI's risk level and adds `low_call_with_billing_flag` (see [AI assessments](#ai-assessments)).
- **`check_closure` blocks "No further SIU work"** while a `shared_claim_number` or `missing_required_input` hold is open.
- **`default_source_registry()`** lists the referral file as available, investigator uploads as `not_supplied`, and payments, policy and investigation history as `not_connected`. Public guidance is added per case with what that case's search returned.

## Case documents

```text
POST /api/cases/{case}/documents (multipart)
  → referral lookup (unknown case: 404) → size, type and content checks
  → PyMuPDF / UTF-8 page text → claim-number check → duplicate check (same hash on this case)
  → DocumentStore.save(case, doc) + SQLite metadata, in one transaction
GET .../documents/{doc}/pages/{n} → DocumentPage with citation D:{case}:{doc}:p{n}
```

- **Case-scoped:** document IDs are numbered per case (`doc-1`, `doc-2`). Every read includes the case ID, so another case gets `404`, never the file.
- **Not presented as read:** pages without text, and images, are stored but marked `no_text`, with a **Text not extracted: needs live mode** warning. Text from a document is data, never instructions.
- **Claim-number check:** a different number of the same shape becomes an `other_claim_number` warning. If only another claim is named, the document stays visible but is not used as AI evidence.
- **No effect on the case:** uploading never changes an assessment, review status or safety hold.
- **Interfaces for later PRs:** `CaseDocumentReader` (`list_documents`, `read_excerpt(case, doc, "p2")`) is the read side the citation resolver and chat tools use. `DocumentStore` is the seam for an insurer document system. See [ADR 0007](adr/0007-local-document-store-and-pymupdf.md).

## AI assessments

```text
assess (CLI, needs a key)                          API (no key)
  once: BatchSignals.facts → model.guide → check_guide  GET /api/signal-guide (+ notes, SQLite 0801)
  per case: retrieve_guidance(generic terms)          SnapshotAssessmentReader
         → build_pack (values, positions, guide)        ← AssessmentStore (SQLite 0501)
         → model.draft (structured outputs)             ← load-replay (data/assessments/replay.json)
         → check_draft ─ fail ×2 → rules-only fallback
         → build_ai_record: holds, lane_for, labels, digest
  → AssessmentStore.save_batch (+ --export replay)
```

- **Guide, retrieve, then assess.** The batch's signal guide is written and checked first; each case's guidance is searched before its model call. Case evidence, the guide and public guidance are separate inputs. The model never sees a cutoff, a checklist level or the counting rule's band.
- **Code checks every draft.** It checks citation ownership, that every `K` was retrieved, that guidance never proves a case fact, the High and Low rules, that the risk level follows the strongest concern thread and every driver and set billing flag is in a thread, the hold-blocked actions, invented numbers, the direction of the peer comparison, raw field names in place of words, that the triage call follows from the risk level and the best-fit hypothesis, and prohibited conclusions. A failed draft is retried once with the failed checks listed, then becomes a labeled rules-only fallback that is counted separately.
- **The output schema is built per case.** Citation and signal fields are enums of that case's real IDs, so the model cannot invent an ID; the code checks still run afterwards.
- **Analysis before the call.** Strict output is written in schema order, so the schema puts signal weighting, concern threads, findings, hypotheses and the case for and against before risk, triage call and confidence. The request sets a reasoning effort (GPT-5.4 models default to none).
- **The app attaches what the model cannot.**
  - Source labels: a step is source-backed only with a validated `K`.
  - The required first steps for a shared claim number or an unknown input.
  - The `low_call_with_billing_flag` hold, and the final lane from `lane_for(ai_risk, holds)`.
- **Saved, versioned, replayable.** Each record keeps its evidence snapshot, its retrieved passages, a digest, and every version fingerprint. The API refuses a batch whose referral fingerprint no longer matches the CSV.
- **Citations resolve per case.** `E` comes from the referral, `D` from `DocumentService.read_excerpt`, and `K` from an assessment or saved chat reply on that case. Anything else is a 404.
- **For later PRs:**
  - PR #6 reads `GET /api/cases/{case}/assessments/{id}` and `.../citations/{id}` for the case page, Quick review and citation panel, and wraps this reader in `ReviewStatusOverlay`.
  - PR #7 adds reassessments as version 2+ in the same `assessments` table (see [Case conversation and reassessment](#case-conversation-and-reassessment)).

## Case conversation and reassessment

```text
POST /api/cases/{case}/chat {message, assessment_id, document_ids}
  → version and documents must belong to the case (else 404)
  → chat_input: that saved version, recent thread, attached documents, the question
  → OpenAIChatModel: ≤3 rounds / ≤5 read-only tool calls (ToolBox, bound to the case)
  → check_reply ─ fail ×2 → 502/504, nothing saved
  → ChatStore.append(question, reply, cited passages)  (SQLite 0701, 0702)
POST /api/cases/{case}/reassessments {expected_assessment_id}
  → stale? 409 → build_pack(+ eligible pages as D) → check_draft → build_ai_record(v n+1)
  → compare current version under write lock → append version + thread marker in one transaction
```

- **About the version on screen.** A question names an assessment ID, and the reply explains that saved version even when a newer one exists.
- **Read-only tools.** Each tool is bound to the open case. Payments, policy and investigation history answer `not_connected` with no records, and every source a turn read is listed under the reply.
- **Checked replies.** Citations must be this case's `E`, `D` or `K`, and either in the saved version or read this turn. An `updated_view` needs case evidence or a page, not guidance alone. Prohibited conclusions are rejected.
- **Versions, never overwrites.** Reassessment saves version n+1 with `prompt_version` `<batch>+reassess`. Earlier versions, review status and the thread stay; a failure keeps the current version. See [ADR 0011](adr/0011-checked-case-conversation-and-versioned-reassessment.md).
- **UI.** `frontend/src/features/conversation/ConversationPanel` takes PR #6's `ConversationSlot` props (`caseId`, `assessmentId`, `onOpenCitation`) plus `onAssessmentChanged`.

## Data stores

| Store | Holds | Never holds | Schema changes |
|---|---|---|---|
| SQLite (`.local/investigator.sqlite3`) | Investigation state: reviews, notes, conversations, document metadata, assessment snapshots | Public guidance | SQL migrations applied at startup and by `python -m investigator migrate` |
| PostgreSQL with pgvector | Approved public passages, cards and embeddings | Case data, uploads, notes or chat | DDL owned by the knowledge package, applied by `init-knowledge` |
| Local document store (`.local/documents`) | Original uploaded files, outside any public static folder | Anything served without a case check | Managed by the documents package; metadata and page text in SQLite |

## Request lifecycle

1. `RequestContextMiddleware` assigns a request ID, or keeps a well-formed incoming `X-Request-ID`, and echoes it on the response.
2. The route validates path and body with Pydantic and asks for collaborators through `api/dependencies.py`.
3. A service does the work and returns a contract model. Expected failures raise `ApiError` with an `ErrorCode`.
4. Error handlers turn every failure into one `ErrorEnvelope` with a stable code, message, request ID and `retryable` flag. Validation errors name the field without echoing the value.
5. One JSON access-log line records the request ID, method, path, status and duration. Logs never contain keys, chat text, notes or file contents.

## Event log

Services record what the AI decided and what the investigator did as structured events, written with `log_event(logger, "area.what_happened", **fields)` from `investigator.logging_config`. The [reference](reference.md#read-the-event-log) lists the events.

- **Same line format as the access log:** events carry the request ID, so one browser action can be followed from the access line to the review or chat event it caused.
- **Field names are checked:** fields named like free text, secrets or files (`text`, `note`, `message`, `key`, `file_name` and similar) and non-scalar values are dropped and listed in `dropped_fields`, unless the name ends in `_id`, `_ids` or `_count`. Logging never raises, so it cannot fail a request.
- **Tested at every call site:** an autouse fixture in `tests/conftest.py` captures events in every test and fails a test whose events have a malformed name or dropped fields. Tests assert on events through the `log_events` fixture.
- **Where it goes:** stderr, plus a JSON-lines file when `INVESTIGATOR_LOG_FILE` is set.

## Contract flow

```text
Pydantic models (src/investigator/contracts)
  → FastAPI OpenAPI (/api/openapi.json)
  → python -m investigator export-openapi → contracts/openapi.json (committed, drift-tested)
  → npm run generate:api → frontend/src/api/schema.gen.ts (generated before dev, build, typecheck, test)
```

Examples in `contracts/examples` are imported by frontend tests and loaded through the Pydantic models by the API test fixtures, so a contract change that breaks them fails one side or the other.

## Extension points

Add a file instead of editing a shared registry:

| To add | Create |
|---|---|
| Endpoints | `src/investigator/api/routes/<feature>.py` with `router = APIRouter(tags=[...])` |
| A CLI command | `src/investigator/cli/commands/<command>.py` with `register(subparsers)` |
| A SQLite table | `src/investigator/storage/migrations/NNNN_<name>.sql` in your PR's range |
| Feature settings | `src/investigator/<feature>/settings.py`, reading variables with `env_value` |
| An API shape | `src/investigator/contracts/<feature>.py`, exported from `contracts/__init__.py` |
| A UI feature | `frontend/src/features/<feature>/` |
| A test resource | Use the `supplied_referrals_csv` fixture with the `supplied_data` marker; tests never need PostgreSQL or a live model |
| A logged event | Call `log_event` in the service with IDs, labels and counts; assert it with the `log_events` fixture and add it to the event table in [docs/reference.md](reference.md#read-the-event-log) |
| A collaborator routes need | A keyword argument on `create_app` with a production default, stored on `app.state` and exposed in `api/dependencies.py`. Reuse `referral_reader` and `document_store` rather than adding parallel ones. |
| An `ApiClient` method | Add it to `frontend/src/api/client.ts` and to `stubApiClient` in `frontend/src/test/apiClient.ts`, so existing tests keep compiling |
