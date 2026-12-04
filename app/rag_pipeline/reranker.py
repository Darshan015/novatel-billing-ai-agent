
import os
import time

from dotenv import load_dotenv
from langchain_cohere import CohereRerank
from langchain_core.documents import Document
from langsmith import traceable

load_dotenv()


class Reranker:

    def __init__(self, top_n: int = 5):

        self.reranker = CohereRerank(
            model=os.getenv(
                "COHERE_RERANK_MODEL",
                "rerank-v5.0-fast"
            ),
            top_n=top_n
        )

    @traceable(name="cohere_reranking")
    def rerank(
        self,
        query: str,
        documents: list[Document]
    ) -> list[Document]:

        if not documents:
            return []

        start_time = time.perf_counter()

        reranked_docs = self.reranker.compress_documents(
            documents=documents,
            query=query
        )

        elapsed = (time.perf_counter() - start_time) * 1000

        print(f"Reranking candidates: {len(documents)}")
        print(f"Reranked documents: {len(reranked_docs)}")
        print(f"Reranking latency: {elapsed:.2f} ms")

        return list(reranked_docs)
