# Assessment evaluation report

Model `gpt-5.4-mini-2026-03-17`, prompt `2026-12-09.3`, knowledge bundle `2026.12.0` loaded with hybrid retrieval, run on 2026-12-09 against the supplied 50-case file.

These are **code checks against the golden cases' expected ranges**, not a measure of fraud accuracy. Reasoning quality still needs a person to read the drafts (design plan section 5).

**Replay correction:** an offline review corrected the peer-average explanations in C1005, C1006, C1007, C1023, C1024 and C1042. The CSV field is a signed percent difference, not a percent of the average. The original 50 drafts' classifications and lanes were retained; the revised replay passes the current draft checks on all 50 cases and the golden checks on all 8. No model was rerun. The run statistics and guidance comparison below describe the original model runs.

## Full batch (the replay)

- **Drafts:** 50 of 50 cases produced a validated AI draft. There were 0 rules-only fallbacks and 0 rejected first attempts.
- **AI risk:** 6 High, 14 Moderate, 30 Low. The rule baseline is 8 / 12 / 30.
- **Lanes after safety limits:** 6 Priority review, 15 Verify next, 29 Quick review. No case with a safety hold is in Quick review.
- **AI vs. rules:** 2 disagreements, C1006 and C1036. The AI rated both Moderate where the rules said High: one level lower, which is allowed, so no hold applies.
- **C1001 and C1031** both keep the shared-claim-number hold, with verifying the number as the first step. C1031 stays in Priority review.
- **C1050:** Moderate, needs verification. It weighs a corrected-claim explanation against a duplicate line, and links the duplicate flag to CMS guidance on checking for a second payment. It does not claim double billing.
- **Golden cases:** 8 of 8 passed.

## With vs. without retrieved guidance (golden cases)

Same model, prompt, evidence and settings; only the retrieved public guidance differs. Single runs.

| Case | With guidance | Without guidance |
|---|---|---|
| C1001 | pass | **miss:** rated Uncertain (expected Low or Moderate) |
| C1015 | pass | pass |
| C1022 | pass | pass |
| C1024 | pass | pass |
| C1031 | pass | **miss:** rated Moderate (expected High) |
| C1037 | pass | pass |
| C1042 | pass | pass |
| C1050 | **miss:** no correction/resubmission or duplicate hypothesis matched | **miss:** no correction/resubmission hypothesis |
| **Passed** | **7 / 8** | **5 / 8** |

## Run-to-run variation

The golden cases were graded in four runs with guidance: a trial run of the 8 cases (5 / 8), the full batch (8 / 8), and the comparison above (7 / 8). The trial misses were C1001 (Uncertain), C1031 (Moderate) and C1050 (no correction hypothesis), the same cases that move without guidance. C1050's correction-versus-duplicate distinction is the least stable. The retrieved CMS passage covers exact duplicate claims but not corrected or voided resubmissions, so adding a passage on corrections is the first knowledge-base improvement to try. Run the planned three-run consistency check before relying on any single result.

## How to reproduce

```powershell
python -m investigator assess --export
python -m investigator evaluate-assessments
python -m investigator evaluate-assessments --compare-guidance
```

These need `OPENAI_API_KEY`, `OPENAI_MODEL` and `DATABASE_URL` pointing at a database loaded with `init-knowledge`.
