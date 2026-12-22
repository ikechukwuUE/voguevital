"""
Automated Unit and Integration Test Suite for VogueVital FastMCP Server.
Tests clinical risk calculators, safety checkers, guideline resource resolution,
and the official FastMCP SDK integration.
"""
import asyncio
import json
import tempfile
import unittest
from pathlib import Path
import sys
from unittest.mock import patch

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
from clinical_engine.guideline_store import GuidelineOverlayStore
from resources import guidelines_resource
import server as server_module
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

    def test_summary_counts_unique_epfl_files_and_jsonl_records_like_catalog(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            nstg_dir = root / "nstg"
            epfl_dir = root / "epfl"
            nstg_dir.mkdir()
            epfl_dir.mkdir()
            (nstg_dir / "Malaria.txt").write_text("NSTG", encoding="utf-8")
            (epfl_dir / "Asthma (WHO).txt").write_text("WHO guideline", encoding="utf-8")
            (epfl_dir / "Hypertension (NICE).txt").write_text("NICE guideline", encoding="utf-8")
            jsonl_path = epfl_dir / "all_guidelines.jsonl"
            jsonl_path.write_text(
                '{"title":"Asthma","source":"WHO"}\n'
                '{"title":"COPD","source":"NICE"}\n',
                encoding="utf-8",
            )
            with (
                patch.object(guidelines_resource, "NSTG_RAW_DIR", nstg_dir),
                patch.object(guidelines_resource, "EPFL_RAW_DIR", epfl_dir),
                patch.object(guidelines_resource, "EPFL_JSONL", jsonl_path),
                patch.object(guidelines_resource.guideline_store, "list_changes", return_value={}),
            ):
                summary = get_guidelines_summary()
                catalog = get_guidelines_catalog()

        self.assertEqual(summary["epfl_global_guidelines_count"], 3)
        self.assertEqual(summary["total_clinical_guidelines"], catalog["total_conditions"])
        self.assertEqual(catalog["total_conditions"], 4)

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
        self.assertEqual(len(tools), 24)
        tool_names = [t.name for t in tools]
        self.assertIn("calculate_hearts_score_tool", tool_names)
        self.assertIn("check_drug_interactions_tool", tool_names)
        self.assertIn("run_clinical_decision_support_tool", tool_names)
        self.assertIn("list_guidelines_tool", tool_names)
        self.assertIn("restore_guideline_tool", tool_names)
        self.assertIn("list_external_mcp_tools_tool", tool_names)
        self.assertIn("call_external_mcp_tool_tool", tool_names)
        self.assertIn("search_clinical_trials_tool", tool_names)
        self.assertIn("search_rxnorm_medications_tool", tool_names)
        self.assertIn("search_fda_drug_labels_tool", tool_names)
        self.assertIn("search_fda_adverse_event_signals_tool", tool_names)

    def test_guideline_writes_are_disabled_by_default(self):
        with self.assertRaisesRegex(PermissionError, "Guideline mutations are disabled"):
            server_module._require_mcp_guideline_write(confirmed=True)

    def test_mcp_guideline_crud_when_writes_are_opted_in(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = GuidelineOverlayStore(Path(temp_dir) / "guidelines.db")
            with (
                patch.object(server_module, "MCP_GUIDELINE_WRITES_ENABLED", True),
                patch.object(server_module, "guideline_store", store),
                patch.object(guidelines_resource, "guideline_store", store),
            ):
                created_result = asyncio.run(mcp.call_tool(
                    "create_guideline_tool",
                    {
                        "dataset": "epfl",
                        "guideline_json": json.dumps({
                            "title": "MCP Managed Test",
                            "full_text": "MCP guideline content.",
                        }),
                        "confirmed": True,
                    },
                ))
                self.assertFalse(created_result.is_error)
                record_id = created_result.structured_content["guideline"]["id"]

                updated_result = asyncio.run(mcp.call_tool(
                    "update_guideline_tool",
                    {
                        "record_id": record_id,
                        "guideline_json": json.dumps({"title": "MCP Updated Test"}),
                        "confirmed": True,
                    },
                ))
                self.assertFalse(updated_result.is_error)
                self.assertEqual(
                    updated_result.structured_content["guideline"]["condition"],
                    "MCP Updated Test",
                )

                deleted_result = asyncio.run(mcp.call_tool(
                    "delete_guideline_tool",
                    {"record_id": record_id, "confirmed": True},
                ))
                self.assertFalse(deleted_result.is_error)
                self.assertEqual(store.get_change(record_id), None)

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
        templates = asyncio.run(mcp.list_resource_templates())
        template_uris = [template.uri_template for template in templates]
        self.assertIn("guidelines://record/{record_id}", template_uris)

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
