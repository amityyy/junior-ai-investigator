# 0009. Prepare AI assessments in a checked batch and replay them without a key

- **Status:** Accepted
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
  - the text states a prohibited conclusion (fraud occurred, intent, deny the claim, confirmed double billing)
- **Retry once, then fall back with a label.** A transient error or a rejected draft is retried once. After that, the case gets a **rules-only fallback** that carries its reason. It is counted separately and never shown or graded as an AI draft.
- **Apply safety limits after validation.** The app adds:
  - the `ai_rules_disagreement` hold: AI two levels below the rules, or Low over an integrity flag
  - the hold-required first steps
  - the final lane, from `lane_for(ai_risk, holds)`
  - the source labels: a step is source-backed only with a validated `K` citation
- **Save versions; replay them.** Each record is saved in SQLite (migration `0501`) with a stable assessment ID and digest, its evidence snapshot, the retrieved passages, and all version fingerprints (referral data, prompt, draft schema, playbook, knowledge corpus). `assess --export` writes `data/assessments/replay.json`. Because the file embeds the supplied values, it follows the same publishing rule as the CSV.
  - `load-replay` refuses a replay that is missing cases, is out of date, or has a citation that does not resolve.
  - The API serves the loaded batch, and reports it as not ready when the referral file no longer matches.
- **Golden cases** in `data/evaluation/golden_cases.json` set expected ranges. `evaluate-assessments` grades the loaded batch, and with `--compare-guidance` reruns the golden cases with and without retrieval.

## Consequences

- Browsing never calls a model; only `assess`, `evaluate-assessments --compare-guidance` and later chat need a key.
- Code checks catch wrong citations and unsafe wording, but not unsound reasoning. The golden rubric and a human read of the drafts cover that.
- A changed prompt, schema, playbook, corpus or referral file makes a normal replay out of date until regenerated. The marked editorial demo is pinned to its original prompt for provenance and passes the current draft checks at load time.
- Revisit concurrency, queueing and caching before running more than a few hundred cases.
