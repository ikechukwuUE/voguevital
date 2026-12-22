"""Free public medical-data APIs exposed through VogueVital's MCP server."""
from __future__ import annotations

import logging
import re
from typing import Any, Dict, List

import requests

logger = logging.getLogger(__name__)

USER_AGENT = "VogueVital-CDSS/1.0 (public medical research tools)"
REQUEST_TIMEOUT = (3, 10)
CLINICAL_TRIALS_API = "https://clinicaltrials.gov/api/v2/studies"
RXNORM_API = "https://rxnav.nlm.nih.gov/REST/drugs.json"
OPENFDA_DRUG_LABEL_API = "https://api.fda.gov/drug/label.json"
OPENFDA_DRUG_EVENT_API = "https://api.fda.gov/drug/event.json"
MEDICATION_NAME_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ,.'+/()-]{0,99}\Z")


class PublicMedicalSourceError(RuntimeError):
    """Raised when a public medical source is unavailable or returns invalid data."""


def _validate_query(query: str, *, field_name: str = "query", max_length: int = 300) -> str:
    if not isinstance(query, str):
        raise ValueError(f"{field_name} must be a string.")
    value = query.strip()
    if not value or len(value) > max_length:
        raise ValueError(f"{field_name} must contain 1-{max_length} characters.")
    return value


def _validate_limit(limit: int, *, maximum: int = 10) -> int:
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= maximum:
        raise ValueError(f"max_results must be an integer from 1 to {maximum}.")
    return limit


def _get_json(
    url: str,
    *,
    params: Dict[str, Any],
    source: str,
    not_found_is_empty: bool = False,
) -> Dict[str, Any]:
    try:
        response = requests.get(
            url,
            params=params,
            headers={"Accept": "application/json", "User-Agent": USER_AGENT},
            timeout=REQUEST_TIMEOUT,
        )
    except requests.RequestException as exc:
        logger.warning("%s request failed (%s)", source, type(exc).__name__)
        raise PublicMedicalSourceError(f"{source} is currently unavailable.") from exc

    if not_found_is_empty and response.status_code == 404:
        return {}
    if not response.ok:
        logger.warning("%s returned HTTP %s", source, response.status_code)
        raise PublicMedicalSourceError(f"{source} returned HTTP {response.status_code}.")
    try:
        payload = response.json()
    except ValueError as exc:
        raise PublicMedicalSourceError(f"{source} returned invalid JSON.") from exc
    if not isinstance(payload, dict):
        raise PublicMedicalSourceError(f"{source} returned an unexpected response.")
    return payload


def search_clinical_trials(query: str, max_results: int = 5) -> Dict[str, Any]:
    """Search ClinicalTrials.gov for registered studies; registration is not proof of efficacy."""
    term = _validate_query(query)
    limit = _validate_limit(max_results)
    payload = _get_json(
        CLINICAL_TRIALS_API,
        params={
            "query.term": term,
            "format": "json",
            "pageSize": limit,
            "countTotal": "false",
        },
        source="ClinicalTrials.gov",
    )
    studies = payload.get("studies", [])
    if not isinstance(studies, list):
        raise PublicMedicalSourceError("ClinicalTrials.gov returned an unexpected study list.")

    results: List[Dict[str, Any]] = []
    for study in studies[:limit]:
        if not isinstance(study, dict):
            continue
        protocol = study.get("protocolSection") or {}
        identity = protocol.get("identificationModule") or {}
        status = protocol.get("statusModule") or {}
        design = protocol.get("designModule") or {}
        conditions = protocol.get("conditionsModule") or {}
        description = protocol.get("descriptionModule") or {}
        nct_id = str(identity.get("nctId") or "")
        results.append({
            "nct_id": nct_id,
            "title": identity.get("briefTitle") or identity.get("officialTitle") or "",
            "status": status.get("overallStatus") or "",
            "study_type": design.get("studyType") or "",
            "conditions": conditions.get("conditions") or [],
            "summary": str(description.get("briefSummary") or "")[:1200],
            "url": f"https://clinicaltrials.gov/study/{nct_id}" if nct_id else "",
        })
    return {
        "status": "success",
        "source": "ClinicalTrials.gov",
        "source_url": "https://clinicaltrials.gov/",
        "query": term,
        "count": len(results),
        "trials": results,
        "interpretation_note": "A registered trial is not evidence that an intervention is effective or approved.",
    }


def search_rxnorm_drugs(query: str, max_results: int = 10) -> Dict[str, Any]:
    """Look up normalized medication concepts in the free NLM RxNorm API."""
    term = _validate_query(query, field_name="medication query", max_length=100)
    limit = _validate_limit(max_results)
    payload = _get_json(
        RXNORM_API,
        params={"name": term},
        source="NLM RxNorm",
    )
    groups = (payload.get("drugGroup") or {}).get("conceptGroup") or []
    matches: List[Dict[str, str]] = []
    for group in groups:
        if not isinstance(group, dict):
            continue
        for concept in group.get("conceptProperties") or []:
            if not isinstance(concept, dict):
                continue
            matches.append({
                "rxcui": str(concept.get("rxcui") or ""),
                "name": str(concept.get("name") or ""),
                "term_type": str(concept.get("tty") or ""),
            })
            if len(matches) >= limit:
                break
        if len(matches) >= limit:
            break
    return {
        "status": "success",
        "source": "NLM RxNorm",
        "source_url": "https://rxnav.nlm.nih.gov/",
        "query": term,
        "count": len(matches),
        "medications": matches,
        "interpretation_note": "RxNorm supports medication terminology normalization; it does not determine patient-specific safety.",
    }


def _validate_medication_name(value: str) -> str:
    medication = _validate_query(value, field_name="medication_name", max_length=100)
    if not MEDICATION_NAME_PATTERN.fullmatch(medication):
        raise ValueError("medication_name may contain letters, numbers, spaces, and common name punctuation only.")
    return medication


def search_fda_drug_labels(medication_name: str, max_results: int = 3) -> Dict[str, Any]:
    """Retrieve selected product-label sections from the public openFDA drug-label API."""
    medication = _validate_medication_name(medication_name)
    limit = _validate_limit(max_results, maximum=5)
    escaped = medication.replace("\\", "\\\\").replace('"', '\\"')
    search = (
        f'openfda.generic_name:"{escaped}" OR '
        f'openfda.brand_name:"{escaped}"'
    )
    payload = _get_json(
        OPENFDA_DRUG_LABEL_API,
        params={
            "search": search,
            "limit": limit,
        },
        source="openFDA drug labeling",
        not_found_is_empty=True,
    )
    labels = []
    for item in payload.get("results") or []:
        if not isinstance(item, dict):
            continue
        product = item.get("openfda") or {}
        labels.append({
            "brand_names": product.get("brand_name") or [],
            "generic_names": product.get("generic_name") or [],
            "manufacturers": product.get("manufacturer_name") or [],
            "effective_time": item.get("effective_time") or "",
            "indications_and_usage": " ".join(item.get("indications_and_usage") or [])[:1600],
            "warnings": " ".join(item.get("warnings") or [])[:1600],
            "contraindications": " ".join(item.get("contraindications") or [])[:1200],
            "dosage_and_administration": " ".join(item.get("dosage_and_administration") or [])[:1200],
        })
    return {
        "status": "success",
        "source": "U.S. FDA openFDA drug labeling",
        "source_url": "https://open.fda.gov/apis/drug/label/",
        "medication_name": medication,
        "count": len(labels),
        "labels": labels,
        "interpretation_note": "Labels can vary by product and jurisdiction; verify the current product labeling and local guidance.",
    }


def search_fda_adverse_event_signals(
    medication_name: str,
    max_results: int = 10,
) -> Dict[str, Any]:
    """Summarize reported FAERS reaction terms for a product without returning patient-level records."""
    medication = _validate_medication_name(medication_name)
    limit = _validate_limit(max_results)
    escaped = medication.replace("\\", "\\\\").replace('"', '\\"')
    payload = _get_json(
        OPENFDA_DRUG_EVENT_API,
        params={
            "search": f'patient.drug.medicinalproduct:"{escaped}"',
            "count": "patient.reaction.reactionmeddrapt.exact",
            "limit": limit,
        },
        source="U.S. FDA openFDA adverse-event reports",
        not_found_is_empty=True,
    )
    signals = [
        {"reaction": str(item.get("term") or ""), "report_count": item.get("count", 0)}
        for item in (payload.get("results") or [])
        if isinstance(item, dict)
    ]
    return {
        "status": "success",
        "source": "U.S. FDA openFDA / FAERS",
        "source_url": "https://open.fda.gov/apis/drug/event/",
        "medication_name": medication,
        "count": len(signals),
        "reaction_report_counts": signals,
        "interpretation_note": (
            "Spontaneous reports are unverified, may be incomplete or duplicated, and cannot establish causation "
            "or incidence. Do not use alone for clinical decisions."
        ),
    }


__all__ = [
    "PublicMedicalSourceError",
    "search_clinical_trials",
    "search_fda_adverse_event_signals",
    "search_fda_drug_labels",
    "search_rxnorm_drugs",
]
