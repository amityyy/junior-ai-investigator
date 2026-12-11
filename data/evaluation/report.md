# Assessment evaluation report

Model `gpt-5.4-mini-2026-03-17` with medium reasoning effort, prompt `2026-12-10.6` (analysis-first draft schema `f3b27c9c9fed`), knowledge bundle `2026.12.1` loaded with hybrid retrieval, run on 2026-12-10 against the supplied 50-case file.

These are **code checks against the golden cases' expected ranges**, not a measure of fraud accuracy. Reasoning quality still needs a person to read the drafts (design plan section 5).

## What changed, and why

| Problem in the previous run (prompt `2026-12-10.3`) | Change | Result now |
|---|---|---|
| Confidence was "medium" on all 50 drafts. | The prompt defines each level by how far one record could move the risk level, and says that unconnected sources, which are the same for every case, do not lower it by themselves. Code rejects high confidence while a needed value is missing. The queue no longer uses confidence as a tie-break; within a risk level it orders by how many signals the checklist flags. | 45 medium, 5 high (3 Low, 2 High). Still weakly separating, which is why the queue stopped relying on it. |
| The call label on High cases flipped between "needs verification" and "likely genuine concern" (the same in every run for 6 of 11 golden cases). | The call is defined by the risk level and the best-fit explanation: Low is a likely false positive with an innocent explanation first; Moderate and Uncertain need verification; High is a likely genuine concern only when a concerning explanation ranks first. Code rejects a call that does not follow. | The call now changes only when the risk level changes: the same call in every run for 9 of 11 golden cases, matching the risk level. |
| C1050 was rated High with no hypothesis about a correction or resubmission; no retrieved passage covered corrected or voided claims. | Added four passages from the CMS Medicare Claims Processing Manual, Chapter 1 (suspect vs. exact duplicates, what makes an exact duplicate, overlapping bills, and the correction and void/cancel frequency codes). Batch triage now gets the same "reading the data" guidance as reassessment and chat, narrowed to the two integrity flags: duplicate billing and overlap count as one concern, while elevated visits and billing stay separate evidence. | C1050 is Moderate in the replay and in all three reruns, ranks a corrected or voided resubmission first and links both flags to the new CMS passages. |

A first, broader wording of the flag guidance ("weigh them as one concern", prompt `2026-12-10.5`) over-corrected: C1006 and C1037, which set every flag and elevate every billing signal, dropped to Moderate in some runs (same risk level for 7 of 11 golden cases, 28 of 33 checks). Narrowing it to the two flags fixed that.

## Full batch (the replay)

- **Drafts:** 50 of 50 cases produced a validated AI draft, with no rules-only fallbacks. Three first attempts were rejected and passed on the retry that listed the failed checks: C1006 (one hypothesis instead of two), C1008 (an uncited case against) and C1047 (a peer comparison in counterfactual text).
- **AI risk:** 8 High, 12 Moderate, 30 Low, the same counts as the rule baseline. All 8 rules-High cases are High, including C1006 and C1036.
- **Lanes after safety limits:** 8 Priority review, 14 Verify next, 28 Quick review. Two Low cases wait in Verify next: C1001, held by its shared claim number, and C1042, held because the rules rate it higher.
- **AI vs. rules:** 2 disagreements, each one level: C1043 Moderate over Low, and C1042 Low under Moderate (its golden range accepts Low). A Low call below the rules is held out of Quick review, so C1042 is decided on the full case page. The holds and lanes were re-derived from the saved drafts after that rule changed; no draft changed.
- **Calls:** 30 likely false positive, 12 needs verification, 8 likely genuine concern (the 8 High cases). Every call follows from its risk level and best-fit explanation.
- **Peer comparison:** 147 statements compare billing with peers; every one matches the signed value.
- **Plain words:** no draft names a raw field.
- **Distance:** discounted in 20 of the 21 residential cases and not weighed in the other; it never drives a residential call.
- **Golden cases:** 11 of 11 passed.

## With vs. without retrieved guidance (golden cases)

Same model, prompt, evidence and settings; only the retrieved public guidance differs. Single runs.

| | With guidance | Without guidance |
|---|---|---|
| **Passed** | **11 / 11** | **11 / 11** |

Retrieval does not change a golden result in this run. It shows in the reasoning instead: C1050 links its duplicate flag to the CMS passage on suspect duplicates and its overlap flag to the passage on overlapping bills, and other drafts link observations to passages for their next checks.

## Three-run consistency (golden cases)

Each golden case was drafted three more times with the same model, prompt, evidence and guidance (`evaluate-assessments --runs 3`).

| Case | Risk, runs 1–3 | Call, runs 1–3 | Golden |
|---|---|---|---|
| C1001 | low ×3 | false positive ×3 | 3 / 3 |
| C1006 | high ×3 | genuine concern ×3 | 3 / 3 |
| C1015 | moderate / high / moderate | verification / concern / verification | 3 / 3 |
| C1022 | low ×3 | false positive ×3 | 3 / 3 |
| C1023 | moderate / high / moderate | verification / concern / verification | 3 / 3 |
| C1024 | high ×3 | genuine concern ×3 | 3 / 3 |
| C1031 | high ×3 | genuine concern ×3 | 3 / 3 |
| C1036 | high ×3 | genuine concern ×3 | 3 / 3 |
| C1037 | high ×3 | genuine concern ×3 | 3 / 3 |
| C1042 | moderate ×3 | verification ×3 | 3 / 3 |
| C1050 | moderate ×3 | verification ×3 | 1 / 3 |

- **Risk level:** the same in every run for 9 of 11 cases (previous prompt: 9 of 11). C1015 and C1023 move between Moderate and High, both accepted.
- **Triage call:** the same in every run for 9 of 11 (previous prompt: 6 of 11). It now varies only where the risk level does.
- **Golden checks:** 31 of 33 drafts passed (previous prompt: 30 of 33). C1050 kept its Moderate call in every run; two of its drafts missed on wording, with no hypothesis saying "duplicate" or "twice" and no next step naming payment records or service lines.

## Retrieval

The retrieval evaluation ([`data/knowledge/evaluation/report.md`](../knowledge/evaluation/report.md)) gained one tuning query, "corrected claim void reversal resubmission", which the duplicate-billing signal already searched for but which no passage answered before. It now passes in keyword, semantic and hybrid modes. No other query changed, and the held-out set still passes 12 of 12 with hybrid search. The cutoffs were not recalibrated.

## How to reproduce

```powershell
python -m investigator init-knowledge --bundle data/knowledge
python -m investigator assess --export
python -m investigator evaluate-assessments
python -m investigator evaluate-assessments --compare-guidance
python -m investigator evaluate-assessments --runs 3
```

These need `OPENAI_API_KEY`, `OPENAI_MODEL` and `DATABASE_URL` pointing at a database loaded with `init-knowledge`. Grading the loaded batch (the third command) needs no key.
