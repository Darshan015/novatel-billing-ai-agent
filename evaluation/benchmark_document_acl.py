"""Opt-in benchmark. Reuses the existing V3 query sample without modifying it."""

import csv
import os
from pathlib import Path
from statistics import mean, quantiles
from time import sleep
from traceback import extract_tb

from dotenv import dotenv_values


STAGES = (
    "identity_validation_latency_ms",
    "query_embedding_latency_ms",
    "vector_search_latency_ms",
    "keyword_search_latency_ms",
    "hybrid_retrieval_latency_ms",
    "total_latency_ms",
)

WARMUP_STAGES = (
    "jwt_verification_latency_ms",
    *STAGES[:4],
    "rrf_latency_ms",
    "reranking_latency_ms",
    "context_filter_latency_ms",
    "generation_latency_ms",
)


def report_failure(label, stage, exc):
    # Provider exceptions can contain headers, SQL parameters or request bodies.
    # Match only known signatures and print fixed messages rather than raw text.
    if "Tracing using LangChainTracerV1 is no longer supported" in str(exc):
        message = "Legacy LangChain v1 tracing is unsupported. Remove LANGCHAIN_TRACING and LANGCHAIN_HANDLER."
    elif stage == "benchmark result validation":
        message = "The response is missing required numeric timings."
    else:
        message = "Exception details withheld because they may contain request data."
    print(f"{label} failed at {stage} ({type(exc).__name__}): {message}", flush=True)
    for frame in extract_tb(exc.__traceback__)[-8:]:
        print(f"  {Path(frame.filename).name}:{frame.lineno} in {frame.name}", flush=True)


def benchmark_metrics(response):
    from math import isfinite

    metrics = response["metrics"]
    timings = {key: metrics[key] for key in STAGES}
    if any(type(value) not in (float, int) or not isfinite(value) or value < 0 for value in timings.values()):
        raise ValueError("Invalid benchmark timing")
    return timings


def summarize(values):
    if len(values) == 1:
        return [values[0]] * 4
    percentiles = quantiles(values, n=100, method="inclusive")
    return mean(values), percentiles[49], percentiles[89], percentiles[94]


def main():
    config = dotenv_values(Path(__file__).resolve().parents[1] / ".env")
    if os.getenv("RUN_DOCUMENT_ACL_BENCHMARK", config.get("RUN_DOCUMENT_ACL_BENCHMARK")) != "1":
        raise SystemExit("Benchmark is disabled until reviewed A3.5 deployment.")
    token = os.getenv("BILLING_BENCHMARK_ACCESS_TOKEN")
    if not token:
        raise SystemExit("Set a synthetic employee access token in the process environment.")

    import json

    import truststore

    truststore.inject_into_ssl()

    from sqlalchemy import text

    from app.auth import verify_token
    from app.authorization import ROLE_PERMISSIONS, verified_transaction
    from app.rag_pipeline.rag_pipeline import AuthenticatedRAGPipeline

    base = Path(__file__).resolve().parent
    with (base / "results/v3_latency_breakdown.csv").open(encoding="utf-8", newline="") as file:
        v3 = list(csv.DictReader(file))
    if len(v3) != 10 or len({row["id"] for row in v3}) != 10:
        raise SystemExit("Expected the existing ten-query V3 sample.")
    golden = {row["id"]: row["question"] for row in json.loads(
        (base / "golden_dataset.json").read_text(encoding="utf-8")
    )}
    if any(golden[row["id"]] != row["question"] for row in v3):
        raise SystemExit("The V3 sample no longer matches the golden dataset.")

    pipeline = None
    samples = []
    failures = 0
    warmup = {"stage": "pipeline setup"}
    try:
        pipeline = AuthenticatedRAGPipeline()
        warmup["stage"] = "employee verification"
        subject = verify_token(token)
        warmup["stage"] = "employee identity lookup"
        with verified_transaction(pipeline.hybrid_retriever.authorized_retriever.engine, subject) as connection:
            role = connection.scalar(text("SELECT role FROM billing.identities WHERE active"))
            if "internal_sop:read" not in ROLE_PERMISSIONS.get(role, ()):
                raise SystemExit("Benchmark requires an active employee with internal SOP access.")
        try:
            result = pipeline.invoke(golden["Q003"], token=token, diagnostics=warmup)
            warmup["stage"] = "benchmark result validation"
            benchmark_metrics(result)
        finally:
            print("Warm-up timings (ms, excluded from benchmark):")
            for key in WARMUP_STAGES:
                value = warmup.get("timings", {}).get(key)
                print(f"  {key}: {value:.2f}" if value is not None else f"  {key}: unavailable")
        for row in v3:
            sleep(7)
            sample_diagnostics = {}
            try:
                result = pipeline.invoke(row["question"], token=token, diagnostics=sample_diagnostics)
                sample_diagnostics["stage"] = "benchmark result validation"
                samples.append((row, benchmark_metrics(result)))
            except Exception as exc:
                failures += 1
                report_failure(row["id"], sample_diagnostics.get("stage", "pipeline invocation"), exc)
    except Exception as exc:
        report_failure("Benchmark setup or warm-up", warmup["stage"], exc)
        return 1
    finally:
        if pipeline is not None:
            pipeline.close()

    print(f"Successful samples: {len(samples)}/10; failures: {failures}")
    print("All timings are in ms. V3 comparison uses matching successful question IDs.")
    for stage in STAGES:
        if not samples:
            break
        actual = summarize([metrics[stage] for _, metrics in samples])
        print(f"{stage}: mean={actual[0]:.2f} P50={actual[1]:.2f} P90={actual[2]:.2f} P95={actual[3]:.2f}")
        if stage in v3[0]:
            baseline = summarize([float(row[stage]) for row, _ in samples])
            print(f"  V3 mean={baseline[0]:.2f}; mean difference={actual[0] - baseline[0]:+.2f}")
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
