-- Review and apply after authorization.sql. Requires pgvector in the extensions schema.
BEGIN;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'billing_runtime' AND (rolsuper OR rolbypassrls)
    ) OR EXISTS (
        SELECT 1 FROM pg_catalog.pg_class
        WHERE oid IN ('public.langchain_pg_collection'::regclass, 'public.langchain_pg_embedding'::regclass)
          AND pg_has_role('billing_runtime', relowner, 'MEMBER')
    ) THEN
        RAISE EXCEPTION 'A3.5 requires a non-owner runtime role without RLS bypass';
    END IF;
END;
$$;

ALTER TABLE billing.knowledge_documents
    ALTER COLUMN audience DROP DEFAULT,
    DROP CONSTRAINT knowledge_documents_audience_check,
    ADD CONSTRAINT knowledge_documents_audience_check
        CHECK (audience IN ('CUSTOMER_FAQ', 'INTERNAL_SOP'));

ALTER POLICY read_internal_sop_registry ON billing.knowledge_documents
    USING (
        EXISTS (
            SELECT 1 FROM billing.identities AS i
            WHERE (audience = 'CUSTOMER_FAQ' AND i.role = 'customer')
               OR (audience IN ('CUSTOMER_FAQ', 'INTERNAL_SOP')
                   AND i.role IN ('support_agent', 'supervisor', 'admin', 'finance_approver'))
        )
    );

ALTER TABLE public.langchain_pg_embedding
    ADD COLUMN billing_source_key text REFERENCES billing.knowledge_documents (source_key)
    ON DELETE SET NULL;

-- Backfill only existing internal sources in the billing collection. Customer
-- FAQ chunks must receive their registry key explicitly from trusted ingestion.
UPDATE public.langchain_pg_embedding AS e
SET billing_source_key = d.source_key
FROM public.langchain_pg_collection AS c, billing.knowledge_documents AS d
WHERE c.uuid = e.collection_id AND c.name = 'billing_knowledge_base'
  AND d.audience = 'INTERNAL_SOP'
  AND d.source_key = regexp_replace(replace(e.cmetadata ->> 'source', chr(92), '/'), '^.*/', '');

ALTER TABLE public.langchain_pg_collection ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.langchain_pg_embedding ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.langchain_pg_collection, public.langchain_pg_embedding
    FROM PUBLIC, anon, authenticated, service_role, billing_runtime;
REVOKE ALL (uuid, name, cmetadata) ON public.langchain_pg_collection
    FROM PUBLIC, anon, authenticated, service_role, billing_runtime;
REVOKE ALL (id, collection_id, embedding, document, cmetadata, search_vector, billing_source_key)
    ON public.langchain_pg_embedding FROM PUBLIC, anon, authenticated, service_role, billing_runtime;
GRANT USAGE ON SCHEMA public, extensions TO billing_runtime;
GRANT SELECT (uuid, name) ON public.langchain_pg_collection TO billing_runtime;
GRANT SELECT (id, collection_id, embedding, document, cmetadata, search_vector, billing_source_key)
    ON public.langchain_pg_embedding TO billing_runtime;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM pg_catalog.pg_roles AS r CROSS JOIN pg_catalog.pg_class AS c
        WHERE r.rolname IN ('anon', 'authenticated')
          AND c.oid IN ('public.langchain_pg_collection'::regclass, 'public.langchain_pg_embedding'::regclass)
          AND (
              has_any_column_privilege(r.oid, c.oid, 'SELECT,INSERT,UPDATE,REFERENCES')
              OR has_table_privilege(r.oid, c.oid, 'DELETE,TRUNCATE,TRIGGER')
          )
    ) THEN
        RAISE EXCEPTION 'Review inherited API role privileges on the retrieval tables';
    END IF;
END;
$$;

-- Restrictive policies keep these predicates mandatory even if another
-- permissive SELECT policy is added later.
CREATE POLICY billing_collection_select ON public.langchain_pg_collection
    FOR SELECT TO billing_runtime USING (true);
CREATE POLICY billing_collection_scope ON public.langchain_pg_collection AS RESTRICTIVE
    FOR SELECT TO billing_runtime
    USING (name = 'billing_knowledge_base' AND EXISTS (SELECT 1 FROM billing.identities));

CREATE POLICY billing_embedding_select ON public.langchain_pg_embedding
    FOR SELECT TO billing_runtime USING (true);
CREATE POLICY billing_embedding_scope ON public.langchain_pg_embedding AS RESTRICTIVE
    FOR SELECT TO billing_runtime
    USING (
        EXISTS (SELECT 1 FROM public.langchain_pg_collection AS c WHERE c.uuid = collection_id)
        AND EXISTS (
            SELECT 1 FROM billing.knowledge_documents AS d WHERE d.source_key = billing_source_key
        )
    );

-- Report coverage without returning documents. Unmatched rows remain denied.
SELECT count(*) AS billing_chunks,
       count(e.billing_source_key) AS registered_chunks,
       count(*) FILTER (WHERE e.billing_source_key IS NULL) AS denied_unregistered_chunks
FROM public.langchain_pg_embedding AS e
JOIN public.langchain_pg_collection AS c ON c.uuid = e.collection_id
WHERE c.name = 'billing_knowledge_base';

COMMIT;
