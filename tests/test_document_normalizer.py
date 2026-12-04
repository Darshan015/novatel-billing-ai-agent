import pytest

from langchain_core.documents import Document
from app.rag_pipeline.document_normalizer import DocumentNormalizer


@pytest.fixture
def normalizer():
    return DocumentNormalizer()


def test_whitespace_normalization(normalizer):

    text = "Refunds   take\t5 days.\n\n\nContact support."

    result = normalizer.normalize_text(text)

    assert result == (
        "Refunds take 5 days.\n\nContact support."
    )


def test_header_removal(normalizer):

    text = (
        "NOVATEL COMMUNICATIONS | OPERATIONS KNOWLEDGE BASE\n"
        "NT-REF-001 | v1.0\n\n"
        "Refunds take 5-7 business days."
    )

    result = normalizer.remove_header_footer(text)

    assert result == "Refunds take 5-7 business days."


def test_footer_removal(normalizer):

    text = (
        "Refunds take 5-7 business days.\n\n"
        "SYNTHETIC TRAINING DATA | INTERNAL DEMO ONLY\n"
        "Page 1"
    )

    result = normalizer.remove_header_footer(text)

    assert result == "Refunds take 5-7 business days."


def test_blank_page_removal(normalizer):

    documents = [
        Document(page_content=""),
        Document(page_content="   \n\t"),
        Document(page_content="Refund policy")
    ]

    result = normalizer.normalize_documents(documents)

    assert len(result) == 1
    assert normalizer.metrics.blank_pages == 2


def test_header_footer_only_page(normalizer):

    documents = [
        Document(
            page_content=(
                "NOVATEL COMMUNICATIONS | "
                "OPERATIONS KNOWLEDGE BASE\n"
                "NT-REF-001 | v1.0\n\n"
                "SYNTHETIC TRAINING DATA | "
                "INTERNAL DEMO ONLY\n"
                "Page 1"
            )
        )
    ]

    result = normalizer.normalize_documents(documents)

    assert len(result) == 0
    assert normalizer.metrics.blank_pages == 1


def test_duplicate_page_removal(normalizer):

    documents = [
        Document(
            page_content="Refunds take 5 days.",
            metadata={"source": "refund.pdf", "page": 0}
        ),
        Document(
            page_content="Refunds  take 5 days.",
            metadata={"source": "refund.pdf", "page": 5}
        )
    ]

    result = normalizer.normalize_documents(documents)

    assert len(result) == 1
    assert normalizer.metrics.duplicate_pages == 1


def test_duplicate_paragraph_removal(normalizer):

    paragraph = (
        "Customers requesting refunds must provide "
        "their invoice number, payment reference and "
        "valid account identification."
    )

    documents = [
        Document(
            page_content=(
                f"{paragraph}\n\n{paragraph}"
            ),
            metadata={"source": "refund.pdf"}
        )
    ]

    result = normalizer.normalize_documents(documents)

    assert result[0].page_content == paragraph
    assert normalizer.metrics.duplicate_paragraphs == 1


def test_metadata_preservation(normalizer):

    documents = [
        Document(
            page_content="Refund policy",
            metadata={
                "source": "refund.pdf",
                "page": 3
            }
        )
    ]

    result = normalizer.normalize_documents(documents)

    assert result[0].metadata["source"] == "refund.pdf"
    assert result[0].metadata["page"] == 3
    assert result[0].metadata["normalized"] is True
    assert "content_hash" in result[0].metadata


def test_content_hash(normalizer):

    hash1 = normalizer.generate_content_hash(
        "Refund policy"
    )

    hash2 = normalizer.generate_content_hash(
        "Refund  policy"
    )

    assert hash1 == hash2
    assert len(hash1) == 64


def test_cross_source_preservation(normalizer):

    documents = [
        Document(
            page_content="Refund policy",
            metadata={"source": "policy.pdf"}
        ),
        Document(
            page_content="Refund policy",
            metadata={"source": "faq.pdf"}
        )
    ]

    result = normalizer.normalize_documents(documents)

    assert len(result) == 2


def test_metrics_reset(normalizer):

    documents = [
        Document(page_content=""),
        Document(page_content="Refund policy")
    ]

    normalizer.normalize_documents(documents)
    normalizer.normalize_documents(documents)

    assert normalizer.metrics.total_pages == 2
    assert normalizer.metrics.blank_pages == 1


def test_original_document_unchanged(normalizer):

    document = Document(
        page_content="Refund   policy"
    )

    normalizer.normalize_documents([document])

    assert document.page_content == "Refund   policy"

from pathlib import Path
import json

from app.rag_pipeline.document_loader import DocumentLoader


def test_normalize_actual_documents(normalizer):

    project_root = Path(__file__).resolve().parents[1]

    data_path = project_root / "data" / "raw"

    loader = DocumentLoader(data_path)

    raw_documents = loader.load_documents()

    cleaned_documents = normalizer.normalize_documents(
        raw_documents
    )

    metrics = normalizer.get_metrics()

    print("\nNormalization Metrics:")
    print(json.dumps(metrics, indent=4))

    assert len(raw_documents) == 102

    assert len(cleaned_documents) > 0

    assert len(cleaned_documents) < len(raw_documents)

    assert all(
        doc.page_content.strip()
        for doc in cleaned_documents
    )

    assert metrics["duplicate_pages"] > 0

    assert metrics["blank_pages"] > 0

    assert (
        metrics["characters_after"]
        < metrics["characters_before"]
    )

    assert (
        metrics["retained_pages"]
        + metrics["blank_pages"]
        + metrics["duplicate_pages"]
        == metrics["total_pages"]
    )

    print("\nSample cleaned document:")
    print(cleaned_documents[0].page_content)