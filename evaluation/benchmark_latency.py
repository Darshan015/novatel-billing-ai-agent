import json
from pathlib import Path
from time import sleep

import truststore

truststore.inject_into_ssl()

import pandas as pd

from app.rag_pipeline.rag_pipeline import RAGPipeline


WARMUP_ID = "Q003"
SAMPLE_IDS = (
    "Q001", "Q005", "Q009", "Q016", "Q022",
    "Q027", "Q032", "Q037", "Q042", "Q050",
)
STAGES = {
    "query_embedding_latency_ms": "Query embedding",
    "vector_search_latency_ms": "Vector search",
    "keyword_search_latency_ms": "Keyword retrieval",
    "rrf_latency_ms": "RRF",
    "hybrid_retrieval_latency_ms": "Hybrid retrieval",
    "reranking_latency_ms": "Reranking",
    "generation_latency_ms": "Generation",
    "total_latency_ms": "Total execution",
}


def main():
    base_dir = Path(__file__).parent
    dataset = json.loads((base_dir / "golden_dataset.json").read_text(encoding="utf-8"))
    by_id = {sample["id"]: sample for sample in dataset}
    warmup = by_id[WARMUP_ID]
    samples = [by_id[question_id] for question_id in SAMPLE_IDS]
    rows = []

    pipeline = RAGPipeline()
    try:
        print(f"Warm-up {WARMUP_ID} (excluded)", flush=True)
        pipeline.invoke(warmup["question"])
        for index, sample in enumerate(samples, start=1):
            # Pace calls below Cohere's 10 requests per minute trial limit.
            sleep(7)
            print(f"[{index}/{len(samples)}] {sample['id']} {sample['question']}", flush=True)
            metrics = pipeline.invoke(sample["question"])["metrics"]
            rows.append({
                "id": sample["id"],
                "category": sample["category"],
                "question": sample["question"],
                **{key: metrics[key] for key in STAGES},
            })
    finally:
        pipeline.close()

    frame = pd.DataFrame(rows)
    output = base_dir / "results" / "v3_latency_breakdown.csv"
    output.parent.mkdir(exist_ok=True)
    frame.to_csv(output, index=False)

    timings = frame[list(STAGES)]
    summary = pd.DataFrame({
        "Mean": timings.mean(),
        "P50": timings.quantile(0.50),
        "P90": timings.quantile(0.90),
        "P95": timings.quantile(0.95),
    }).rename(index=STAGES)
    print(f"\nLatency summary (ms, n={len(frame)})")
    print(summary.to_string(float_format=lambda value: f"{value:.2f}"))
    print(f"\nPer-query timings saved to {output}")


if __name__ == "__main__":
    main()
