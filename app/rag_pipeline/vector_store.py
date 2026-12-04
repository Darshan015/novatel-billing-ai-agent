import os
import time

from dotenv import load_dotenv
from langchain_openai import OpenAIEmbeddings
from langchain_postgres import PGVector
from langsmith import traceable

load_dotenv()


class VectorStore:

    def __init__(self):

        self.embeddings = OpenAIEmbeddings(
            model="text-embedding-3-small",
            dimensions=1536
        )

        self.vector_store = PGVector(
            embeddings=self.embeddings,
            connection=os.environ["SUPABASE_DATABASE_URL"],
            collection_name="billing_knowledge_base",
            embedding_length=1536,
            use_jsonb=True
        )

    def store_embeddings(self, chunks, vectors):

        return self.vector_store.add_embeddings(
            texts=[chunk.page_content for chunk in chunks],
            embeddings=vectors,
            metadatas=[chunk.metadata for chunk in chunks],
            ids=[chunk.metadata["chunk_id"] for chunk in chunks]
        )
    
    def similarity_search(self, query: str, k: int = 5):
        results, _ = self.similarity_search_with_timings(query, k)
        return results

    @traceable(name="dense_similarity_search")
    def similarity_search_with_timings(self, query: str, k: int = 5):
        start = time.perf_counter()
        embedding = self.embeddings.embed_query(query)
        embedded = time.perf_counter()
        results = self.vector_store.similarity_search_with_score_by_vector(
            embedding=embedding, k=k
        )
        searched = time.perf_counter()
        return results, {
            "query_embedding_latency_ms": round((embedded - start) * 1000, 2),
            "vector_search_latency_ms": round((searched - embedded) * 1000, 2),
        }
