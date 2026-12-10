# Knowledge retrieval evaluation

- Corpus: bundle 2026.12.0, corpus 897b16e9b66d, text-embedding-3-small (1536 dims)
- Cases: 36 (a related case passes when an expected passage is in the top 5; an unrelated case passes when nothing qualifies)
- Semantic search: ran
- Thresholds: keyword minimum 2.0, cosine cutoff 0.475 (chosen on the tuning split in this run)

| Split | Mode | Passed | Misses |
|---|---|---|---|
| tuning | keyword_only | 19/24 | t-duplicate-paraphrase, t-evv-paraphrase, t-overcharge-paraphrase, t-distance-paraphrase, t-documentation-paraphrase |
| tuning | semantic_only | 19/24 | t-evv-paraphrase, t-upcoding-exact, t-overcharge-paraphrase, t-cash-benefit-exact, t-distance-paraphrase |
| tuning | hybrid | 21/24 | t-evv-paraphrase, t-overcharge-paraphrase, t-distance-paraphrase |
| held_out | keyword_only | 10/12 | h2-unsupervised-paraphrase, h2-spouse-split-paraphrase |
| held_out | semantic_only | 9/12 | h2-conflicting-services-exact, h2-qualifications-exact, h2-personal-care-exact |
| held_out | hybrid | 12/12 | none |

Calibration, hybrid passes on the tuning split (keyword minimum x cosine cutoff):

| Keyword minimum | Cosine cutoff | Passed |
|---|---|---|
| 0.0 | 0.1 | 16/24 |
| 0.0 | 0.125 | 16/24 |
| 0.0 | 0.15 | 16/24 |
| 0.0 | 0.175 | 16/24 |
| 0.0 | 0.2 | 16/24 |
| 0.0 | 0.225 | 17/24 |
| 0.0 | 0.25 | 18/24 |
| 0.0 | 0.275 | 19/24 |
| 0.0 | 0.3 | 19/24 |
| 0.0 | 0.325 | 19/24 |
| 0.0 | 0.35 | 19/24 |
| 0.0 | 0.375 | 21/24 |
| 0.0 | 0.4 | 21/24 |
| 0.0 | 0.425 | 21/24 |
| 0.0 | 0.45 | 21/24 |
| 0.0 | 0.475 | 21/24 |
| 0.0 | 0.5 | 19/24 |
| 0.0 | 0.525 | 19/24 |
| 0.0 | 0.55 | 19/24 |
| 0.0 | 0.575 | 19/24 |
| 0.0 | 0.6 | 19/24 |
| 0.0 | 0.625 | 19/24 |
| 0.0 | 0.65 | 19/24 |
| 0.0 | 0.675 | 19/24 |
| 0.0 | 0.7 | 19/24 |
| 1.0 | 0.1 | 16/24 |
| 1.0 | 0.125 | 16/24 |
| 1.0 | 0.15 | 16/24 |
| 1.0 | 0.175 | 16/24 |
| 1.0 | 0.2 | 16/24 |
| 1.0 | 0.225 | 17/24 |
| 1.0 | 0.25 | 18/24 |
| 1.0 | 0.275 | 19/24 |
| 1.0 | 0.3 | 19/24 |
| 1.0 | 0.325 | 19/24 |
| 1.0 | 0.35 | 19/24 |
| 1.0 | 0.375 | 21/24 |
| 1.0 | 0.4 | 21/24 |
| 1.0 | 0.425 | 21/24 |
| 1.0 | 0.45 | 21/24 |
| 1.0 | 0.475 | 21/24 |
| 1.0 | 0.5 | 19/24 |
| 1.0 | 0.525 | 19/24 |
| 1.0 | 0.55 | 19/24 |
| 1.0 | 0.575 | 19/24 |
| 1.0 | 0.6 | 19/24 |
| 1.0 | 0.625 | 19/24 |
| 1.0 | 0.65 | 19/24 |
| 1.0 | 0.675 | 19/24 |
| 1.0 | 0.7 | 19/24 |
| 2.0 | 0.1 | 17/24 |
| 2.0 | 0.125 | 17/24 |
| 2.0 | 0.15 | 17/24 |
| 2.0 | 0.175 | 17/24 |
| 2.0 | 0.2 | 17/24 |
| 2.0 | 0.225 | 18/24 |
| 2.0 | 0.25 | 19/24 |
| 2.0 | 0.275 | 20/24 |
| 2.0 | 0.3 | 20/24 |
| 2.0 | 0.325 | 20/24 |
| 2.0 | 0.35 | 20/24 |
| 2.0 | 0.375 | 21/24 |
| 2.0 | 0.4 | 21/24 |
| 2.0 | 0.425 | 21/24 |
| 2.0 | 0.45 | 21/24 |
| 2.0 | 0.475 | 21/24 |
| 2.0 | 0.5 | 19/24 |
| 2.0 | 0.525 | 19/24 |
| 2.0 | 0.55 | 19/24 |
| 2.0 | 0.575 | 19/24 |
| 2.0 | 0.6 | 19/24 |
| 2.0 | 0.625 | 19/24 |
| 2.0 | 0.65 | 19/24 |
| 2.0 | 0.675 | 19/24 |
| 2.0 | 0.7 | 19/24 |
