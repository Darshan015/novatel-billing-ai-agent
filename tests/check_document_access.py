"""Standalone A3.5 checks. The optional PostgreSQL mode requires reviewed fixtures."""

import os
from concurrent.futures import ThreadPoolExecutor
from statistics import median
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import UUID, uuid4

from sqlalchemy import text

from app.authorization import AuthorizationDenied, verified_transaction
from app.database import create_billing_engine
from app.rag_pipeline import rag_pipeline as rag
from app.rag_pipeline.authorized_retriever import AuthorizedRetriever, _DENSE, _KEYWORD
from app.rag_pipeline.hybrid_retriever import HybridRetriever


def offline():
    subject = uuid4()
    rendezvous = Barrier(2, timeout=5)
    faq = rag.Document(page_content="Synthetic FAQ", metadata={"source": "faq", "chunk_id": "faq"})
    pipeline = rag.AuthenticatedRAGPipeline.__new__(rag.AuthenticatedRAGPipeline)
    retriever = AuthorizedRetriever.__new__(AuthorizedRetriever)
    retriever.embeddings = SimpleNamespace(embed_query=lambda _: [1])
    retriever.close = lambda: None
    retriever.engine = object()
    connections = []

    def transaction(engine, bound):
        assert engine is retriever.engine and bound == subject
        connection = Mock()
        connection.scalar.return_value = role
        connections.append(connection)
        from contextlib import nullcontext

        return nullcontext(connection)

    def search(connection, statement, params):
        assert connection in connections
        assert statement in (_DENSE, _KEYWORD)
        assert "JOIN billing.knowledge_documents" in statement.text.split("ORDER BY")[0]
        assert params["k"] == 10
        rendezvous.wait()
        return [] if empty else [(faq, 1.0)]

    retriever._search = search
    pipeline.hybrid_retriever = HybridRetriever(authorized_retriever=retriever)
    pipeline.relevance_threshold = 0.25
    ranked = rag.Document(page_content=faq.page_content, metadata={**faq.metadata, "relevance_score": 0.9})
    pipeline.reranker = SimpleNamespace(rerank=Mock(return_value=[ranked]))
    pipeline.chain = SimpleNamespace(invoke=Mock(return_value=SimpleNamespace(content="[S1]", usage_metadata={})))
    try:
        with patch.object(rag, "verify_token", return_value=subject), patch(
            "app.rag_pipeline.authorized_retriever.verified_transaction", side_effect=transaction
        ):
            empty = False
            role = "customer"
            assert pipeline.invoke("query", token="fixture")["retrieved_contexts"] == ["Synthetic FAQ"]
            assert len(connections) == 2 and connections[0] is not connections[1]
            assert [doc.page_content for doc in pipeline.reranker.rerank.call_args.kwargs["documents"]] == ["Synthetic FAQ"]
            assert "Synthetic FAQ" in pipeline.chain.invoke.call_args.args[0]["context"]
            empty = True
            assert pipeline.invoke("query", token="fixture")["retrieved_contexts"] == []
            pipeline.reranker.rerank.assert_called_once()
            pipeline.chain.invoke.assert_called_once()
            assert retriever.keyword(subject, " \t", 10) == []
            role = None
            with patch.object(retriever.embeddings, "embed_query") as embed:
                try:
                    retriever.dense(subject, "query", 10)
                except AuthorizationDenied:
                    pass
                else:
                    raise AssertionError("Missing or inactive identity reached embeddings")
                embed.assert_not_called()
    finally:
        pipeline.close()
    print("PASS: mocked authorized candidates through both branches, RRF, reranking, generation and abstention")


def postgres():
    retriever = AuthorizedRetriever.__new__(AuthorizedRetriever)
    retriever.engine = create_billing_engine()
    retriever._owns_engine = True
    retriever.embeddings = SimpleNamespace(embed_query=lambda _: [1] + [0] * 1535)
    hybrid = HybridRetriever(authorized_retriever=retriever)
    query = "Novatelaclfixture"
    faq, internal = "acl-test-faq", "acl-test-internal"
    fixtures = {faq, internal, "acl-test-unregistered"}

    def ids(results):
        return {doc.metadata["chunk_id"] for doc, _ in results}

    try:
        customer = UUID(os.environ["BILLING_TEST_ASHA_SUBJECT"])
        employee = UUID(os.environ["BILLING_TEST_SUPPORT_SUBJECT"])
        inactive = os.getenv("BILLING_TEST_INACTIVE_SUBJECT")
        with retriever.engine.connect() as conn:
            assert conn.scalar(text("""
                SELECT count(*) FROM pg_catalog.pg_class
                WHERE oid IN ('public.langchain_pg_collection'::regclass,
                              'public.langchain_pg_embedding'::regclass)
                  AND relrowsecurity
            """)) == 2
            assert not conn.scalar(text("""
                SELECT EXISTS (
                    SELECT 1 FROM pg_catalog.pg_roles AS r CROSS JOIN pg_catalog.pg_class AS c
                    WHERE r.rolname IN ('anon', 'authenticated')
                      AND c.oid IN ('public.langchain_pg_embedding'::regclass,
                                    'public.langchain_pg_collection'::regclass)
                      AND has_any_column_privilege(r.oid, c.oid, 'SELECT')
                )
            """))
            assert not conn.scalar(text("""
                SELECT EXISTS (
                    SELECT 1 FROM pg_catalog.pg_class AS c
                    WHERE c.oid IN ('public.langchain_pg_embedding'::regclass,
                                    'billing.knowledge_documents'::regclass)
                      AND (
                          has_any_column_privilege(current_user, c.oid, 'INSERT,UPDATE,REFERENCES')
                          OR has_table_privilege(current_user, c.oid, 'DELETE,TRUNCATE,TRIGGER')
                      )
                )
            """))
        with verified_transaction(retriever.engine, employee) as conn:
            registered = conn.scalar(text("""
                SELECT count(e.id) FROM public.langchain_pg_embedding AS e
                JOIN billing.knowledge_documents AS d ON d.source_key = e.billing_source_key
                WHERE d.audience = 'INTERNAL_SOP' AND e.id <> 'acl-test-internal'
            """))
            print(f"Registered internal corpus chunks visible to employee: {registered}")
            assert registered == 78, "Expected 78 registered internal chunks if the corpus is unchanged"
            visible_fixtures = set(conn.scalars(text("""
                SELECT id FROM public.langchain_pg_embedding
                WHERE id IN ('acl-test-faq', 'acl-test-internal')
            """)))
            if visible_fixtures != {faq, internal}:
                raise SystemExit(
                    "Live document ACL check blocked: the employee cannot see both approved synthetic fixtures. "
                    "Verify deployment of database/document_access_test_fixtures.sql."
                )
        cases = [(customer, {faq}), (employee, {faq, internal}), (uuid4(), set())]
        if inactive:
            cases.append((UUID(inactive), set()))
        else:
            print("SKIP: inactive identity case requires BILLING_TEST_INACTIVE_SUBJECT")
        for subject, expected in cases:
            if expected:
                dense, _ = retriever.dense(subject, query, 10)
            else:
                with patch.object(retriever.embeddings, "embed_query") as embed:
                    try:
                        retriever.dense(subject, query, 10)
                    except AuthorizationDenied:
                        dense = []
                    else:
                        raise AssertionError("Missing or inactive identity reached embeddings")
                    embed.assert_not_called()
            keyword = retriever.keyword(subject, query, 10)
            assert retriever.keyword(subject, "", 10) == []
            assert retriever.keyword(subject, "the", 10) == []
            assert ids(dense) & fixtures == ids(keyword) & fixtures == expected
            if not expected:
                assert not dense and not keyword
            with verified_transaction(retriever.engine, subject) as conn:
                assert set(conn.scalars(text(
                    "SELECT id FROM public.langchain_pg_embedding WHERE id LIKE 'acl-test-%'"
                ))) == expected
        with retriever.engine.connect() as conn:
            assert conn.scalar(text("SELECT count(id) FROM public.langchain_pg_embedding")) == 0
        timings, exposed = [], 0
        with ThreadPoolExecutor(max_workers=2) as executor:
            for _ in range(10):
                customer_job = executor.submit(hybrid.search_authorized, customer, query)
                employee_job = executor.submit(hybrid.search_authorized, employee, query)
                results, sample = customer_job.result()
                exposed += len(ids(results) - {faq})
                assert internal in ids(employee_job.result()[0])
                timings.append(sample)
        print(f"Unauthorized customer candidates (10 paired requests): {exposed}")
        assert exposed == 0
        for field in ("vector_search_latency_ms", "keyword_search_latency_ms", "hybrid_retrieval_latency_ms"):
            print(f"{field} median (n=10): {median(t[field] for t in timings):.2f} ms")
        print("PASS: live ACL, direct runtime reads, and concurrent isolation")
    finally:
        hybrid.close()


if __name__ == "__main__":
    offline()
    if os.getenv("RUN_DOCUMENT_ACL_TEST") == "1":
        from sqlalchemy.exc import SQLAlchemyError

        try:
            postgres()
        except (SQLAlchemyError, KeyError, ValueError, AssertionError) as exc:
            raise SystemExit(f"Live document ACL check failed ({type(exc).__name__})") from None
    else:
        print("SKIP: live ACL check requires manual migration and fixture deployment")
