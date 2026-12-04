import re
import hashlib
import logging
import time
import unicodedata

from dataclasses import dataclass, asdict

from langchain_core.documents import Document
from langsmith import traceable


logger = logging.getLogger(__name__)


@dataclass
class NormalizationMetrics:
    total_pages: int = 0
    blank_pages: int = 0
    duplicate_pages: int = 0
    headers_removed: int = 0
    footers_removed: int = 0
    duplicate_paragraphs: int = 0
    retained_pages: int = 0
    characters_before: int = 0
    characters_after: int = 0
    execution_time_ms: float = 0.0


class DocumentNormalizer:

    HEADER_PATTERNS = [
        r"^NOVATEL COMMUNICATIONS\s*\|\s*"
        r"(OPERATIONS|CUSTOMER SUPPORT) KNOWLEDGE BASE$",

        r"^NT-[A-Z]+-\d+\s*\|\s*v\d+(?:\.\d+)*$"
    ]

    FOOTER_PATTERNS = [
        r"^SYNTHETIC TRAINING DATA\s*\|\s*"
        r"INTERNAL DEMO ONLY(?:\s+(?:Page\s+)?\d+)?$",

        r"^Page\s+\d+(?:\s+of\s+\d+)?$",

        r"^\d+$"
    ]

    def __init__(self):
        self.metrics = NormalizationMetrics()

        self.header_patterns = [
            re.compile(pattern, re.IGNORECASE)
            for pattern in self.HEADER_PATTERNS
        ]

        self.footer_patterns = [
            re.compile(pattern, re.IGNORECASE)
            for pattern in self.FOOTER_PATTERNS
        ]

    def normalize_text(self, text: str) -> str:
        """Normalize Unicode, line endings and whitespace."""

        text = unicodedata.normalize("NFC", text)

        text = text.replace("\r\n", "\n")
        text = text.replace("\r", "\n")
        text = text.replace("\u00a0", " ")

        # Replace repeated horizontal whitespace.
        text = re.sub(r"[ \t]+", " ", text)

        # Remove leading/trailing spaces from lines.
        text = "\n".join(
            line.strip() for line in text.split("\n")
        )

        # Preserve paragraph boundaries.
        text = re.sub(r"\n{3,}", "\n\n", text)

        return text.strip()

    def remove_header_footer(self, text: str) -> str:
        """Remove known header and footer patterns."""

        lines = text.splitlines()
        cleaned_lines = []

        non_empty_indices = [
            idx for idx, line in enumerate(lines)
            if line.strip()
        ]

        header_indices = set(non_empty_indices[:3])
        footer_indices = set(non_empty_indices[-3:])

        for idx, line in enumerate(lines):

            line = line.strip()

            if idx in header_indices and any(
                pattern.fullmatch(line)
                for pattern in self.header_patterns
            ):
                self.metrics.headers_removed += 1
                continue

            if idx in footer_indices and any(
                pattern.fullmatch(line)
                for pattern in self.footer_patterns
            ):
                self.metrics.footers_removed += 1
                continue

            cleaned_lines.append(line)

        return "\n".join(cleaned_lines).strip()

    @staticmethod
    def generate_content_hash(text: str) -> str:
        """Generate a deterministic SHA-256 content hash."""

        canonical_text = re.sub(
            r"\s+", " ", text
        ).strip()

        return hashlib.sha256(
            canonical_text.encode("utf-8")
        ).hexdigest()

    def remove_duplicate_paragraphs(
        self,
        text: str,
        seen_paragraphs: set[str]
    ) -> str:
        """Remove exact repeated paragraphs within a source."""

        paragraphs = re.split(r"\n\s*\n", text)

        unique_paragraphs = []

        for paragraph in paragraphs:

            paragraph = paragraph.strip()

            if not paragraph:
                continue

            # Avoid deduplicating short headings or labels.
            if len(paragraph) < 100:
                unique_paragraphs.append(paragraph)
                continue

            paragraph_hash = self.generate_content_hash(
                paragraph
            )

            if paragraph_hash in seen_paragraphs:
                self.metrics.duplicate_paragraphs += 1
                continue

            seen_paragraphs.add(paragraph_hash)
            unique_paragraphs.append(paragraph)

        return "\n\n".join(unique_paragraphs)

    @traceable(name="normalize_documents")
    def normalize_documents(
        self,
        documents: list[Document]
    ) -> list[Document]:

        start_time = time.perf_counter()

        # Reset metrics for every ingestion run.
        self.metrics = NormalizationMetrics(
            total_pages=len(documents)
        )

        seen_pages: set[tuple[str, str]] = set()

        paragraphs_by_source: dict[str, set[str]] = {}

        normalized_documents = []

        for document in documents:

            original_text = document.page_content

            self.metrics.characters_before += len(
                original_text
            )

            # Step 1: Normalize whitespace.
            text = self.normalize_text(original_text)

            # Step 2: Remove headers and footers.
            text = self.remove_header_footer(text)

            text = self.normalize_text(text)

            # Step 3: Remove empty pages.
            if not text:
                self.metrics.blank_pages += 1
                continue

            # Step 4: Detect duplicate pages.
            source = str(document.metadata.get("source", ""))

            content_hash = self.generate_content_hash(text)

            page_key = (source, content_hash)

            if page_key in seen_pages:
                self.metrics.duplicate_pages += 1
                continue

            seen_pages.add(page_key)


            

            # Step 5: Remove repeated paragraphs.
            if source:
                seen_paragraphs = paragraphs_by_source.setdefault(
                    source, set()
                )

                text = self.remove_duplicate_paragraphs(
                    text,
                    seen_paragraphs
                )

            if not text.strip():
                self.metrics.duplicate_pages += 1
                continue

            # Step 6: Enrich metadata.
            metadata = {
                **document.metadata,
                "normalized": True,
                "original_char_count": len(original_text),
                "normalized_char_count": len(text),
                "content_hash": self.generate_content_hash(text)
            }

            normalized_documents.append(
                Document(
                    page_content=text,
                    metadata=metadata
                )
            )

            self.metrics.characters_after += len(text)

        self.metrics.retained_pages = len(
            normalized_documents
        )

        self.metrics.execution_time_ms = round(
            (time.perf_counter() - start_time) * 1000,
            2
        )

        logger.info(
            "Normalization metrics: %s",
            asdict(self.metrics)
        )

        return normalized_documents

    def get_metrics(self) -> dict:
        return asdict(self.metrics)