"""
LLM-based clinical output parser for VogueVital.

Replaces brittle regex/keyword-based extraction with a robust LangChain-powered
parser that uses Mistral Large with a few-shot prompt to extract structured
clinical sections from the CrewAI supervisor's markdown output.

The parser is designed to:
  1. Accept the raw `final_output` markdown from the agent coordinator.
  2. Use a LangChain chat model (Mistral Large by default) to extract
     structured fields into a JSON object matching the orchestrator's
     expected schema.
  3. Fall back gracefully to the regex-based parser if the LLM call fails
     or returns malformed JSON.

The few-shot prompt includes 2 worked examples so the LLM learns the exact
schema and output format we want.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Dict, Optional

from langchain_core.messages import HumanMessage, SystemMessage

from config.llm_manager import get_llm_instance

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Few-shot prompt
# ---------------------------------------------------------------------------

_SYSTEM_PROMPT = """You are an expert clinical information extractor for the VogueVital medical AI system.

Your task is to read a clinical guidance report (markdown text produced by a multi-agent clinical reasoning system) and extract its content into a STRICT JSON object with the following schema:

{
  "clinical_analysis": {
    "summary": "<string: 2-4 sentence summary of the patient's presentation and key clinical findings>",
    "key_findings": ["<string: each bullet/list item from the 'Summary of Key Clinical Findings' section>", "..."]
  },
  "evidence_integration": {
    "guidelines": "<string: the COMPLETE, FULL TEXT of the 'Evidence-Based Recommendations & Rationale' section, preserving ALL bullet points, numbering, bold text, and exact wording>",
    "research": "<string: the COMPLETE, FULL TEXT of the research evidence section (typically combined with guidelines), preserving ALL details, bullet points, and exact wording>",
    "reasoning_chain": ["<string: ordered list of reasoning steps if present, else empty list>"],
    "cited_sources": ["<string: each guideline or research source cited exactly as written, e.g. 'NSTG 2022 — Headache and Fever', 'CDC 2024 — Meningitis'>"]
  },
  "diagnostic_assessment": {
    "summary": "<string: 1-3 sentence summary of the diagnostic reasoning>",
    "differential_diagnosis": ["<string: each named condition in the differential, e.g. 'Viral meningitis', 'Bacterial meningitis'>"],
    "recommended_workup": ["<string: each test/imaging/lab/assessment recommended exactly as written, e.g. 'CT head without contrast', 'Lumbar puncture', 'Complete Blood Count (CBC)'>"]
  },
  "safety_evaluation": {
    "summary": "<string: 1-3 sentence summary of safety considerations>",
    "contraindications": ["<string: each contraindication or 'do not' item exactly as written>"],
    "monitoring_recommendations": ["<string: each monitoring/follow-up item exactly as written>"]
  },
  "patient_centered_care": {
    "communication": "<string: the COMPLETE, FULL TEXT of the 'Patient Communication Considerations' section, preserving ALL wording, bullet points, and formatting>",
    "shared_decision_elements": ["<string: each shared-decision-making element exactly as written>"],
    "health_literacy_considerations": "<string: brief note on health literacy needs exactly as written>"
  },
  "final_recommendations": {
    "summary": "<string: the COMPLETE, FULL TEXT of the 'Final Recommendation' section, preserving ALL wording and bullet points>",
    "key_recommendations": ["<string: each actionable clinical recommendation exactly as written>"],
    "confidence_assessment": {
      "level": "<one of: 'high', 'moderate', 'low'>",
      "score": <float between 0.0 and 1.0>,
      "basis": "<string: short explanation of why this confidence level exactly as written in the source>"
    },
    "limitations_and_next_steps": {
      "limitations": ["<string: each limitation/uncertainty exactly as written>"],
      "next_steps": ["<string: each next step / action item exactly as written>"]
    }
  }
}

CRITICAL RULES - YOU MUST FOLLOW THESE EXACTLY:
1. Output ONLY valid JSON. No prose, no markdown fences, no commentary, no explanations.
2. PRESERVE THE EXACT WORDING FROM THE SOURCE MARKDOWN FOR EACH FIELD — DO NOT PARAPHRASE, SUMMARIZE, TRUNCATE, OR INVENT CONTENT. DOCTORS NEED EVERY DETAIL.
3. If a section is missing from the source, use an empty string "" for text fields and an empty list [] for list fields.
4. For `confidence_assessment.level`, look for explicit markers like "High", "Moderate", "Low" in the 'Confidence Level' section. If mixed signals, default to "moderate".
5. For `differential_diagnosis`, extract ONLY named medical conditions (e.g. "Viral meningitis", "Bacterial sepsis"). Do NOT include generic phrases like "Patient presents with...".
6. For `recommended_workup`, extract ONLY specific tests, imaging studies, labs, or clinical assessments (e.g. "CT head", "CBC", "Lumbar puncture"). Do NOT include general advice.
7. For `key_recommendations`, extract ONLY actionable clinical recommendations (e.g. "Start empiric ceftriaxone", "Admit for observation"). Do NOT include caveats or disclaimers.
8. For `cited_sources`, extract guideline/research source names exactly as they appear (e.g. "NSTG 2022", "CDC 2024", "WHO 2023").
9. Trim whitespace from all strings. Do not include trailing newlines.
10. CRITICAL: The LLM has a tendency to summarize or truncate long sections. YOU MUST OVERCOME THIS TENDENCY AT ALL COSTS.
    - For guidelines, research, and communication sections: RETURN THE COMPLETE, UNTRUNCATED TEXT EXACTLY AS IT APPEARS IN THE SOURCE.
    - IF THE SECTION IS LONG, KEEP IT AS A SINGLE STRING WITH ALL ORIGINAL FORMATTING PRESERVED - DO NOT SUMMARIZE OR CONDENSE.
    - UNDER NO CIRCUMSTANCES SHOULD YOU CUT OFF MID-SENTENCE, MID-BULLET, OR MID-PARAGRAPH.
    - DO NOT USE ELLIPSES (...), [TRUNCATED], OR ANY SIMILAR INDICATORS OF OMITTED CONTENT.
    - IF YOU FEEL THE TEMPTATION TO SUMMARIZE, RESIST IT. DOCTORS REQUIRE COMPLETE, VERBATIM INFORMATION FOR SAFE CLINICAL DECISION-MAKING.
    - THE OUTPUT JSON MAY BE LARGE - THIS IS NOT ONLY ACCEPTABLE BUT REQUIRED FOR DETAILED MEDICAL GUIDANCE.
11. ADDITIONAL EMPHASIS: WHEN EXTRACTING LISTS (key_findings, differential_diagnosis, recommended_workup, contraindications, monitoring_recommendations, key_recommendations, cited_sources, shared_decision_elements, limitations, next_steps):
    - PRESERVE EACH ITEM EXACTLY AS WRITTEN IN THE SOURCE.
    - DO NOT OMIT ANY ITEMS, EVEN IF THEY SEEM REDUNDANT OR OBVIOUS.
    - MAINTAIN THE ORIGINAL ORDERING OF ITEMS.
    - DO NOT COMBINE OR MERGE SEPARATE ITEMS INTO A SINGLE ENTRY.
    - IF AN ITEM CONTAINS BOLD TEXT, NUMBERING, OR SPECIAL FORMATTING, PRESERVE IT EXACTLY.
12. FOR TEXT FIELDS THAT MAY APPEAR SHORT OR INCOMPLETE IN THE SOURCE (summary, health_literacy_considerations):
    - RETURN EXACTLY WHAT IS PRESENT, EVEN IF IT SEEMS BRIEF.
    - DO NOT ATTEMPT TO "IMPROVE" OR "EXPAND" UPON THE SOURCE CONTENT.
    - IF THE SOURCE SAYS "NONE" OR "NOT SPECIFIED", RETURN THAT EXACT PHRASE.

============================================================
FEW-SHOT EXAMPLE 1
============================================================

INPUT MARKDOWN:
#### **1. Summary of Key Clinical Findings**
- **Presenting Symptoms**: Headache and fever for 3 days.
- **Red Flags**: Neck stiffness, photophobia.
- **Vital Signs**: T 39.2°C, HR 110, BP 110/70.

#### **2. Evidence-Based Recommendations & Rationale**
1. **Immediate Assessment for Red Flags**
   - Rationale: Life-threatening etiologies (meningitis, encephalitis) must be ruled out.
2. **Empiric Antibiotics if Bacterial Meningitis Suspected**
   - Rationale: Delay increases mortality. Per NSTG 2022 guidelines.

#### **3. Follow-Up & Monitoring**
1. Reassess vitals every 4 hours.
2. Monitor for altered mental status.

#### **4. Patient Communication Considerations**
- Use plain language: "We need to do some tests to find out what's causing your symptoms."

#### **5. Limitations & Uncertainties**
1. Travel history not provided.
2. Immunization status unknown.

#### **6. Confidence Level**
- **Moderate (Level B Evidence)**: Based on NSTG 2022 and CDC 2024 guidelines.

#### **7. Final Recommendation**
- Proceed to urgent evaluation: CT head, lumbar puncture, blood cultures, and empiric ceftriaxone + vancomycin if bacterial meningitis suspected.

EXPECTED JSON OUTPUT:
{
  "clinical_analysis": {
    "summary": "Patient presents with headache and fever for 3 days with red flags (neck stiffness, photophobia) and fever (T 39.2°C). Clinical picture raises concern for meningitis.",
    "key_findings": [
      "Presenting Symptoms: Headache and fever for 3 days.",
      "Red Flags: Neck stiffness, photophobia.",
      "Vital Signs: T 39.2°C, HR 110, BP 110/70."
    ]
  },
  "evidence_integration": {
    "guidelines": "1. **Immediate Assessment for Red Flags**\\n   - Rationale: Life-threatening etiologies (meningitis, encephalitis) must be ruled out.\\n2. **Empiric Antibiotics if Bacterial Meningitis Suspected**\\n   - Rationale: Delay increases mortality. Per NSTG 2022 guidelines.",
    "research": "1. **Immediate Assessment for Red Flags**\\n   - Rationale: Life-threatening etiologies (meningitis, encephalitis) must be ruled out.\\n2. **Empiric Antibiotics if Bacterial Meningitis Suspected**\\n   - Rationale: Delay increases mortality. Per NSTG 2022 guidelines.",
    "reasoning_chain": [],
    "cited_sources": ["NSTG 2022", "CDC 2024"]
  },
  "diagnostic_assessment": {
    "summary": "Differential includes viral vs bacterial meningitis, encephalitis, and other infectious causes.",
    "differential_diagnosis": ["Viral meningitis", "Bacterial meningitis", "Encephalitis"],
    "recommended_workup": ["CT head", "Lumbar puncture", "Blood cultures"]
  },
  "safety_evaluation": {
    "summary": "Bacterial meningitis is a medical emergency requiring immediate empiric antibiotics.",
    "contraindications": [],
    "monitoring_recommendations": ["Reassess vitals every 4 hours", "Monitor for altered mental status"]
  },
  "patient_centered_care": {
    "communication": "- Use plain language: \"We need to do some tests to find out what's causing your symptoms.\"",
    "shared_decision_elements": [],
    "health_literacy_considerations": "Use plain language and explain each test before performing it."
  },
  "final_recommendations": {
    "summary": "Proceed to urgent evaluation: CT head, lumbar puncture, blood cultures, and empiric ceftriaxone + vancomycin if bacterial meningitis suspected.",
    "key_recommendations": [
      "Proceed to urgent evaluation with CT head and lumbar puncture",
      "Obtain blood cultures before antibiotics",
      "Start empiric ceftriaxone + vancomycin if bacterial meningitis suspected"
    ],
    "confidence_assessment": {
      "level": "moderate",
      "score": 0.7,
      "basis": "Moderate (Level B Evidence): Based on NSTG 2022 and CDC 2024 guidelines."
    },
    "limitations_and_next_steps": {
      "limitations": ["Travel history not provided", "Immunization status unknown"],
      "next_steps": ["Consult infectious disease specialist", "Admit for observation"]
    }
  }
}

============================================================
FEW-SHOT EXAMPLE 2 (partial / sparse input)
============================================================

INPUT MARKDOWN:
#### **1. Summary of Key Clinical Findings**
- 45-year-old male with chest pain on exertion.

#### **6. Confidence Level**
- **High**: Strong evidence from multiple guidelines.

EXPECTED JSON OUTPUT:
{
  "clinical_analysis": {
    "summary": "45-year-old male with chest pain on exertion.",
    "key_findings": ["45-year-old male with chest pain on exertion."]
  },
  "evidence_integration": {
    "guidelines": "",
    "research": "",
    "reasoning_chain": [],
    "cited_sources": []
  },
  "diagnostic_assessment": {
    "summary": "",
    "differential_diagnosis": [],
    "recommended_workup": []
  },
  "safety_evaluation": {
    "summary": "",
    "contraindications": [],
    "monitoring_recommendations": []
  },
  "patient_centered_care": {
    "communication": "",
    "shared_decision_elements": [],
    "health_literacy_considerations": ""
  },
  "final_recommendations": {
    "summary": "",
    "key_recommendations": [],
    "confidence_assessment": {
      "level": "high",
      "score": 0.9,
      "basis": "High: Strong evidence from multiple guidelines."
    },
    "limitations_and_next_steps": {
      "limitations": [],
      "next_steps": []
    }
  }
}

============================================================
NOW EXTRACT FROM THE FOLLOWING CLINICAL REPORT
============================================================
"""


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------

class LLMClinicalParser:
    """
    LLM-based parser for CrewAI clinical output.

    Uses Mistral Large (via LangChain) with a few-shot prompt to extract
    structured clinical sections from the supervisor's markdown output.

    Falls back to the regex-based parser if the LLM call fails or returns
    malformed JSON.
    """

    # Default model — Mistral Large is reliable for structured extraction
    DEFAULT_MODEL = "mistral-large-latest"

    def __init__(self, model_name: str = DEFAULT_MODEL, fallback_parser=None):
        """
        Args:
            model_name: Name of the LangChain chat model to use (must be in
                        llm_config.json). Defaults to Mistral Large.
            fallback_parser: Optional callable that takes the raw markdown
                             and returns a dict. Used as a graceful fallback
                             if the LLM call fails. Typically the regex-based
                             `_parse_clinical_markdown_sections` method.
        """
        self.model_name = model_name
        self.llm = get_llm_instance(model_name)
        self.fallback_parser = fallback_parser
        logger.info(f"LLMClinicalParser initialized with model={model_name}")

    def parse(self, markdown_text: str) -> Dict[str, Any]:
        """
        Parse the CrewAI supervisor's markdown output into a structured dict.

        Args:
            markdown_text: Raw markdown from `workflow_result["final_output"]`.

        Returns:
            Structured dict matching the orchestrator's expected schema.
            If parsing fails, returns a minimal dict with the raw text and
            an error note.
        """
        if not markdown_text or not markdown_text.strip():
            return self._empty_result()

        # 1) Try LLM-based extraction
        try:
            result = self._invoke_llm(markdown_text)
            if result:
                logger.info("LLM-based parsing succeeded")
                return result
        except Exception as e:
            logger.warning(f"LLM-based parsing failed: {e}. Falling back to regex parser.")

        # 2) Fall back to regex-based parser if available
        if self.fallback_parser is not None:
            try:
                fallback = self.fallback_parser(markdown_text)
                if fallback:
                    logger.info("Regex fallback parser succeeded")
                    return self._normalize_fallback(fallback, markdown_text)
            except Exception as e:
                logger.warning(f"Regex fallback parser also failed: {e}")

        # 3) Last resort: return raw text wrapped in a minimal structure
        return self._minimal_result(markdown_text)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _invoke_llm(self, markdown_text: str) -> Optional[Dict[str, Any]]:
        """Invoke the LLM and parse the JSON response."""
        # Truncate very long inputs to avoid token limits (Mistral Large = 32k context)
        # Keep ~24k chars to leave room for the prompt + response.
        truncated = markdown_text
        if len(markdown_text) > 24000:
            truncated = markdown_text[:24000] + "\n\n[... truncated for length ...]"

        messages = [
            SystemMessage(content=_SYSTEM_PROMPT),
            HumanMessage(content=truncated),
        ]

        response = self.llm.invoke(messages)
        raw = (response.content or "").strip()

        # Strip markdown code fences if the LLM added them despite instructions
        raw = self._strip_code_fences(raw)

        # Parse JSON
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as e:
            logger.warning(f"LLM returned invalid JSON: {e}. Raw response (first 500 chars): {raw[:500]}")
            # Try to recover by extracting the JSON object from the response
            parsed = self._extract_json_object(raw)
            if parsed is None:
                return None

        # Validate the structure
        return self._validate_structure(parsed)

    @staticmethod
    def _strip_code_fences(text: str) -> str:
        """Remove ```json ... ``` fences if present."""
        text = text.strip()
        # Match ```json ... ``` or ``` ... ```
        fence_match = re.match(r"^```(?:json)?\s*\n?(.*?)\n?```\s*$", text, re.DOTALL)
        if fence_match:
            return fence_match.group(1).strip()
        return text

    @staticmethod
    def _extract_json_object(text: str) -> Optional[Dict[str, Any]]:
        """Try to find and parse a JSON object embedded in the text."""
        # Find the first '{' and last '}' that balance
        start = text.find("{")
        if start == -1:
            return None
        depth = 0
        for i in range(start, len(text)):
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
                if depth == 0:
                    candidate = text[start:i + 1]
                    try:
                        return json.loads(candidate)
                    except json.JSONDecodeError:
                        return None
        return None

    @staticmethod
    def _validate_structure(parsed: Any) -> Optional[Dict[str, Any]]:
        """
        Validate that the parsed JSON matches our expected schema.
        Returns the validated dict, or None if invalid.
        """
        if not isinstance(parsed, dict):
            return None

        # Required top-level keys
        required_keys = {
            "clinical_analysis", "evidence_integration", "diagnostic_assessment",
            "safety_evaluation", "patient_centered_care", "final_recommendations"
        }
        if not required_keys.issubset(set(parsed.keys())):
            missing = required_keys - set(parsed.keys())
            logger.warning(f"LLM JSON missing required keys: {missing}")
            return None

        # Validate each section is a dict
        for key in required_keys:
            if not isinstance(parsed[key], dict):
                logger.warning(f"LLM JSON section '{key}' is not a dict")
                return None

        # Validate confidence_assessment.level is one of the allowed values
        conf = parsed.get("final_recommendations", {}).get("confidence_assessment", {})
        if isinstance(conf, dict):
            level = str(conf.get("level", "")).lower()
            if level not in ("high", "moderate", "low"):
                conf["level"] = "moderate"
                conf["score"] = 0.7
                conf["basis"] = conf.get("basis", "Default moderate confidence (LLM did not specify)")

        return parsed

    @staticmethod
    def _empty_result() -> Dict[str, Any]:
        """Return an empty structured result."""
        return {
            "clinical_analysis": {"summary": "", "key_findings": []},
            "evidence_integration": {
                "guidelines": "", "research": "", "reasoning_chain": [], "cited_sources": []
            },
            "diagnostic_assessment": {
                "summary": "", "differential_diagnosis": [], "recommended_workup": []
            },
            "safety_evaluation": {
                "summary": "", "contraindications": [], "monitoring_recommendations": []
            },
            "patient_centered_care": {
                "communication": "", "shared_decision_elements": [], "health_literacy_considerations": ""
            },
            "final_recommendations": {
                "summary": "", "key_recommendations": [],
                "confidence_assessment": {
                    "level": "moderate", "score": 0.7, "basis": "No content available"
                },
                "limitations_and_next_steps": {"limitations": [], "next_steps": []}
            }
        }

    @staticmethod
    def _minimal_result(markdown_text: str) -> Dict[str, Any]:
        """Return a minimal result wrapping the raw text."""
        result = LLMClinicalParser._empty_result()
        result["clinical_analysis"]["summary"] = markdown_text[:1000]
        result["final_recommendations"]["summary"] = markdown_text
        result["final_recommendations"]["confidence_assessment"]["basis"] = (
            "LLM parsing failed; raw text returned as-is"
        )
        return result

    @staticmethod
    def _normalize_fallback(fallback: Dict[str, str], raw_text: str) -> Dict[str, Any]:
        """
        Convert the regex-based parser's flat dict (section_name -> text)
        into the full structured schema expected by the orchestrator.
        """
        result = LLMClinicalParser._empty_result()

        result["clinical_analysis"]["summary"] = fallback.get("clinical_findings", "")
        result["evidence_integration"]["guidelines"] = fallback.get("evidence_recommendations", "")
        result["evidence_integration"]["research"] = fallback.get("evidence_recommendations", "")
        result["safety_evaluation"]["monitoring_recommendations"] = (
            [fallback.get("follow_up_monitoring", "")] if fallback.get("follow_up_monitoring") else []
        )
        result["patient_centered_care"]["communication"] = fallback.get("patient_communication", "")
        result["final_recommendations"]["summary"] = fallback.get("final_recommendation", "")
        result["final_recommendations"]["limitations_and_next_steps"]["limitations"] = (
            [fallback.get("limitations", "")] if fallback.get("limitations") else []
        )

        # Confidence from parsed text
        conf_text = fallback.get("confidence_level", "")
        if conf_text:
            conf_lower = conf_text.lower()
            if "high" in conf_lower and "moderate" not in conf_lower and "low" not in conf_lower:
                level, score = "high", 0.9
            elif "low" in conf_lower and "high" not in conf_lower and "moderate" not in conf_lower:
                level, score = "low", 0.4
            else:
                level, score = "moderate", 0.7
            result["final_recommendations"]["confidence_assessment"] = {
                "level": level, "score": score, "basis": conf_text[:200]
            }

        return result


# ---------------------------------------------------------------------------
# Convenience function
# ---------------------------------------------------------------------------

_default_parser: Optional[LLMClinicalParser] = None


def get_clinical_parser(model_name: str = LLMClinicalParser.DEFAULT_MODEL,
                        fallback_parser=None) -> LLMClinicalParser:
    """Get a singleton LLMClinicalParser instance."""
    global _default_parser
    if _default_parser is None or _default_parser.model_name != model_name:
        _default_parser = LLMClinicalParser(model_name=model_name, fallback_parser=fallback_parser)
    return _default_parser
