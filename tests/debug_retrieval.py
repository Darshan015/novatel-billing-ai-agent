from app.rag_pipeline.vector_store import VectorStore

vector_store = VectorStore()

results = vector_store.similarity_search(
    query="What is the response SLA for a P1 incident?",
    k=5
)

for doc, score in results:
    print(f"Distance: {score}")
    print(doc.page_content)  # Print the first 200 characters of the content

print("Retrieval completed successfully")