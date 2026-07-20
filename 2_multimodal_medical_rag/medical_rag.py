import os
from pathlib import Path
from medical_embeddings import MedicalEmbeddingEncoder
from rag_pipeline import MedicalRAGPipeline

# ================================
# Full RAG Pipeline for our CDSS
# ================================

base_path = Path(__file__).resolve().parent
nstg_path = base_path.parent / "1_structured_medical_data" / "guidelines" / "nstg" / "all_guidelines_complete.json"
epfl_path = base_path.parent / "1_structured_medical_data" / "guidelines" / "epfl" / "all_guidelines.jsonl"
chroma_db_path = base_path.parent / "2_multimodal_medical_rag" / "chroma_db"

encoder = MedicalEmbeddingEncoder(model_name="all-MiniLM-L6-v2")
pipeline = MedicalRAGPipeline(encoder=encoder, content_key="clean_text")


def index_building():
    # Load structured medical guidelines
    print("Loading structured medical guidelines...")
    structured_medical_guidelines = pipeline.load_guidelines(nstg_path=nstg_path, epfl_path=epfl_path)

    # Build documents
    print("Building documents...")
    documents = pipeline.build_documents(structured_medical_guidelines)

    # Build index
    print("Building index...")
    pipeline.build_index(documents)

    # Verify index
    print("Verifying index...")
    pipeline.verify_index()

    print("Index building completed successfully!")


def retrieval(query: str, title: str, filter: dict | None = None) -> None:
    print("Verifying medical guidelines vectors already exist...")
    pipeline.verify_index()

    print(f"Retrieving top results for query:{query}\\n\\n")
    ids, docs, metas, dists = pipeline.retrieve_guidelines(query=query, top_k=5, where=filter)
    pipeline.print_hits(ids, docs, metas, dists, title=title)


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
    # Always build the index to ensure it's up-to-date
    # index_building()

    retrieval(query=query_1, title=title_1)
    print("\n\n")
    retrieval(query=query_1, title=title_2, filter=filter_1)
    print("\n\n")
    retrieval(query=query_1, title=title_3, filter=filter_2)
    print("\n\n")
    retrieval(query=query_1, title=title_4, filter=filter_3)

