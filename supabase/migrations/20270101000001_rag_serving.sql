-- Apply as the corpus owner in one transaction. The owner provisions LOGIN separately.
CREATE ROLE veriscope_rag_api NOLOGIN NOINHERIT;
CREATE SCHEMA veriscope_rag;
REVOKE ALL ON SCHEMA veriscope_rag FROM PUBLIC, anon, authenticated, service_role;
GRANT USAGE ON SCHEMA veriscope_rag TO veriscope_rag_api;

CREATE TABLE veriscope_rag.control (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    enabled boolean NOT NULL DEFAULT false,
    admissions timestamptz[] NOT NULL DEFAULT '{}' CHECK (cardinality(admissions) <= 20)
);
INSERT INTO veriscope_rag.control DEFAULT VALUES;

CREATE VIEW veriscope_rag.passages AS
SELECT p.chunk_id, p.document_id, p.embedding, jsonb_build_object(
    'corpus_id', p.corpus_id, 'chunk_id', p.chunk_id, 'document_id', p.document_id,
    'chunk_ordinal', p.chunk_ordinal, 'text', p.text, 'part', p.part,
    'section_index', p.section_index, 'section_heading', p.section_heading,
    'paragraph_spans', p.paragraph_spans, 'source_id', p.source_id, 'title', p.title,
    'authors', p.authors, 'source_url', p.source_url, 'source_version', p.source_version,
    'license_id', p.license_id, 'license_url', p.license_url, 'attribution', p.attribution
) AS passage
FROM veriscope.production_chunks AS p
JOIN veriscope.corpora AS c USING (corpus_id)
JOIN veriscope.documents AS d USING (corpus_id, document_id)
WHERE p.corpus_id = 'veriscope-technical-notes-v1'
  AND c.manifest_sha256 = 'ff1aa0858da31c8b0c528ed0f24a83605b5e495bfcd0825045c5f2796b80623d'
  AND d.evaluation_split IS NULL
  AND p.embedding_model = 'gemini-embedding-2'
  AND p.embedding_config = '{
    "api_version":"v1beta", "output_dimensionality":768,
    "document_template":"title: {title} | text: {content}",
    "query_template":"task: search result | query: {content}"
  }'::jsonb
  AND p.embedded_content_sha256 = p.content_sha256
  AND extensions.vector_dims(p.embedding) = 768 AND extensions.vector_norm(p.embedding) > 0;

CREATE FUNCTION veriscope_rag.ready() RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp
AS $$
    SELECT EXISTS (SELECT 1 FROM veriscope_rag.control WHERE singleton AND enabled)
       AND (SELECT count(*) = 6 FROM veriscope.documents WHERE corpus_id = 'veriscope-technical-notes-v1')
       AND (SELECT count(*) = 32 FROM veriscope.chunks WHERE corpus_id = 'veriscope-technical-notes-v1')
       AND (SELECT count(*) = 32 AND count(DISTINCT document_id) = 6
                   AND bool_and(octet_length(passage::text) <= 4096)
            FROM veriscope_rag.passages);
$$;

CREATE FUNCTION veriscope_rag.admit() RETURNS text
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
    history timestamptz[];
    admitted_at timestamptz;
    recent integer;
BEGIN
    SELECT admissions INTO history FROM veriscope_rag.control WHERE singleton FOR UPDATE;
    IF NOT FOUND OR NOT veriscope_rag.ready() THEN
        RETURN 'unavailable';
    END IF;

    -- Evaluate database time after waiting for the lock. Consume only upon admission.
    admitted_at := clock_timestamp();
    SELECT coalesce(array_agg(stamp), '{}'::timestamptz[]),
           count(*) FILTER (WHERE stamp > admitted_at - interval '60 seconds')
    INTO history, recent
    FROM unnest(history) AS entry(stamp)
    WHERE stamp > admitted_at - interval '24 hours';

    IF cardinality(history) >= 20 OR recent >= 3 THEN
        RETURN 'quota_exhausted';
    END IF;

    UPDATE veriscope_rag.control SET admissions = array_append(history, admitted_at) WHERE singleton;
    RETURN 'admitted';
END;
$$;

-- NULL vector serves BM25. Hybrid returns every lexical row and exact dense scores for the first 20.
CREATE FUNCTION veriscope_rag.search(query_vector text, hybrid boolean)
RETURNS TABLE (passage jsonb, dense_score double precision, dense_rank integer)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
    query_embedding extensions.vector(768);
BEGIN
    IF NOT veriscope_rag.ready() THEN
        RAISE EXCEPTION 'RAG unavailable' USING ERRCODE = '55000';
    END IF;
    IF query_vector IS NULL THEN
        RETURN QUERY SELECT p.passage, NULL::double precision, NULL::integer
        FROM veriscope_rag.passages AS p ORDER BY p.chunk_id COLLATE "C";
        RETURN;
    END IF;

    IF octet_length(query_vector) > 24576 THEN
        RAISE EXCEPTION 'Invalid query vector' USING ERRCODE = '22023';
    END IF;
    query_embedding := query_vector::extensions.vector(768);
    IF extensions.vector_norm(query_embedding) = 0 THEN
        RAISE EXCEPTION 'Invalid query vector' USING ERRCODE = '22023';
    END IF;
    RETURN QUERY
    WITH distances AS MATERIALIZED (
        SELECT p.chunk_id, p.passage, p.embedding OPERATOR(extensions.<=>) query_embedding AS distance
        FROM veriscope_rag.passages AS p
    ), ranked AS (
        SELECT d.passage, d.distance,
               row_number() OVER (ORDER BY d.distance, d.chunk_id COLLATE "C")::integer AS rank
        FROM distances AS d
    )
    SELECT r.passage,
           CASE WHEN r.rank <= 20 THEN 1 - r.distance END,
           CASE WHEN r.rank <= 20 THEN r.rank END
    FROM ranked AS r WHERE hybrid IS TRUE OR r.rank <= 5 ORDER BY r.rank;
END;
$$;

REVOKE ALL ON veriscope_rag.control, veriscope_rag.passages
FROM PUBLIC, anon, authenticated, service_role, veriscope_rag_api;
REVOKE ALL ON FUNCTION veriscope_rag.admit(), veriscope_rag.ready(), veriscope_rag.search(text, boolean)
FROM PUBLIC, anon, authenticated, service_role;
GRANT EXECUTE ON FUNCTION veriscope_rag.admit(), veriscope_rag.ready(), veriscope_rag.search(text, boolean)
TO veriscope_rag_api;
