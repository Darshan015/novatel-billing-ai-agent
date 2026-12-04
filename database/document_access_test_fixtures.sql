-- Optional synthetic fixtures for a reviewed test deployment only.
BEGIN;

INSERT INTO billing.knowledge_documents (source_key, audience)
VALUES ('acl-test-customer-faq', 'CUSTOMER_FAQ')
ON CONFLICT (source_key) DO NOTHING;

INSERT INTO public.langchain_pg_embedding
    (id, collection_id, embedding, document, cmetadata, billing_source_key)
SELECT fixture.id, c.uuid,
       CAST('[1,' || repeat('0,', 1534) || '0]' AS extensions.vector),
       fixture.document, '{}'::jsonb, fixture.source_key
FROM public.langchain_pg_collection AS c
CROSS JOIN (VALUES
    ('acl-test-faq', 'Novatelaclfixture synthetic customer FAQ.', 'acl-test-customer-faq'),
    ('acl-test-internal', 'Novatelaclfixture synthetic internal SOP.', 'Refund_and_Adjustment_Policy.pdf'),
    ('acl-test-unregistered', 'Novatelaclfixture synthetic unregistered chunk.', NULL)
) AS fixture(id, document, source_key)
WHERE c.name = 'billing_knowledge_base'
ON CONFLICT (id) DO NOTHING;

COMMIT;
