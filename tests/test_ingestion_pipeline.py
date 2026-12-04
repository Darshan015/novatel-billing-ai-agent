import json

from pathlib import Path

from app.rag_pipeline.document_loader import DocumentLoader
from app.rag_pipeline.document_normalizer import DocumentNormalizer
from app.rag_pipeline.document_chunker import DocumentChunker


def test_ingestion_pipeline():

    project_root = Path(__file__).resolve().parents[1]
    data_path = project_root / "data" / "raw"

    loader = DocumentLoader(data_path)
    normalizer = DocumentNormalizer()

    chunker = DocumentChunker(
        chunk_size=550,
        overlap_ratio=0.20
    )

    raw_documents = loader.load_documents()

    cleaned_documents = normalizer.normalize_documents(
        raw_documents
    )

    chunks = chunker.chunk_documents(
        cleaned_documents
    )

    print("\nNormalization Metrics:")
    print(json.dumps(normalizer.get_metrics(), indent=4))

    print("\nChunking Metrics:")
    print(json.dumps(chunker.get_metrics(), indent=4))

    assert len(raw_documents) == 102
    assert len(cleaned_documents) == 54
    assert len(chunks) > 0

    assert all(
        len(chunk.page_content) <= 550
        for chunk in chunks
    )

    print("\nSample Chunk:")
    print(chunks[0].page_content)

    print("\nChunk Metadata:")
    print(json.dumps(chunks[0].metadata, indent=4))

    small_chunks = [
        chunk for chunk in chunks
        if len(chunk.page_content) < 100
    ]

    print(f"Total small chunks: {len(small_chunks)}")

    for chunk in small_chunks:
        print("-" * 60)
        print("Content:", repr(chunk.page_content))
        print("Length:", len(chunk.page_content))
        print("Source:", chunk.metadata.get("source"))
        print("Page:", chunk.metadata.get("page"))
        print("Chunk Index:", chunk.metadata.get("chunk_index"))

    import time
    from app.rag_pipeline.embeddings import EmbeddingGenerator

    generator = EmbeddingGenerator()

    start_time = time.perf_counter()

    vectors = generator.generate_embeddings(chunks)

    elapsed = time.perf_counter() - start_time

    assert len(vectors) == len(chunks)
    assert all(len(vector) == 1536 for vector in vectors)

    print("\nEMBEDDING METRICS")
    print("-" * 50)
    print(f"Total chunks: {len(chunks)}")
    print(f"Total embeddings: {len(vectors)}")
    print(f"Embedding dimensions: {len(vectors[0])}")
    print(f"Execution time: {elapsed * 1000:.2f} ms")
    print(f"Average time per chunk: {elapsed * 1000 / len(chunks):.2f} ms")
    print(f"Throughput: {len(chunks) / elapsed:.2f} chunks/sec")
    print(f"Sample vector: {vectors[0][:5]}")

    from app.rag_pipeline.vector_store import VectorStore
    import time

    vector_store = VectorStore()

    start_time = time.perf_counter()

    ids = vector_store.store_embeddings(chunks, vectors)

    elapsed = (time.perf_counter() - start_time) * 1000

    print("\nVECTOR STORE METRICS")
    print("-" * 50)
    print(f"Total vectors stored: {len(ids)}")
    print(f"Storage latency: {elapsed:.2f} ms")

    assert len(ids) == len(chunks)