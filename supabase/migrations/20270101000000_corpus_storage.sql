-- Apply once, as the database owner, in a single transaction.
-- Uses the existing pgvector extension in the extensions schema.
CREATE SCHEMA veriscope;
REVOKE ALL ON SCHEMA veriscope FROM PUBLIC, anon, authenticated, service_role;

CREATE TABLE veriscope.corpora (
    corpus_id text PRIMARY KEY CHECK (corpus_id ~ '^[a-z0-9][a-z0-9_-]{0,79}$'),
    purpose text NOT NULL CHECK (purpose IN ('integration_fixture', 'production_eligible')),
    dataset_name text NOT NULL CHECK (btrim(dataset_name) <> ''),
    dataset_version text NOT NULL CHECK (btrim(dataset_version) <> ''),
    manifest_sha256 text NOT NULL CHECK (manifest_sha256 ~ '^[0-9a-f]{64}$'),
    artifact_schema_version integer NOT NULL CHECK (artifact_schema_version > 0),
    chunker_version text NOT NULL CHECK (btrim(chunker_version) <> ''),
    target_words integer NOT NULL CHECK (target_words > 0),
    overlap_words integer NOT NULL CHECK (overlap_words >= 0 AND overlap_words < target_words),
    provenance jsonb NOT NULL CHECK (jsonb_typeof(provenance) = 'object'),
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (corpus_id, purpose),
    CHECK ((purpose = 'integration_fixture') = (left(corpus_id, 8) = 'fixture-'))
);

CREATE TABLE veriscope.documents (
    corpus_id text NOT NULL,
    document_id text NOT NULL CHECK (btrim(document_id) <> ''),
    purpose text NOT NULL,
    source_id text NOT NULL CHECK (btrim(source_id) <> ''),
    title text NOT NULL CHECK (btrim(title) <> ''),
    authors text[] NOT NULL CHECK (cardinality(authors) > 0 AND array_position(authors, NULL) IS NULL),
    source_url text NOT NULL CHECK (source_url LIKE 'https://%' OR source_url LIKE 'urn:%'),
    source_version text NOT NULL CHECK (btrim(source_version) <> ''),
    source_sha256 text NOT NULL CHECK (source_sha256 ~ '^[0-9a-f]{64}$'),
    evaluation_split text CHECK (btrim(evaluation_split) <> ''),
    license_id text NOT NULL CHECK (btrim(license_id) <> ''),
    license_url text CHECK (license_url LIKE 'https://%'),
    attribution text NOT NULL CHECK (btrim(attribution) <> ''),
    rights_status text NOT NULL,
    rights_verified_on date,
    public_excerpts_approved boolean NOT NULL,
    gemini_processing_approved boolean NOT NULL,
    supabase_storage_approved boolean NOT NULL,
    PRIMARY KEY (corpus_id, document_id),
    UNIQUE (corpus_id, source_id),
    FOREIGN KEY (corpus_id, purpose) REFERENCES veriscope.corpora (corpus_id, purpose),
    CHECK (
        (purpose = 'integration_fixture' AND rights_status = 'synthetic'
            AND rights_verified_on IS NULL AND NOT public_excerpts_approved
            AND NOT gemini_processing_approved AND supabase_storage_approved)
        OR
        (purpose = 'production_eligible' AND rights_status = 'cleared'
            AND rights_verified_on IS NOT NULL AND license_url IS NOT NULL AND source_url LIKE 'https://%'
            AND public_excerpts_approved AND gemini_processing_approved AND supabase_storage_approved)
    )
);

CREATE TABLE veriscope.chunks (
    corpus_id text NOT NULL,
    chunk_id text NOT NULL CHECK (chunk_id ~ '^[0-9a-f]{64}$'),
    document_id text NOT NULL,
    chunk_ordinal integer NOT NULL CHECK (chunk_ordinal >= 0),
    text text NOT NULL CHECK (btrim(text) <> ''),
    part text NOT NULL CHECK (part IN ('abstract', 'body')),
    section_index integer,
    section_heading text,
    paragraph_spans jsonb NOT NULL CHECK (
        jsonb_typeof(paragraph_spans) = 'array' AND paragraph_spans <> '[]'::jsonb
    ),
    word_count integer NOT NULL CHECK (word_count > 0),
    content_sha256 text NOT NULL CHECK (
        content_sha256 = encode(sha256(convert_to(text, 'UTF8')), 'hex')
    ),
    embedding extensions.vector(768),
    embedding_model text,
    embedding_config jsonb,
    embedded_content_sha256 text,
    PRIMARY KEY (corpus_id, chunk_id),
    UNIQUE (corpus_id, document_id, chunk_ordinal),
    FOREIGN KEY (corpus_id, document_id) REFERENCES veriscope.documents (corpus_id, document_id),
    CHECK (
        (part = 'abstract' AND section_index IS NULL)
        OR (part = 'body' AND section_index IS NOT NULL AND section_index >= 0)
    ),
    CHECK (
        (embedding IS NULL AND embedding_model IS NULL AND embedding_config IS NULL
            AND embedded_content_sha256 IS NULL)
        OR
        (embedding IS NOT NULL AND extensions.vector_norm(embedding) > 0
            AND embedding_model IS NOT NULL AND btrim(embedding_model) <> ''
            AND embedding_config IS NOT NULL AND jsonb_typeof(embedding_config) = 'object'
            AND embedding_config <> '{}'::jsonb
            AND embedded_content_sha256 IS NOT NULL AND embedded_content_sha256 = content_sha256)
    )
);

ALTER TABLE veriscope.corpora ENABLE ROW LEVEL SECURITY;
ALTER TABLE veriscope.documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE veriscope.chunks ENABLE ROW LEVEL SECURITY;

CREATE VIEW veriscope.production_chunks WITH (security_barrier = true) AS
SELECT ch.*, d.source_id, d.title, d.authors, d.source_url, d.source_version,
       d.license_id, d.license_url, d.attribution
FROM veriscope.chunks AS ch
JOIN veriscope.documents AS d USING (corpus_id, document_id)
JOIN veriscope.corpora AS c ON c.corpus_id = d.corpus_id AND c.purpose = d.purpose
WHERE c.purpose = 'production_eligible'
  AND d.rights_status = 'cleared'
  AND d.public_excerpts_approved AND d.gemini_processing_approved AND d.supabase_storage_approved;

REVOKE ALL ON TABLE veriscope.corpora, veriscope.documents, veriscope.chunks,
    veriscope.production_chunks FROM PUBLIC, anon, authenticated, service_role;
