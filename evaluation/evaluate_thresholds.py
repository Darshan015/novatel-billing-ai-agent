import argparse
import csv
import json
from pathlib import Path
from statistics import mean
from time import sleep

BASE_DIR = Path(__file__).parent
THRESHOLDS = (0.0, 0.15, 0.25, 0.35, 0.45, 0.50, 0.60, 0.80)


def collect(samples, raw, path):
    import truststore

    truststore.inject_into_ssl()

    from app.rag_pipeline.hybrid_retriever import HybridRetriever
    from app.rag_pipeline.reranker import Reranker

    retriever = HybridRetriever(candidate_k=10)
    try:
        reranker = Reranker(top_n=5)
        for sample in samples:
            question_id = sample["id"]
            if question_id in raw:
                continue
            print(f"{question_id} ({len(raw) + 1}/{len(samples)})", flush=True)
            query = sample["question"]
            candidates = retriever.search(query=query, k=10)
            # Pace Cohere calls below the trial limit of ten per minute.
            sleep(7)
            docs = reranker.rerank(query=query, documents=[doc for doc, _ in candidates])
            chunks = []
            for rank, doc in enumerate(docs, start=1):
                chunk_id = doc.metadata["chunk_id"]
                chunks.append({
                    "chunk_id": chunk_id,
                    "rank": rank,
                    "relevance_score": doc.metadata["relevance_score"],
                    "is_relevant": chunk_id in sample["relevant_chunk_ids"],
                    "characters": len(doc.page_content),
                })
            raw[question_id] = {
                "question": query,
                "relevant_chunk_ids": sample["relevant_chunk_ids"],
                "chunks": chunks,
            }
            temporary = path.with_suffix(".tmp")
            temporary.write_text(json.dumps(raw, indent=2, ensure_ascii=False), encoding="utf-8")
            temporary.replace(path)
    finally:
        retriever.close()


def summarize(raw, threshold):
    precision, recall, precision_at_5, hits, counts = [], [], [], [], []
    baseline_chars = retained_chars = 0
    for row in raw.values():
        chunks = row["chunks"]
        retained = [chunk for chunk in chunks if chunk["relevance_score"] >= threshold]
        relevant = {chunk["chunk_id"] for chunk in retained if chunk["is_relevant"]}
        count = len(retained)
        precision.append(len(relevant) / count if count else 0.0)
        recall.append(len(relevant) / len(set(row["relevant_chunk_ids"])))
        precision_at_5.append(len(relevant) / 5)
        hits.append(bool(relevant))
        counts.append(count)
        baseline_chars += sum(chunk["characters"] for chunk in chunks)
        retained_chars += sum(chunk["characters"] for chunk in retained)

    return {
        "threshold": threshold,
        "questions": len(raw),
        "precision": mean(precision),
        "recall": mean(recall),
        "precision_at_5": mean(precision_at_5),
        "hit_rate": mean(hits),
        "average_retained_chunks": mean(counts),
        "context_character_reduction": 1 - retained_chars / baseline_chars if baseline_chars else 0.0,
        "zero_retained_questions": counts.count(0),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--offline", action="store_true", help="Require a complete raw checkpoint")
    args = parser.parse_args()
    dataset = json.loads((BASE_DIR / "golden_dataset.json").read_text(encoding="utf-8"))
    samples = [sample for sample in dataset if sample["expected_behavior"] == "answer"]
    by_id = {sample["id"]: sample for sample in samples}
    if len(by_id) != len(samples) or not samples or any(not s["relevant_chunk_ids"] for s in samples):
        raise ValueError("Answerable questions need unique IDs and relevance labels.")

    output_dir = BASE_DIR / "results"
    output_dir.mkdir(exist_ok=True)
    raw_path = output_dir / "v4_reranking_raw.json"
    raw = json.loads(raw_path.read_text(encoding="utf-8")) if raw_path.exists() else {}
    for question_id, row in raw.items():
        if question_id not in by_id or any(
            row[key] != by_id[question_id][key] for key in ("question", "relevant_chunk_ids")
        ):
            raise ValueError(f"Raw checkpoint does not match the dataset at {question_id}.")
    if len(raw) < len(samples):
        if args.offline:
            parser.error(f"Raw checkpoint incomplete ({len(raw)}/{len(samples)} questions)")
        collect(samples, raw, raw_path)

    rows = [summarize(raw, threshold) for threshold in THRESHOLDS]
    output = output_dir / "v4_threshold_analysis.csv"
    with output.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print("Macro precision includes zero-retained questions as precision 0.")
    print(f"Analyzed {len(raw)} questions. Results: {output}")


if __name__ == "__main__":
    main()
