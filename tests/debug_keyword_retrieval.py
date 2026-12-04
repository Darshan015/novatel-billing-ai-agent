from app.rag_pipeline.keyword_retriever import KeywordRetriever

retriever = KeywordRetriever()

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

        results = retriever.search(query, k=5)

        print(f"Total results: {len(results)}")

        for rank, (doc, score) in enumerate(results, 1):

            print(f"\nRank: {rank}")
            print(f"Keyword score: {score:.4f}")
            print(f"Content: {doc.page_content}")

finally:
    retriever.close()