import argparse
import os
from pathlib import Path

# ================================
# Full RAG Pipeline for our CDSS
# ================================

base_path = Path(__file__).resolve().parent
nstg_path = base_path.parent / "1_structured_medical_data" / "guidelines" / "nstg" / "all_guidelines_complete.json"
epfl_path = base_path.parent / "1_structured_medical_data" / "guidelines" / "epfl" / "all_guidelines.jsonl"
chroma_db_path = base_path.parent / "2_multimodal_medical_rag" / "chroma_db"

pipeline = None


def _get_pipeline():
    global pipeline
    if pipeline is None:
        from rag_pipeline import MedicalRAGPipeline

        pipeline = MedicalRAGPipeline(content_key="clean_text")
    return pipeline


def index_building(force_rebuild: bool = False, model_name: str | None = None):
    from medical_embeddings import MedicalEmbeddingEncoder
    from rag_pipeline import MedicalRAGPipeline

    index_pipeline = MedicalRAGPipeline(
        encoder=MedicalEmbeddingEncoder(model_name=model_name),
        content_key="clean_text",
        db_dir=chroma_db_path,
    )

    # Load structured medical guidelines
    print("Loading structured medical guidelines...")
    structured_medical_guidelines = index_pipeline.load_guidelines(
        nstg_path=nstg_path,
        epfl_path=epfl_path,
    )

    # Build documents
    print("Building documents...")
    documents = index_pipeline.build_documents(structured_medical_guidelines)

    # Build index
    print("Building index...")
    index_pipeline.build_index(documents, force_rebuild=force_rebuild)

    # Verify index
    print("Verifying index...")
    index_pipeline.verify_index()

    print("Index building completed successfully!")


def retrieval(query: str, title: str, filter: dict | None = None) -> None:
    active_pipeline = _get_pipeline()
    print("Verifying medical guidelines vectors already exist...")
    active_pipeline.verify_index()

    print(f"Retrieving top results for query:{query}\\n\\n")
    ids, docs, metas, dists = active_pipeline.retrieve_guidelines(
        query=query,
        top_k=5,
        where=filter,
    )
    active_pipeline.print_hits(ids, docs, metas, dists, title=title)


# ---- Testing our RAG system with different queries and with/without filter ----
query_1 = "left lower abdominal pain in a pregnant female"
query_2 = "headaches in an adult male"

filter_1 = { "dataset": "nstg" }
filter_2 = { "source": "CDC"}
filter_3 = { "source" : "PUBMED"}

title_1 = "Demo 1: Testing the medical rag system without filters"
title_2 = f"Demo 2: Testing the medical rag system with {filter_1}"
title_3 = f"Demo 3: Testing the medical rag system with {filter_2}"
title_4 = f"Demo 4: Testing the medical rag system with {filter_3}"

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Build or query the medical guideline vector index."
    )
    parser.add_argument("--build-index", action="store_true", help="Build the persisted vector index")
    parser.add_argument(
        "--force-rebuild",
        action="store_true",
        help="Replace the existing Chroma index before building",
    )
    parser.add_argument(
        "--model",
        default=os.environ.get("MEDICAL_EMBEDDING_MODEL", "all-MiniLM-L6-v2"),
        help="SentenceTransformer model used for document and query embeddings",
    )
    args = parser.parse_args()

    if args.force_rebuild and not args.build_index:
        parser.error("--force-rebuild requires --build-index")

    os.environ["MEDICAL_EMBEDDING_MODEL"] = args.model
    if args.build_index:
        index_building(force_rebuild=args.force_rebuild, model_name=args.model)
    else:
        retrieval(query=query_1, title=title_1)
        print("\n\n")
        retrieval(query=query_1, title=title_2, filter=filter_1)
        print("\n\n")
        retrieval(query=query_1, title=title_3, filter=filter_2)
        print("\n\n")
        retrieval(query=query_1, title=title_4, filter=filter_3)

