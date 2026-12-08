"""
Clinical Guidelines MCP Resource Providers.
Exposes structured clinical practice guidelines via standardized URIs, clearly
delineating between Nigerian Standard Treatment Guidelines (NSTG 2022) and
EPFL-LLM Global Guidelines (WHO, NICE, ESC, ACC/AHA, GINA, ADA).
"""
from collections import Counter
import json
from pathlib import Path
import re
from typing import Dict, Any, List, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
NSTG_RAW_DIR = PROJECT_ROOT / "1_structured_medical_data" / "guidelines" / "nstg" / "raw text"
EPFL_RAW_DIR = PROJECT_ROOT / "1_structured_medical_data" / "guidelines" / "epfl"
EPFL_JSONL = EPFL_RAW_DIR / "all_guidelines.jsonl"


def _load_epfl_jsonl_records() -> List[Dict[str, Any]]:
    """Load structured EPFL guidelines from all_guidelines.jsonl if present."""
    if not EPFL_JSONL.exists():
        return []
    records: List[Dict[str, Any]] = []
    try:
        with open(EPFL_JSONL, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    try:
                        records.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue
    except Exception:
        return []
    return records


def get_guidelines_summary() -> Dict[str, Any]:
    """
    Returns summary statistics of available clinical guideline repositories,
    clearly delineating between Nigerian National Guidelines and EPFL Global Guidelines.
    """
    nstg_count = len(list(NSTG_RAW_DIR.glob("*.txt"))) if NSTG_RAW_DIR.exists() else 0

    epfl_txt_count = len(list(EPFL_RAW_DIR.glob("*.txt"))) if EPFL_RAW_DIR.exists() else 0
    epfl_records = _load_epfl_jsonl_records()
    source_breakdown = dict(Counter(r.get("source") or "EPFL Global" for r in epfl_records))
    epfl_count = max(epfl_txt_count, len(epfl_records))

    chroma_db_dir = PROJECT_ROOT / "2_multimodal_medical_rag" / "chroma_db"
    has_chroma = chroma_db_dir.exists() and any(chroma_db_dir.iterdir())

    return {
        "repository_name": "VogueVital Clinical Knowledge Base",
        "total_clinical_guidelines": nstg_count + epfl_count,
        "nigerian_standard_treatment_guidelines_count": nstg_count,
        "epfl_global_guidelines_count": epfl_count,
        "epfl_structured_jsonl_count": len(epfl_records),
        "epfl_source_breakdown": source_breakdown,
        "chroma_vector_db_active": has_chroma,
        "primary_focus": "Dual-tier evidence-grounded clinical decision support with clear regional and international delineation",
        "standard": "NSTG 2022 (National) & EPFL Global Guidelines (International)",
        "delineated_repositories": [
            {
                "id": "nstg",
                "name": "Nigerian Standard Treatment Guidelines (NSTG 2022)",
                "jurisdiction": "Nigeria / West Africa (National Standard)",
                "issuing_authority": "Federal Ministry of Health Nigeria",
                "guidelines_count": nstg_count,
                "scope": "Primary, Secondary, and Tertiary Care in resource-relevant clinical settings",
                "uri_pattern": "guidelines://nstg/{condition_slug}"
            },
            {
                "id": "epfl",
                "name": "EPFL-LLM Global Clinical Guidelines",
                "jurisdiction": "International / Global Practice",
                "issuing_authority": "WHO, NICE, CDC, CCO, CMA, ESC, ACC/AHA, GINA, ADA",
                "guidelines_count": epfl_count,
                "source_breakdown": source_breakdown,
                "scope": "International tertiary standard of care, organ-protective pharmacotherapy, advanced resuscitation",
                "uri_pattern": "guidelines://epfl/{condition_slug}"
            }
        ],
        "uri_patterns": [
            "guidelines://summary",
            "guidelines://catalog",
            "guidelines://nstg/{condition_slug}",
            "guidelines://epfl/{condition_slug}"
        ]
    }


def get_guidelines_catalog(
    dataset_filter: Optional[str] = None,
    search: Optional[str] = None,
    limit: Optional[int] = None,
    offset: int = 0,
) -> Dict[str, Any]:
    """
    Returns the catalog of indexed clinical guidelines, clearly delineating dataset source.

    Args:
        dataset_filter: 'nstg' for Nigerian guidelines, 'epfl' for global guidelines, or None for all.
        search: Optional substring filter across condition/title/authority.
        limit: Optional max items to return for pagination.
        offset: Pagination offset (default: 0).
    """
    catalog: List[Dict[str, Any]] = []

    # 1. Nigerian Standard Treatment Guidelines (NSTG 2022)
    if dataset_filter in (None, "nstg") and NSTG_RAW_DIR.exists():
        for f in sorted(NSTG_RAW_DIR.glob("*.txt")):
            slug = re.sub(r"[^a-zA-Z0-9]+", "-", f.stem.lower()).strip("-")
            catalog.append({
                "condition": f.stem.replace("_", " ").title(),
                "slug": slug,
                "dataset": "nstg",
                "dataset_label": "🇳🇬 Nigerian National Standard (NSTG 2022)",
                "jurisdiction": "Nigeria (National)",
                "issuing_authority": "Federal Ministry of Health Nigeria",
                "uri": f"guidelines://nstg/{slug}"
            })

    # 2. EPFL Global Guidelines (.txt files + structured JSONL)
    if dataset_filter in (None, "epfl") and EPFL_RAW_DIR.exists():
        seen_slugs = set()
        for f in sorted(EPFL_RAW_DIR.glob("*.txt")):
            slug = re.sub(r"[^a-zA-Z0-9]+", "-", f.stem.lower()).strip("-")
            seen_slugs.add(slug)
            clean_title = f.stem.split("(")[0].strip().title()
            auth = f.stem.split("(")[1].replace(")", "").strip() if "(" in f.stem else "Global Consensus"
            catalog.append({
                "condition": clean_title,
                "full_title": f.stem,
                "slug": slug,
                "dataset": "epfl",
                "dataset_label": f"🌐 EPFL Global Guideline ({auth})",
                "jurisdiction": "International / Global",
                "issuing_authority": auth,
                "uri": f"guidelines://epfl/{slug}"
            })

        for rec in _load_epfl_jsonl_records():
            raw_title = str(rec.get("title") or "").strip()
            title = (
                rec.get("condition_name") or "Clinical Guideline"
                if raw_title.lower() in ("", "none", "null", "nan", "n/a")
                else raw_title
            )
            auth = rec.get("source") or "Global Consensus"
            slug = re.sub(r"[^a-zA-Z0-9]+", "-", f"{title} {auth}".lower()).strip("-")
            if slug in seen_slugs:
                continue
            seen_slugs.add(slug)
            catalog.append({
                "condition": title,
                "full_title": f"{title} ({auth})",
                "slug": slug,
                "dataset": "epfl",
                "dataset_label": f"🌐 EPFL Global Guideline ({auth})",
                "jurisdiction": "International / Global",
                "issuing_authority": auth,
                "uri": f"guidelines://epfl/{slug}"
            })

    if search:
        q = search.strip().lower()
        catalog = [
            c for c in catalog
            if q in c.get("condition", "").lower()
            or q in c.get("issuing_authority", "").lower()
            or q in c.get("slug", "").lower()
        ]

    total_count = len(catalog)
    nstg_count = sum(1 for c in catalog if c["dataset"] == "nstg")
    epfl_count = sum(1 for c in catalog if c["dataset"] == "epfl")

    if offset or limit is not None:
        end = (offset + limit) if limit is not None else None
        catalog = catalog[offset:end]

    return {
        "total_conditions": total_count,
        "dataset_filter": dataset_filter or "all",
        "nstg_count": nstg_count,
        "epfl_count": epfl_count,
        "catalog": catalog
    }


def get_nstg_guideline(condition_slug: str) -> Dict[str, Any]:
    """Retrieve full Nigerian Standard Treatment Guideline document."""
    return _read_guideline_from_dir(NSTG_RAW_DIR, condition_slug, "NSTG 2022", "guidelines://nstg/")


def _format_epfl_record_text(rec: Dict[str, Any]) -> str:
    """Format a structured EPFL JSONL record into readable clinical markdown."""
    title = rec.get("title") or rec.get("condition_name") or "Clinical Guideline"
    if str(title).strip().lower() in ("", "none", "null", "nan"):
        title = rec.get("condition_name") or "Clinical Guideline"
    src = rec.get("source") or "EPFL Global"
    lines = [
        f"# {title}",
        f"**Source:** {src} | **Evidence:** {rec.get('evidence_level', 'N/A')} | **Grade:** {rec.get('recommendation_grade', 'N/A')}",
        "",
    ]
    if rec.get("introduction"):
        lines += ["## Introduction", rec["introduction"], ""]
    pico = rec.get("pico_elements") or {}
    if isinstance(pico, dict) and pico.get("population"):
        lines += [
            "## PICO Framework",
            f"- **Population:** {pico.get('population')}",
            f"- **Intervention:** {pico.get('intervention')}",
            f"- **Comparison:** {pico.get('comparison') or 'N/A'}",
            f"- **Outcome:** {pico.get('outcome')}",
            "",
        ]
    for key, heading in (
        ("clinical_features", "## Clinical Features"),
        ("investigations", "## Investigations"),
        ("differential_diagnoses", "## Differential Diagnoses"),
        ("complications", "## Complications"),
        ("prevention", "## Prevention"),
        ("contraindications", "## Contraindications"),
        ("safety_alerts", "## Safety Alerts"),
    ):
        items = rec.get(key) or []
        if items:
            lines += [heading, *(f"- {i}" for i in items), ""]
    tp = rec.get("treatment_plan") or {}
    if isinstance(tp, dict) and any(tp.values()):
        lines.append("## Treatment Plan")
        for key, label in (
            ("goals", "Goals"),
            ("drug", "Drug Therapy"),
            ("non_drug", "Non-Drug Interventions"),
            ("supportive_measures", "Supportive Measures"),
            ("adverse_reactions", "Adverse Reactions"),
            ("monitoring", "Monitoring"),
        ):
            items = tp.get(key) or []
            if items:
                lines += [f"### {label}", *(f"- {i}" for i in items), ""]
    if rec.get("source_url"):
        lines.append(f"**Source URL:** {rec['source_url']}")
    return "\n".join(lines)


def get_epfl_guideline(condition_slug: str) -> Dict[str, Any]:
    """Retrieve full EPFL Global Clinical Guideline document (from .txt or all_guidelines.jsonl)."""
    res = _read_guideline_from_dir(EPFL_RAW_DIR, condition_slug, "EPFL Global Guidelines", "guidelines://epfl/")
    if "error" not in res:
        return res

    target = condition_slug.lower().replace("-", " ").replace("_", " ").strip()
    for rec in _load_epfl_jsonl_records():
        raw_title = str(rec.get("title") or "").strip()
        title = rec.get("condition_name") or "Clinical Guideline" if raw_title.lower() in ("", "none", "null", "nan") else raw_title
        auth = rec.get("source") or "Global Consensus"
        slug_clean = re.sub(r"[^a-zA-Z0-9]+", " ", f"{title} {auth}".lower()).strip()
        title_clean = re.sub(r"[^a-zA-Z0-9]+", " ", str(title).lower()).strip()
        if target == slug_clean or target == title_clean or target in slug_clean or target in title_clean:
            return {
                "condition": str(title),
                "slug": condition_slug,
                "dataset": "EPFL Global Guidelines",
                "jurisdiction": "International / Global Practice",
                "issuing_authority": auth,
                "uri": f"guidelines://epfl/{condition_slug}",
                "source_file": "all_guidelines.jsonl",
                "full_text": _format_epfl_record_text(rec),
            }
    return res


def get_guideline_by_uri(uri: str) -> Dict[str, Any]:
    """Retrieve guideline from any supported URI pattern."""
    if uri.startswith("guidelines://epfl/"):
        slug = uri.replace("guidelines://epfl/", "").strip()
        return get_epfl_guideline(slug)
    elif uri.startswith("guidelines://nstg/"):
        slug = uri.replace("guidelines://nstg/", "").strip()
        return get_nstg_guideline(slug)
    
    # Fallback search both
    slug = uri.replace("guidelines://", "").strip()
    nstg_res = get_nstg_guideline(slug)
    if "error" not in nstg_res:
        return nstg_res
    return get_epfl_guideline(slug)


def _read_guideline_from_dir(directory: Path, condition_slug: str, dataset_name: str, uri_prefix: str) -> Dict[str, Any]:
    """Helper to locate and read a guideline file by slug or title match."""
    if not directory.exists():
        return {
            "error": f"Guideline directory '{directory.name}' not found.",
            "condition_slug": condition_slug
        }

    target = condition_slug.lower().replace("-", " ").replace("_", " ").strip()
    
    # Pass 1: exact clean match
    for f in directory.glob("*.txt"):
        stem_clean = re.sub(r"[^a-zA-Z0-9]+", " ", f.stem.lower()).strip()
        if stem_clean == target or target in stem_clean or stem_clean in target:
            try:
                with open(f, "r", encoding="utf-8", errors="ignore") as fp:
                    content = fp.read()
                
                jurisdiction = "Nigeria (National Standard)" if "NSTG" in dataset_name else "International / Global Practice"
                return {
                    "condition": f.stem.replace("_", " ").title(),
                    "slug": condition_slug,
                    "dataset": dataset_name,
                    "jurisdiction": jurisdiction,
                    "uri": f"{uri_prefix}{condition_slug}",
                    "source_file": f.name,
                    "full_text": content
                }
            except Exception as exc:
                return {"error": f"Failed reading guideline: {exc}"}

    return {
        "error": f"No guideline found matching slug '{condition_slug}' in {dataset_name}.",
        "suggestion": "Check 'guidelines://catalog' for available condition slugs."
    }
