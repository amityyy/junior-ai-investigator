# 0009. Prepare AI assessments in a checked batch and replay them without a key

- **Status:** Accepted. How the case input is built and how the AI combines signals is [ADR 0012](0012-ai-signal-guide-and-concern-threads.md)
- **Date:** 2026-12-09
- **Roadmap PR:** #5

## Context

The AI makes the review call for each of the 50 referrals. That call must be grounded in the case's evidence and in public guidance, independent of any fixed rule, and safe to show. Reviewers must be able to open the app without a model key. Model output can be malformed, cite the wrong case, invent numbers or overstate a conclusion. Options considered:
- Call the model when a case is opened. This is slow, costs money and needs a key.
- Let the rules decide and have the model only explain. That isn't the AI's judgment.
- Use an agent framework. That's more than one structured call needs.

## Decision

- **Retrieve, then assess, in one batch.** For each case, code builds generic search terms and retrieves public guidance (PR #3) first.
  - The notable signals (set flags first, then values in the top quarter of the same care setting) drive the queries: the first gets a concern query and a legitimate-alternative query; the next two get their concern query.
  - One OpenAI Responses call then gets two separate inputs: the case evidence (values with their position among same-setting cases, the signal guide from ADR 0012, data checks, source statuses and playbook checks), and the guidance. The guidance is marked as reference text, never instructions.
  - The output uses a strict JSON schema built from `AssessmentDraft` for each case. Its citation and signal fields are enums of that case's present `E` IDs, retrieved `K` IDs and field names, so the model cannot shorten a passage ID or cite a field that does not exist.
  - Strict output is written in schema order, so the schema lists the analysis (signal weighting, concern threads, findings, hypotheses, case for and against, guidance links) before the call (risk, triage call, confidence). The request sets a reasoning effort, because GPT-5.4 models default to none.
  - The prompt defines each confidence level by how far one record could move the risk level. Unconnected payment, policy and investigation records are the same for every case, so they do not lower confidence by themselves.
  - Batch triage, reassessment and chat share one "Reading the data" block, so all three weigh correlated flags the same way: duplicate billing and service overlap often come from one billing event and count as one concern.
  - The model never sees a cutoff, a checklist level or the counting rule's band.
- **Check in code before anyone sees it.** `assessments/validation.py` rejects a draft if any of these hold:
  - an `E` citation is not present evidence on this case, or a `K` citation was not retrieved for it
  - guidance is used as proof of a case fact
  - a High call cites fewer than two pieces of evidence
  - the risk level does not follow the strongest concern thread, or a set duplicate or overlap flag, or a signal that drives the call, is not read in a thread (ADR 0012)
  - a Low call leaves a set duplicate or overlap flag undiscounted
  - the hypotheses lack a concerning or a legitimate explanation
  - `complete_review` is chosen while a hold applies
  - a number appears that is not in the evidence or its same-setting context
  - an explicit peer-average comparison misstates the signed percent difference
  - a text field names a raw column such as `weekend_billing_ratio` instead of describing the signal
  - the triage call does not follow from the risk level and the best-fit hypothesis: Low is a likely false positive with a legitimate explanation first; Moderate and Uncertain need verification; High is a likely genuine concern only when a concerning explanation ranks first, otherwise it needs verification
  - confidence is high while a value the call needs is missing or invalid
  - the text states a prohibited conclusion (fraud occurred, intent, deny the claim, confirmed double billing)
- **Retry once, then fall back with a label.** A transient error or a rejected draft is retried once. The retry of a rejected draft lists the failed checks as a separate input, so the model fixes them instead of drawing again blind. After that, the case gets a **rules-only fallback** that carries its reason: a simple cutoff checklist's band and fixed first steps. It is counted separately and never shown or graded as an AI draft.
- **Apply safety limits after validation.** The app adds:
  - the safety holds: a claim number shared with another case, a missing required input, and `low_call_with_billing_flag` (a Low call while the duplicate or overlap flag is set), each of which keeps the case out of Quick review
  - the hold-required first steps
  - the final lane, from `lane_for(ai_risk, holds)`
  - the source labels: a step is source-backed only with a validated `K` citation
- **Save versions; replay them.** Each record is saved in SQLite (migration `0501`) with a stable assessment ID and digest, its evidence snapshot, the retrieved passages, and all version fingerprints (referral data, prompt, draft schema, playbook, knowledge corpus). `assess --export` writes `data/assessments/replay.json`. Because the file embeds the supplied values, it follows the same publishing rule as the CSV.
  - `load-replay` refuses a replay that is missing cases, is out of date, or has a citation that does not resolve.
  - The API serves the loaded batch, and reports it as not ready when the referral file no longer matches.
  - The queue sorts by the AI's risk level; within a level, the case with the stronger concern thread comes first, then the one whose call rests on more signals, then case ID. Confidence is shown with its reason rather than used to order the queue.
- **Golden cases** in `data/evaluation/golden_cases.json` set expected ranges. `evaluate-assessments` grades the loaded batch and reports agreement with the checklist baseline, with `--counterfactuals` reruns cases with one input changed, with `--compare-guidance` reruns the golden cases with and without retrieval, and with `--runs N` reruns them N times to report how stable each risk level and call is.

## Consequences

- Browsing never calls a model; only `assess`, `evaluate-assessments --compare-guidance` or `--runs`, and later chat need a key.
- Code checks catch wrong citations and unsafe wording, but not unsound reasoning. The golden rubric and a human read of the drafts cover that.
- A changed prompt, schema, playbook, corpus or referral file makes the replay out of date until it is regenerated. This is deliberate.
- Revisit concurrency, queueing and caching before running more than a few hundred cases.
