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

from clinical_engine.guideline_store import guideline_store

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
NSTG_RAW_DIR = PROJECT_ROOT / "1_structured_medical_data" / "guidelines" / "nstg" / "raw text"
NSTG_COMPLETE_JSON = PROJECT_ROOT / "1_structured_medical_data" / "guidelines" / "nstg" / "all_guidelines_complete.json"
EPFL_RAW_DIR = PROJECT_ROOT / "1_structured_medical_data" / "guidelines" / "epfl"
EPFL_JSONL = EPFL_RAW_DIR / "all_guidelines.jsonl"


def _load_epfl_jsonl_records() -> List[Dict[str, Any]]:
    """Load structured EPFL guidelines from all_guidelines.jsonl if present."""
    if not EPFL_JSONL.exists():
        return []
    records: List[Dict[str, Any]] = []
    try:
        with open(EPFL_JSONL, "r", encoding="utf-8") as f:
            for line_number, line in enumerate(f, 1):
                if line.strip():
                    try:
                        record = json.loads(line)
                        record["_record_id"] = f"epfl-jsonl:{line_number}"
                        records.append(record)
                    except json.JSONDecodeError:
                        continue
    except Exception:
        return []
    return records


def _epfl_record_identity(record: Dict[str, Any]) -> tuple[str, str, str]:
    """Return the catalog title, source, and deduplication slug for an EPFL record."""
    raw_title = str(record.get("title") or "").strip()
    title = (
        record.get("condition_name") or "Clinical Guideline"
        if raw_title.lower() in ("", "none", "null", "nan", "n/a")
        else raw_title
    )
    source = record.get("source") or "Global Consensus"
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", f"{title} {source}".lower()).strip("-")
    return str(title), str(source), slug


def get_guidelines_summary() -> Dict[str, Any]:
    """
    Returns summary statistics of available clinical guideline repositories,
    clearly delineating between Nigerian National Guidelines and EPFL Global Guidelines.
    """
    nstg_count = len(list(NSTG_RAW_DIR.glob("*.txt"))) if NSTG_RAW_DIR.exists() else 0

    epfl_records = _load_epfl_jsonl_records()
    source_breakdown = dict(Counter(r.get("source") or "EPFL Global" for r in epfl_records))
    epfl_slugs = {
        re.sub(r"[^a-zA-Z0-9]+", "-", f.stem.lower()).strip("-")
        for f in EPFL_RAW_DIR.glob("*.txt")
    } if EPFL_RAW_DIR.exists() else set()
    for record in epfl_records:
        _, _, slug = _epfl_record_identity(record)
        epfl_slugs.add(slug)
    epfl_count = len(epfl_slugs)
    changes = guideline_store.list_changes()
    managed_additions = Counter(
        change["dataset"]
        for record_id, change in changes.items()
        if record_id.startswith("managed:") and change["operation"] == "upsert"
    )
    source_deletions = Counter(
        change["dataset"]
        for record_id, change in changes.items()
        if not record_id.startswith("managed:") and change["operation"] == "delete"
    )
    nstg_count = max(
        0,
        nstg_count + managed_additions["nstg"] - source_deletions["nstg"],
    )
    epfl_count = max(
        0,
        epfl_count + managed_additions["epfl"] - source_deletions["epfl"],
    )

    chroma_db_dir = PROJECT_ROOT / "2_multimodal_medical_rag" / "chroma_db"
    has_chroma = chroma_db_dir.exists() and any(chroma_db_dir.iterdir())

    return {
        "repository_name": "VogueVital Clinical Knowledge Base",
        "total_clinical_guidelines": nstg_count + epfl_count,
        "nigerian_standard_treatment_guidelines_count": nstg_count,
        "epfl_global_guidelines_count": epfl_count,
        "epfl_structured_jsonl_count": len(epfl_records),
        "managed_guideline_changes": len(changes),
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
                "id": f"nstg-file:{f.name}",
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
                "id": f"epfl-file:{f.name}",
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
            title, auth, slug = _epfl_record_identity(rec)
            if slug in seen_slugs:
                continue
            seen_slugs.add(slug)
            catalog.append({
                "id": rec.get("_record_id", f"epfl-jsonl:{len(catalog)}"),
                "condition": title,
                "full_title": f"{title} ({auth})",
                "slug": slug,
                "dataset": "epfl",
                "dataset_label": f"🌐 EPFL Global Guideline ({auth})",
                "jurisdiction": "International / Global",
                "issuing_authority": auth,
                "uri": f"guidelines://epfl/{slug}"
            })

    catalog = _apply_guideline_changes(catalog, dataset_filter)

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
    return _get_guideline_by_slug(condition_slug, "nstg")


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
    return _get_guideline_by_slug(condition_slug, "epfl")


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


def get_guideline_by_id(record_id: str) -> Dict[str, Any]:
    """Return one effective source or app-managed guideline by its stable ID."""
    change = guideline_store.get_change(record_id)
    if change:
        if change["operation"] == "delete":
            return {"error": "This guideline has been removed from the active knowledge base."}
        return _guideline_detail(record_id, change["dataset"], change["payload"])

    if record_id.startswith("nstg-file:"):
        filename = record_id.removeprefix("nstg-file:")
        directory = NSTG_RAW_DIR
        dataset = "nstg"
        dataset_name = "NSTG 2022"
        uri_prefix = "guidelines://nstg/"
    elif record_id.startswith("epfl-file:"):
        filename = record_id.removeprefix("epfl-file:")
        directory = EPFL_RAW_DIR
        dataset = "epfl"
        dataset_name = "EPFL Global Guidelines"
        uri_prefix = "guidelines://epfl/"
    else:
        filename = ""
        directory = Path()
        dataset = ""
        dataset_name = ""
        uri_prefix = ""

    if filename:
        if Path(filename).name != filename:
            return {"error": "Invalid guideline identifier."}
        path = directory / filename
        if not path.is_file():
            return {"error": "Guideline source record not found."}
        title = path.stem.replace("_", " ").title()
        slug = re.sub(r"[^a-zA-Z0-9]+", "-", title.lower()).strip("-")
        try:
            full_text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError as exc:
            return {"error": f"Failed reading guideline: {exc}"}
        payload = (
            _nstg_structured_record(path)
            if dataset == "nstg"
            else None
        ) or {
            "title": title,
            "condition_name": title,
            "source": "NSTG 2022" if dataset == "nstg" else "EPFL Global",
        }
        payload["full_text"] = full_text
        payload.setdefault("title", title)
        payload.setdefault("condition_name", title)
        payload.setdefault("source", "NSTG 2022" if dataset == "nstg" else "EPFL Global")
        return _guideline_detail(
            record_id,
            dataset,
            payload,
            slug=slug,
            dataset_name=dataset_name,
            uri_prefix=uri_prefix,
            source_file=filename,
        )

    if record_id.startswith("epfl-jsonl:"):
        try:
            target_line = int(record_id.removeprefix("epfl-jsonl:"))
        except ValueError:
            return {"error": "Invalid guideline identifier."}
        if target_line < 1:
            return {"error": "Invalid guideline identifier."}
        try:
            with EPFL_JSONL.open("r", encoding="utf-8") as file:
                for line_number, line in enumerate(file, 1):
                    if line_number == target_line:
                        if not line.strip():
                            break
                        record = json.loads(line)
                        record.pop("_record_id", None)
                        title = record.get("title") or record.get("condition_name") or "Clinical Guideline"
                        record["title"] = title
                        record["full_text"] = _format_epfl_record_text(record)
                        slug = re.sub(r"[^a-zA-Z0-9]+", "-", str(title).lower()).strip("-")
                        return _guideline_detail(
                            record_id,
                            "epfl",
                            record,
                            slug=slug,
                            source_file="all_guidelines.jsonl",
                        )
        except (OSError, json.JSONDecodeError) as exc:
            return {"error": f"Failed reading structured guideline: {exc}"}

    return {"error": "Guideline not found."}


def _nstg_structured_record(text_path: Path) -> Optional[Dict[str, Any]]:
    if not NSTG_COMPLETE_JSON.exists():
        return None
    try:
        data = json.loads(NSTG_COMPLETE_JSON.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    records = data.get("guidelines", []) if isinstance(data, dict) else data
    if not isinstance(records, list):
        return None

    title_key = _normalize_guideline_title(text_path.stem)
    matches = [
        record
        for record in records
        if isinstance(record, dict)
        and _normalize_guideline_title(
            record.get("condition_name") or record.get("title") or ""
        ) == title_key
    ]
    if not matches:
        return None

    occurrence = 0
    for candidate in sorted(NSTG_RAW_DIR.glob("*.txt")):
        if candidate.name == text_path.name:
            break
        if _normalize_guideline_title(candidate.stem) == title_key:
            occurrence += 1
    return dict(matches[min(occurrence, len(matches) - 1)])


def _normalize_guideline_title(value: str) -> str:
    value = re.sub(r"_\d+$", "", str(value).strip().lower())
    return re.sub(r"[^a-z0-9]+", " ", value).strip()


def _get_guideline_by_slug(condition_slug: str, dataset: str) -> Dict[str, Any]:
    target = condition_slug.lower().replace("-", " ").replace("_", " ").strip()
    catalog = get_guidelines_catalog(dataset_filter=dataset)["catalog"]
    for item in catalog:
        slug = item["slug"].lower().replace("-", " ").replace("_", " ").strip()
        if target == slug or target in slug or slug in target:
            return get_guideline_by_id(item["id"])
    return {
        "error": f"No guideline found matching slug '{condition_slug}'.",
        "suggestion": "Check 'guidelines://catalog' for available condition slugs.",
    }


def _apply_guideline_changes(
    catalog: List[Dict[str, Any]],
    dataset_filter: Optional[str] = None,
) -> List[Dict[str, Any]]:
    entries = {item["id"]: item for item in catalog}
    for record_id, change in guideline_store.list_changes().items():
        if dataset_filter and change["dataset"] != dataset_filter:
            continue
        if change["operation"] == "delete":
            entries.pop(record_id, None)
            continue
        payload = change["payload"]
        entries[record_id] = _catalog_entry(record_id, change["dataset"], payload)
    return list(entries.values())


def _catalog_entry(record_id: str, dataset: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    title = str(payload.get("title") or payload.get("condition_name") or "Clinical Guideline").strip()
    source = str(payload.get("source") or ("NSTG 2022" if dataset == "nstg" else "Global Consensus"))
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", title.lower()).strip("-")
    if record_id.startswith("managed:"):
        slug = f"{slug}-{record_id.removeprefix('managed:')[:8]}"
    dataset_label = (
        "🇳🇬 Nigerian National Standard (NSTG 2022)"
        if dataset == "nstg"
        else f"🌐 EPFL Global Guideline ({source})"
    )
    return {
        "id": record_id,
        "condition": title,
        "full_title": f"{title} ({source})",
        "slug": slug,
        "dataset": dataset,
        "dataset_label": dataset_label,
        "jurisdiction": "Nigeria (National)" if dataset == "nstg" else "International / Global",
        "issuing_authority": source,
        "source_url": payload.get("source_url"),
        "uri": f"guidelines://{dataset}/{slug}",
    }


def _guideline_detail(
    record_id: str,
    dataset: str,
    payload: Dict[str, Any],
    *,
    slug: Optional[str] = None,
    dataset_name: Optional[str] = None,
    uri_prefix: Optional[str] = None,
    source_file: Optional[str] = None,
) -> Dict[str, Any]:
    title = str(payload.get("title") or payload.get("condition_name") or "Clinical Guideline")
    slug = slug or re.sub(r"[^a-zA-Z0-9]+", "-", title.lower()).strip("-")
    dataset_name = dataset_name or ("NSTG 2022" if dataset == "nstg" else "EPFL Global Guidelines")
    uri_prefix = uri_prefix or f"guidelines://{dataset}/"
    full_text = str(payload.get("full_text") or _format_epfl_record_text(payload))
    record = dict(payload)
    record["title"] = title
    record["full_text"] = full_text
    return {
        "id": record_id,
        "condition": title,
        "slug": slug,
        "dataset": dataset_name,
        "dataset_id": dataset,
        "jurisdiction": "Nigeria (National Standard)" if dataset == "nstg" else "International / Global Practice",
        "issuing_authority": payload.get("source") or dataset_name,
        "source_url": payload.get("source_url"),
        "uri": f"{uri_prefix}{slug}",
        "source_file": source_file,
        "full_text": full_text,
        "record": record,
    }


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
