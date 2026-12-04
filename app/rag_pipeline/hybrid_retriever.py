
import time
from collections import defaultdict
from contextvars import copy_context
from functools import partial

from langsmith import traceable
from concurrent.futures import ThreadPoolExecutor


class HybridRetriever:

    def __init__(
        self,
        dense_weight: float = 0.5,
        keyword_weight: float = 0.5,
        rrf_constant: int = 60,
        candidate_k: int = 10,
        authorized_retriever=None,
    ):
        self.authorized_retriever = authorized_retriever
        if authorized_retriever is None:
            from app.rag_pipeline.vector_store import VectorStore
            from app.rag_pipeline.keyword_retriever import KeywordRetriever

            self.vector_store = VectorStore()
            self.keyword_retriever = KeywordRetriever()

        self.dense_weight = dense_weight
        self.keyword_weight = keyword_weight
        self.rrf_constant = rrf_constant
        self.candidate_k = candidate_k
        self.executor = ThreadPoolExecutor(max_workers=2)

    def reciprocal_rank_fusion(
        self,
        dense_results,
        keyword_results,
        k: int = 5
    ):
        scores = defaultdict(float)
        documents = {}

        retrievers = [
            (dense_results, self.dense_weight),
            (keyword_results, self.keyword_weight)
        ]

        for results, weight in retrievers:

            seen = set()

            for rank, (doc, _) in enumerate(results, start=1):

                chunk_id = doc.metadata["chunk_id"]

                if chunk_id in seen:
                    continue

                seen.add(chunk_id)

                scores[chunk_id] += (
                    weight / (self.rrf_constant + rank)
                )

                documents[chunk_id] = doc

        ranked_ids = sorted(
            scores,
            key=lambda chunk_id: (-scores[chunk_id], chunk_id)
        )

        return [
            (documents[chunk_id], scores[chunk_id])
            for chunk_id in ranked_ids[:k]
        ]

    def search(self, query: str, k: int = 10):
        results, _ = self.search_with_timings(query, k)
        return results

    @traceable(name="hybrid_retrieval")
    def search_with_timings(self, query: str, k: int = 10):
        return self._search(
            query, k, self.vector_store.similarity_search_with_timings, self.keyword_retriever.search
        )

    def search_authorized(self, subject, query: str, k: int = 10):
        return self._search(
            query, k,
            partial(self.authorized_retriever.dense, subject),
            partial(self.authorized_retriever.keyword, subject),
        )

    def _search(self, query, k, search_dense, search_keyword):
        def search_keywords():
            start = time.perf_counter()
            results = search_keyword(query=query, k=self.candidate_k)
            return results, (time.perf_counter() - start) * 1000

        start_time = time.perf_counter()

        # Submit dense retrieval
        dense_future = self.executor.submit(
            copy_context().run,
            search_dense,
            query=query,
            k=self.candidate_k
        )

        # Submit keyword retrieval
        keyword_future = self.executor.submit(
            copy_context().run,
            search_keywords,
        )

        # Wait for both retrieval operations
        dense_results, timings = dense_future.result()
        keyword_results, keyword_latency = keyword_future.result()

        # Perform Reciprocal Rank Fusion
        rrf_start = time.perf_counter()
        results = self.reciprocal_rank_fusion(
            dense_results,
            keyword_results,
            k=k
        )

        finished = time.perf_counter()
        latency = (finished - start_time) * 1000

        print(f"Dense candidates: {len(dense_results)}")
        print(f"Keyword candidates: {len(keyword_results)}")
        print(f"Hybrid retrieval latency: {latency:.2f} ms")

        return results, {
            **timings,
            "keyword_search_latency_ms": round(keyword_latency, 2),
            "rrf_latency_ms": round((finished - rrf_start) * 1000, 2),
            "hybrid_retrieval_latency_ms": round(latency, 2),
        }

    def close(self):

        self.executor.shutdown(wait=True)
        if self.authorized_retriever is None:
            self.keyword_retriever.close()
        else:
            self.authorized_retriever.close()
