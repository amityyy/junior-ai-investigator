# Assessment evaluation report

Model `gpt-5.4-mini-2026-03-17` with medium reasoning effort, case prompt `2026-12-11.4`, signal-guide prompt `2026-12-11.2`, knowledge bundle `2026.12.1` with hybrid retrieval, run against the supplied 50-case file. Signal guide `guide_d1808fee48cc`.

These are **code checks against the golden cases' expected ranges**, not a measure of fraud accuracy. Golden ranges and counterfactual expectations were set by a person, not learned. Reasoning quality still needs a person to read the drafts (design plan section 5).

## How the assessment works

1. **Signal guide, written by the AI from batch facts.** Code computes facts only: per-setting spreads (median, quartiles), flag rates and correlations between signals. The model writes a guide: a role for each signal (primary, supporting or context), the overlaps to avoid double-counting, and the combinations that matter. Code checks the guide: every signal exactly once, numbers only taken from the facts, no raw field names, no conclusions about fraud. Investigators can add notes on the Signal guide page, and the next run reads them.
2. **Values and positions, never cutoffs.** Each case gets the raw values and their position among cases of the same care setting ("higher than 41 of 49"), plus the guide. The model groups signals into 1–3 **concern threads**, rates each thread weak, moderate or strong, and sets the risk from the strongest thread. Code rejects drafts where the risk does not follow from the threads, where a set billing-integrity flag is not in any thread, or where a thread cites none of its own signals.
3. **Evaluation of the reasoning.** Golden cases, counterfactuals (`evaluate-assessments --counterfactuals` changes one signal in a copy of the CSV and re-runs the base case and the variant with the same guide), with vs. without guidance, and three-run consistency.

A simple cutoff checklist is kept as a **baseline**: it is reported here for comparison and used as the labeled fallback if a draft fails twice. The AI never sees it. Safety holds come from the data, not from the AI's call: a shared claim number, a missing required input, or a Low call with a duplicate-billing or overlap flag set keeps a case out of Quick review.

## The signal guide

| Role | Signals |
|---|---|
| Primary | duplicate service billed, overlap with another provider, weekly visit frequency, billing vs. peer average |
| Supporting | weekend billing ratio, round-dollar billing ratio, shared contact with provider |
| Context | distance to provider, recent policy change, prior claims in 12 months |

The primary set varies between guide runs: in another run only the two billing-integrity flags were primary. Each assessment therefore records the guide ID it used, and the replay pins one guide.

## Full batch (the committed replay)

- **Drafts:** 50 of 50 validated AI drafts, no rules-only fallbacks; every case draft passed the code checks on its first attempt.
- **What the checks caught:** the signal guide's first attempt was rejected for naming raw columns (`service_overlap_other_provider`, `duplicate_service_billed`) instead of describing them; the retry, which listed both problems, passed. The checks that reject drafts (numbers not in the evidence, a wrong peer direction, a Low call that ignores a set flag, risk that does not follow the threads, and others) are covered by unit tests in `tests/unit/assessments/test_validation.py`.
- **AI risk:** 9 High, 9 Moderate, 32 Low.
- **Lanes after safety limits:** 9 Priority review, 10 Verify next, 31 Quick review. Only C1001 and C1031 carry a hold (shared claim number).
- **Agreement with the checklist baseline:** 47 of 50, although the model never sees it. The three differences:
  - C1019: AI Low, checklist Moderate.
  - C1023: AI High, checklist Moderate (its golden range accepts High).
  - C1042: AI Low, checklist Moderate (its golden range accepts Low).
- **How the AI used each signal (cases):**

| Signal | Drives the call | Discounted |
|---|---|---|
| Duplicate service billed | 13 | |
| Overlap with another provider | 10 | |
| Billing vs. peer average | 4 | |
| Distance to provider | | 34 |
| Recent policy change | | 48 |

- **Golden cases:** 11 of 11 passed.

## Counterfactuals

One signal changed in a copy of the CSV. The base case and the variant were drafted again with the same guide (`evaluate-assessments --counterfactuals`).

| Change | Expected | Risk before → after | Strongest thread | Result |
|---|---|---|---|---|
| C1006: duplicate and overlap flags off | not higher | High → High | strong → strong | pass |
| C1022: duplicate flag set | higher | Low → Moderate | weak → moderate | pass |
| C1042: care type Home Health Aide → Adult Day Care | not lower | Moderate → Moderate | moderate → moderate | pass |
| C1024: distance 3 miles | same | High → High | strong → strong | pass |
| C1050: recent policy change off | not lower | High → Moderate | strong → moderate | **miss** |

**4 of 5 passed.**
- **C1006:** with both flags off, the call stayed High on a "dense home-care billing pattern" thread built from visits, weekend share, billing vs. peers and round-dollar billing.
- **C1022:** setting the duplicate flag raised the case to Moderate and added a repeat-billing thread.
- **The miss on C1050** is worth discussing. The guide calls a recent policy change context, but removing it lowered the call. The base rerun also came out High, while the replay has C1050 at Moderate. So this case sits on the High/Moderate boundary, and some of the change is run-to-run noise rather than the flag itself.
- **C1042's base rerun** was Moderate, while the replay has Low. That is the same boundary effect.

## With vs. without retrieved guidance (golden cases)

Same model, prompts, guide and evidence; only the retrieved public guidance differs. Single runs.

| | With guidance | Without guidance |
|---|---|---|
| **Passed** | **10 / 11** | **9 / 11** |

- **With guidance:** C1050 kept the Moderate call but missed on wording: no hypothesis about a duplicate or twice-billed line.
- **Without guidance:**
  - C1050 went to High / likely genuine concern.
  - C1023 relied on distance.
- In this run, retrieval helped on the duplicate-or-correction question. Single runs are noisy, so treat this as a hint, not proof.

## Three-run consistency (golden cases)

Each golden case was drafted three more times with the same model, prompts, guide, evidence and guidance (`evaluate-assessments --runs 3`).

| Case | Risk, runs 1–3 | Call, runs 1–3 | Golden |
|---|---|---|---|
| C1001 | low / low / moderate | false positive / false positive / verification | 3 / 3 |
| C1006 | high ×3 | genuine concern ×3 | 3 / 3 |
| C1015 | moderate ×3 | verification ×3 | 3 / 3 |
| C1022 | low ×3 | false positive ×3 | 3 / 3 |
| C1023 | high / high / moderate | concern / concern / verification | 2 / 3 |
| C1024 | high ×3 | genuine concern ×3 | 3 / 3 |
| C1031 | high ×3 | genuine concern ×3 | 3 / 3 |
| C1036 | high ×3 | genuine concern ×3 | 3 / 3 |
| C1037 | high ×3 | genuine concern ×3 | 3 / 3 |
| C1042 | low / moderate / moderate | false positive / verification / verification | 3 / 3 |
| C1050 | moderate / high / moderate | verification ×3 | 1 / 3 |

| | Result |
|---|---|
| Same risk level in every run | 7 / 11 |
| Same triage call in every run | 8 / 11 |
| Golden checks passed | 30 / 33 |

Judging by position rather than a fixed rule leaves some variance. The cases that move (C1001, C1023, C1042, C1050) sit between two risk levels, and every move is one level.
- **C1050:** one run rated it High, and one missed the duplicate-or-twice wording.
- **C1023:** one run relied on distance.
- **Safety holds:** C1001 is held by its shared claim number in every run. A Low call with a set flag never reaches Quick review. So these movements change queue order, not whether a flagged case can be closed quickly.
- **What steadies it:** the guide is pinned for every case in a batch; calibrating thread strength against investigator decisions is the next step.

## Limits

- The guide's primary signals change between runs, and boundary cases (C1023, C1042, C1050) can move one risk level between runs.
- Golden ranges and counterfactual expectations are human judgements made without labelled outcomes. Passing them shows consistency with those judgements, not accuracy.
- The quartiles come from 50 synthetic cases (8–13 per care setting).
- Each hypothesis's evidence is split only into for and against, so context can land on the wrong side (C1006 lists a recent policy change and a shared contact as "against" a duplicate-billing hypothesis). The workspace does not show these lists; a richer schema (supporting, counterevidence, compatible context, unresolved) needs the drafts regenerated.

## How to reproduce

```powershell
python -m investigator init-knowledge --bundle data/knowledge
python -m investigator assess --export
python -m investigator evaluate-assessments
python -m investigator evaluate-assessments --counterfactuals
python -m investigator evaluate-assessments --compare-guidance
python -m investigator evaluate-assessments --runs 3
```

These need `OPENAI_API_KEY`, `OPENAI_MODEL` and `DATABASE_URL` pointing at a database loaded with `init-knowledge`. Grading the loaded batch (the third command) needs no key.
