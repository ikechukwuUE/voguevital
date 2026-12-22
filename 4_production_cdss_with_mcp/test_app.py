"""
Test suite for VogueVital Medical CDSS Flask Web Application.

Verifies:
- GET / (UI Dashboard HTML template rendering)
- POST /api/chat (Clinical Decision Support and consultation reasoning)
- GET /api/tools & POST /api/tools/call (12 web-dispatched clinical tools)
- GET /api/resources & GET /api/resources/read (8 resource templates)
- Admin-only guideline overlay CRUD and source restoration
- GET /api/prompts & POST /api/prompts/render (FastMCP 4 prompts)
- GET /api/health (Diagnostics)
"""
from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
import sys
from urllib.parse import parse_qs, urlparse
import uuid
from unittest.mock import AsyncMock, Mock, patch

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

import app as app_module
from app import app
from clinical_engine.account_store import AccountStore
from clinical_engine.conversation_memory import ConversationMemory
from clinical_engine.guideline_store import GuidelineOverlayStore
from resources import guidelines_resource
from tools import guidelines_retrieval

app.config["TESTING"] = True


class TestFlaskCDSSApp(unittest.TestCase):
    def setUp(self):
        test_dir = tempfile.TemporaryDirectory()
        self.addCleanup(test_dir.cleanup)
        original_accounts = app_module.accounts
        original_memory = app_module.memory
        self.addCleanup(setattr, app_module, "accounts", original_accounts)
        self.addCleanup(setattr, app_module, "memory", original_memory)
        app_module.accounts = AccountStore(Path(test_dir.name) / "accounts.db")
        app_module.memory = ConversationMemory(Path(test_dir.name) / "conversations.db")
        self.client = app.test_client()
        response = self.client.post("/api/auth/register", json={
            "name": "Test Clinician",
            "email": f"test-{uuid.uuid4().hex}@example.test",
            "password": "test-password-123",
        })
        self.assertEqual(response.status_code, 201, response.get_json())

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

    def test_external_mcp_endpoints_require_sign_in(self):
        response = app.test_client().get("/api/external-mcp/tools")
        self.assertEqual(response.status_code, 401)

    def test_external_mcp_call_requires_no_phi_confirmation(self):
        with patch.object(app_module.remote_mcp_client, "call_tool_sync") as call_tool:
            response = self.client.post("/api/external-mcp/call", json={
                "server_id": "tavily",
                "tool": "tavily_search",
                "arguments": {"query": "general malaria treatment guidelines"},
            })
        self.assertEqual(response.status_code, 400)
        self.assertIn("no identifiable patient information", response.get_json()["message"])
        call_tool.assert_not_called()

    def test_external_mcp_call_forwards_confirmed_general_query(self):
        expected = {
            "server_id": "tavily",
            "tool": "tavily_search",
            "result": {"content": [{"type": "text", "text": "source result"}]},
        }
        with patch.object(
            app_module.remote_mcp_client,
            "call_tool_sync",
            return_value=expected,
        ) as call_tool:
            response = self.client.post("/api/external-mcp/call", json={
                "server_id": "tavily",
                "tool": "tavily_search",
                "arguments": {"query": "general malaria treatment guidelines"},
                "confirm_no_phi": True,
            })
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(response.get_json()["status"], "success")
        self.assertEqual(response.get_json()["result"], expected["result"])
        call_tool.assert_called_once_with(
            "tavily",
            "tavily_search",
            {"query": "general malaria treatment guidelines"},
        )

    def test_external_mcp_failure_is_reported_as_gateway_error(self):
        with patch.object(
            app_module.remote_mcp_client,
            "call_tool_sync",
            side_effect=app_module.RemoteMCPError("Remote server unavailable."),
        ):
            response = self.client.post("/api/external-mcp/call", json={
                "server_id": "tavily",
                "tool": "tavily_search",
                "arguments": {"query": "general clinical guidance"},
                "confirm_no_phi": True,
            })
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.get_json()["status"], "error")
        self.assertEqual(response.get_json()["message"], "Remote server unavailable.")

    def test_mcp_research_requires_no_phi_confirmation(self):
        with patch("clinical_engine.mcp_research_agent.run_mcp_research", new=AsyncMock()) as run_agent:
            response = self.client.post("/api/mcp/research", json={
                "query": "general asthma inhaler evidence",
            })
        self.assertEqual(response.status_code, 400)
        run_agent.assert_not_awaited()

    def test_mcp_research_runs_discovered_tool_host_after_confirmation(self):
        result = {
            "status": "success",
            "answer": "Research summary",
            "tools_discovered": 6,
            "tool_calls": [{"tool_id": "local::search_biomedical_literature_tool", "source": "Europe PMC"}],
        }
        with patch(
            "clinical_engine.mcp_research_agent.run_mcp_research",
            new=AsyncMock(return_value=result),
        ) as run_agent:
            response = self.client.post("/api/mcp/research", json={
                "query": "general asthma inhaler evidence",
                "confirm_no_phi": True,
            })
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(response.get_json()["answer"], "Research summary")
        run_agent.assert_awaited_once()
        self.assertEqual(run_agent.await_args.args[0], "general asthma inhaler evidence")
        self.assertIs(run_agent.await_args.args[1], app_module.mcp)

    def test_list_resources(self):
        res = self.client.get("/api/resources")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["count"], 8)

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
        self.assertTrue(data["content"]["record"]["pico_elements"]["population"])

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
        self.assertEqual(data["mcp"]["tools"], 24)

    def test_guideline_management_is_admin_only(self):
        response = self.client.post("/api/admin/guidelines", json={
            "dataset": "epfl",
            "guideline": {"title": "Restricted guideline", "full_text": "Clinical guidance."},
        })
        self.assertEqual(response.status_code, 403)

    def test_admin_can_create_update_and_remove_managed_guideline(self):
        test_dir = tempfile.TemporaryDirectory()
        self.addCleanup(test_dir.cleanup)
        test_store = GuidelineOverlayStore(Path(test_dir.name) / "guidelines.db")
        original_app_store = app_module.guideline_store
        original_resource_store = guidelines_resource.guideline_store
        original_retrieval_store = guidelines_retrieval.guideline_store
        self.addCleanup(setattr, app_module, "guideline_store", original_app_store)
        self.addCleanup(setattr, guidelines_resource, "guideline_store", original_resource_store)
        self.addCleanup(setattr, guidelines_retrieval, "guideline_store", original_retrieval_store)
        app_module.guideline_store = test_store
        guidelines_resource.guideline_store = test_store
        guidelines_retrieval.guideline_store = test_store
        self._promote_current_user_to_admin()

        created = self.client.post("/api/admin/guidelines", json={
            "dataset": "epfl",
            "guideline": {
                "title": "VogueVitalZorbaxTestGuideline",
                "full_text": "Initial zorbax clinical guidance.",
            },
        })
        self.assertEqual(created.status_code, 201, created.get_json())
        record_id = created.get_json()["guideline"]["id"]
        self.assertTrue(record_id.startswith("managed:"))
        nstg_catalog = guidelines_resource.get_guidelines_catalog("nstg")["catalog"]
        self.assertNotIn(record_id, [item["id"] for item in nstg_catalog])

        updated = self.client.patch(f"/api/admin/guidelines/{record_id}", json={
            "title": "UpdatedVogueVitalZorbaxTestGuideline",
            "full_text": "Updated zorbax clinical guidance.",
        })
        self.assertEqual(updated.status_code, 200, updated.get_json())
        self.assertEqual(
            updated.get_json()["guideline"]["condition"],
            "UpdatedVogueVitalZorbaxTestGuideline",
        )
        search = guidelines_retrieval.search_clinical_guidelines(
            "UpdatedVogueVitalZorbaxTestGuideline",
            top_k=5,
            dataset_filter="epfl",
        )
        self.assertEqual(search["retrieval_method"], "cached_bm25_structured_index")
        self.assertIn(record_id, [item["record_id"] for item in search["guidelines"]])

        removed = self.client.delete(
            f"/api/admin/guidelines/{record_id}",
            json={"confirm": True},
        )
        self.assertEqual(removed.status_code, 200, removed.get_json())
        missing = self.client.get(f"/api/guidelines/{record_id}")
        self.assertEqual(missing.status_code, 404)
        search_after_delete = guidelines_retrieval.search_clinical_guidelines(
            "UpdatedVogueVitalZorbaxTestGuideline",
            top_k=5,
            dataset_filter="epfl",
        )
        self.assertNotIn(
            record_id,
            [item["record_id"] for item in search_after_delete["guidelines"]],
        )

    def test_admin_can_tombstone_and_restore_source_guideline(self):
        test_dir = tempfile.TemporaryDirectory()
        self.addCleanup(test_dir.cleanup)
        test_store = GuidelineOverlayStore(Path(test_dir.name) / "guidelines.db")
        original_app_store = app_module.guideline_store
        original_resource_store = guidelines_resource.guideline_store
        self.addCleanup(setattr, app_module, "guideline_store", original_app_store)
        self.addCleanup(setattr, guidelines_resource, "guideline_store", original_resource_store)
        app_module.guideline_store = test_store
        guidelines_resource.guideline_store = test_store
        self._promote_current_user_to_admin()

        source = next(
            item
            for item in guidelines_resource.get_guidelines_catalog("nstg")["catalog"]
            if "Acute Coronary Syndrome" in item["condition"]
        )
        record_id = source["id"]
        removed = self.client.delete(
            f"/api/admin/guidelines/{record_id}",
            json={"confirm": True},
        )
        self.assertEqual(removed.status_code, 200, removed.get_json())
        deleted = self.client.get("/api/admin/guidelines/deleted")
        self.assertIn(record_id, [item["record_id"] for item in deleted.get_json()["guidelines"]])

        restored = self.client.post(f"/api/admin/guidelines/{record_id}/restore")
        self.assertEqual(restored.status_code, 200, restored.get_json())
        self.assertEqual(restored.get_json()["guideline"]["id"], record_id)

    def _promote_current_user_to_admin(self):
        with self.client.session_transaction() as session:
            user_id = session["user_id"]
        with app_module.accounts._connect() as connection:
            connection.execute(
                "UPDATE accounts SET is_admin = 1 WHERE id = ?",
                (int(user_id),),
            )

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

    def test_accounts_isolate_saved_conversations(self):
        created = self.client.post("/api/conversations", json={"title": "Private case"})
        self.assertEqual(created.status_code, 201)
        conversation_id = created.get_json()["conversation"]["id"]

        other_client = app.test_client()
        response = other_client.post("/api/auth/register", json={
            "name": "Other Clinician",
            "email": f"other-{uuid.uuid4().hex}@example.test",
            "password": "other-password-123",
        })
        self.assertEqual(response.status_code, 201)
        self.assertEqual(other_client.get("/api/conversations").get_json()["count"], 0)
        self.assertEqual(
            other_client.get(f"/api/conversations/{conversation_id}").status_code,
            404,
        )

    def test_clinical_api_requires_sign_in_and_csrf(self):
        anonymous = app.test_client()
        self.assertEqual(anonymous.get("/api/conversations").status_code, 401)
        self.assertEqual(
            self.client.post("/api/settings/llm/shared", json={"provider": "groq"}).status_code,
            403,
        )

        was_testing = app.testing
        app.testing = False
        try:
            response = self.client.post("/api/conversations", json={"title": "CSRF check"})
            self.assertEqual(response.status_code, 403)
        finally:
            app.testing = was_testing

    def test_legacy_conversations_can_be_claimed_by_admin(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database = Path(temp_dir) / "conversations.db"
            connection = sqlite3.connect(database)
            connection.execute(
                """
                CREATE TABLE conversations (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    specialty TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                "INSERT INTO conversations VALUES (?, ?, ?, ?, ?)",
                ("legacy-case", "Legacy", "", "2025-01-01T00:00:00+00:00", "2025-01-01T00:00:00+00:00"),
            )
            connection.commit()
            connection.close()

            store = ConversationMemory(database)
            legacy = {"id": "legacy-case"}
            owned = store.create_conversation(title="Already owned", owner_id="other-user")

            self.assertEqual(store.claim_legacy_conversations("initial-admin"), 1)
            self.assertEqual(
                [item["id"] for item in store.list_conversations(owner_id="initial-admin")],
                [legacy["id"]],
            )
            self.assertEqual(
                [item["id"] for item in store.list_conversations(owner_id="other-user")],
                [owned["id"]],
            )

    def test_initial_admin_setup_claims_legacy_history(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            original_accounts = app_module.accounts
            original_memory = app_module.memory
            original_token = app.config["ADMIN_SETUP_TOKEN"]
            app_module.accounts = AccountStore(Path(temp_dir) / "accounts.db")
            app_module.memory = ConversationMemory(Path(temp_dir) / "conversations.db")
            legacy = app_module.memory.create_conversation(title="Before accounts")
            app.config["ADMIN_SETUP_TOKEN"] = "one-time-test-admin-token"
            try:
                client = app.test_client()
                response = client.post("/api/auth/register", json={
                    "name": "Initial Administrator",
                    "email": "initial-admin@example.test",
                    "password": "initial-admin-password-123",
                    "admin_setup_token": "one-time-test-admin-token",
                })
                self.assertEqual(response.status_code, 201)
                self.assertTrue(response.get_json()["user"]["is_admin"])
                self.assertEqual(
                    [item["id"] for item in app_module.memory.list_conversations(
                        owner_id=response.get_json()["user"]["id"]
                    )],
                    [legacy["id"]],
                )
            finally:
                app_module.accounts = original_accounts
                app_module.memory = original_memory
                app.config["ADMIN_SETUP_TOKEN"] = original_token

    def test_model_picker_filters_provider_catalog_and_marks_recommendations(self):
        response_data = {
            "data": [
                {"id": "openai/gpt-oss-120b"},
                {"id": "provider-only-model"},
            ]
        }
        provider_response = Mock()
        provider_response.json.return_value = response_data
        with patch.object(app_module.requests, "get", return_value=provider_response):
            response = self.client.post("/api/settings/llm/models", json={
                "provider": "groq",
                "api_key": "temporary-test-key",
            })

        self.assertEqual(response.status_code, 200)
        models = response.get_json()["models"]
        recommended = next(model for model in models if model["id"] == "openai/gpt-oss-120b")
        self.assertTrue(recommended["recommended"])
        self.assertFalse(next(model for model in models if model["id"] == "provider-only-model")["recommended"])
        provider_response.raise_for_status.assert_called_once()

    def test_private_provider_key_is_encrypted_and_never_returned(self):
        with patch.dict(os.environ, {"VOGUEVITAL_SECRET_KEY": "stable-test-encryption-secret"}):
            saved = self.client.post("/api/settings/llm", json={
                "provider": "groq",
                "api_key": "private-test-key-123",
                "model": "openai/gpt-oss-120b",
            })
            self.assertEqual(saved.status_code, 200)

            settings = self.client.get("/api/settings/llm")
            self.assertEqual(settings.status_code, 200)
            payload = settings.get_json()
            self.assertTrue(payload["private_key_configured"])
            self.assertTrue(payload["has_active_key"])
            self.assertNotIn("api_key", payload)

    def test_unreadable_private_key_can_be_replaced_without_losing_account(self):
        with self.client.session_transaction() as user_session:
            user_id = user_session["user_id"]

        with patch.dict(os.environ, {"VOGUEVITAL_SECRET_KEY": "original-test-secret"}):
            encrypted_key = app_module._get_keys_fernet().encrypt(
                b"old-private-test-key"
            ).decode("ascii")
            app_module.accounts.save_llm_settings(
                user_id, "groq", "old-model", encrypted_key
            )

        with patch.dict(os.environ, {"VOGUEVITAL_SECRET_KEY": "replacement-test-secret"}):
            settings = self.client.get("/api/settings/llm")
            self.assertEqual(settings.status_code, 200)
            settings_payload = settings.get_json()
            self.assertTrue(settings_payload["private_key_configured"])
            self.assertTrue(settings_payload["private_key_unreadable"])
            self.assertNotIn("api_key", settings_payload)

            unchanged = self.client.post("/api/settings/llm", json={
                "provider": "groq",
                "model": "new-model",
            })
            self.assertEqual(unchanged.status_code, 409)

            with patch.object(app_module, "_available_provider_models", return_value=[]):
                models = self.client.post("/api/settings/llm/models", json={
                    "provider": "groq",
                    "api_key": "replacement-private-test-key",
                })
            self.assertEqual(models.status_code, 200)

            replaced = self.client.post("/api/settings/llm", json={
                "provider": "groq",
                "api_key": "replacement-private-test-key",
                "model": "new-model",
            })
            self.assertEqual(replaced.status_code, 200, replaced.get_json())

            settings = self.client.get("/api/settings/llm")
            self.assertEqual(settings.status_code, 200)
            self.assertFalse(settings.get_json()["private_key_unreadable"])
            saved = app_module.accounts.get_llm_settings(user_id)
            self.assertEqual(
                app_module._get_keys_fernet().decrypt(
                    saved["encrypted_api_key"].encode("ascii")
                ).decode("utf-8"),
                "replacement-private-test-key",
            )

    def test_google_oauth_state_and_verified_profile_create_session(self):
        token_response = Mock()
        token_response.json.return_value = {"access_token": "mock-google-access-token"}
        profile_response = Mock()
        profile_response.json.return_value = {
            "sub": "google-user-001",
            "email": "google-clinician@example.test",
            "email_verified": True,
            "name": "Google Clinician",
        }
        with patch.dict(os.environ, {
            "GOOGLE_CLIENT_ID": "test-client-id",
            "GOOGLE_CLIENT_SECRET": "test-client-secret",
            "GOOGLE_OAUTH_REDIRECT_URI": "https://example.test/auth/google/callback",
        }):
            with patch.object(app_module.requests, "post", return_value=token_response), patch.object(
                app_module.requests, "get", return_value=profile_response
            ):
                start = self.client.get("/auth/google")
                state = parse_qs(urlparse(start.location).query)["state"][0]
                callback = self.client.get(
                    "/auth/google/callback",
                    query_string={"state": state, "code": "mock-auth-code"},
                )

        self.assertEqual(callback.status_code, 302)
        user = self.client.get("/api/auth/session").get_json()["user"]
        self.assertEqual(user["email"], "google-clinician@example.test")
        self.assertEqual(user["name"], "Google Clinician")


if __name__ == "__main__":
    unittest.main()
