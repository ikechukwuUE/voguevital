"""
Medical Schemas MCP Resource Providers.
Exposes JSON Schema specifications of VogueVital clinical models.
"""
from typing import Dict, Any

_SCHEMAS = {
    "guideline": {
        "title": "Clinical Practice Guideline",
        "description": "Structured clinical practice guideline schema supporting evidence levels and recommendation grades.",
        "properties": {
            "title": {"type": "string", "description": "Title of the guideline document"},
            "condition_name": {"type": "string", "description": "Target clinical condition"},
            "evidence_level": {"type": "string", "enum": ["Level A", "Level B", "Level C", "Level X"]},
            "recommendation_grade": {"type": "string", "enum": ["Class I", "Class IIA", "Class IIB", "Class IIC", "Class III"]},
            "pico_elements": {
                "type": "object",
                "properties": {
                    "population": {"type": "string"},
                    "intervention": {"type": "string"},
                    "comparison": {"type": "string"},
                    "outcome": {"type": "string"}
                },
                "required": ["population", "intervention", "outcome"]
            },
            "clinical_features": {"type": "array", "items": {"type": "string"}},
            "investigations": {"type": "array", "items": {"type": "string"}},
            "treatment_plan": {"type": "object", "description": "Drug, non-drug, and supportive measures"},
            "differential_diagnoses": {"type": "array", "items": {"type": "string"}},
            "contraindications": {"type": "array", "items": {"type": "string"}},
            "safety_alerts": {"type": "array", "items": {"type": "string"}}
        },
        "required": ["title", "evidence_level", "recommendation_grade", "pico_elements"]
    },
    "patient_case": {
        "title": "Patient Clinical Case",
        "description": "De-identified clinical patient case presentation schema.",
        "properties": {
            "patient_id": {"type": "string", "description": "De-identified patient ID"},
            "indexed_date": {"type": "string"},
            "chief_complaint": {"type": "string"},
            "history_of_present_illness": {"type": "string"},
            "physical_exam": {"type": "object"},
            "lab_results": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "test_name": {"type": "string"},
                        "value": {"type": "number"},
                        "reference_range": {"type": "string"},
                        "interpretation": {"type": "string"}
                    }
                }
            },
            "diagnosis": {"type": "string"}
        },
        "required": ["patient_id", "chief_complaint", "history_of_present_illness"]
    },
    "research_study": {
        "title": "Biomedical Research Study",
        "description": "Structured representation of evidence-based medical research articles.",
        "properties": {
            "title": {"type": "string"},
            "study_design": {"type": "string", "description": "RCT, Meta-analysis, Cohort, Case-Control"},
            "sample_size": {"type": "integer"},
            "primary_outcome": {"type": "string"},
            "key_findings": {"type": "array", "items": {"type": "string"}},
            "clinical_applicability": {"type": "boolean"}
        },
        "required": ["title", "study_design", "primary_outcome", "key_findings"]
    }
}


def get_schemas_catalog() -> Dict[str, Any]:
    """Returns the catalog of clinical data schemas."""
    return {
        "schemas": [
            {"name": name, "title": s["title"], "uri": f"schemas://{name}"}
            for name, s in _SCHEMAS.items()
        ]
    }


def get_schema(schema_name: str) -> Dict[str, Any]:
    """
    Get the JSON Schema specification for a specific clinical model.
    
    Args:
        schema_name: Name of schema ('guideline', 'patient_case', 'research_study').
    """
    key = schema_name.lower().strip()
    if key in _SCHEMAS:
        return {
            "schema_name": key,
            "json_schema": _SCHEMAS[key]
        }
    return {
        "error": f"Schema '{schema_name}' not found.",
        "available_schemas": list(_SCHEMAS.keys())
    }
