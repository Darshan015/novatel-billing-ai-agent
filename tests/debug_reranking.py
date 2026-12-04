
import time

from langchain_core.documents import Document

from app.rag_pipeline.hybrid_retriever import HybridRetriever
from app.rag_pipeline.reranker import Reranker


hybrid_retriever = HybridRetriever(
    dense_weight=0.5,
    keyword_weight=0.5,
    rrf_constant=60,
    candidate_k=10
)

reranker = Reranker(top_n=5)

queries = [
    "How long does it take to process a refund?",
    "What documents are required to open a new customer account?",
    "What is the data allowance for the POST599 plan?",
    "What is the response SLA for a P1 incident?"
]

try:

    for query in queries:

        print("\n" + "=" * 70)
        print(f"Query: {query}")

        start_time = time.perf_counter()

        # Step 1: Hybrid retrieval
        hybrid_results = hybrid_retriever.search(
            query=query,
            k=10
        )

        # Step 2: Extract documents and preserve RRF scores
        documents = [
            Document(
                page_content=doc.page_content,
                metadata={
                    **doc.metadata,
                    "rrf_score": score,
                    "rrf_rank": rank
                }
            )
            for rank, (doc, score) in enumerate(
                hybrid_results, start=1
            )
        ]

        # Step 3: Cohere reranking
        reranked_docs = reranker.rerank(
            query=query,
            documents=documents
        )

        elapsed = (
            time.perf_counter() - start_time
        ) * 1000

        print(f"\nTotal retrieval pipeline latency: {elapsed:.2f} ms")
        print(f"Final documents: {len(reranked_docs)}")

        for rank, doc in enumerate(
            reranked_docs, start=1
        ):

            print(f"\nReranked position: {rank}")

            print(f"Previous RRF rank: "
                  f"{doc.metadata.get('rrf_rank')}")

            print(f"RRF score: "
                  f"{doc.metadata['rrf_score']:.6f}")

            print(f"Relevance score: "
                  f"{doc.metadata['relevance_score']:.6f}")

            print(f"Content: {doc.page_content}")

            print(f"Source: "
                  f"{doc.metadata.get('source')}")

            print(f"Page: "
                  f"{doc.metadata.get('page')}")

            print(f"Chunk ID: "
                  f"{doc.metadata.get('chunk_id')}")

finally:

    hybrid_retriever.close()
