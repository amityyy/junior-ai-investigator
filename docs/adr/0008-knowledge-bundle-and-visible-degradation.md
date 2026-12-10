# 0008. Ship public guidance as a fingerprinted bundle and degrade retrieval visibly

- **Status:** Accepted
- **Date:** 2026-12-09
- **Roadmap PR:** #3

## Context

The design plan fixes the retrieval approach: PostgreSQL full-text search and exact pgvector cosine distance, filtered by topic and care setting, fused with reciprocal rank fusion (k = 60). It leaves several choices open:

- how the corpus is packaged and how a running app knows which corpus it is searching;
- what happens when there are no embeddings yet (building them needs an API key, and fake vectors must never pose as the real corpus);
- how strict keyword matching should be;
- how each failure is reported so the UI can tell "no relevant guidance" apart from "we could not look".

## Decision

- **Bundle.** `data/knowledge/` holds `manifest.json` (version, sources with publisher, URL, scope, retrieval date and content hash, retrieval thresholds and the embedding model), `passages.json` (each with a SHA-256 of its text), `cards.json` and, once built, `embeddings.json`. Loading validates every cross-reference, so a card cannot cite a missing passage and an embedding built from older text is rejected. Card fields are `source_backed` (must cite passages), `prototype_assumption` or `gap` (must not cite).
- **Fingerprint.** `init-knowledge` records the schema version, bundle version, a SHA-256 over the whole bundle, and the embedding model and dimensions. The reader is built for one expected fingerprint and returns `error/corpus_mismatch` for any other. The query embedder must use the corpus's model and dimensions.
- **No embeddings means keyword only.** A bundle may declare no embedding model. It still loads, and every search reports `keyword_only` with `corpus_without_embeddings`. `embed-knowledge` builds real embeddings with `OPENAI_API_KEY`; nothing else writes vectors into `data/knowledge`. The column is an unsized `vector` because the fingerprint pins the dimension and search is an exact scan.
- **Keyword terms are OR-ed and ranked by coverage.** Generic words are joined with `or` inside `websearch_to_tsquery`, so a passage need not contain every word. A keyword hit scores the number of distinct query terms it covers plus `ts_rank_cd` scaled into [0, 1), so covering more terms beats repeating one. Raw `ts_rank_cd` let long passages with repeated common words outrank the exact definition once the corpus grew. Each list must clear its threshold: a keyword score at or above `min_keyword_rank` (0 accepts any match), or cosine similarity at or above `min_cosine_similarity`. `evaluate-knowledge --calibrate --write` chooses both cutoffs together on the tuning split of `data/knowledge/evaluation/queries.json` and marks them calibrated. Ties go to the stricter setting: more required keyword terms first, then a higher cosine cutoff. Held-out cases are only measured. The first held-out set was inspected while diagnosing misses, so it was moved into tuning and a new held-out set was written before the next calibration ran. The current setting is a keyword minimum of 2 terms with a cosine cutoff of 0.475. Single shared words such as "benefit" or "claim" no longer qualify a passage, and a one-word query relies on semantic search.
- **Public-domain sources only.** The corpus quotes U.S. federal works (CMS, HHS OIG, ACL, the U.S. Code), which can be quoted and redistributed. Privately published guides such as the NAIC shopper's guide are left out unless their terms allow it. Quotes are verbatim, except that footnote markers are dropped and names of individuals in case examples are replaced with a bracketed role.
- **Only generic words leave the app.** `KnowledgeSearchRequest` rejects any query containing a digit, which keeps case IDs, claim numbers and case values away from the embedding service.
- **One vocabulary with the rules.** `CareSetting` lives in `contracts/common.py` and the rule cutoffs use it too, so the setting the rules derive from a care type filters guidance directly. Card `signals` must be referral signal columns from `investigator.referrals.schema`.
- **Status mapping.**

  | Outcome | Result |
  |---|---|
  | Hits with vector search | `available`, `hybrid` |
  | Hits without vector search | `available`, `keyword_only` and why: `embedding_failed`, `embedding_not_configured` or `corpus_without_embeddings` |
  | No hits after hybrid search | `empty/no_relevant_guidance` |
  | No keyword hits, embeddings unavailable by configuration | `empty/no_keyword_match` |
  | No keyword hits after the embedding call failed | `error/embedding_failed` |
  | Database unreachable or a query failed | `error/read_failed` |
  | Corpus missing or different | `error/knowledge_not_initialized` or `error/corpus_mismatch` |

## Consequences

- A reviewer can seed the real public corpus without a key and get labeled keyword-only search. Semantic search arrives by running `embed-knowledge` once and committing the result.
- Changing any passage, card or threshold changes the fingerprint, so a replay or a running app cannot silently search a different corpus.
- OR-ed terms favor recall. If keyword lists become noisy as the corpus grows, raise `min_keyword_rank` or move to phrase queries.
- Revisit the exact scan, and add an approximate index with its own ADR, only if the corpus grows beyond a few thousand passages.
