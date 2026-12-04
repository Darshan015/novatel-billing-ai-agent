
import os
import json

from pathlib import Path
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

load_dotenv()


def export_chunks():

    engine = create_engine(
        os.environ["SUPABASE_DATABASE_URL"],
        pool_pre_ping=True
    )

    sql = text("""
        SELECT
            e.id,
            e.document,
            e.cmetadata
        FROM public.langchain_pg_embedding e
        JOIN public.langchain_pg_collection c
            ON e.collection_id = c.uuid
        WHERE c.name = :collection
        ORDER BY
            e.cmetadata->>'source',
            (e.cmetadata->>'page')::int,
            (e.cmetadata->>'chunk_index')::int,
            e.id
    """)

    try:

        with engine.connect() as conn:

            rows = conn.execute(
                sql,
                {"collection": "billing_knowledge_base"}
            ).mappings().all()

        chunks = []

        for row in rows:

            metadata = row["cmetadata"] or {}

            chunks.append({
                "chunk_id": metadata.get(
                    "chunk_id", str(row["id"])
                ),
                "source": Path(
                    metadata.get("source") or "unknown"
                ).name,
                "page": metadata.get("page"),
                "chunk_index": metadata.get("chunk_index"),
                "content": row["document"]
            })

        output_path = (
            Path(__file__).parent / "corpus_chunks.json"
        )

        with open(output_path, "w", encoding="utf-8") as file:

            json.dump(
                chunks,
                file,
                indent=4,
                ensure_ascii=False
            )

        print(f"Total chunks exported: {len(chunks)}")
        print(f"Output file: {output_path}")

    finally:

        engine.dispose()


if __name__ == "__main__":
    export_chunks()
