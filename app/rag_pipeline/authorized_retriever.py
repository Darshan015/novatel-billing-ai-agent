"""ACL-filtered retrieval through the restricted billing runtime connection."""

import time
from uuid import UUID

from langchain_core.documents import Document
from langchain_openai import OpenAIEmbeddings
from sqlalchemy import text

from app.authorization import AuthorizationDenied, KNOWLEDGE_READ, ROLE_PERMISSIONS, verified_transaction
from app.database import create_billing_engine


_VISIBLE_CHUNKS = """
    FROM public.langchain_pg_embedding AS e
    JOIN public.langchain_pg_collection AS c ON c.uuid = e.collection_id
    JOIN billing.knowledge_documents AS d ON d.source_key = e.billing_source_key
"""

_DENSE = text(f"""
    SELECT e.id, e.document, e.cmetadata, d.source_key,
           e.embedding OPERATOR(extensions.<=>) CAST(:embedding AS extensions.vector) AS score
    {_VISIBLE_CHUNKS}
    WHERE c.name = 'billing_knowledge_base' AND e.embedding IS NOT NULL
    ORDER BY score, e.id
    LIMIT :k
""")

_KEYWORD = text(f"""
    WITH search_query AS (
        SELECT to_tsquery(
            'simple', NULLIF(array_to_string(tsvector_to_array(to_tsvector('english', :query)), ' | '), '')
        ) AS ts_query
    )
    SELECT e.id, e.document, e.cmetadata, d.source_key,
           ts_rank_cd(e.search_vector, q.ts_query) AS score
    {_VISIBLE_CHUNKS}
    CROSS JOIN search_query AS q
    WHERE c.name = 'billing_knowledge_base' AND e.search_vector @@ q.ts_query
    ORDER BY score DESC, e.id
    LIMIT :k
""")


class AuthorizedRetriever:
    def __init__(self, engine=None):
        self.embeddings = OpenAIEmbeddings(model="text-embedding-3-small", dimensions=1536)
        self._owns_engine = engine is None
        self.engine = create_billing_engine() if engine is None else engine

    def _search(self, connection, statement, params):
        rows = connection.execute(statement, params).all()
        return [
            (
                Document(
                    page_content=row.document,
                    metadata={"source": row.source_key, "page": (row.cmetadata or {}).get("page"), "chunk_id": row.id},
                ),
                float(row.score),
            )
            for row in rows
        ]

    def dense(self, subject: UUID, query: str, k: int):
        with verified_transaction(self.engine, subject) as connection:
            lookup_started = time.perf_counter()
            role = connection.scalar(text("SELECT role FROM billing.identities WHERE active"))
            if KNOWLEDGE_READ not in ROLE_PERMISSIONS.get(role, ()):
                raise AuthorizationDenied
            started = time.perf_counter()
            embedding = self.embeddings.embed_query(query)
            embedded = time.perf_counter()
            results = self._search(connection, _DENSE, {"embedding": str(embedding), "k": k})
        return results, {
            "identity_validation_latency_ms": round((started - lookup_started) * 1000, 2),
            "query_embedding_latency_ms": round((embedded - started) * 1000, 2),
            "vector_search_latency_ms": round((time.perf_counter() - embedded) * 1000, 2),
        }

    def keyword(self, subject: UUID, query: str, k: int):
        if not query.strip():
            return []
        with verified_transaction(self.engine, subject) as connection:
            return self._search(connection, _KEYWORD, {"query": query, "k": k})

    def close(self):
        if self._owns_engine:
            self.engine.dispose()
