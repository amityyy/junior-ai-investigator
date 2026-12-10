-- Knowledge schema version 1: approved public guidance only, never case data, uploads, notes
-- or chat. The placeholder schema name is substituted as a quoted identifier.
CREATE SCHEMA IF NOT EXISTS {schema};

CREATE TABLE IF NOT EXISTS {schema}.corpus_meta (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    schema_version integer NOT NULL,
    bundle_version text NOT NULL,
    corpus_sha256 text NOT NULL,
    embedding_model text,
    embedding_dimensions integer,
    loaded_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS {schema}.sources (
    source_id text PRIMARY KEY,
    publisher text NOT NULL,
    title text NOT NULL,
    url text NOT NULL,
    scope text NOT NULL,
    retrieved_on date NOT NULL,
    content_sha256 text NOT NULL
);

CREATE TABLE IF NOT EXISTS {schema}.passages (
    passage_id text PRIMARY KEY,
    source_id text NOT NULL REFERENCES {schema}.sources (source_id),
    locator text NOT NULL,
    heading text,
    body text NOT NULL,
    topics text[] NOT NULL,
    care_settings text[] NOT NULL,
    content_sha256 text NOT NULL,
    search_tsv tsvector GENERATED ALWAYS AS (
        to_tsvector('english'::regconfig, coalesce(heading, '') || ' ' || body)
    ) STORED,
    -- No fixed dimension: the corpus fingerprint pins it, and search is an exact scan.
    embedding vector
);

CREATE INDEX IF NOT EXISTS passages_search_tsv_idx ON {schema}.passages USING gin (search_tsv);

CREATE TABLE IF NOT EXISTS {schema}.cards (
    card_id text PRIMARY KEY,
    kind text NOT NULL,
    body jsonb NOT NULL
);

CREATE TABLE IF NOT EXISTS {schema}.card_passages (
    card_id text NOT NULL REFERENCES {schema}.cards (card_id) ON DELETE CASCADE,
    passage_id text NOT NULL REFERENCES {schema}.passages (passage_id) ON DELETE CASCADE,
    PRIMARY KEY (card_id, passage_id)
);
