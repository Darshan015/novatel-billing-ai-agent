from pathlib import Path

import pytest
from langchain_core.documents import Document

from app.rag_pipeline.document_loader import DocumentLoader


@pytest.fixture(scope="module") #Fixature to provide reusable test data for the entire module. The loaded_documents fixture will be executed once per module, and the result will be shared among all tests that use it.
def loaded_documents():

    project_root = Path(__file__).resolve().parents[1]
    data_path = project_root / "data" / "raw"

    loader = DocumentLoader(data_path)

    return loader.load_documents()


def test_document_loading(loaded_documents):

    assert len(loaded_documents) > 0


def test_document_count(loaded_documents):

    assert len(loaded_documents) == 102


def test_document_type(loaded_documents):

    assert all(
        isinstance(doc, Document)
        for doc in loaded_documents
    )


def test_document_metadata(loaded_documents):

    for doc in loaded_documents:
        assert "source" in doc.metadata
        assert "page" in doc.metadata


def test_blank_pages_preserved(loaded_documents):

    assert any(
        not doc.page_content.strip()
        for doc in loaded_documents
    )


def test_invalid_directory(tmp_path):

    loader = DocumentLoader(tmp_path / "nonexistent")

    with pytest.raises(FileNotFoundError):
        loader.load_documents()


def test_empty_directory(tmp_path):

    loader = DocumentLoader(tmp_path)

    with pytest.raises(ValueError):
        loader.load_documents()


def test_invalid_file_path(tmp_path):

    file_path = tmp_path / "sample.txt"
    file_path.write_text("Sample content")

    loader = DocumentLoader(file_path)

    with pytest.raises(NotADirectoryError):
        loader.load_documents()