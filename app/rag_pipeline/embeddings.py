import time
import logging

from langchain_openai import OpenAIEmbeddings
from langchain_core.documents import Document
from langsmith import traceable
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)


class EmbeddingGenerator:

    def __init__(
        self,
        model: str = "text-embedding-3-small",
        dimensions: int = 1536
    ):
        self.embeddings = OpenAIEmbeddings(
            model=model,
            dimensions=dimensions
        )

    @traceable(name="generate_document_embeddings")
    def generate_embeddings(
        self,
        chunks: list[Document]
    ) -> list[list[float]]:

        if not chunks:
            return []

        start_time = time.perf_counter()

        texts = [chunk.page_content for chunk in chunks]

        vectors = self.embeddings.embed_documents(texts)

        elapsed = time.perf_counter() - start_time

        logger.info(
            "Generated %d embeddings in %.2f ms",
            len(vectors),
            elapsed * 1000
        )

        return vectors

    @traceable(name="generate_query_embedding")
    def generate_query_embedding(
        self,
        query: str
    ) -> list[float]:

        return self.embeddings.embed_query(query)