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

Implement only the numbered PR below. Reuse existing contracts and modules,
add focused tests, run the relevant checks, and report the diff, actual test
results, and any remaining blockers. Test fixtures are not real AI output.
Do not push, open a PR, or merge unless explicitly asked.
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
Expected on origin/main: PR #1's app skeleton and shared API conventions.
Depends on: PR #1. Can run independently of PR #3.

Implement the CSV adapter, typed case/evidence records with deterministic
case-bound citation IDs, and the source availability shape. Read and validate
all 50 supplied synthetic referrals. Implement the independent rule baseline,
claim-number holds, handling for missing/invalid values, and rules that gate
review priority. Keep the service usable from both the API and CLI.

Done when: a test verifies 50 distinct cases, the 8/13/29 baseline lane counts,
C1001 and C1031 remain distinct and cannot be closed while held, and a missing
required field is not silently turned into zero. If the supplied CSV cannot be
distributed, read it through a configured local path and use approved test
fixtures; don't commit the original interview package. No model calls, RAG
implementation or React work here.
```

## PR #3 — Public knowledge and hybrid retrieval

```text
Branch: feat/knowledge-retrieval
Expected on origin/main: PR #1's app skeleton and shared source shapes. PR #2
may still be in flight.
Depends on: PR #1. Can run independently of PR #2.

Implement KnowledgeReader over PostgreSQL full-text search and pgvector. Seed
the public, approved corpus from versioned passages, cards and precomputed
embeddings without a model call. Combine keyword and semantic rankings; return
passage IDs, publisher, locator and scope. Keep results bounded and treat no
match, missing embeddings and storage failures differently. Use only generic
search terms for embedding calls; don't put any case attachments into this index.

Done when: a clean PostgreSQL setup can load the bundle without an OpenAI key,
and focused tests cover a known exact and paraphrased match, no match and
explicit degraded/error status. Do not implement assessment or chat logic.
```

## PR #4 — Document upload and page references

```text
Branch: feat/document-uploads
Expected on origin/main: PR #1's API foundation and PR #2's stable case lookup.
Depends on: PR #2. Can run independently of PR #3 and PR #5.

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

From PR #6: mount the panel through WorkspaceApp's conversationSlot prop
(ConversationSlot in features/workspace/CaseView.tsx); it receives caseId, the
assessmentId on screen and onOpenCitation, which opens E, D, K and N citations
in the existing panel. Reassessment input: ReviewService.review(case_id) and
SqliteReviewRepository.finding_decisions(case_id, assessment_id) give the
verdicts (rejections carry the reason) and notes. A saved v2 makes every
review write that names v1 return 409 stale_assessment; status is untouched.

From PR #4: chat tools read documents through CaseDocumentReader
(DocumentService.list_documents and read_excerpt), and the composer uploads with
ApiClient.uploadDocument before sending the question with the returned ID. The
SYNTHETIC C1050 corrected invoice and C1037 attendance log (design section 4)
do not exist yet; generate them with a script using PyMuPDF (see
tests/builders.py pdf_bytes) and keep them clearly labeled SYNTHETIC.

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
- **Built:** the chat and reassessment routes, migration `0701`, the `conversation/` package, `demo-documents`, `ConversationPanel` and the ApiClient calls ([ADR 0011](adr/0011-checked-case-conversation-and-versioned-reassessment.md)).
- **Verified live with `gpt-5.4-mini` on C1050 (API level, no browser):**
  - The reply disclosed that payments are not connected.
  - The invoice page was cited in an `updated_view`.
  - Reassessment saved v2, moving the case from moderate to low.
  - A later question still explained v1, and a stale reassessment returned 409.
- **Phase B done after PR #6 merged:**
  - The panel is mounted through `conversationSlot`, with document attachment; a reassessment reloads the case.
  - `get_review_context` reads PR #6's saved verdicts, notes and decision, attributed to the investigator. Reassessment weighs them without changing review status.
  - The CSV, replay and SYNTHETIC demo PDFs (`data/demo/`) are committed, because the assignment states the data is synthetic.
  - The 3-slide write-up is in `docs/writeup/`.
- **Browser walkthrough of C1050 with live AI:**
  1. Question: payments are disclosed as not connected.
  2. Invoice attached: the reply is an `updated_view` with a page citation.
  3. The citation opens in the panel.
  4. Reassessment: risk moderate -> low, with a thread marker.
  5. Finding accepted and case decided as awaiting evidence.
  6. Page refreshed: the thread persists, and the follow-up explains v1 vs v2 and the investigator's decision.
- **Not run:** the three-run golden consistency check. The committed report lists one full-batch run and one comparison run.
