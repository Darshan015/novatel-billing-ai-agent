
import json

from app.rag_pipeline.rag_pipeline import RAGPipeline


pipeline = RAGPipeline()

queries = [
    "How long does it take to process a refund?",

    "What documents are required to open a new customer account?",

    "What is the data allowance for the POST599 plan?",

    "What is the response SLA for a P1 incident?",

    "What is the capital of France?",

    "What is my current outstanding balance?",

    "Does NovaTel offer a POST999 plan?"
]

try:

    for query in queries:

        print("\n" + "=" * 70)
        print(f"QUERY: {query}")

        result = pipeline.invoke(query)

        print("\nANSWER:")
        print(result["answer"])

        print("\nCITED SOURCES:")
        print(
            json.dumps(
                result["sources"],
                indent=4
            )
        )

        print("\nMETRICS:")
        print(
            json.dumps(
                result["metrics"],
                indent=4
            )
        )

finally:

    pipeline.close()
