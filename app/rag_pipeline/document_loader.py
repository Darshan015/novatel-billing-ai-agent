import logging
import time
from pathlib import Path

from langchain_community.document_loaders import PyPDFDirectoryLoader
from langchain_core.documents import Document
from langsmith import traceable

logger = logging.getLogger(__name__)


class DocumentLoader:

    def __init__(self, directory_path: str | Path):
        self.directory_path = Path(directory_path)# To make this portable across different operating systems

    @traceable(name="load_pdf_documents")#langsmith traceable decorator to enable tracing of this method
    def load_documents(self) -> list[Document]:

        start_time = time.perf_counter()

        if not self.directory_path.exists():
            raise FileNotFoundError(
                f"Directory not found: {self.directory_path}"
            )

        if not self.directory_path.is_dir():
            raise NotADirectoryError(
                f"Invalid directory: {self.directory_path}"
            )

        pdf_files = list(self.directory_path.rglob("*.pdf"))

        if not pdf_files:
            raise ValueError(
                f"No PDF files found in {self.directory_path}"
            )

        logger.info("Found %d PDF files", len(pdf_files))

        loader = PyPDFDirectoryLoader(
            path=str(self.directory_path),
            glob="**/*.pdf",
            mode="page", #Each page of the PDF will be treated as a separate document
            silent_errors=False #If set to True, the loader will ignore errors and continue loading other files. If set to False, it will raise an error and stop loading.
        )

        documents = loader.load()

        execution_time = time.perf_counter() - start_time

        logger.info(
            "Loaded %d pages from %d PDF files in %.2f seconds",
            len(documents),
            len(pdf_files),
            execution_time
        )

        return documents