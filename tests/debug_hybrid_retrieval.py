
from app.rag_pipeline.hybrid_retriever import HybridRetriever


retriever = HybridRetriever(
    dense_weight=0.5,
    keyword_weight=0.5,
    rrf_constant=60,
    candidate_k=10
)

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

        results = retriever.search(query, k=10)

        print(f"Total fused results: {len(results)}")

        for rank, (doc, score) in enumerate(results, start=1):

            print(f"\nRank: {rank}")
            print(f"RRF score: {score:.6f}")
            print(f"Content: {doc.page_content}")
            print(f"Source: {doc.metadata.get('source')}")
            print(f"Page: {doc.metadata.get('page')}")
            print(f"Chunk ID: {doc.metadata.get('chunk_id')}")

finally:
    retriever.close()
