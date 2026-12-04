from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from langchain_core.documents import Document

from app.rag_pipeline.rag_pipeline import RAGPipeline


@pytest.fixture(autouse=True)
def disable_remote_tracing(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "false")
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "false")


def pipeline_for(scores_by_query):
    pipeline = RAGPipeline.__new__(RAGPipeline)
    pipeline.relevance_threshold = 0.25

    def search(query, k):
        assert k == 10
        return [
            (Document(page_content=f"chunk {index}", metadata={
                "chunk_id": f"{query}-{index}",
                "source": "policy.pdf",
                "page": index,
                "relevance_score": score,
            }), 0.01)
            for index, score in enumerate(scores_by_query[query])
        ], {}

    pipeline.hybrid_retriever = SimpleNamespace(search_with_timings=search)
    pipeline.reranker = SimpleNamespace(rerank=lambda query, documents: documents)
    pipeline.chain = SimpleNamespace(invoke=lambda _: SimpleNamespace(
        content="Answer [S1]", usage_metadata={}
    ))
    return pipeline


def test_threshold_includes_boundary_and_preserves_order_and_citations():
    pipeline = pipeline_for({"query": [0.249, 0.25, 0.9]})
    result = pipeline.invoke("query")
    assert result["retrieved_contexts"] == ["chunk 1", "chunk 2"]
    assert [source["chunk_id"] for source in result["retrieved_sources"]] == ["query-1", "query-2"]
    assert result["sources"] == [result["retrieved_sources"][0]]
    assert result["sources"][0]["page"] == 2
    assert result["sources"][0]["relevance_score"] == 0.25
    assert result["metrics"]["reranked_documents"] == 3
    assert result["metrics"]["dropped_documents"] == 1
    assert result["metrics"]["context_reduction_pct"] == 33.33


def test_empty_selection_abstains_without_generation():
    pipeline = pipeline_for({"filtered": [0.1], "empty": []})

    def unexpected_generation(_):
        raise AssertionError("Generation must be skipped without context")

    pipeline.chain.invoke = unexpected_generation
    for query, reduction in (("filtered", 100.0), ("empty", 0.0)):
        result = pipeline.invoke(query)
        assert result["answer"] == "I couldn't find sufficient information in the knowledge base."
        assert result["sources"] == result["retrieved_sources"] == result["retrieved_contexts"] == []
        assert result["metrics"]["retained_documents"] == 0
        assert result["metrics"]["generation_latency_ms"] == 0
        assert result["metrics"]["context_reduction_pct"] == reduction


def test_concurrent_requests_have_independent_selection_metrics():
    pipeline = pipeline_for({"first": [0.1, 0.25], "second": [0.8, 0.5]})
    with ThreadPoolExecutor(2) as executor:
        first, second = executor.map(pipeline.invoke, ("first", "second"))
    assert first["metrics"]["retained_documents"] == 1
    assert second["metrics"]["retained_documents"] == 2
    assert first["metrics"] is not second["metrics"]
