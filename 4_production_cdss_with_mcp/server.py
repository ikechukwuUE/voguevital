"""
VogueVital Medical CDSS - FastMCP Server.

Exclusively uses the FastMCP SDK architecture to expose clinical risk calculators,
guideline knowledge bases, pharmacovigilance checks, and multi-agent clinical workflows.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

# Ensure project root, package directory, and virtual environment are in sys.path
PACKAGE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = PACKAGE_DIR.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(PACKAGE_DIR) not in sys.path:
    sys.path.insert(0, str(PACKAGE_DIR))

# Auto-detect local virtualenv site-packages if running under system python
venv_site_pkgs = list((PROJECT_ROOT / ".venv" / "lib").glob("python*/site-packages"))
if venv_site_pkgs and str(venv_site_pkgs[0].resolve()) not in sys.path:
    sys.path.insert(0, str(venv_site_pkgs[0].resolve()))

# Import official FastMCP SDK
try:
    from fastmcp import FastMCP
except ImportError:
    from mcp.server.fastmcp import FastMCP

from clinical_engine.remote_mcp import remote_mcp_client

# Internal clinical tool, resource, and prompt imports
try:
    from .clinical_engine.guideline_store import GuidelinePayload, guideline_store
    from .tools import (
        calculate_chads2vasc,
        calculate_hearts_score,
        calculate_wells_pe,
        check_drug_interactions,
        check_contraindications,
        search_clinical_guidelines,
        search_biomedical_literature,
        explain_medical_term,
        run_clinical_decision_support,
        run_medical_qa,
        run_medical_research_synthesis,
        run_medical_news_brief,
    )
    from .tools.open_medical_sources import (
        search_clinical_trials,
        search_fda_adverse_event_signals,
        search_fda_drug_labels,
        search_rxnorm_drugs,
    )
    from .resources import (
        get_guidelines_summary,
        get_guidelines_catalog,
        get_nstg_guideline,
        get_epfl_guideline,
        get_guideline_by_id,
        get_schemas_catalog,
        get_schema,
        get_system_health,
    )
    from .prompts import (
        render_prompt,
    )
except ImportError:
    from clinical_engine.guideline_store import GuidelinePayload, guideline_store
    from tools import (
        calculate_chads2vasc,
        calculate_hearts_score,
        calculate_wells_pe,
        check_drug_interactions,
        check_contraindications,
        search_clinical_guidelines,
        search_biomedical_literature,
        explain_medical_term,
        run_clinical_decision_support,
        run_medical_qa,
        run_medical_research_synthesis,
        run_medical_news_brief,
    )
    from tools.open_medical_sources import (
        search_clinical_trials,
        search_fda_adverse_event_signals,
        search_fda_drug_labels,
        search_rxnorm_drugs,
    )
    from resources import (
        get_guidelines_summary,
        get_guidelines_catalog,
        get_nstg_guideline,
        get_epfl_guideline,
        get_guideline_by_id,
        get_schemas_catalog,
        get_schema,
        get_system_health,
    )
    from prompts import (
        render_prompt,
    )

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    stream=sys.stderr,
)
logger = logging.getLogger("VogueVital-FastMCP")

# ==============================================================================
# FASTMCP SERVER INITIALIZATION
# ==============================================================================

mcp = FastMCP(
    "VogueVital Medical CDSS",
    instructions="Evidence-based medical clinical decision support system combining curated Nigerian Standard Treatment Guidelines (NSTG), multimodal RAG, and multi-agent reasoning.",
    version="1.0.0",
)
MCP_GUIDELINE_WRITES_ENABLED = False

# ==============================================================================
# FASTMCP TOOLS
# ==============================================================================

@mcp.tool()
def calculate_chads2vasc_tool(
    age: int,
    sex: str,
    chf: bool = False,
    hypertension: bool = False,
    diabetes: bool = False,
    stroke: bool = False,
    vascular_disease: bool = False,
) -> Dict[str, Any]:
    """Calculate the CHA2DS2-VASc stroke risk stratification score for patients with atrial fibrillation."""
    return calculate_chads2vasc(
        age=age,
        sex=sex,
        chf=chf,
        hypertension=hypertension,
        diabetes=diabetes,
        stroke=stroke,
        vascular_disease=vascular_disease,
    )


@mcp.tool()
def calculate_hearts_score_tool(
    history: int,
    ekg: int,
    age: int,
    risk_factors: int,
    troponin: int,
) -> Dict[str, Any]:
    """Calculate HEART score (0-10) for chest pain risk stratification and 6-week MACE prediction."""
    return calculate_hearts_score(
        history=history,
        ekg=ekg,
        age=age,
        risk_factors=risk_factors,
        troponin=troponin,
    )


@mcp.tool()
def calculate_wells_pe_tool(
    clinical_signs_dvt: bool = False,
    pe_most_likely: bool = False,
    heart_rate: int = 80,
    immobilization_or_surgery: bool = False,
    prior_dvt_or_pe: bool = False,
    hemoptysis: bool = False,
    active_malignancy: bool = False,
) -> Dict[str, Any]:
    """Calculate Wells Criteria score for suspected Pulmonary Embolism (PE) probability."""
    return calculate_wells_pe(
        clinical_signs_dvt=clinical_signs_dvt,
        pe_most_likely=pe_most_likely,
        heart_rate=heart_rate,
        immobilization_or_surgery=immobilization_or_surgery,
        prior_dvt_or_pe=prior_dvt_or_pe,
        hemoptysis=hemoptysis,
        active_malignancy=active_malignancy,
    )


@mcp.tool()
def check_drug_interactions_tool(medications: List[str]) -> Dict[str, Any]:
    """Screen a patient medication list for clinically significant drug-drug interactions."""
    return check_drug_interactions(medications=medications)


@mcp.tool()
def check_contraindications_tool(condition: str, medication: str) -> Dict[str, Any]:
    """Check if a medication is contraindicated in a clinical state (e.g. pregnancy, renal failure, asthma)."""
    return check_contraindications(condition=condition, medication=medication)


@mcp.tool()
def search_clinical_guidelines_tool(
    query: str,
    top_k: int = 5,
    dataset_filter: Optional[str] = None,
) -> Dict[str, Any]:
    """Search 270+ clinical practice guidelines (Nigerian Standard Treatment Guidelines - NSTG and global datasets)."""
    return search_clinical_guidelines(query=query, top_k=top_k, dataset_filter=dataset_filter)


@mcp.tool()
def list_guidelines_tool(
    dataset_filter: Optional[str] = None,
    search: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> Dict[str, Any]:
    """List and filter active NSTG and EPFL guideline records, including local administrator-managed changes."""
    if dataset_filter not in (None, "nstg", "epfl"):
        raise ValueError("dataset_filter must be 'nstg', 'epfl', or null.")
    if not 1 <= limit <= 100 or offset < 0:
        raise ValueError("limit must be 1-100 and offset must be non-negative.")
    return get_guidelines_catalog(
        dataset_filter=dataset_filter,
        search=search,
        limit=limit,
        offset=offset,
    )


@mcp.tool()
def get_guideline_tool(record_id: str) -> Dict[str, Any]:
    """Read one guideline by its stable record_id returned by list_guidelines_tool."""
    return get_guideline_by_id(record_id)


@mcp.tool()
async def list_external_mcp_tools_tool() -> Dict[str, Any]:
    """Discover configured, allowlisted read-only tools from Tavily and optional external MCP endpoints."""
    return await remote_mcp_client.list_tools()


@mcp.tool()
async def call_external_mcp_tool_tool(
    server_id: str,
    tool_name: str,
    arguments_json: str = "{}",
    confirm_no_phi: bool = False,
) -> Dict[str, Any]:
    """Call one allowlisted external MCP read tool. Confirm the query contains no identifiable patient data."""
    if confirm_no_phi is not True:
        raise ValueError("Set confirm_no_phi to true only for de-identified or general queries.")
    try:
        arguments = json.loads(arguments_json)
    except json.JSONDecodeError as exc:
        raise ValueError(f"arguments_json must be valid JSON: {exc.msg}") from exc
    if not isinstance(arguments, dict):
        raise ValueError("arguments_json must contain a JSON object.")
    return await remote_mcp_client.call_tool(server_id, tool_name, arguments)


@mcp.tool()
def search_biomedical_literature_tool(query: str, max_results: int = 5) -> Dict[str, Any]:
    """Search PubMed / Europe PMC for peer-reviewed medical literature and clinical trials."""
    return search_biomedical_literature(query=query, max_results=max_results)


@mcp.tool()
def search_clinical_trials_tool(query: str, max_results: int = 5) -> Dict[str, Any]:
    """Search the public ClinicalTrials.gov registry for clinical studies on a general medical topic."""
    return search_clinical_trials(query=query, max_results=max_results)


@mcp.tool()
def search_rxnorm_medications_tool(query: str, max_results: int = 10) -> Dict[str, Any]:
    """Normalize a general medication name using the free U.S. National Library of Medicine RxNorm API."""
    return search_rxnorm_drugs(query=query, max_results=max_results)


@mcp.tool()
def search_fda_drug_labels_tool(medication_name: str, max_results: int = 3) -> Dict[str, Any]:
    """Retrieve product-label indications, warnings, contraindications, and dosing sections from openFDA."""
    return search_fda_drug_labels(medication_name=medication_name, max_results=max_results)


@mcp.tool()
def search_fda_adverse_event_signals_tool(
    medication_name: str,
    max_results: int = 10,
) -> Dict[str, Any]:
    """Summarize public FAERS reaction-report counts for a medicine; reports do not establish causation."""
    return search_fda_adverse_event_signals(
        medication_name=medication_name,
        max_results=max_results,
    )


@mcp.tool()
def explain_medical_term_tool(term: str) -> Dict[str, Any]:
    """Translate complex medical terminology into plain language with patient-friendly analogies."""
    return explain_medical_term(term=term)


@mcp.tool()
def run_clinical_decision_support_tool(
    query: str,
    patient_context: str = "",
) -> Dict[str, Any]:
    """Run the multi-agent clinical decision support reasoning workflow for patient management and diagnosis."""
    return run_clinical_decision_support(query=query, patient_context=patient_context)


@mcp.tool()
def run_medical_qa_tool(question: str) -> Dict[str, Any]:
    """Execute evidence-based clinical question-and-answering grounded in clinical guidelines."""
    return run_medical_qa(question=question)


@mcp.tool()
def run_medical_research_synthesis_tool(research_topic: str) -> Dict[str, Any]:
    """Synthesize biomedical research literature and clinical trial evidence on a clinical topic."""
    return run_medical_research_synthesis(research_topic=research_topic)


@mcp.tool()
def run_medical_news_brief_tool(topic: str = "clinical medicine") -> Dict[str, Any]:
    """Retrieve recent clinical advances, health breakthroughs, and medical news digest."""
    return run_medical_news_brief(topic=topic)


def _require_mcp_guideline_write(confirmed: bool) -> None:
    if not MCP_GUIDELINE_WRITES_ENABLED:
        raise PermissionError(
            "Guideline mutations are disabled for this MCP session. "
            "Enable them only for a trusted local stdio server with "
            "VOGUEVITAL_MCP_GUIDELINE_WRITES=1."
        )
    if confirmed is not True:
        raise ValueError("Set confirmed to true to apply this guideline change.")


def _parse_guideline_json(guideline_json: str) -> Dict[str, Any]:
    try:
        payload = json.loads(guideline_json)
    except json.JSONDecodeError as exc:
        raise ValueError(f"guideline_json must be valid JSON: {exc.msg}") from exc
    if not isinstance(payload, dict):
        raise ValueError("guideline_json must contain a JSON object.")
    return payload


@mcp.tool()
def create_guideline_tool(
    dataset: str,
    guideline_json: str,
    confirmed: bool = False,
) -> Dict[str, Any]:
    """Add an app-managed guideline from a JSON object. Mutations require trusted local stdio and explicit confirmation."""
    _require_mcp_guideline_write(confirmed)
    if dataset not in {"nstg", "epfl"}:
        raise ValueError("dataset must be 'nstg' or 'epfl'.")
    record = GuidelinePayload.validate_record(_parse_guideline_json(guideline_json))
    record_id = guideline_store.new_record_id()
    guideline_store.save(record_id, dataset, record.model_dump(mode="json"))
    return {"status": "success", "guideline": get_guideline_by_id(record_id)}


@mcp.tool()
def update_guideline_tool(
    record_id: str,
    guideline_json: str,
    confirmed: bool = False,
) -> Dict[str, Any]:
    """Update an active guideline using its stable record_id and a complete JSON object. Requires local stdio and confirmation."""
    _require_mcp_guideline_write(confirmed)
    current = get_guideline_by_id(record_id)
    if "error" in current:
        raise ValueError(current["error"])
    payload = {**current["record"], **_parse_guideline_json(guideline_json)}
    for field in ("id", "dataset", "dataset_id", "full_title", "slug", "uri", "source_file"):
        payload.pop(field, None)
    record = GuidelinePayload.validate_record(payload)
    guideline_store.save(
        record_id,
        current["dataset_id"],
        record.model_dump(mode="json"),
    )
    return {"status": "success", "guideline": get_guideline_by_id(record_id)}


@mcp.tool()
def delete_guideline_tool(record_id: str, confirmed: bool = False) -> Dict[str, Any]:
    """Remove a guideline from the active knowledge base. Source records are hidden by a reversible tombstone; requires local stdio and confirmation."""
    _require_mcp_guideline_write(confirmed)
    current = get_guideline_by_id(record_id)
    if "error" in current:
        raise ValueError(current["error"])
    if record_id.startswith("managed:"):
        removed = guideline_store.remove_managed(record_id)
        if not removed:
            raise ValueError("Guideline no longer exists.")
    else:
        guideline_store.tombstone(record_id, current["dataset_id"])
    return {"status": "success", "removed_id": record_id}


@mcp.tool()
def restore_guideline_tool(record_id: str, confirmed: bool = False) -> Dict[str, Any]:
    """Restore a source guideline previously hidden by an administrator. Requires trusted local stdio and confirmation."""
    _require_mcp_guideline_write(confirmed)
    if not guideline_store.restore_source(record_id):
        raise ValueError("No removed source guideline was found.")
    return {"status": "success", "guideline": get_guideline_by_id(record_id)}


# ==============================================================================
# FASTMCP RESOURCES
# ==============================================================================

@mcp.resource("guidelines://summary")
def guidelines_summary() -> str:
    """Summary statistics of Nigerian Standard Treatment Guidelines (NSTG) and vector database status."""
    return json.dumps(get_guidelines_summary(), indent=2)


@mcp.resource("guidelines://catalog")
def guidelines_catalog() -> str:
    """Complete index of 270+ conditions covered in the NSTG dataset."""
    return json.dumps(get_guidelines_catalog(), indent=2)


@mcp.resource("guidelines://nstg/{condition_slug}")
def nstg_guideline(condition_slug: str) -> str:
    """Full-text Nigerian Standard Treatment Guideline for a specific condition slug."""
    return json.dumps(get_nstg_guideline(condition_slug), indent=2)


@mcp.resource("guidelines://epfl/{condition_slug}")
def epfl_guideline(condition_slug: str) -> str:
    """Full-text EPFL Global Clinical Guideline for a specific condition slug."""
    return json.dumps(get_epfl_guideline(condition_slug), indent=2)


@mcp.resource("guidelines://record/{record_id}")
def guideline_record(record_id: str) -> str:
    """Read a source or administrator-managed guideline by its stable record ID."""
    return json.dumps(get_guideline_by_id(record_id), indent=2)


@mcp.resource("schemas://catalog")
def schemas_catalog() -> str:
    """Catalog of VogueVital clinical data models and Pydantic schemas."""
    return json.dumps(get_schemas_catalog(), indent=2)


@mcp.resource("schemas://{schema_name}")
def schema_item(schema_name: str) -> str:
    """JSON Schema specification for a specific clinical model."""
    return json.dumps(get_schema(schema_name), indent=2)


@mcp.resource("system://health")
def system_health() -> str:
    """Status of the CDSS engine, vector database, and loaded agents."""
    return json.dumps(get_system_health(), indent=2)


# ==============================================================================
# FASTMCP PROMPTS
# ==============================================================================

@mcp.prompt()
def clinical_case_intake(
    chief_complaint: str,
    patient_age: str,
    sex: str,
    vital_signs: str = "",
) -> str:
    """Structured clinical case intake using the PICO framework with red-flag symptom screening."""
    rendered = render_prompt(
        "clinical_case_intake",
        {
            "chief_complaint": chief_complaint,
            "patient_age": patient_age,
            "sex": sex,
            "vital_signs": vital_signs,
        },
    )
    return rendered["messages"][0]["content"]["text"]


@mcp.prompt()
def differential_diagnosis_reasoning(
    presentation: str,
    pertinent_positives: str = "",
    pertinent_negatives: str = "",
) -> str:
    """Bayesian clinical differential diagnosis ranking probable conditions by pre-test likelihood."""
    rendered = render_prompt(
        "differential_diagnosis_reasoning",
        {
            "presentation": presentation,
            "pertinent_positives": pertinent_positives,
            "pertinent_negatives": pertinent_negatives,
        },
    )
    return rendered["messages"][0]["content"]["text"]


@mcp.prompt()
def pharmacotherapy_safety_audit(
    diagnosed_condition: str,
    proposed_medications: str,
    comorbidities: str,
) -> str:
    """Pre-prescribing clinical safety audit checking renal dosing, pregnancy risk, and drug interactions."""
    rendered = render_prompt(
        "pharmacotherapy_safety_audit",
        {
            "diagnosed_condition": diagnosed_condition,
            "proposed_medications": proposed_medications,
            "comorbidities": comorbidities,
        },
    )
    return rendered["messages"][0]["content"]["text"]


@mcp.prompt()
def patient_communication_translator(
    clinical_plan: str,
    target_reading_level: str = "6th grade plain language",
) -> str:
    """Translates complex clinical management plans into patient-friendly, empathetic health instructions."""
    rendered = render_prompt(
        "patient_communication_translator",
        {
            "clinical_plan": clinical_plan,
            "target_reading_level": target_reading_level,
        },
    )
    return rendered["messages"][0]["content"]["text"]


# ==============================================================================
# MAIN ENTRYPOINT
# ==============================================================================

def main():
    global MCP_GUIDELINE_WRITES_ENABLED

    parser = argparse.ArgumentParser(description="VogueVital Medical CDSS FastMCP Server")
    parser.add_argument(
        "--transport",
        choices=["stdio", "sse"],
        default="stdio",
        help="Transport mode (default: stdio)",
    )
    parser.add_argument("--host", default="0.0.0.0", help="Host for SSE transport")
    parser.add_argument("--port", type=int, default=8000, help="Port for SSE transport")
    parser.add_argument("--list-tools", action="store_true", help="List registered tools and exit")

    args = parser.parse_args()
    MCP_GUIDELINE_WRITES_ENABLED = (
        args.transport == "stdio"
        and os.environ.get("VOGUEVITAL_MCP_GUIDELINE_WRITES", "").lower()
        in {"1", "true", "yes"}
    )

    if args.list_tools:
        import asyncio
        tools = asyncio.run(mcp.list_tools())
        print(f"=== {len(tools)} Registered VogueVital FastMCP Tools ===")
        for i, t in enumerate(tools, 1):
            print(f"{i}. {t.name}: {t.description}")
        return

    mcp.run(transport=args.transport)


if __name__ == "__main__":
    main()
