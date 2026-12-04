from unittest.mock import patch
from langchain_core.documents import Document
from app.rag_pipeline.embeddings import EmbeddingGenerator


@patch("app.rag_pipeline.embeddings.OpenAIEmbeddings")
def test_generate_embeddings(mock_openai):

    mock_openai.return_value.embed_documents.return_value = [
        [0.1] * 1536,
        [0.2] * 1536
    ]

    generator = EmbeddingGenerator()

    chunks = [
        Document(page_content="Refund policy"),
        Document(page_content="Billing information")
    ]

    vectors = generator.generate_embeddings(chunks)

    assert len(vectors) == 2
    assert all(len(vector) == 1536 for vector in vectors)

    mock_openai.return_value.embed_documents.assert_called_once_with(
        ["Refund policy", "Billing information"]
    )


@patch("app.rag_pipeline.embeddings.OpenAIEmbeddings")
def test_empty_chunks(mock_openai):

    generator = EmbeddingGenerator()

    assert generator.generate_embeddings([]) == []

    mock_openai.return_value.embed_documents.assert_not_called()


@patch("app.rag_pipeline.embeddings.OpenAIEmbeddings")
def test_query_embedding(mock_openai):

    mock_openai.return_value.embed_query.return_value = [0.1] * 1536

    generator = EmbeddingGenerator()

    vector = generator.generate_query_embedding(
        "What is the refund policy?"
    )

    assert len(vector) == 1536