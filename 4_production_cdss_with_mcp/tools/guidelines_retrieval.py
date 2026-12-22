"""
Clinical Guideline and Evidence Retrieval Tools for VogueVital MCP Server.
Provides vector semantic search (via RAG pipeline) and a high-speed cached
Okapi BM25 + structured-field index over NSTG 2022 and EPFL Global Guidelines
(`all_guidelines.jsonl` + curated `.txt` files).
"""
from collections import Counter
from pathlib import Path
import json
import logging
import math
import re
from typing import List, Dict, Any, Optional, Tuple

from clinical_engine.guideline_store import guideline_store

logger = logging.getLogger(__name__)

# Base paths
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
NSTG_RAW_DIR = PROJECT_ROOT / "1_structured_medical_data" / "guidelines" / "nstg" / "raw text"
EPFL_RAW_DIR = PROJECT_ROOT / "1_structured_medical_data" / "guidelines" / "epfl"
EPFL_JSONL = EPFL_RAW_DIR / "all_guidelines.jsonl"
RAG_DIR = PROJECT_ROOT / "2_multimodal_medical_rag"

_STOPWORDS = frozenset({
    "with", "first", "set", "what", "whats", "best", "plan", "from", "have", "has", "had",
    "was", "are", "were", "been", "well", "also", "for", "the", "and", "that", "this",
    "him", "her", "his", "born", "reveals", "currently", "child", "previous", "history",
    "about", "into", "over", "such", "than", "them", "then", "there", "these", "they",
    "patient", "patients", "management", "treatment", "guideline", "guidelines",
})

_TOKEN_RE = re.compile(r"[a-z0-9]{2,}")


def _tokenize(text: str) -> List[str]:
    return [t for t in _TOKEN_RE.findall(text.lower()) if t not in _STOPWORDS]


def _expand_clinical_query(query: str) -> List[str]:
    """Tokenize query and add domain-specific clinical aliases."""
    tokens = _tokenize(query)
    q_lower = query.lower()
    extras: List[str] = []
    if any(k in q_lower for k in ("preterm", "lbw", "baby", "neonate", "newborn", "twin", "birth")):
        extras.extend(["neonatal", "sepsis", "asphyxiated", "newborn", "jaundice", "rds"])
    if any(k in q_lower for k in ("abruptio", "placenta", "asphyx")):
        extras.extend(["asphyxiated", "haemorrhage", "shock"])
    if any(k in q_lower for k in ("dyspne", "dysneic", "cpap", "recession", "breath")):
        extras.extend(["respiratory", "apnea", "asphyxia", "distress", "asthma"])
    if any(k in q_lower for k in ("chest", "pain", "angina", "coronary", "stemi", "nstemi", "acs")):
        extras.extend(["coronary", "syndrome", "myocardial", "infarction", "angina"])
    if any(k in q_lower for k in ("sugar", "glucose", "diabetes", "diabetic", "hba1c", "sglt2", "empagliflozin", "dapagliflozin", "metformin")):
        extras.extend(["diabetes", "mellitus", "glycemic", "hyperglycemia"])
    if any(k in q_lower for k in ("artesunate", "artemether", "lumefantrine", "malaria", "falciparum", "antimalarial")):
        extras.extend(["malaria", "falciparum", "artesunate", "artemether", "severe"])
    if any(k in q_lower for k in ("gina", "asthma", "formoterol", "budesonide", "inhaler", "bronchodilator")):
        extras.extend(["asthma", "inhaled", "corticosteroid", "bronchodilator"])
    if any(k in q_lower for k in ("bp", "blood pressure", "hypertension", "hypertensive")):
        extras.extend(["hypertension", "hypertensive", "pressure"])
    if any(k in q_lower for k in ("cancer", "carcinoma", "tumor", "tumour", "oncology", "chemo")):
        extras.extend(["cancer", "oncology", "malignancy", "staging"])
    if any(k in q_lower for k in ("vaccine", "immunization", "immunisation", "vaccination")):
        extras.extend(["immunization", "vaccine", "vaccination"])
    # Preserve order while deduplicating
    seen = set(tokens)
    for e in extras:
        if e not in seen:
            tokens.append(e)
            seen.add(e)
    return tokens


def _format_structured_epfl_excerpt(doc: Dict[str, Any]) -> str:
    """Format a structured EPFL Guideline JSON record into high-signal clinical text."""
    parts: List[str] = []
    title = doc.get("title") or doc.get("condition_name") or "Clinical Guideline"
    src = doc.get("source") or "EPFL Global"
    parts.append(f"{title} ({src})")
    if doc.get("introduction"):
        parts.append(f"Overview: {doc['introduction'][:400]}")
    pico = doc.get("pico_elements") or {}
    if isinstance(pico, dict) and pico.get("population"):
        parts.append(
            f"PICO: P={pico.get('population')} | I={pico.get('intervention')} | "
            f"C={pico.get('comparison') or 'N/A'} | O={pico.get('outcome')}"
        )
    for key, label in (
        ("clinical_features", "Clinical Features"),
        ("investigations", "Investigations"),
        ("safety_alerts", "Safety Alerts"),
        ("contraindications", "Contraindications"),
    ):
        items = doc.get(key) or []
        if items:
            parts.append(f"{label}: {'; '.join(str(x) for x in items[:8])}")
    tp = doc.get("treatment_plan") or {}
    if isinstance(tp, dict):
        for key, label in (
            ("goals", "Goals"),
            ("drug", "Drug Therapy"),
            ("non_drug", "Non-Drug"),
            ("monitoring", "Monitoring"),
        ):
            items = tp.get(key) or []
            if items:
                parts.append(f"{label}: {'; '.join(str(x) for x in items[:8])}")
    return "\n".join(parts)[:2400]


class _GuidelineBM25Index:
    """
    In-memory Okapi BM25 index with automatic staleness detection.
    Refreshes only when NSTG/EPFL file counts or `all_guidelines.jsonl` mtime/size change.
    """

    def __init__(self) -> None:
        self._signature: Optional[Tuple[int, int, float, int, float, int, int]] = None
        self._docs: List[Dict[str, Any]] = []
        self._tf: List[Counter] = []
        self._doc_lens: List[int] = []
        self._idf: Dict[str, float] = {}
        self._avgdl: float = 1.0

    def _current_signature(self) -> Tuple[int, int, float, int, float, int, int]:
        nstg_n = sum(1 for _ in NSTG_RAW_DIR.glob("*.txt")) if NSTG_RAW_DIR.exists() else 0
        epfl_txt_n = sum(1 for _ in EPFL_RAW_DIR.glob("*.txt")) if EPFL_RAW_DIR.exists() else 0
        nstg_json = NSTG_RAW_DIR.parent / "all_guidelines_complete.json"
        if nstg_json.exists():
            nstg_stat = nstg_json.stat()
            nstg_mtime, nstg_size = nstg_stat.st_mtime, nstg_stat.st_size
        else:
            nstg_mtime, nstg_size = 0.0, 0
        if EPFL_JSONL.exists():
            st = EPFL_JSONL.stat()
            epfl_mtime, epfl_size = st.st_mtime, st.st_size
        else:
            epfl_mtime, epfl_size = 0.0, 0
        return (
            nstg_n,
            epfl_txt_n,
            nstg_mtime,
            nstg_size,
            epfl_mtime,
            epfl_size,
            guideline_store.revision(),
        )

    def _ensure_fresh(self) -> None:
        sig = self._current_signature()
        if sig == self._signature and self._docs:
            return
        self._build(sig)

    def _build(self, sig: Tuple[int, int, float, int, float, int, int]) -> None:
        docs: List[Dict[str, Any]] = []
        tfs: List[Counter] = []
        structured_by_title: Dict[str, List[Dict[str, Any]]] = {}
        for record in _load_nstg_structured_records():
            title_key = _normalize_title(
                record.get("condition_name") or record.get("title") or ""
            )
            if title_key:
                structured_by_title.setdefault(title_key, []).append(record)
        structured_seen: Counter = Counter()

        # 1. Index NSTG 2022 raw text files
        if NSTG_RAW_DIR.exists():
            for fp in sorted(NSTG_RAW_DIR.glob("*.txt")):
                try:
                    preview = fp.read_text(encoding="utf-8", errors="ignore")[:3000]
                except Exception:
                    continue
                title = fp.stem.replace("_", " ").title()
                title_key = _normalize_title(fp.stem)
                matching_records = structured_by_title.get(title_key, [])
                structured_index = structured_seen[title_key]
                structured_seen[title_key] += 1
                structured_record = (
                    matching_records[structured_index]
                    if structured_index < len(matching_records)
                    else None
                )
                structured_text = _format_structured_guideline(structured_record or {})
                indexed_text = "\n".join(part for part in (preview, structured_text) if part)
                title_toks = _tokenize(title)
                body_toks = _tokenize(indexed_text)
                tf = Counter(body_toks)
                for t in title_toks:
                    tf[t] += 3  # Title boost
                docs.append({
                    "id": f"nstg_{fp.stem.lower().replace(' ', '_')}",
                    "record_id": f"nstg-file:{fp.name}",
                    "title": title,
                    "dataset": "nstg",
                    "dataset_label": "🇳🇬 NSTG 2022 (Nigerian National)",
                    "source": "Nigerian Standard Treatment Guidelines (NSTG 2022)",
                    "jurisdiction": "Nigeria (National Standard)",
                    "excerpt": indexed_text.strip(),
                })
                tfs.append(tf)

        # 2. Index structured EPFL JSONL (growing live from epfl_processor.py)
        seen_epfl_titles = set()
        if EPFL_JSONL.exists():
            try:
                with open(EPFL_JSONL, "r", encoding="utf-8") as f:
                    for idx, line in enumerate(f):
                        if not line.strip():
                            continue
                        try:
                            rec = json.loads(line)
                        except json.JSONDecodeError as exc:
                            logger.warning(
                                "Skipping malformed EPFL JSONL record at line %d: %s",
                                idx + 1,
                                exc,
                            )
                            continue
                        raw_title = str(rec.get("title") or "").strip()
                        title = (
                            rec.get("condition_name") or f"EPFL Guideline {idx}"
                            if raw_title.lower() in ("", "none", "null", "nan", "n/a")
                            else raw_title
                        )
                        seen_epfl_titles.add(title.lower().strip())
                        excerpt = _format_structured_epfl_excerpt(rec)

                        tp = rec.get("treatment_plan") or {}
                        high_signal = " ".join(
                            str(x)
                            for x in (
                                (rec.get("clinical_features") or [])
                                + (rec.get("investigations") or [])
                                + (tp.get("drug") or [] if isinstance(tp, dict) else [])
                                + (rec.get("safety_alerts") or [])
                            )
                        )
                        tf = Counter(_tokenize(excerpt))
                        for t in _tokenize(f"{title} {rec.get('condition_name') or ''}"):
                            tf[t] += 4
                        for t in _tokenize(high_signal):
                            tf[t] += 1

                        slug = re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_")
                        docs.append({
                            "id": f"epfl_{slug}_{idx}",
                            "record_id": f"epfl-jsonl:{idx + 1}",
                            "title": title,
                            "dataset": "epfl",
                            "dataset_label": f"🌐 EPFL Global ({rec.get('source') or 'International'})",
                            "source": f"EPFL-LLM Global Guidelines ({rec.get('source') or 'International'})",
                            "jurisdiction": "International / Global Practice",
                            "evidence_level": rec.get("evidence_level"),
                            "recommendation_grade": rec.get("recommendation_grade"),
                            "source_url": rec.get("source_url"),
                            "excerpt": excerpt,
                        })
                        tfs.append(tf)
            except Exception as exc:
                logger.warning(f"Error reading {EPFL_JSONL}: {exc}")

        # 3. Also index curated hand-crafted EPFL .txt files not already in JSONL
        if EPFL_RAW_DIR.exists():
            for fp in EPFL_RAW_DIR.glob("*.txt"):
                clean_title = fp.stem.split("(")[0].replace("_", " ").strip().title()
                if clean_title.lower() in seen_epfl_titles:
                    continue
                try:
                    preview = fp.read_text(encoding="utf-8", errors="ignore")[:3000]
                except Exception:
                    continue
                tf = Counter(_tokenize(preview))
                for t in _tokenize(fp.stem):
                    tf[t] += 4
                docs.append({
                    "id": f"epfl_{fp.stem.lower().replace(' ', '_')}",
                    "record_id": f"epfl-file:{fp.name}",
                    "title": fp.stem.replace("_", " ").title(),
                    "dataset": "epfl",
                    "dataset_label": "🌐 EPFL Global Guideline",
                    "source": "EPFL-LLM Global Clinical Guidelines (WHO / ESC / NICE / GINA)",
                    "jurisdiction": "International / Global Practice",
                    "excerpt": preview.strip(),
                })
                tfs.append(tf)

        docs, tfs = _apply_guideline_changes(docs, tfs)

        # Compute Okapi BM25 IDF across corpus
        n_docs = len(docs)
        df: Counter = Counter()
        doc_lens: List[int] = []
        for tf in tfs:
            doc_lens.append(sum(tf.values()) or 1)
            for term in tf:
                df[term] += 1

        idf = {
            term: math.log(1.0 + (n_docs - freq + 0.5) / (freq + 0.5))
            for term, freq in df.items()
        }

        self._docs = docs
        self._tf = tfs
        self._doc_lens = doc_lens
        self._idf = idf
        self._avgdl = (sum(doc_lens) / n_docs) if n_docs else 1.0
        self._signature = sig

    def search(self, query: str, top_k: int = 5, dataset_filter: Optional[str] = None) -> List[Dict[str, Any]]:
        self._ensure_fresh()
        q_tokens = _expand_clinical_query(query)
        if not q_tokens or not self._docs:
            return []

        k1 = 1.5
        b = 0.75
        scored: List[Tuple[float, int]] = []

        for idx, doc in enumerate(self._docs):
            if dataset_filter and doc["dataset"] != dataset_filter:
                continue
            tf = self._tf[idx]
            dl = self._doc_lens[idx]
            score = 0.0
            for term in q_tokens:
                f = tf.get(term, 0)
                if f == 0:
                    continue
                idf = self._idf.get(term, 0.0)
                denom = f + k1 * (1.0 - b + b * (dl / self._avgdl))
                score += idf * ((f * (k1 + 1.0)) / denom)
            if score > 0.0:
                if doc["dataset"] == "epfl":
                    score *= 1.05  # Slight priority for structured global consensus
                scored.append((score, idx))

        scored.sort(key=lambda x: x[0], reverse=True)
        if not scored:
            return []
        top_score = scored[0][0]
        min_score = max(2.0, top_score * 0.30)
        out: List[Dict[str, Any]] = []
        for score, idx in scored:
            if score < min_score or len(out) >= top_k:
                break
            item = dict(self._docs[idx])
            item["match_relevance_score"] = round(score, 3)
            out.append(item)
        return out


_BM25_INDEX = _GuidelineBM25Index()
_RAG_PIPELINE: Optional[Any] = None


def _normalize_title(value: str) -> str:
    value = re.sub(r"_\d+$", "", str(value).strip().lower())
    return re.sub(r"[^a-z0-9]+", " ", value).strip()


def _load_nstg_structured_records() -> List[Dict[str, Any]]:
    path = NSTG_RAW_DIR.parent / "all_guidelines_complete.json"
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("Could not load structured NSTG records from %s: %s", path, exc)
        return []
    records = data.get("guidelines", []) if isinstance(data, dict) else data
    return records if isinstance(records, list) else []


def _format_structured_guideline(record: Dict[str, Any]) -> str:
    parts = [
        str(record.get("title") or ""),
        str(record.get("condition_name") or ""),
        str(record.get("introduction") or ""),
    ]
    pico = record.get("pico_elements") or {}
    if isinstance(pico, dict):
        parts.extend(
            str(pico.get(key) or "")
            for key in ("population", "intervention", "comparison", "outcome")
        )
    for key in (
        "clinical_features",
        "investigations",
        "differential_diagnoses",
        "complications",
        "prevention",
        "contraindications",
        "safety_alerts",
    ):
        value = record.get(key) or []
        if isinstance(value, list):
            parts.extend(str(item) for item in value)
        else:
            parts.append(str(value))
    treatment = record.get("treatment_plan") or {}
    if isinstance(treatment, dict):
        for value in treatment.values():
            if isinstance(value, list):
                parts.extend(str(item) for item in value)
            elif value:
                parts.append(str(value))
    return " ".join(part for part in parts if part)


def _guideline_text(record: Dict[str, Any]) -> str:
    return str(record.get("full_text") or _format_structured_guideline(record))


def _apply_guideline_changes(
    docs: List[Dict[str, Any]],
    tfs: List[Counter],
) -> Tuple[List[Dict[str, Any]], List[Counter]]:
    changes = guideline_store.list_changes()
    effective_docs: List[Dict[str, Any]] = []
    effective_tfs: List[Counter] = []
    consumed = set()

    for document, term_frequencies in zip(docs, tfs):
        record_id = document.get("record_id", "")
        change = changes.get(record_id)
        if change and change["operation"] == "delete":
            consumed.add(record_id)
            continue
        if change and change["operation"] == "upsert":
            payload = change["payload"]
            document = {
                **document,
                "title": payload.get("title") or payload.get("condition_name") or document["title"],
                "source": payload.get("source") or document.get("source"),
                "source_url": payload.get("source_url") or document.get("source_url"),
                "excerpt": _guideline_text(payload)[:3000],
            }
            term_frequencies = Counter(_tokenize(document["excerpt"]))
            for token in _tokenize(document["title"]):
                term_frequencies[token] += 4
            consumed.add(record_id)
        effective_docs.append(document)
        effective_tfs.append(term_frequencies)

    for record_id, change in changes.items():
        if record_id in consumed or change["operation"] != "upsert":
            continue
        payload = change["payload"]
        title = payload.get("title") or payload.get("condition_name") or "Clinical Guideline"
        excerpt = _guideline_text(payload)[:3000]
        term_frequencies = Counter(_tokenize(excerpt))
        for token in _tokenize(title):
            term_frequencies[token] += 4
        effective_docs.append({
            "id": record_id.replace(":", "_"),
            "record_id": record_id,
            "title": title,
            "dataset": change["dataset"],
            "dataset_label": (
                "🇳🇬 NSTG 2022 (Nigerian National)"
                if change["dataset"] == "nstg"
                else "🌐 EPFL Global"
            ),
            "source": payload.get("source") or (
                "NSTG 2022" if change["dataset"] == "nstg" else "EPFL Global"
            ),
            "jurisdiction": (
                "Nigeria (National Standard)"
                if change["dataset"] == "nstg"
                else "International / Global Practice"
            ),
            "source_url": payload.get("source_url"),
            "excerpt": excerpt,
        })
        effective_tfs.append(term_frequencies)

    return effective_docs, effective_tfs


def search_clinical_guidelines(
    query: str,
    top_k: int = 5,
    dataset_filter: Optional[str] = None
) -> Dict[str, Any]:
    """
    Search clinical guidelines (Nigerian Standard Treatment Guidelines - NSTG and EPFL global datasets).
    Attempts vector retrieval via Chroma RAG first; falls back to cached Okapi BM25 + structured JSONL index.
    """
    # Keep local changes visible until the persisted vectors include them.
    try:
        if guideline_store.revision():
            raise RuntimeError(
                "Local guideline changes are active; using the refreshed BM25 index."
            )
        global _RAG_PIPELINE
        import sys
        if str(RAG_DIR) not in sys.path:
            sys.path.insert(0, str(RAG_DIR))

        if _RAG_PIPELINE is None:
            from rag_pipeline import MedicalRAGPipeline

            _RAG_PIPELINE = MedicalRAGPipeline()

        _RAG_PIPELINE.verify_index()
        where_filter = {"dataset": dataset_filter} if dataset_filter else None
        ids, docs, metas, dists = _RAG_PIPELINE.retrieve_guidelines(
            query=query,
            top_k=top_k,
            where=where_filter,
        )

        results = []
        for i in range(len(ids)):
            results.append({
                "id": ids[i],
                "record_id": metas[i].get("record_id", ids[i]),
                "title": metas[i].get("title", "Clinical Guideline"),
                "dataset": metas[i].get("dataset", "nstg"),
                "source": metas[i].get("source", "Standard Treatment Guidelines"),
                "excerpt": docs[i][:1500] if isinstance(docs[i], str) else str(docs[i]),
                "score_or_distance": float(dists[i]) if i < len(dists) else 0.0,
            })
        if results:
            return {
                "status": "success",
                "retrieval_method": "vector_semantic_search",
                "query": query,
                "count": len(results),
                "guidelines": results,
            }
    except Exception as exc:
        logger.info(f"Vector RAG retrieval unavailable ({exc}). Using cached BM25 structured index.")

    # 2. High-speed Cached Okapi BM25 + Structured JSONL Index
    results = _BM25_INDEX.search(query=query, top_k=top_k, dataset_filter=dataset_filter)
    return {
        "status": "success",
        "retrieval_method": "cached_bm25_structured_index",
        "query": query,
        "count": len(results),
        "guidelines": results,
    }


def search_biomedical_literature(query: str, max_results: int = 5) -> Dict[str, Any]:
    """
    Search PubMed / Europe PMC for peer-reviewed biomedical literature and clinical trials.

    Args:
        query: Clinical research query (e.g. 'SGLT2 inhibitors in heart failure with preserved ejection fraction').
        max_results: Maximum number of articles to return (default: 5).

    Returns:
        Dict containing literature articles with title, authors, DOI, PMCID, and abstract.
    """
    import urllib.request
    import urllib.parse

    base_url = "https://www.europepmc.org/rest/search"
    params = {
        "query": query,
        "fl": "title,authorString,doi,pmcid,abstractText,pubYear,journalTitle",
        "rows": max_results,
        "wt": "json"
    }
    url = f"{base_url}?{urllib.parse.urlencode(params)}"

    try:
        req = urllib.request.Request(url, headers={"User-Agent": "VogueVital-CDSS/1.0", "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as response:
            if response.status == 200:
                data = json.loads(response.read().decode("utf-8"))
                result_list = data.get("resultList", {}).get("result", [])
                articles = []
                for item in result_list:
                    articles.append({
                        "title": item.get("title", ""),
                        "authors": item.get("authorString", ""),
                        "journal": item.get("journalTitle", ""),
                        "year": item.get("pubYear", ""),
                        "doi": item.get("doi", ""),
                        "pmcid": item.get("pmcid", ""),
                        "abstract": item.get("abstractText", "Abstract not directly available via open search index.")
                    })
                return {
                    "status": "success",
                    "query": query,
                    "count": len(articles),
                    "articles": articles
                }
    except Exception as exc:
        logger.warning(f"Europe PMC search query failed: {exc}")

    # Fallback response if network is offline or sandboxed
    return {
        "status": "partial_offline",
        "query": query,
        "count": 0,
        "message": "Biomedical web literature search is offline or restricted. Use local guidelines or check network access.",
        "articles": []
    }


def explain_medical_term(term: str) -> Dict[str, Any]:
    """
    Provide plain language explanation of medical terminology for patient education and health literacy.

    Args:
        term: Medical term (e.g. 'myocardial infarction', 'atrial fibrillation', 'troponin', 'hypertension').

    Returns:
        Dict containing plain-language explanation, layman analogy, and clinical context.
    """
    term_clean = term.strip().lower()

    glossary = {
        "myocardial infarction": {
            "plain_name": "Heart Attack",
            "explanation": "A medical emergency where blood supply to a part of the heart muscle is suddenly blocked, typically by a blood clot.",
            "analogy": "Like a blocked fuel line causing an engine cylinder to stop receiving fuel.",
            "patient_guidance": "Requires immediate emergency medical care. Do not drive yourself to the hospital."
        },
        "hypertension": {
            "plain_name": "High Blood Pressure",
            "explanation": "A long-term condition where the force of blood pumping against artery walls is consistently too high.",
            "analogy": "Like running high pressure through garden hoses for years, causing wear and tear.",
            "patient_guidance": "Often has no early symptoms ('silent killer'). Managed with diet, exercise, and daily medications."
        },
        "atrial fibrillation": {
            "plain_name": "AFib / Irregular Heart Rhythm",
            "explanation": "An irregular and often very fast heartbeat in the upper heart chambers that can lead to blood clots, stroke, or heart failure.",
            "analogy": "Instead of a steady, synchronized drumbeat, the top chambers quiver irregularly like jelly.",
            "patient_guidance": "Patients may need blood thinners (anticoagulants) to prevent blood clots from forming and traveling to the brain."
        },
        "pulmonary embolism": {
            "plain_name": "Blood Clot in the Lungs",
            "explanation": "A blockage in one of the pulmonary arteries in the lungs, usually caused by blood clots that travel to the lungs from deep veins in the legs (DVT).",
            "analogy": "A clogged pipe preventing oxygen from entering the bloodstream.",
            "patient_guidance": "Life-threatening emergency. Watch for sudden shortness of breath, sharp chest pain when breathing in, and coughing blood."
        },
        "troponin": {
            "plain_name": "Heart Muscle Damage Marker",
            "explanation": "A family of proteins found in heart muscle cells. When heart muscle is injured (such as during a heart attack), troponin leaks into the blood.",
            "analogy": "Like smoke leaking out of an engine indicating internal friction or fire.",
            "patient_guidance": "Blood tests measure troponin levels over several hours to confirm or rule out a heart attack."
        },
        "diabetes mellitus": {
            "plain_name": "High Blood Sugar",
            "explanation": "A metabolic disease characterized by elevated blood glucose levels resulting from defects in insulin secretion, insulin action, or both.",
            "analogy": "Like having fuel in the tank (sugar in the blood) that can't get into the engine cells because the key (insulin) doesn't work.",
            "patient_guidance": "Monitored with HbA1c tests; managed with balanced meals, physical activity, and oral medications or insulin."
        }
    }

    if term_clean in glossary:
        entry = glossary[term_clean]
        return {
            "term": term,
            "plain_language_name": entry["plain_name"],
            "explanation": entry["explanation"],
            "analogy": entry["analogy"],
            "guidance": entry["patient_guidance"],
            "source": "VogueVital Health Literacy Engine"
        }

    return {
        "term": term,
        "plain_language_name": term.title(),
        "explanation": f"Medical term '{term}'. Consult your clinical team or specialist for individualized counseling.",
        "analogy": "N/A",
        "guidance": "Discuss with your healthcare provider for clinical interpretation.",
        "source": "VogueVital Medical Directory"
    }
