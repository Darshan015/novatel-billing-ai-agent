import os
import time

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from langchain_core.documents import Document
from langsmith import traceable

load_dotenv()


class KeywordRetriever:

    def __init__(self):

        self.engine = create_engine(
            os.environ["SUPABASE_DATABASE_URL"],
            pool_pre_ping=True
        )

    @traceable(name="keyword_retrieval")
    def search(self, query: str, k: int = 5):

        start_time = time.perf_counter()

        sql = text("""
            WITH search_query AS (
                SELECT to_tsquery(
                    'simple',
                    array_to_string(
                        tsvector_to_array(
                            to_tsvector('english', :query)
                        ),
                        ' | '
                    )
                ) AS ts_query
            )

            SELECT
                e.document,
                e.cmetadata,
                ts_rank_cd(
                    e.search_vector,
                    q.ts_query
                ) AS score

            FROM public.langchain_pg_embedding e

            JOIN public.langchain_pg_collection c
                ON e.collection_id = c.uuid

            CROSS JOIN search_query q

            WHERE c.name = :collection
            AND e.search_vector @@ q.ts_query

            ORDER BY score DESC, e.id

            LIMIT :k
        """)

        with self.engine.connect() as conn:

            rows = conn.execute(
                sql,
                {
                    "query": query,
                    "collection": "billing_knowledge_base",
                    "k": k
                }
            ).fetchall()

        results = [
            (
                Document(
                    page_content=row.document,
                    metadata=row.cmetadata or {}
                ),
                float(row.score)
            )
            for row in rows
        ]

        elapsed = (time.perf_counter() - start_time) * 1000

        print(f"Keyword retrieval latency: {elapsed:.2f} ms")

        return results

    def close(self):
        self.engine.dispose()