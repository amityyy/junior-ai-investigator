# Copilot handoffs: Junior AI Investigator

Use these prompts in separate Copilot chats or worktrees. First merge this file and the [design plan](./design-plan.md) into the public repo's default branch. Then **paste the shared prompt and one numbered PR block into the same chat**. The shared block explains the product and the rules for working from `origin/main`; the numbered block gives Copilot the branch's specific baseline, scope and acceptance criteria.

## Start a branch from the merged baseline

In a clean clone of [amityyy/junior-ai-investigator](https://github.com/amityyy/junior-ai-investigator), run:

```powershell
git fetch origin --prune
git switch -c feat/case-evidence origin/main
```

Use the branch name from the PR block in place of `feat/case-evidence`. Push that feature branch and open a PR targeting `main`. For example, pushing PR #1's `feat/foundation` does not publish that work to `main`. Once GitHub merges PR #1, fetch again and create both PR #2 and PR #3 from that same updated `origin/main`. Use separate worktrees or clones to edit both at once. If you already started a branch against an earlier baseline, integrate the updated `origin/main` before the final tests. If you choose to stack a draft on an unmerged PR, say so and keep its dependency separate from the feature diff; don't present it as ready for `main`.

## Shared prompt: paste this before any PR block

```text
You are implementing one PR for Junior AI Investigator in
amityyy/junior-ai-investigator. Read docs/design-plan.md, especially the API
boundary, validation and seven-PR roadmap. The product is a local take-home
prototype for investigators reviewing 50 synthetic insurance referrals:
pre-assess each case; let the investigator drill in, challenge the AI's
judgment, add evidence and decide what happens next.

The AI retrieves approved public guidance BEFORE judging and weighs it
alongside case evidence. Public guidance is not case evidence. Independent
rules apply safety limits. The AI never decides fraud, payment or disposition.
Keep React/TypeScript/Vite and FastAPI/Pydantic; PostgreSQL/pgvector indexes only
public knowledge, SQLite holds local investigation state, and an interface
stores original documents locally. Use OpenAI SDK and PyMuPDF where the PR calls
for them. Do not add Docker Compose, Streamlit or another agent framework.

Check the current branch, worktree, origin URL and fetched origin/main before
editing. origin/main is the actual merged baseline, not unmerged work in other
PRs. Verify that the dependencies in the PR block are present; do not assume
they merged. If a dependency is missing, only do explicitly allowed independent
work and report what blocks integration. Preserve unrelated edits, use approved
synthetic/public inputs only, and do not publish secrets, original interview
materials, raw external records or session history.

Before editing, also read README.md, CONTRIBUTING.md, docs/architecture.md and
docs/adr/. Follow them: layering rules (contracts import only stdlib and
Pydantic; services never import FastAPI), extension points (add a route module,
CLI command module, migration in your PR's version range, feature settings.py
using env_value, or frontend feature folder instead of editing a shared
registry), contract-first API changes (regenerate contracts/openapi.json and
update contracts/examples), dependency pinning, comments (explain why where it is
not obvious; at most two lines per comment block or docstring), and the
Definition of Done.
Use the registered test fixtures and markers (postgres_url, supplied_referrals_csv,
live_model) for anything outside the repository, so plain pytest stays green on
a fresh clone. Synthetic fixtures use case IDs C9000-C9999.

Implement only the numbered PR below. Reuse existing contracts and modules,
add focused tests, run every check in CONTRIBUTING.md, and report the diff,
actual test results (including skipped suites and why), and any remaining
blockers. Update docs/architecture.md (repository map status), README
(setup and the sorted configuration table) and add an ADR for any significant
new decision. Test fixtures are not real AI output. Do not push, open a PR, or
merge unless explicitly asked.
```

## PR #1 — Foundation

```text
Branch: feat/foundation
Expected on origin/main: README, design plan and these handoffs. No app yet.
Depends on: the design-only PR.

Set up a minimal React/TypeScript/Vite frontend and FastAPI/Pydantic backend
with a local health check, Vite proxy for /api, pytest setup and clear README
startup instructions. Define the shared response shapes and test-only examples
for queue/case, assessment ID, citations, source statuses and errors, including
how the browser distinguishes live from replay. Publish the API contract
through FastAPI OpenAPI. Establish where route modules and SQLite schema changes
go so later parallel PRs can avoid editing the same central file.

Done when: the browser reaches the backend in the documented local setup, the
frontend builds, and a targeted pytest check passes without a model key.
Do not implement CSV loading, RAG, real case screens or chat in this PR.
```

## PR #2 — Case evidence and baseline

```text
Branch: feat/case-evidence
Expected on origin/main: PR #1 foundation: contracts, route/CLI discovery,
env_value, SQLite migrations, test fixtures and markers, architecture docs.
Depends on: PR #1. Can run independently of PR #3.

Reuse the PR #1 contracts instead of redefining them: case_evidence_citation,
EvidenceItem/EvidenceValueStatus, RiskLevel, Lane, CaseHold/HoldCode,
SourceAvailability, ReadResult and KnownReasonCode. Add a contracts module only
for genuinely new shapes.

Build three service packages (no FastAPI imports):
- investigator/referrals/: ReferralReader protocol and CsvReferralReader. Read
  with utf-8-sig (the file has a BOM). Validate as in design-plan section 3,
  "How the app prepares each draft", step 1: required headers, unique case IDs,
  binary flags, ratios in [0, 1], non-negative counts and distance, finite peer
  percentage above -100, positive amount, ISO dates. Batch-level problems stop
  with a clear message; a bad field becomes missing or invalid, never 0.
  Convert claim_amount_usd to integer cents. Give every field a deterministic
  E citation and keep row/column provenance.
- investigator/rules/: one labeled cutoff table from design-plan section 2,
  Watch/elevated markers per care setting (residential distance is context
  only), the independent baseline in order Uncertain, High, Moderate, Low,
  the baseline lane with the shared-claim-number limit, the safety holds
  shared_claim_number and missing_required_input, and a closure-eligibility
  function later PRs call. ai_rules_disagreement belongs to PR #5. Rules never
  read guidance or model output; state and claim amount never change risk.
- investigator/sources/: the source registry. Referrals available; investigator
  uploads unavailable/not_supplied; payments, policy and investigation history
  unavailable/not_connected. Do not add public guidance; PR #5 registers it.

Add investigator/referrals/settings.py reading INVESTIGATOR_REFERRALS_CSV
(default data/sample_cases.csv) with env_value, and a CLI command
`python -m investigator baseline [--input PATH]` that prints validation issues,
risk-band and lane counts, and holds. Do not wire readers into create_app or add
HTTP endpoints; PR #5 serves the queue. No new runtime dependencies.

Data: data/sample_cases.csv is gitignored. Do not commit the supplied CSV unless
the repository owner confirms it may be published. Put synthetic edge cases in
tests/fixtures/referrals/ (BOM, missing and invalid values, values exactly at
cutoffs, a repeated claim number, residential distance). Tests that need the
real file use the supplied_referrals_csv fixture and @pytest.mark.supplied_data.

Done when: always-run tests cover validation, cutoff boundaries, missing is not
zero, holds and closure blocking, and that state or amount never change risk.
With the supplied CSV present, tests confirm 50 distinct cases, 49 claim
numbers, 8 High / 12 Moderate / 30 Low / 0 Uncertain, lanes 8 / 13 / 29, and
C1001 and C1031 kept distinct and both blocked from closure. Report that run
explicitly, because it skips on a clean clone. contracts/openapi.json stays
unchanged unless a contract truly changed. Update the architecture map for
referrals, rules and sources, and the README configuration table.
```

## PR #3 — Public knowledge and hybrid retrieval

```text
Branch: feat/knowledge-retrieval
Expected on origin/main: PR #1 foundation. PR #2 may still be in flight; do not
depend on it.
Depends on: PR #1. Can run independently of PR #2.

Build investigator/knowledge/ (no FastAPI imports):
- A KnowledgeReader protocol and a PostgreSQL implementation. Keep the
  PostgreSQL DDL in this package, not in SQLite migrations. init applies it
  idempotently and records the schema version and corpus fingerprint (bundle
  version, embedding model and dimensions); search refuses a mismatched corpus.
- A versioned bundle in data/knowledge/: a manifest of sources (publisher, URL,
  scope, retrieval date, content hash), passages with stable IDs used in
  K citations via public_guidance_citation, signal and scheme cards, and
  precomputed embeddings with their model name and dimensions. Validate it with
  Pydantic. Add the CLI command
  `python -m investigator init-knowledge --bundle data/knowledge`, which loads
  it with no model call.
- Hybrid search: websearch_to_tsquery with ts_rank_cd over a GIN tsvector index,
  and exact pgvector cosine distance. Filter by topic and care setting, apply
  calibrated thresholds, merge the top 10 of each list with reciprocal rank
  fusion (k = 60), and return at most five passages with passage ID, publisher,
  locator and scope.
- Add contracts/knowledge.py with a search result that carries the passages
  and the retrieval mode (hybrid or keyword_only), wrapped in ReadResult:
  available, empty (nothing qualified), or error (storage failed). If the query
  embedding is unavailable, return keyword_only results instead of failing.
  Put query embeddings behind a protocol; send only generic search terms;
  without OPENAI_API_KEY use keyword_only.
- Add investigator/knowledge/settings.py reading DATABASE_URL with env_value.
  Pin new dependencies (psycopg, pgvector, and the openai SDK if you implement
  query embedding) in pyproject.toml and requirements.txt.

Corpus: start with the three verified public seeds in the design plan (CMS, HHS
OIG and ACL) and record each one's scope. Never index case data or uploads.
Building real embeddings needs an API key. Without one, ship the tooling plus a
small synthetic bundle in tests/fixtures/knowledge/ with deterministic vectors,
and report the real bundle as blocked. Never commit fake vectors as the real
corpus.

Tests: unit tests without PostgreSQL for rank fusion, thresholds, bundle
validation and status mapping. Integration tests use the postgres_url fixture
and @pytest.mark.postgres, each in its own schema that it drops afterwards:
clean init without a key, an exact match, a paraphrased match, no match (empty),
an embedding failure (keyword_only) and a storage failure (error).

Do not touch the source registry, create_app or HTTP endpoints, and do not
implement assessment or chat logic. Done when the checks pass, the postgres
suite passes against a real PostgreSQL with pgvector (or is reported as not run
with the reason), and the README documents the PostgreSQL prerequisite,
DATABASE_URL and init-knowledge. Update the architecture map. Add an ADR only
if you depart from the plan, for example by using an approximate vector index.
```

## PR #4 — Document upload and page references

```text
Branch: feat/document-uploads
Expected on origin/main: PR #1's API foundation and PR #2's stable case lookup.
Depends on: PR #2. Can run independently of PR #3 and PR #5.

From PR #2, look up cases with ReferralReader.read_batch().get(case_id), which
raises ReferralNotFoundError, and compare uploads with referral.claim_number.

Implement DocumentStore and a local adapter, plus the case-scoped multipart
upload endpoint. Validate the upload, retain file hash and case ownership,
extract text-PDF pages with PyMuPDF, and expose stable document and page IDs to
the later citation and chat adapters. Store originals outside the public static
directory. Surface wrong-claim-number warnings and extraction failures; don't
imply that an unreadable document was read.

Done when: a synthetic PDF can be uploaded and its source page opened without a
model key; another case cannot read it; duplicate, bad input and wrong-claim
behavior are tested. Upload does not change assessment or disposition. No OCR,
chat orchestration or mixed knowledge index in this PR.
```

## PR #5 — Structured AI assessment and no-key replay

```text
Branch: feat/ai-assessments
Expected on origin/main: PR #2's case evidence and rules plus PR #3's knowledge
reader. PR #4 may still be in flight.
Depends on: PR #2 and PR #3. Does not depend on PR #4.

Reuse PR #2 instead of re-deriving it: investigator.referrals.evidence_items for
E-cited case evidence, investigator.rules.evaluate_batch/evaluate_case for the
baseline and its holds, lane_for(ai_risk, holds) for the final lane after you add
ai_rules_disagreement holds, check_closure for "No further SIU work", and
default_source_registry().with_source(...) to register public guidance.
create_app already takes referral_reader (default: CsvReferralReader on
INVESTIGATOR_REFERRALS_CSV); reuse it for queue and case routes rather than
adding a second reader. If PR #4 has merged, resolve D citations with
DocumentService.read_excerpt(case_id, document_id, "p2").

Implement batch triage: retrieve public guidance before model assessment, keep
it separate from case evidence, and don't show the rule baseline to the model.
Validate the structured summary, key signals, risk, citations and next check.
Only after validation compare with the independent baseline and apply safety
limits. Save versioned assessment snapshots and expose real queue, case,
assessment and case/public citation reads. Generate the 50-assessment replay.

Done when: replay runs without provider credentials, reports genuine validated
drafts separately from labeled rules-only fallbacks, and rendering can resolve
its citations. Add the golden cases and with/without-RAG rubric now. Verify at
least C1050's distinction between correction and duplicate payment plus one
invalid-output fallback. If real model credentials are not available, report
replay generation and live evaluation as blocked instead of shipping mocks.
Do not implement UI or live chat.
```

## PR #6 — React investigator workspace and human review

```text
Branch: feat/investigator-workspace
Expected before merge: PR #5's real queue, assessment and citation API and its
merged evidence/knowledge prerequisites. Start React work after PR #1 using
test-only responses; wire the real API before requesting final review.
Depends on: PR #5 for merge. Can share development time with PR #7.

From PR #5: GET /api/queue and /api/cases/{id} serve the loaded batch;
GET /api/cases/{id}/assessments/{assessment_id} returns AssessmentRecord (draft,
labeled findings with finding_id, labeled steps with required_by_hold, rule
comparison, retrieved guidance); GET /api/cases/{id}/citations/{citation_id}
resolves E, D and K. ApiClient has getAssessment and resolveCitation. Review
decisions pin assessment_id and digest; add review tables in 0600-0699. If no
replay is committed yet, develop against assessment-detail.fixture.json.

PR #4 added ApiClient document calls (listDocuments, uploadDocument,
getDocument, getDocumentPage, documentFileUrl) for the Supporting Documents
panel. Mock the client in tests with stubApiClient from src/test/apiClient.ts
and add any new ApiClient method there too.

Own the React queue and case shell, morning briefing, Quick review eligibility,
evidence/citation panel and review forms. Save accept/reject, notes and a
human-owned disposition against the intended assessment. Use the backend safety
limits and return 409 on stale writes; do not duplicate triage rules in React.
Add one editable records-request template. Give PR #7 a place to mount its
chat panel without requiring that PR to rewrite the case shell.

Done when: the browser navigates real queue/case data, opens citations, and
persists a human decision on refresh without an OpenAI key. Verify C1001 cannot
close and stale writes leave the saved review unchanged. No generic chat,
standalone Patterns page or all three drafting variants in this PR.
```

## PR #7 — Case conversation, reassessment and reviewer release (final PR)

The original PR #7 (conversation) and PR #8 (reviewer release) are combined, so the
end-to-end walkthrough is verified in the same change that completes it. Work in two
phases on one branch; only phase B needs PR #6 on origin/main.

```text
Branch: feat/case-conversation
Expected on origin/main: PRs #1-#5 (evidence, rules, knowledge, documents, AI
assessments and replay). PR #6 (React workspace and review) may still be in
flight; phase B starts once it merges.
Depends on: PR #4 + PR #5 for phase A; PR #6 for phase B and for merge.

Phase A - before PR #6 merges (backend and a standalone panel):
- Case-scoped chat: GET/POST /api/cases/{case_id}/chat, one thread per case in
  SQLite (migrations 0700-0799). A question names the assessment_id on screen
  and any uploaded document IDs; both must belong to the case. Why this risk?
  explains that exact saved version from its original reasons, even after a v2
  exists. Read-only OpenAI tool calls (at most 3 rounds and 5 calls, with a
  timeout) over this case only: case evidence, source list, documents (list and
  page excerpts), public guidance search and playbook checks. Validate each
  reply: kind (answer, clarify, not_available, updated_view), every citation
  from the saved assessment or a read this turn, K never as a case fact, no
  prohibited conclusions, unavailable sources disclosed rather than invented.
  On timeout or a failed check return a retryable error and save nothing.
- Reassessment: POST /api/cases/{case_id}/reassessments with the expected
  current assessment_id (409 stale_assessment otherwise). Reuse PR #5's
  retrieve_guidance, build_pack, check_draft and build_ai_record with the
  case's uploaded pages as D evidence (labeled investigator-supplied); save
  version n+1 in the same batch, add a v1 -> v2 marker to the thread, never
  overwrite earlier versions, and never change review status. On failure keep
  the current version.
- Generate the SYNTHETIC C1050 corrected invoice and C1037 attendance log with
  a script (PyMuPDF), clearly labeled SYNTHETIC.
- React: frontend/src/features/conversation/ConversationPanel, matching PR
  #6's ConversationSlot props (caseId, assessmentId, onOpenCitation), with
  ApiClient chat and reassess calls. Test it standalone with stubApiClient.

Phase B - after PR #6 merges (integration and release):
- Mount the panel through CaseView's conversationSlot; refresh the case after a
  reassessment. Chat must not write review decisions; the review context tool
  reads PR #6's saved decisions and notes, labeled as the investigator's.
- Release checks (formerly PR #8): ask the owner whether the supplied CSV and
  data/assessments/replay.json may be published, then commit them or document
  how reviewers obtain them. Run the documented fresh-checkout setup without
  Docker Compose: seed public knowledge, start the built React app through
  FastAPI, read all 50 replay assessments and record human decisions with no
  key. Run pytest and the real-model golden suite three times (consistency)
  and report the with/without-guidance comparison, pass counts, misses and
  limits. In the browser, walk through C1050: question, follow-up, synthetic
  PDF, page citation, reassessment, human decision and a follow-up after
  refresh.

Done when: asking about v1 after v2 exists still explains v1; the C1050 PDF is
cited, reassessed and discussed in the same thread after refresh; cross-case
references and stale reassessments are rejected; unavailable payments are
disclosed, not invented; chat cannot write a review decision; and the README
and demo describe only behavior actually verified, list what needs a key, and
separate source-grounded review quality from unmeasured fraud accuracy. Use
mocks in ordinary tests and the real model for the live walkthrough. Report
steps you could not run.
```

**Status (phase A done on `feat/case-conversation`):**
- **Built:** the chat and reassessment routes, migration `0701`, the `conversation/` package, `demo-documents`, `ConversationPanel` and the ApiClient calls ([ADR 0010](adr/0010-checked-case-conversation-and-versioned-reassessment.md)).
- **Verified live with `gpt-5.4-mini` on C1050 (API level, no browser):**
  - The reply disclosed that payments are not connected.
  - The invoice page was cited in an `updated_view`.
  - Reassessment saved v2, moving the case from moderate to low.
  - A later question still explained v1, and a stale reassessment returned 409.
- **Waiting on PR #6:** mounting the panel and the review-context tool.
- **Phase B:** the remaining release checks.
