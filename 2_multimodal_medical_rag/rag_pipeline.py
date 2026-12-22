import os
import json
import logging
import re
import shutil
import numpy as np
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence
from langchain_core.documents import Document
from langchain_chroma import Chroma
from medical_embeddings import MedicalEmbeddingEncoder

logger = logging.getLogger(__name__)


class MedicalRAGPipeline:
    """A simple retrieval pipeline for medical guideline documents."""

    def __init__(
        self,
        encoder: Optional[MedicalEmbeddingEncoder] = None,
        content_key: str = "clean_text",
        db_dir: Optional[Path] = None,
    ) -> None:
        self.encoder = encoder
        self.content_key = content_key
        self.db_dir = db_dir or Path(__file__).resolve().parent / "chroma_db"
        self.store_guidelines = None
        self._fallback_documents: List[Document] | None = None

    def _get_encoder(self) -> MedicalEmbeddingEncoder:
        if self.encoder is None:
            self.encoder = MedicalEmbeddingEncoder()
        return self.encoder

    def load_jsonl(self, path: Path) -> List[Dict[str, Any]]:
        documents: List[Dict[str, Any]] = []
        with path.open("r", encoding="utf-8") as file:
            for line_number, line in enumerate(file, 1):
                if not line.strip():
                    continue
                try:
                    documents.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    logger.warning(
                        "Skipping malformed JSONL record at %s:%d: %s",
                        path,
                        line_number,
                        exc,
                    )
        return documents

    def load_json(self, path: Path) -> Any:
        with path.open("r", encoding="utf-8") as file:
            data = json.load(file)
            
        if isinstance(data, (list, dict)):
            return data
            
        raise ValueError("Unsupported JSON structure for guideline data")

    def load_guidelines(self, nstg_path: Path, epfl_path: Path) -> List[Dict[str, Any]]:
        nstg_docs: List[Dict[str, Any]] = []
        epfl_docs: List[Dict[str, Any]] = []

        if nstg_path.exists():
            nstg_data = self.load_json(nstg_path)
            if isinstance(nstg_data, dict) and "guidelines" in nstg_data:
                nstg_docs = nstg_data["guidelines"]
            elif isinstance(nstg_data, list):
                nstg_docs = nstg_data
        else:
            logger.warning("NSTG guideline file is not available: %s", nstg_path)

        if epfl_path.exists():
            epfl_docs = self.load_jsonl(epfl_path)
        else:
            logger.warning("EPFL guideline file is not available: %s", epfl_path)

        if not nstg_path.exists() and not epfl_path.exists():
            raise FileNotFoundError(
                f"Neither NSTG nor EPFL guideline data was found "
                f"({nstg_path}, {epfl_path})."
            )

        for d in nstg_docs:
            d.setdefault("_dataset", "nstg")
        for d in epfl_docs:
            d.setdefault("_dataset", "epfl")

        print(f"✅ Loaded Nigerian guidelines: {len(nstg_docs)}")
        print(f"✅ Loaded Global guidelines: {len(epfl_docs)}")

        return nstg_docs + epfl_docs

    def _get_store(self) -> Chroma:
        if self.store_guidelines is None:
            self.db_dir.mkdir(parents=True, exist_ok=True)
            try:
                self.store_guidelines = Chroma(
                    collection_name="medical_guidelines",
                    persist_directory=str(self.db_dir),
                )
            except Exception as exc:
                raise RuntimeError(
                    f"Failed to initialize Chroma vector store at {self.db_dir}; "
                    "the existing index was left untouched."
                ) from exc
        return self.store_guidelines
    
    def build_documents(self, raw_documents: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
        prepared_documents: List[Dict[str, Any]] = []
        for idx, raw_document in enumerate(raw_documents):
            dataset = raw_document.get("_dataset", "guideline")
            title = raw_document.get("title") or raw_document.get("condition_name") or raw_document.get("name") or "untitled"
            text = self._extract_text(raw_document, dataset)
            if not text:
                continue

            doc_id = f"{dataset}_{idx}"

            metadata_base = {
                "doc_id": doc_id,
                "dataset": dataset,
                "source": raw_document.get("source", "guideline"),
                "title": title,
            }
            for key in ["evidence_level", "recommendation_grade", "condition_name", "source_url"]:
                if raw_document.get(key) is not None:
                    metadata_base[key] = raw_document[key]

            prepared_documents.append(
                Document(page_content=text, metadata=metadata_base)
            )

        return prepared_documents

    def build_index(self, documents: List[Document], batch_size: int = 500, force_rebuild: bool = False) -> None:
        if force_rebuild and os.path.isdir(self.db_dir):
            shutil.rmtree(self.db_dir)

        store = self._get_store()
        existing_count = store._collection.count()
        if existing_count > 0:
            print(f"✅ Index already exists with {existing_count} documents. Skipping rebuild.")
            return

        # 1. Generate all embeddings first
        print(f"Encoding {len(documents)} documents...")
        all_embeddings = self._get_encoder().encode_texts(
            [d.page_content for d in documents]
        )
        embeddings_list = all_embeddings.tolist()

        # 2. Process in batches to stay under the 5461 limit
        print("Upserting to database in batches...")
        for i in range(0, len(documents), batch_size):
            end_idx = min(i + batch_size, len(documents))
            
            # Slice all four lists by the current batch window
            batch_ids = [d.metadata["doc_id"] for d in documents[i:end_idx]]
            batch_embeddings = embeddings_list[i:end_idx]
            batch_docs = [d.page_content for d in documents[i:end_idx]]
            batch_metas = [d.metadata for d in documents[i:end_idx]]

            store._collection.upsert(
                ids=batch_ids,
                embeddings=batch_embeddings,
                documents=batch_docs,
                metadatas=batch_metas,
            )
            print(f"✅ Batch {i // batch_size + 1} ({end_idx}/{len(documents)}) complete.")

        print("🚀 Medical Guidelines DB ready!")

    def verify_index(self):
        if not self.db_dir:
            raise RuntimeError(
                f"Vector database directory not found: '{self.db_dir}'. "
                "Please run build_index() function first."
            )
        
        n_medical_guidelines = self._get_store()._collection.count()

        if n_medical_guidelines <= 0:
            raise RuntimeError(
                "Medical guidelines collections is empty. Please run build_index() function first.."
            )
        
        print(f"✅ Medical guidelines vectors: {n_medical_guidelines}")

    def retrieve_guidelines(
        self,
        query: str,
        top_k: int = 5,
        where: dict | None = None,
    ) -> List[Dict[str, Any]]:
        try:
            medical_guideline_db = self._get_store()
            collection = getattr(medical_guideline_db, "_collection", None)
            if collection is None:
                print("⚠️ Medical guideline vector collection is not available yet.")
                return self._fallback_keyword_search(query, top_k, where)
            if collection.count() <= 0:
                return self._fallback_keyword_search(query, top_k, where)

            query_embedding = self._get_encoder().encode_query(query)

            result = collection.query(
                query_embeddings=[query_embedding.tolist()],
                n_results=top_k,
                where=where,
                include=["documents", "metadatas", "distances"],
            )

            ids, docs, metas, dists = self._unwrap(result)
            sims = self._to_similarity(dists)

            if not docs:
                return self._fallback_keyword_search(query, top_k, where)

            print("✅ Medical guidelines retrieval ready")
            return ids, docs, metas, sims
        except BaseException as exc:
            print(f"⚠️ Medical guidelines retrieval failed: {exc}")
            return self._fallback_keyword_search(query, top_k, where)

    def _fallback_keyword_search(self, query: str, top_k: int = 5, where: dict | None = None) -> List[Dict[str, Any]]:
        """Fallback retrieval using simple keyword matching over bundled guideline data."""
        if not self._fallback_documents:
            base_path = Path(__file__).resolve().parent.parent
            nstg_path = base_path / "1_structured_medical_data" / "guidelines" / "nstg" / "all_guidelines_complete.json"
            epfl_path = base_path / "1_structured_medical_data" / "guidelines" / "epfl" / "all_guidelines.jsonl"
            if not nstg_path.exists() and not epfl_path.exists():
                return [], [], [], []
            raw_documents = self.load_guidelines(nstg_path=nstg_path, epfl_path=epfl_path)
            self._fallback_documents = self.build_documents(raw_documents)

        if not self._fallback_documents:
            return [], [], [], []

        terms = [term.lower() for term in re.findall(r"[a-z0-9]+", query.lower()) if len(term) > 2]
        if not terms:
            return [], [], [], []

        scored_docs: List[tuple[int, Document]] = []
        for document in self._fallback_documents:
            if where and any(
                document.metadata.get(key) != value for key, value in where.items()
            ):
                continue
            text = (document.page_content or "").lower()
            score = sum(1 for term in terms if term in text)
            if score > 0:
                scored_docs.append((score, document))

        scored_docs.sort(key=lambda item: item[0], reverse=True)
        selected = scored_docs[:top_k]

        ids = []
        docs = []
        metas = []
        sims = []
        for score, document in selected:
            ids.append(document.metadata.get("doc_id", f"fallback_{len(ids)}"))
            docs.append(document.page_content)
            metas.append(document.metadata)
            sims.append(max(0.0, min(1.0, score / max(1, len(terms)))))

        print("✅ Medical guidelines retrieval ready (fallback keyword search)")
        return ids, docs, metas, sims

    # ================================
    # Retrieval utilities
    # ================================
    
    def _extract_text(self, document: Dict[str, Any], dataset: str) -> str:
        if self.content_key and document.get(self.content_key):
            return str(document[self.content_key])

        if dataset == "nstg":
            return self._build_nstg_text(document)
        if dataset == "epfl":
            return self._build_epfl_text(document)

        for fallback in [
            "text",
            "body",
            "raw_text",
            "content",
            "summary",
            "description",
            "guideline_text",
            "management",
            "recommendations",
        ]:
            if document.get(fallback):
                return str(document[fallback])
        return ""

    # Chroma returns lists-of-lists; unwrap the first query.
    def _unwrap(self, res: dict):  
        ids = res.get("ids", [[]])[0]
        docs = res.get("documents", [[]])[0]
        metas = res.get("metadatas", [[]])[0]
        dists = res.get("distances", [[]])[0]
        return ids, docs, metas, dists

    def _to_similarity(self, dists):
        """Convert 'smaller is better' distance to 'larger is better' similarity."""
        d = np.array(dists, dtype=np.float32)
        return 1.0 - d

    # def _minmax(x):
    #     """Min-max normalize to [0, 1] with safe handling for constant arrays."""
    #     x = np.array(x, dtype=np.float32)
    #     if x.size == 0:
    #         return x
    #     lo, hi = float(x.min()), float(x.max())
    #     if abs(hi - lo) < 1e-8:
    #         return np.ones_like(x)  # all equal -> treat as same confidence
    #     return (x - lo) / (hi - lo)

    def print_hits(self, ids, docs, metas, dists, title: str, max_chars: int = 4096):
        print(f"\n=== {title} ===")
        for i in range(len(ids)):
            meta = metas[i] if i < len(metas) else {}
            dist = float(dists[i]) if i < len(dists) else None

            snippet = (docs[i] or "").replace("\n", " ").strip()
            if len(snippet) > max_chars:
                snippet = snippet[:max_chars].rstrip() + "..."
                

            # compact metadata view
            dataset = meta.get("dataset", "N/A") if isinstance(meta, dict) else "N/A"
            doc_id = meta.get("doc_id", "N/A") if isinstance(meta, dict) else "N/A"
            source = meta.get("source", "N/A") if isinstance(meta, dict) else "N/A"
            source_url = meta.get("source_url", "N/A") if isinstance(meta, dict) else "N/A"

            
            evidence_level = meta.get("evidence_level", "N/A") if isinstance(meta, dict) else "N/A"
            recommendation_grade = meta.get("recommendation_grade", "N/A") if isinstance(meta, dict) else "N/A"
            condition_name = meta.get("condition_name", "N/A") if isinstance(meta, dict) else "N/A"
            
            print(f"[{i+1}] id={doc_id} | condition_name={condition_name} | dataset={dataset} | evidence_level={evidence_level} | recommendation_grade={recommendation_grade} | source={source} | source_url={source_url} |distance={dist:.4f}")
            print(f"{snippet}")


    def _build_nstg_text(self, document: Dict[str, Any]) -> str:
        parts: List[str] = []
        
        if document.get("title"):
            parts.append(str(document["title"]))
        if document.get("condition_name"):
            parts.append(f"Condition: {document['condition_name']}")
            
        # 1. Handle standard flat keys and lists
        standard_keys = [
            "summary", "introduction", "clinical_features", "presentation",
            "investigations", "management", "recommendations", 
            "differential_diagnoses", "complications", "prevention", 
            "contraindications", "safety_alerts", "definitive_treatment", "prognosis"
        ]
        
        for key in standard_keys:
            value = document.get(key)
            if value:
                if isinstance(value, list):
                    parts.append(" ".join(str(item) for item in value))
                else:
                    parts.append(str(value))

        # 2. Handle PICO elements (nested dictionary)
        pico = document.get("pico_elements")
        if isinstance(pico, dict):
            parts.append("PICO Elements:")
            for k, v in pico.items():
                if v:
                    parts.append(f"{k.capitalize()}: {str(v)}")

        # 3. Handle Treatment Plan (nested dictionary of lists)
        tp = document.get("treatment_plan")
        if isinstance(tp, dict):
            parts.append("Treatment Plan:")
            for k, v in tp.items():
                if v:
                    if isinstance(v, list):
                        parts.append(f"{k.capitalize()}: " + " ".join(str(item) for item in v))
                    else:
                        parts.append(f"{k.capitalize()}: {str(v)}")

        return "\n".join(part for part in parts if part)

    def _build_epfl_text(self, document: Dict[str, Any]) -> str:
        parts: List[str] = []
        if document.get("title"):
            parts.append(str(document["title"]))
        if document.get("condition_name"):
            parts.append(f"Condition: {document['condition_name']}")
        for key in ["introduction", "clinical_features", "investigations", "treatment_plan", "differential_diagnoses", "complications", "prevention", "contraindications", "safety_alerts", "definitive_treatment", "prognosis"]:
            value = document.get(key)
            if value:
                if isinstance(value, list):
                    parts.append(" ".join(str(item) for item in value))
                else:
                    parts.append(str(value))
        return "\n".join(part for part in parts if part)


