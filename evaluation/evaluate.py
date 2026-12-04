import os
import json
import argparse
import tempfile
import truststore

truststore.inject_into_ssl()

from pathlib import Path
import ssl
import httpx
import pandas as pd
from dotenv import load_dotenv
from openai import AsyncOpenAI

from ragas.llms import llm_factory
from ragas.embeddings.base import embedding_factory
from ragas.metrics.collections import (
    Faithfulness,
    AnswerCorrectness,
    AnswerRelevancy,
    ContextPrecision,
    ContextRecall,
)
import asyncio

from app.rag_pipeline.rag_pipeline import RAGPipeline

load_dotenv()

BASE_DIR = Path(__file__).parent
K = 5

# RAGAS evaluator configuration

client = AsyncOpenAI(timeout=30.0, max_retries=2)
SCORING_TIMEOUT_SECONDS = 180

llm = llm_factory(
    os.getenv("EVAL_LLM_MODEL", "gpt-4o-mini"),
    client=client
)

embeddings = embedding_factory(
    "openai",
    model="text-embedding-3-small",
    client=client
)

faithfulness = Faithfulness(llm=llm)

correctness = AnswerCorrectness(
    llm=llm,
    embeddings=embeddings
)

relevancy = AnswerRelevancy(
    llm=llm,
    embeddings=embeddings
)

context_precision = ContextPrecision(llm=llm)
context_recall = ContextRecall(llm=llm)


# Deterministic retrieval metrics

def retrieval_metrics(retrieved_ids, relevant_ids, k=5):

    retrieved = retrieved_ids[:k]
    relevant = set(relevant_ids)

    if not relevant:
        return {}

    hits = len(set(retrieved) & relevant)

    rr = next(
        (
            1 / rank
            for rank, chunk_id in enumerate(
                retrieved, start=1
            )
            if chunk_id in relevant
        ),
        0.0
    )

    return {
        f"precision@{k}": hits / k,
        "dynamic_context_precision": (
            len(set(retrieved_ids) & relevant) / len(retrieved_ids) if retrieved_ids else 0.0
        ),
        f"recall@{k}": hits / len(relevant),
        f"rr@{k}": rr,
        f"hit@{k}": int(hits > 0)
    }


# RAGAS evaluation

async def ragas_metrics(question, answer, contexts, reference):

    return {
        "faithfulness": (await faithfulness.ascore(
            user_input=question,
            response=answer,
            retrieved_contexts=contexts
        )).value,

        "answer_correctness": (await correctness.ascore(
            user_input=question,
            response=answer,
            reference=reference
        )).value,

        "answer_relevancy": (await relevancy.ascore(
            user_input=question,
            response=answer
        )).value,

        "context_precision": (await context_precision.ascore(
            user_input=question,
            reference=reference,
            retrieved_contexts=contexts
        )).value,

        "context_recall": (await context_recall.ascore(
            user_input=question,
            reference=reference,
            retrieved_contexts=contexts
        )).value
    }


# Main evaluation

def failure_reason(error):
    reason = type(error).__name__
    while error is not None:
        if isinstance(error, ssl.SSLCertVerificationError):
            return "certificate_verification"
        if isinstance(error, (httpx.TimeoutException, httpx.NetworkError)):
            reason = "transient_network"
        error = error.__cause__ or error.__context__
    return reason


def checkpoint(path, rows):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
    try:
        frame = pd.DataFrame(list(rows.values())) if rows else pd.DataFrame(columns=["id"])
        frame.to_csv(temporary, index=False)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


async def score_response(sample, response):
    question = sample["question"]
    reference = sample["reference_answer"]
    answer = response["answer"]
    contexts = response["retrieved_contexts"]
    retrieved_ids = [source["chunk_id"] for source in response["retrieved_sources"]]
    scores = retrieval_metrics(retrieved_ids, sample["relevant_chunk_ids"], K)
    if sample["expected_behavior"] != "answer":
        scores["answer_correctness"] = (await correctness.ascore(
            user_input=question, response=answer, reference=reference
        )).value
    elif contexts:
        scores.update(await ragas_metrics(question, answer, contexts, reference))
    else:
        scores["context_recall"] = 0.0
    return answer, retrieved_ids, scores


async def evaluate_sample(pipeline, sample):
    question = sample["question"]
    row = {
        field: sample[field]
        for field in ("id", "category", "question", "reference_answer",
                      "expected_behavior", "relevant_chunk_ids")
    }
    stage = "pipeline"
    try:
        for attempt in range(3):
            try:
                # Pace requests below the Cohere trial limit.
                await asyncio.sleep(7)
                response = pipeline.invoke(question)
                break
            except Exception as error:
                if attempt == 2 or failure_reason(error) != "transient_network":
                    raise
                await asyncio.sleep(2 ** attempt)

        stage = "scoring"
        async with asyncio.timeout(SCORING_TIMEOUT_SECONDS):
            answer, retrieved_ids, scores = await score_response(sample, response)
        row.update(response["metrics"])
        row.update(scores)
        row.update(answer=answer, retrieved_chunk_ids=retrieved_ids, status="ok", error="")
        print(scores, flush=True)
    except TimeoutError:
        row.update(status="error", error=f"{stage}: operation timed out")
    except Exception as error:
        reason = failure_reason(error)
        status = getattr(error, "status_code", None)
        detail = f" (HTTP {status})" if isinstance(status, int) else ""
        row.update(status="error", error=f"{stage}: {reason}{detail}")
    if row["status"] == "error":
        print(row["error"], flush=True)
    return row


async def run_evaluation(limit=None):
    dataset = json.loads((BASE_DIR / "golden_dataset.json").read_text(encoding="utf-8"))
    output_dir = BASE_DIR / "results"
    output_dir.mkdir(exist_ok=True)
    output = output_dir / (
        "v4_dynamic_context.csv" if limit is None else f"v4_dynamic_context_smoke_{limit}.csv"
    )
    failure_output = output.with_name(f"{output.stem}_failures.csv")
    if limit is not None:
        dataset = dataset[:limit]
    samples = {sample["id"]: sample for sample in dataset}
    results = {}
    failures = {}
    pipeline = None

    try:
        if failure_output.exists():
            failures = {
                row["id"]: row for row in pd.read_csv(failure_output).to_dict("records")
            }
        if output.exists():
            seen = set()
            legacy_errors = False
            for row in pd.read_csv(output).to_dict("records"):
                question_id = row["id"]
                sample = samples.get(question_id)
                if question_id in seen or sample is None or any(
                    row[field] != sample[field]
                    for field in ("question", "reference_answer", "category", "expected_behavior")
                ):
                    raise ValueError(f"Checkpoint does not match dataset at {question_id}")
                seen.add(question_id)
                if row.get("status") == "error":
                    failures.setdefault(question_id, {
                        field: row[field] for field in ("id", "question", "error")
                    })
                    legacy_errors = True
                else:
                    results[question_id] = row
            if legacy_errors:
                checkpoint(failure_output, failures)
                checkpoint(output, results)

        for index, sample in enumerate(dataset, start=1):
            question_id = sample["id"]
            if question_id in results:
                continue
            if pipeline is None:
                pipeline = RAGPipeline()
                if any(row["rerank_relevance_threshold"] != pipeline.relevance_threshold
                       for row in results.values()):
                    raise ValueError("Checkpoint uses a different relevance threshold.")
            print(f"\n[{index}/{len(dataset)}] {sample['question']}", flush=True)
            row = await evaluate_sample(pipeline, sample)
            if row["status"] == "ok":
                results[question_id] = row
                checkpoint(output, results)
            else:
                failures[question_id] = {
                    field: row[field] for field in ("id", "question", "error")
                }
                checkpoint(failure_output, failures)
    finally:
        try:
            if pipeline is not None:
                pipeline.close()
        finally:
            await client.close()

    completed = list(results.values())
    failed_count = len((samples.keys() & failures.keys()) - results.keys())
    print(f"V4 dynamic context: {len(completed)}/{len(dataset)} complete, "
          f"{failed_count} failed")
    df = pd.DataFrame(completed)
    print(df.select_dtypes(include="number").mean().round(4))
    if "total_latency_ms" in df.columns:
        print(df["total_latency_ms"].quantile([0.50, 0.55, 0.90, 0.95, 0.99]).round(2))
    print("Results:", output)
    if failures:
        print("Failure log:", failure_output)
    return len(completed) == len(dataset)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")
    raise SystemExit(0 if asyncio.run(run_evaluation(args.limit)) else 1)

