# 0009. Prepare AI assessments in a checked batch and replay them without a key

- **Status:** Accepted; its case input (cutoff markers) and AI-vs-rules hold are amended by [ADR 0012](0012-ai-signal-guide-and-concern-threads.md)
- **Date:** 2026-12-09
- **Roadmap PR:** #5

## Context

The AI makes the review call for each of the 50 referrals. That call must be grounded in the case's evidence and in public guidance, independent of the rule baseline, and safe to show. Reviewers must be able to open the app without a model key. Model output can be malformed, cite the wrong case, invent numbers or overstate a conclusion. Options considered:
- Call the model when a case is opened. This is slow, costs money and needs a key.
- Let the rules decide and have the model only explain. That isn't the AI's judgment.
- Use an agent framework. That's more than one structured call needs.

## Decision

- **Retrieve, then assess, in one batch.** For each case, code builds generic search terms and retrieves public guidance (PR #3) first.
  - The strongest signal gets a concern query and a legitimate-alternative query; the next two signals get their concern query.
  - One OpenAI Responses call then gets two separate inputs: the case evidence (with Watch/elevated markers, data checks, source statuses and playbook checks), and the guidance. The guidance is marked as reference text, never instructions.
  - The output uses a strict JSON schema built from `AssessmentDraft` for each case. Its citation and signal fields are enums of that case's present `E` IDs, retrieved `K` IDs and field names. Early runs showed the model shortening passage IDs and citing non-fields; the enums remove that whole class of error at the source.
  - Strict output is written in schema order, so the schema lists the analysis (signal weighting, findings, hypotheses, case for and against, guidance links) before the call (risk, triage call, confidence). The request sets a reasoning effort, because GPT-5.4 models default to none.
  - The prompt defines each confidence level by how far one record could move the risk level. Unconnected payment, policy and investigation records are the same for every case, so they do not lower confidence by themselves; an earlier prompt without these definitions said "medium" on all 50 drafts.
  - Batch triage, reassessment and chat share one "Reading the data" block, so all three weigh correlated flags the same way: duplicate billing and service overlap often come from one billing event and count as one concern. Earlier, only reassessment and chat had it, and batch drafts treated the two flags as two independent reasons for High.
  - The model never sees the rule baseline's risk band or reasons.
- **Check in code before anyone sees it.** `assessments/validation.py` rejects a draft if any of these hold:
  - an `E` citation is not present evidence on this case, or a `K` citation was not retrieved for it
  - guidance is used as proof of a case fact
  - a High call cites fewer than two pieces of evidence
  - a Low call leaves an elevated signal or integrity flag undiscounted
  - there is no legitimate hypothesis
  - `complete_review` is chosen while a hold applies
  - a number appears that is not in the evidence or cutoffs
  - an explicit peer-average comparison misstates the signed percent difference
  - a text field names a raw column such as `weekend_billing_ratio` instead of describing the signal
  - the triage call does not follow from the risk level and the best-fit hypothesis: Low is a likely false positive with a legitimate explanation first; Moderate and Uncertain need verification; High is a likely genuine concern only when a concerning explanation ranks first, otherwise it needs verification
  - confidence is high while a value the call needs is missing or invalid
  - the text states a prohibited conclusion (fraud occurred, intent, deny the claim, confirmed double billing)
- **Retry once, then fall back with a label.** A transient error or a rejected draft is retried once. The retry of a rejected draft lists the failed checks as a separate input, so the model fixes them instead of drawing again blind. After that, the case gets a **rules-only fallback** that carries its reason. It is counted separately and never shown or graded as an AI draft.
- **Apply safety limits after validation.** The app adds:
  - the `ai_rules_disagreement` hold: the AI rates a case Low while the rules rate it higher, which keeps it out of Quick review without blocking a closure on the case page
  - the hold-required first steps
  - the final lane, from `lane_for(ai_risk, holds)`
  - the source labels: a step is source-backed only with a validated `K` citation
- **Save versions; replay them.** Each record is saved in SQLite (migration `0501`) with a stable assessment ID and digest, its evidence snapshot, the retrieved passages, and all version fingerprints (referral data, prompt, draft schema, playbook, knowledge corpus). `assess --export` writes `data/assessments/replay.json`. Because the file embeds the supplied values, it follows the same publishing rule as the CSV.
  - `load-replay` refuses a replay that is missing cases, is out of date, or has a citation that does not resolve.
  - The API serves the loaded batch, and reports it as not ready when the referral file no longer matches.
  - The queue sorts by the AI's risk level; within a level, AI-vs-rules disagreements come first, then cases where the checklist flags more signals (elevated, then watch), then case ID. It used to break ties by lower confidence, but confidence barely separates cases (45 of 50 drafts say medium), so it is shown with its reason instead of ordering the queue.
- **Golden cases** in `data/evaluation/golden_cases.json` set expected ranges. `evaluate-assessments` grades the loaded batch, with `--compare-guidance` reruns the golden cases with and without retrieval, and with `--runs N` reruns them N times to report how stable each risk level and call is.

## Consequences

- Browsing never calls a model; only `assess`, `evaluate-assessments --compare-guidance` or `--runs`, and later chat need a key.
- Code checks catch wrong citations and unsafe wording, but not unsound reasoning. The golden rubric and a human read of the drafts cover that.
- A changed prompt, schema, playbook, corpus or referral file makes the replay out of date until it is regenerated. This is deliberate.
- Revisit concurrency, queueing and caching before running more than a few hundred cases.
