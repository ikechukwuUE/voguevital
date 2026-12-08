"""
Test suite for VogueVital Medical CDSS Flask Web Application.

Verifies:
- GET / (UI Dashboard HTML template rendering)
- POST /api/chat (Clinical Decision Support and consultation reasoning)
- GET /api/tools & POST /api/tools/call (FastMCP 12 tools)
- GET /api/resources & GET /api/resources/read (FastMCP 6 resources)
- GET /api/prompts & POST /api/prompts/render (FastMCP 4 prompts)
- GET /api/health (Diagnostics)
"""
from __future__ import annotations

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

from app import app


class TestFlaskCDSSApp(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_get_dashboard_index(self):
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"VogueVital", res.data)
        self.assertIn(b"Clinical Decision Support", res.data)

    def test_get_system_health(self):
        res = self.client.get("/api/health")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["status"], "healthy")
        self.assertIn("diagnostics", data)

    def test_list_tools(self):
        res = self.client.get("/api/tools")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["count"], 12)
        tool_names = [t["name"] for t in data["tools"]]
        self.assertIn("calculate_heart_score", tool_names)
        self.assertIn("calculate_cha2ds2_vasc", tool_names)
        self.assertIn("check_drug_interactions", tool_names)
        self.assertIn("query_nstg_guidelines", tool_names)

    def test_call_heart_score_tool(self):
        res = self.client.post("/api/tools/call", json={
            "tool": "calculate_heart_score",
            "arguments": {
                "history_score": 2,
                "ecg_score": 1,
                "age_score": 1,
                "risk_factors_score": 2,
                "troponin_score": 1
            }
        })
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["status"], "success")
        self.assertEqual(data["result"]["score"], 7)
        self.assertEqual(data["result"]["risk_level"], "High Risk")

    def test_call_chads_score_tool(self):
        res = self.client.post("/api/tools/call", json={
            "tool": "calculate_cha2ds2_vasc",
            "arguments": {
                "age": 72,
                "female": False,
                "chf_history": False,
                "hypertension": True,
                "stroke_tia_history": False,
                "vascular_disease": False,
                "diabetes": True
            }
        })
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["status"], "success")
        self.assertEqual(data["result"]["score"], 3)
        self.assertIn("Oral anticoagulation", data["result"]["clinical_recommendation"])

    def test_call_drug_interactions_tool(self):
        res = self.client.post("/api/tools/call", json={
            "tool": "check_drug_interactions",
            "arguments": {
                "drugs": ["Warfarin", "Aspirin", "Lisinopril"]
            }
        })
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["status"], "success")
        self.assertGreater(data["result"]["interactions_count"], 0)

    def test_call_guidelines_tool(self):
        res = self.client.post("/api/tools/call", json={
            "tool": "query_nstg_guidelines",
            "arguments": {
                "query": "malaria in pregnancy",
                "max_results": 2
            }
        })
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["status"], "success")
        self.assertGreaterEqual(len(data["result"]["guidelines"]), 1)

    def test_list_resources(self):
        res = self.client.get("/api/resources")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["count"], 7)

    def test_read_guidelines_summary_resource(self):
        res = self.client.get("/api/resources/read?uri=guidelines://summary")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["status"], "success")
        self.assertEqual(data["content"]["nigerian_standard_treatment_guidelines_count"], 270)
        self.assertGreaterEqual(data["content"]["epfl_global_guidelines_count"], 1)

    def test_read_specific_guideline_resource(self):
        res = self.client.get("/api/resources/read?uri=guidelines://nstg/acute-coronary-syndrome")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["status"], "success")
        self.assertIn("Acute Coronary Syndrome", data["content"]["condition"])

    def test_read_epfl_guideline_resource(self):
        res = self.client.get("/api/resources/read?uri=guidelines://epfl/acute-coronary-syndrome-esc-acc-aha")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["status"], "success")
        self.assertIn("Acute Coronary Syndrome", data["content"]["condition"])
        self.assertIn("International", data["content"]["jurisdiction"])

    def test_medical_news_endpoint(self):
        res = self.client.get("/api/news?category=ai")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["status"], "success")
        self.assertGreaterEqual(len(data["articles"]), 1)

    def test_medical_qa_endpoint(self):
        res = self.client.post("/api/qa", json={"question": "What is the mechanism of action of SGLT2 inhibitors?"})
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["status"], "success")
        self.assertIn("SGLT2", data["answer"])
        self.assertIsInstance(data.get("illustrations"), list)

    def test_list_prompts(self):
        res = self.client.get("/api/prompts")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["status"], "success")
        prompt_names = [p["name"] for p in data["prompts"]]
        self.assertIn("clinical_case_intake", prompt_names)
        self.assertIn("differential_diagnosis_reasoning", prompt_names)

    def test_render_prompt(self):
        res = self.client.post("/api/prompts/render", json={
            "prompt_name": "clinical_case_intake",
            "arguments": {
                "chief_complaint": "Retrosternal chest pain",
                "patient_age": "62",
                "patient_sex": "Male"
            }
        })
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["status"], "success")
        self.assertIn("PICO", data["rendered_prompt"])
        self.assertIn("Retrosternal chest pain", data["rendered_prompt"])

    def test_chat_greeting(self):
        for msg in ("Hello!", "hiii", "good day", "thanks"):
            res = self.client.post("/api/chat", json={"query": msg})
            self.assertEqual(res.status_code, 200)
            data = res.get_json()
            self.assertEqual(data["intent"], "greeting")
            self.assertIn("Welcome to VogueVital Medical CDSS", data["reply"])
            self.assertIsNone(data.get("conversation_id"))

    def test_chat_clinical_chest_pain_case(self):
        query = (
            "PATIENT PRESENTATION:\n"
            "- Chief Complaint: Crushing retrosternal chest pain with nausea\n"
            "- Age: 62 | Sex: Male\n"
            "YOUR INTAKE RESPONSIBILITIES:\n"
            "1. Formulate PICO question\n"
            "2. Screen for Red Flags\n"
            "3. Apply HEART score\n"
        )
        res = self.client.post("/api/chat", json={"query": query})
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["intent"], "clinical_decision_support")
        self.assertNotIn("Welcome to VogueVital Medical CDSS", data["reply"])
        self.assertIn("PICO", data["reply"])
        self.assertIn("HEART", data["reply"])
        self.assertIn("High Risk", data["reply"])
        self.assertIn("Acute Coronary Syndrome", data["reply"])
        self.assertEqual(len(data.get("agent_trace", [])), 6)

    def test_analytics_endpoint(self):
        res = self.client.get("/api/analytics")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["status"], "success")
        self.assertIn("corpus", data)
        self.assertIn("retrieval", data)
        self.assertGreater(data["retrieval"]["indexed_documents"], 0)
        self.assertEqual(data["mcp"]["tools"], 12)

    def test_paginated_catalog_search(self):
        res = self.client.get("/api/resources/read?uri=guidelines://catalog&search=malaria&limit=5&offset=0")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["status"], "success")
        self.assertLessEqual(len(data["content"]["catalog"]), 5)

    def test_conversation_memory_and_followup(self):
        # 1. Start a case via /api/chat (auto-creates conversation)
        r1 = self.client.post("/api/chat", json={"query": "17yo male with cola-colored urine and fever x 2 weeks"})
        self.assertEqual(r1.status_code, 200)
        d1 = r1.get_json()
        conv_id = d1.get("conversation_id")
        self.assertTrue(conv_id)

        # 2. Follow up on the same conversation_id
        r2 = self.client.post("/api/chat", json={"query": "Repeat creatinine is 2.8 mg/dL, what next?", "conversation_id": conv_id})
        self.assertEqual(r2.status_code, 200)

        # 3. Verify saved conversation has 4 messages (2 user + 2 assistant)
        r_get = self.client.get(f"/api/conversations/{conv_id}")
        self.assertEqual(r_get.status_code, 200)
        conv = r_get.get_json()["conversation"]
        self.assertEqual(conv["message_count"], 4)

        # 4. Verify it appears in /api/conversations and can be deleted cleanly
        r_list = self.client.get("/api/conversations")
        self.assertEqual(r_list.status_code, 200)
        self.assertTrue(any(c["id"] == conv_id for c in r_list.get_json()["conversations"]))

        r_del = self.client.delete(f"/api/conversations/{conv_id}")
        self.assertEqual(r_del.status_code, 200)

    def test_vision_and_voice_endpoints_validation(self):
        r_vis = self.client.post("/api/vision/extract", json={})
        self.assertEqual(r_vis.status_code, 400)
        r_aud = self.client.post("/api/voice/transcribe")
        self.assertEqual(r_aud.status_code, 400)
        r_tts = self.client.post("/api/voice/speak", json={})
        self.assertEqual(r_tts.status_code, 400)

    def test_chat_stream_sse_endpoint(self):
        res = self.client.post("/api/chat/stream", json={"query": "62yo male with crushing chest pain"})
        self.assertEqual(res.status_code, 200)
        self.assertIn("text/event-stream", res.content_type)
        body = res.data.decode("utf-8")
        self.assertIn("event: agent", body)
        self.assertIn("event: done", body)


if __name__ == "__main__":
    unittest.main()
