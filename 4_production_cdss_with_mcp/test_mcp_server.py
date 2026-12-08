"""
Automated Unit and Integration Test Suite for VogueVital FastMCP Server.
Tests clinical risk calculators, safety checkers, guideline resource resolution,
and the official FastMCP SDK integration.
"""
import asyncio
import json
import unittest
from pathlib import Path
import sys

# Ensure root and package directory are in sys.path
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

from tools import (
    calculate_chads2vasc,
    calculate_hearts_score,
    calculate_wells_pe,
    check_drug_interactions,
    check_contraindications,
    search_clinical_guidelines,
    explain_medical_term,
)
from resources import (
    get_guidelines_summary,
    get_guidelines_catalog,
    get_nstg_guideline,
    get_schemas_catalog,
    get_schema,
    get_system_health,
)
from prompts import (
    get_prompts_catalog,
    render_prompt,
)
from server import mcp


class TestClinicalCalculators(unittest.TestCase):
    def test_chads2vasc_low_risk_male(self):
        res = calculate_chads2vasc(age=40, sex="M")
        self.assertEqual(res["score"], 0)
        self.assertEqual(res["risk_level"], "Low Risk")

    def test_chads2vasc_high_risk_female(self):
        res = calculate_chads2vasc(
            age=76,
            sex="Female",
            hypertension=True,
            diabetes=True,
            stroke=True
        )
        self.assertEqual(res["score"], 7)
        self.assertEqual(res["risk_level"], "High Risk")
        self.assertIn("Oral anticoagulation", res["clinical_recommendation"])

    def test_hearts_score_low_risk(self):
        res = calculate_hearts_score(history=0, ekg=0, age=0, risk_factors=0, troponin=0)
        self.assertEqual(res["score"], 0)
        self.assertEqual(res["risk_level"], "Low Risk")

    def test_hearts_score_high_risk(self):
        res = calculate_hearts_score(history=2, ekg=2, age=2, risk_factors=2, troponin=2)
        self.assertEqual(res["score"], 10)
        self.assertEqual(res["risk_level"], "High Risk")
        self.assertIn("early invasive strategy", res["clinical_recommendation"].lower())

    def test_wells_pe_likely(self):
        res = calculate_wells_pe(clinical_signs_dvt=True, heart_rate=110)
        self.assertEqual(res["score"], 4.5)
        self.assertEqual(res["two_tier_category"], "PE Likely")
        self.assertTrue(res["pe_likely_threshold_met"])


class TestSafetyTools(unittest.TestCase):
    def test_drug_interactions_warfarin_aspirin(self):
        res = check_drug_interactions(["Warfarin", "Aspirin", "Paracetamol"])
        self.assertEqual(res["status"], "success")
        self.assertTrue(res["has_major_interactions"])
        self.assertGreaterEqual(res["interactions_count"], 1)

    def test_contraindication_pregnancy_ace_inhibitor(self):
        res = check_contraindications(condition="Pregnancy (2nd trimester)", medication="Lisinopril")
        self.assertTrue(res["has_contraindication"])
        self.assertIn("Teratogenic", res["severity"])
        self.assertIn("Methyldopa", res["clinical_recommendation"])

    def test_explain_medical_term(self):
        res = explain_medical_term("myocardial infarction")
        self.assertEqual(res["plain_language_name"], "Heart Attack")
        self.assertIn("fuel line", res["analogy"])


class TestGuidelinesAndResources(unittest.TestCase):
    def test_guidelines_summary(self):
        summary = get_guidelines_summary()
        self.assertIn("nigerian_standard_treatment_guidelines_count", summary)
        self.assertGreater(summary["nigerian_standard_treatment_guidelines_count"], 200)

    def test_guidelines_catalog(self):
        cat = get_guidelines_catalog()
        self.assertGreater(cat["total_conditions"], 200)
        sample = cat["catalog"][0]
        self.assertIn("uri", sample)
        self.assertTrue(sample["uri"].startswith("guidelines://nstg/"))

    def test_guideline_direct_read(self):
        res = get_nstg_guideline("acute-coronary-syndrome")
        self.assertNotIn("error", res)
        self.assertIn("full_text", res)
        self.assertGreater(len(res["full_text"]), 100)

    def test_schemas_catalog_and_read(self):
        cat = get_schemas_catalog()
        self.assertGreaterEqual(len(cat["schemas"]), 3)
        schema = get_schema("guideline")
        self.assertIn("json_schema", schema)
        self.assertEqual(schema["schema_name"], "guideline")

    def test_system_health(self):
        health = get_system_health()
        self.assertEqual(health["status"], "healthy")


class TestOfficialFastMCPSDK(unittest.TestCase):
    def test_fastmcp_server_info(self):
        self.assertEqual(mcp.name, "VogueVital Medical CDSS")
        self.assertEqual(mcp.version, "1.0.0")

    def test_fastmcp_tools_list(self):
        tools = asyncio.run(mcp.list_tools())
        self.assertGreaterEqual(len(tools), 12)
        tool_names = [t.name for t in tools]
        self.assertIn("calculate_hearts_score_tool", tool_names)
        self.assertIn("check_drug_interactions_tool", tool_names)
        self.assertIn("run_clinical_decision_support_tool", tool_names)

    def test_fastmcp_tools_call(self):
        res = asyncio.run(
            mcp.call_tool(
                "calculate_hearts_score_tool",
                {"history": 1, "ekg": 1, "age": 1, "risk_factors": 1, "troponin": 1}
            )
        )
        self.assertFalse(res.is_error)
        data = res.structured_content
        self.assertEqual(data["score"], 5)
        self.assertEqual(data["risk_level"], "Moderate Risk")

    def test_fastmcp_resources_list_and_read(self):
        resources = asyncio.run(mcp.list_resources())
        uris = [str(r.uri) for r in resources]
        self.assertIn("guidelines://summary", uris)

        res_read = asyncio.run(mcp.read_resource("guidelines://summary"))
        content_text = res_read.contents[0].content
        data = json.loads(content_text)
        self.assertIn("nigerian_standard_treatment_guidelines_count", data)

    def test_fastmcp_prompts_list_and_render(self):
        prompts = asyncio.run(mcp.list_prompts())
        prompt_names = [p.name for p in prompts]
        self.assertIn("clinical_case_intake", prompt_names)

        rendered = asyncio.run(
            mcp.render_prompt(
                "clinical_case_intake",
                {"chief_complaint": "Acute onset chest pain", "patient_age": 62, "sex": "M"}
            )
        )
        msg_text = rendered.messages[0].content.text
        self.assertIn("Acute onset chest pain", msg_text)
        self.assertIn("PICO framework", msg_text)


if __name__ == "__main__":
    unittest.main()
