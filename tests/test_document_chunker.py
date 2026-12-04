import pytest

from langchain_core.documents import Document
from app.rag_pipeline.document_chunker import DocumentChunker


@pytest.fixture
def chunker():
    return DocumentChunker(
        chunk_size=500,
        overlap_ratio=0.15
    )


@pytest.fixture
def sample_documents():

    text = (
        "Customers can request refunds for duplicate "
        "payments by contacting customer support. "
        "The refund request must include a valid "
        "payment reference and account number. "
    ) * 20

    return [
        Document(
            page_content=text,
            metadata={
                "source": "refund.pdf",
                "page": 0
            }
        )
    ]


def test_chunk_configuration(chunker):

    assert chunker.chunk_size == 500
    assert chunker.chunk_overlap == 75


def test_chunk_creation(chunker, sample_documents):

    chunks = chunker.chunk_documents(sample_documents)

    assert len(chunks) > 1


def test_max_chunk_size(chunker, sample_documents):

    chunks = chunker.chunk_documents(sample_documents)

    assert all(
        len(chunk.page_content) <= 500
        for chunk in chunks
    )


def test_no_empty_chunks(chunker, sample_documents):

    chunks = chunker.chunk_documents(sample_documents)

    assert all(
        chunk.page_content.strip()
        for chunk in chunks
    )


def test_metadata_preservation(chunker, sample_documents):

    chunks = chunker.chunk_documents(sample_documents)

    for chunk in chunks:
        assert chunk.metadata["source"] == "refund.pdf"
        assert chunk.metadata["page"] == 0
        assert "start_index" in chunk.metadata
        assert "chunk_id" in chunk.metadata


def test_unique_chunk_ids(chunker, sample_documents):

    chunks = chunker.chunk_documents(sample_documents)

    chunk_ids = [
        chunk.metadata["chunk_id"]
        for chunk in chunks
    ]

    assert len(chunk_ids) == len(set(chunk_ids))


def test_deterministic_chunk_ids(
    chunker, sample_documents
):

    first = chunker.chunk_documents(sample_documents)
    second = chunker.chunk_documents(sample_documents)

    assert [
        chunk.metadata["chunk_id"]
        for chunk in first
    ] == [
        chunk.metadata["chunk_id"]
        for chunk in second
    ]


def test_empty_document_list(chunker):

    assert chunker.chunk_documents([]) == []
    assert chunker.metrics.total_chunks == 0


def test_short_document(chunker):

    documents = [
        Document(page_content="Refund policy")
    ]

    chunks = chunker.chunk_documents(documents)

    assert len(chunks) == 1
    assert chunks[0].page_content == "Refund policy"


def test_invalid_chunk_size():

    with pytest.raises(ValueError):
        DocumentChunker(chunk_size=0)


@pytest.mark.parametrize("ratio", [-0.1, 1.0, 1.5])
def test_invalid_overlap(ratio):

    with pytest.raises(ValueError):
        DocumentChunker(overlap_ratio=ratio)


def test_chunking_metrics(chunker, sample_documents):

    chunks = chunker.chunk_documents(sample_documents)

    metrics = chunker.get_metrics()

    assert metrics["total_documents"] == 1
    assert metrics["total_chunks"] == len(chunks)
    assert metrics["max_chunk_size"] <= 500
    assert metrics["avg_chunk_size"] > 0


def test_original_metadata_unchanged(
    chunker, sample_documents
):

    chunker.chunk_documents(sample_documents)

    assert "chunk_id" not in sample_documents[0].metadata