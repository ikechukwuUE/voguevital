"""
Standardized Clinical Prompts for VogueVital MCP Server.
Provides structured clinical prompt templates that guide LLM reasoning.
"""
from typing import Dict, Any, List


def get_prompts_catalog() -> List[Dict[str, Any]]:
    """Returns the list of available MCP prompt templates."""
    return [
        {
            "name": "clinical_case_intake",
            "description": "Structured clinical case intake using the PICO framework with red-flag symptom screening.",
            "arguments": [
                {"name": "chief_complaint", "description": "Patient's primary symptom or problem", "required": True},
                {"name": "patient_age", "description": "Age of the patient", "required": True},
                {"name": "sex", "description": "Biological sex ('M' or 'F')", "required": True},
                {"name": "vital_signs", "description": "Heart rate, BP, SpO2, Temperature, RR", "required": False}
            ]
        },
        {
            "name": "differential_diagnosis_reasoning",
            "description": "Bayesian clinical differential diagnosis ranking probable conditions by pre-test likelihood.",
            "arguments": [
                {"name": "presentation", "description": "Summary of symptoms, signs, and timeline", "required": True},
                {"name": "pertinent_positives", "description": "Key positive findings on history/exam", "required": False},
                {"name": "pertinent_negatives", "description": "Key negative findings ruled out", "required": False}
            ]
        },
        {
            "name": "pharmacotherapy_safety_audit",
            "description": "Pre-prescribing clinical safety audit checking renal dosing, pregnancy risk, and drug interactions.",
            "arguments": [
                {"name": "diagnosed_condition", "description": "Confirmed or suspected diagnosis", "required": True},
                {"name": "proposed_medications", "description": "Comma-separated list of planned drugs", "required": True},
                {"name": "comorbidities", "description": "Renal, hepatic, cardiac history or pregnancy status", "required": True}
            ]
        },
        {
            "name": "patient_communication_translator",
            "description": "Translates complex clinical management plans into patient-friendly, empathetic health instructions.",
            "arguments": [
                {"name": "clinical_plan", "description": "Physician clinical instructions or treatment plan", "required": True},
                {"name": "target_reading_level", "description": "e.g. '6th grade plain language'", "required": False}
            ]
        }
    ]


def render_prompt(name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
    """
    Renders a prompt template with provided arguments into MCP messages format.
    """
    args = arguments or {}

    if name == "clinical_case_intake":
        complaint = args.get("chief_complaint", "Unspecified symptom")
        age = args.get("patient_age", "Unknown")
        sex = args.get("sex", "Unknown")
        vitals = args.get("vital_signs", "Not recorded")

        prompt_text = f"""You are an attending physician leading clinical intake on the VogueVital Medical CDSS platform.

PATIENT PRESENTATION:
- Chief Complaint: {complaint}
- Age: {age} | Sex: {sex}
- Vital Signs: {vitals}

YOUR INTAKE RESPONSIBILITIES:
1. Formulate the clinical question using the PICO framework:
   - Population: Describe target patient cohort & risk bracket
   - Intervention: Primary diagnostic or therapeutic action under consideration
   - Comparison: Alternative pathways or watchful waiting
   - Outcome: Goal of care / risk reduction
2. Screen for 'RED FLAG' emergency signs requiring immediate resuscitation or emergency transfer.
3. Identify missing clinical history or laboratory tests required before committing to definitive therapy.
4. Formulate the top 3-5 prioritized differential diagnoses.
5. Apply appropriate clinical decision rules (e.g. HEART score, Wells criteria, CHA2DS2-VASc) if applicable.
"""
        return {
            "description": "Clinical Case Intake",
            "messages": [
                {"role": "user", "content": {"type": "text", "text": prompt_text}}
            ]
        }

    elif name == "differential_diagnosis_reasoning":
        presentation = args.get("presentation", "")
        pos = args.get("pertinent_positives", "None specified")
        neg = args.get("pertinent_negatives", "None specified")

        prompt_text = f"""You are a senior diagnostic reasoning specialist.

CLINICAL PRESENTATION:
{presentation}

PERTINENT POSITIVES:
{pos}

PERTINENT NEGATIVES:
{neg}

REASONING TASK:
1. Generate a structured differential diagnosis ranked by probability:
   - Primary (Most Likely) Diagnosis with clinical justification
   - Secondary / Alternative Diagnoses
   - 'Must-Not-Miss' Life-Threatening Diagnoses to rule out
2. Explain the diagnostic probability using Bayesian clinical reasoning (pre-test probability vs post-test refinement).
3. Outline the sequential diagnostic workup (Labs -> ECG/Bedside -> Advanced Imaging/Specialist consultation).
"""
        return {
            "description": "Differential Diagnosis Reasoning",
            "messages": [
                {"role": "user", "content": {"type": "text", "text": prompt_text}}
            ]
        }

    elif name == "pharmacotherapy_safety_audit":
        cond = args.get("diagnosed_condition", "")
        meds = args.get("proposed_medications", "")
        comorb = args.get("comorbidities", "")

        prompt_text = f"""You are a clinical pharmacologist and patient safety officer.

CLINICAL CONTEXT:
- Diagnosed Condition: {cond}
- Proposed Medications: {meds}
- Comorbidities & Physiological Factors: {comorb}

SAFETY AUDIT CHECKLIST:
1. Drug-Drug Interactions: Screen combinations for pharmacodynamic and pharmacokinetic interactions (e.g. CYP3A4, QT prolongation, bleeding risk).
2. Contraindications & Special Populations: Audit against renal function, hepatic impairment, pregnancy category, lactation, and elderly status.
3. Adverse Reaction Profile: Identify black-box warnings and common side effects requiring surveillance.
4. Monitoring Parameters: Specify baseline and follow-up lab tests (eGFR, LFTs, electrolytes, CBC) with exact recommended timeframes.
"""
        return {
            "description": "Pharmacotherapy Safety Audit",
            "messages": [
                {"role": "user", "content": {"type": "text", "text": prompt_text}}
            ]
        }

    elif name == "patient_communication_translator":
        plan = args.get("clinical_plan", "")
        level = args.get("target_reading_level", "6th grade plain language")

        prompt_text = f"""You are a patient education and health literacy specialist.

CLINICAL TREATMENT PLAN (Medical Jargon):
{plan}

TRANSLATION OBJECTIVES ({level}):
1. Translate all medical terms into plain, everyday language using simple relatable analogies.
2. Clearly explain:
   - What the condition means in simple words
   - What each prescribed medication does and how to take it
   - Warning signs or 'red flags' that mean they should call the clinic or go to the ER immediately
3. Use short sentences, bullet points, and an encouraging, empathetic tone.
"""
        return {
            "description": "Patient Communication Translation",
            "messages": [
                {"role": "user", "content": {"type": "text", "text": prompt_text}}
            ]
        }

    return {
        "description": "Generic Medical Prompt",
        "messages": [
            {"role": "user", "content": {"type": "text", "text": f"Evaluate clinical scenario: {arguments}"}}
        ]
    }
