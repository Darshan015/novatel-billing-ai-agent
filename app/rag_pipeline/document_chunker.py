import hashlib
import logging
import time

from dataclasses import dataclass, asdict

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langsmith import traceable


logger = logging.getLogger(__name__)


@dataclass
class ChunkingMetrics:
    total_documents: int = 0
    total_chunks: int = 0
    chunk_size: int = 0
    chunk_overlap: int = 0
    min_chunk_size: int = 0
    max_chunk_size: int = 0
    avg_chunk_size: float = 0.0
    characters_before: int = 0
    characters_after: int = 0
    execution_time_ms: float = 0.0


class DocumentChunker:

    def __init__(
        self,
        chunk_size: int = 550,
        overlap_ratio: float = 0.20
    ):

        if chunk_size <= 0:
            raise ValueError("Chunk size must be positive")

        if not 0 <= overlap_ratio < 1:
            raise ValueError(
                "Overlap ratio must be between 0 and 1"
            )

        self.chunk_size = chunk_size

        self.chunk_overlap = int(
            chunk_size * overlap_ratio
        )

        self.metrics = ChunkingMetrics()

        self.splitter = RecursiveCharacterTextSplitter(
            chunk_size=self.chunk_size,
            chunk_overlap=self.chunk_overlap,
            length_function=len,
            separators=["\n\n", "\n", " ", ""],
            add_start_index=True
        )

    @staticmethod
    def generate_chunk_id(
        document: Document,
        chunk_index: int
    ) -> str:

        source = document.metadata.get("source", "")
        page = document.metadata.get("page", "")
        content = document.page_content

        raw_id = (
            f"{source}|{page}|{chunk_index}|{content}"
        )

        return hashlib.sha256(
            raw_id.encode("utf-8")
        ).hexdigest()

    @traceable(name="chunk_documents")
    def chunk_documents(
        self,
        documents: list[Document]
    ) -> list[Document]:

        start_time = time.perf_counter()

        self.metrics = ChunkingMetrics(
            total_documents=len(documents),
            chunk_size=self.chunk_size,
            chunk_overlap=self.chunk_overlap,
            characters_before=sum(
                len(doc.page_content)
                for doc in documents
            )
        )

        all_chunks = []

        for document in documents:

            chunks = self.splitter.split_documents(
                [document]
            )

            for index, chunk in enumerate(chunks):

                chunk.metadata.update({
                    "chunk_id": self.generate_chunk_id(
                        chunk, index
                    ),
                    "chunk_index": index,
                    "chunk_length": len(chunk.page_content),
                    "chunking_strategy": "recursive_character",
                    "chunk_size": self.chunk_size,
                    "chunk_overlap": self.chunk_overlap
                })

                all_chunks.append(chunk)

        chunk_lengths = [
            len(chunk.page_content)
            for chunk in all_chunks
        ]

        self.metrics.total_chunks = len(all_chunks)

        if chunk_lengths:

            self.metrics.min_chunk_size = min(
                chunk_lengths
            )

            self.metrics.max_chunk_size = max(
                chunk_lengths
            )

            self.metrics.avg_chunk_size = round(
                sum(chunk_lengths) / len(chunk_lengths),
                2
            )

            self.metrics.characters_after = sum(
                chunk_lengths
            )

        self.metrics.execution_time_ms = round(
            (time.perf_counter() - start_time) * 1000,
            2
        )

        logger.info(
            "Chunking metrics: %s",
            asdict(self.metrics)
        )

        return all_chunks

    def get_metrics(self) -> dict:
        return asdict(self.metrics)