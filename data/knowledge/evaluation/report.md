# Knowledge retrieval evaluation

- Corpus: bundle 2026.12.1, corpus 036bdc5b6342, text-embedding-3-small (1536 dims)
- Cases: 37 (a related case passes when an expected passage is in the top 5; an unrelated case passes when nothing qualifies)
- Semantic search: ran
- Thresholds: keyword minimum 2.0, cosine cutoff 0.475 (calibrated on the tuning split)

| Split | Mode | Passed | Misses |
|---|---|---|---|
| tuning | keyword_only | 20/25 | t-duplicate-paraphrase, t-evv-paraphrase, t-overcharge-paraphrase, t-distance-paraphrase, t-documentation-paraphrase |
| tuning | semantic_only | 20/25 | t-evv-paraphrase, t-upcoding-exact, t-overcharge-paraphrase, t-cash-benefit-exact, t-distance-paraphrase |
| tuning | hybrid | 22/25 | t-evv-paraphrase, t-overcharge-paraphrase, t-distance-paraphrase |
| held_out | keyword_only | 10/12 | h2-unsupervised-paraphrase, h2-spouse-split-paraphrase |
| held_out | semantic_only | 9/12 | h2-conflicting-services-exact, h2-qualifications-exact, h2-personal-care-exact |
| held_out | hybrid | 12/12 | none |
