from app.rag_pipeline.vector_store import VectorStore


def test_dense_retrieval():

    vector_store = VectorStore()

    query = "How long does it take to process a refund?"

    results = vector_store.similarity_search(query, k=5)

    assert len(results) == 5

    for rank, (doc, score) in enumerate(results, 1):

        print(f"\nRank: {rank}")
        print(f"Cosine distance: {score:.4f}")
        print(f"Content: {doc.page_content}")
        print(f"Source: {doc.metadata.get('source')}")
        print(f"Page: {doc.metadata.get('page')}")