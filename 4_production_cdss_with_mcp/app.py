"""
VogueVital Medical CDSS — Production FastMCP Web Application.

A modern, clinical-grade Flask application built with a 3-folder architecture:
- templates/: HTML templates (index.html)
- static/: Clinical design system (CSS, JS)
- clinical_engine/: Core clinical decision support bridge integrating Module 1, Module 2, and Module 3

Exposes:
- Interactive Clinical Reasoning Consultation
- MCP Clinical Tools (HEART, CHA2DS2-VASc, Wells, Drug Safety, Guidelines, etc.)
- 6 MCP Clinical Resources (guidelines://, schemas://, system://)
- 4 MCP Clinical Prompts (PICO Intake, Differential, Drug Audit, Translation)
- Complete FastMCP stdio/SSE interoperability
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import sqlite3
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests
from cryptography.fernet import Fernet, InvalidToken

# ---------------------------------------------------------------------------
# Path & Environment Setup
# ---------------------------------------------------------------------------
PACKAGE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = PACKAGE_DIR.parent

for p in [PROJECT_ROOT, PACKAGE_DIR]:
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

# Auto-inject virtualenv site-packages if running under system python
venv_site_pkgs = list((PROJECT_ROOT / ".venv" / "lib").glob("python*/site-packages"))
if venv_site_pkgs and str(venv_site_pkgs[0].resolve()) not in sys.path:
    sys.path.insert(0, str(venv_site_pkgs[0].resolve()))

# Configure logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("VogueVital-Flask")

# ---------------------------------------------------------------------------
# Flask & MCP Imports
# ---------------------------------------------------------------------------
from flask import Flask, g, jsonify, redirect, render_template, request, Response, session, url_for

from clinical_engine.bridge import ClinicalEngineBridge
from clinical_engine.account_store import AccountStore
from clinical_engine.conversation_memory import ConversationMemory
from clinical_engine.guideline_store import (
    GuidelinePayload,
    ValidationError as GuidelineValidationError,
    guideline_store,
)
from clinical_engine.remote_mcp import (
    RemoteMCPConfigurationError,
    RemoteMCPError,
    remote_mcp_client,
)
from server import mcp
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
from resources import (
    get_guidelines_summary,
    get_guidelines_catalog,
    get_nstg_guideline,
    get_epfl_guideline,
    get_guideline_by_uri,
    get_guideline_by_id,
    get_schemas_catalog,
    get_schema,
    get_system_health,
)
from prompts import (
    get_prompts_catalog,
    render_prompt,
)

# ---------------------------------------------------------------------------
# Initialize Flask Application
# ---------------------------------------------------------------------------
app = Flask(
    __name__,
    template_folder=str(PACKAGE_DIR / "templates"),
    static_folder=str(PACKAGE_DIR / "static"),
    static_url_path="/static",
)
app.config["JSON_SORT_KEYS"] = False
app.secret_key = os.environ.get("VOGUEVITAL_SECRET_KEY") or secrets.token_hex(32)
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = os.environ.get("VOGUEVITAL_COOKIE_SECURE", "").lower() in {
    "1", "true", "yes"
}
app.config["REGISTRATION_OPEN"] = os.environ.get("VOGUEVITAL_REGISTRATION_OPEN", "true").lower() in {
    "1", "true", "yes"
}
app.config["ADMIN_SETUP_TOKEN"] = os.environ.get("VOGUEVITAL_ADMIN_SETUP_TOKEN", "")
if not os.environ.get("VOGUEVITAL_SECRET_KEY"):
    logger.warning("VOGUEVITAL_SECRET_KEY is unset; sessions will not survive application restarts.")

# Initialize unified clinical engine bridge & persistent conversation memory
bridge = ClinicalEngineBridge()
memory = ConversationMemory()
accounts = AccountStore()


def _session_user() -> Optional[Dict[str, Any]]:
    user_id = session.get("user_id")
    return accounts.get_user(str(user_id)) if user_id else None


def _set_authenticated_user(user: Dict[str, Any]) -> None:
    session.clear()
    session["user_id"] = user["id"]
    session["csrf_token"] = secrets.token_urlsafe(32)


def _get_keys_fernet() -> Fernet:
    secret = os.environ.get("VOGUEVITAL_SECRET_KEY")
    if not secret:
        raise RuntimeError("Set VOGUEVITAL_SECRET_KEY before saving private provider keys.")
    key = base64.urlsafe_b64encode(hashlib.sha256(secret.encode("utf-8")).digest())
    return Fernet(key)


def _current_user_llm_settings() -> Dict[str, str]:
    saved = accounts.get_llm_settings(g.user["id"])
    encrypted_key = saved.get("encrypted_api_key", "")
    api_key = ""
    if encrypted_key:
        try:
            api_key = _get_keys_fernet().decrypt(encrypted_key.encode("ascii")).decode("utf-8")
        except InvalidToken as exc:
            logger.warning("Could not decrypt saved LLM key for account %s", g.user["id"])
            raise RuntimeError(
                "The saved private provider key cannot be decrypted. Check VOGUEVITAL_SECRET_KEY."
            ) from exc
    return {
        "provider": saved.get("provider", ""),
        "model": saved.get("model", ""),
        "api_key": api_key,
    }


@app.before_request
def enforce_api_authentication():
    if not request.path.startswith("/api/") or request.path == "/api/health":
        return None

    if request.path.startswith("/api/auth/"):
        user = _session_user()
        if user:
            g.user = user
        if request.method not in {"GET", "HEAD", "OPTIONS"} and not app.testing:
            supplied = request.headers.get("X-CSRF-Token", "")
            expected = session.get("csrf_token", "")
            if not expected or not hmac.compare_digest(supplied, expected):
                return jsonify({"status": "error", "message": "Invalid or missing CSRF token."}), 403
        return None

    user = _session_user()
    if user is None:
        return jsonify({"status": "error", "message": "Sign in to access VogueVital."}), 401
    g.user = user

    if request.method not in {"GET", "HEAD", "OPTIONS"} and not app.testing:
        supplied = request.headers.get("X-CSRF-Token", "")
        expected = session.get("csrf_token", "")
        if not expected or not hmac.compare_digest(supplied, expected):
            return jsonify({"status": "error", "message": "Invalid or missing CSRF token."}), 403
    return None

# ---------------------------------------------------------------------------
# Tool Dispatcher Map (FastMCP 12 Tools)
# ---------------------------------------------------------------------------
TOOL_DISPATCHER = {
    "calculate_heart_score": lambda args: calculate_hearts_score(
        history=int(args.get("history_score", args.get("history", 0))),
        ekg=int(args.get("ecg_score", args.get("ekg", 0))),
        age=int(args.get("age_score", args.get("age", 0))),
        risk_factors=int(args.get("risk_factors_score", args.get("risk_factors", 0))),
        troponin=int(args.get("troponin_score", args.get("troponin", 0))),
    ),
    "calculate_cha2ds2_vasc": lambda args: calculate_chads2vasc(
        age=int(args.get("age", 65)),
        sex=args.get("sex", "female" if args.get("female") else "male"),
        chf=bool(args.get("chf", args.get("chf_history", False))),
        hypertension=bool(args.get("hypertension", False)),
        diabetes=bool(args.get("diabetes", False)),
        stroke=bool(args.get("stroke", args.get("stroke_tia_history", False))),
        vascular_disease=bool(args.get("vascular_disease", False)),
    ),
    "calculate_wells_pe_score": lambda args: calculate_wells_pe(
        clinical_signs_dvt=bool(args.get("clinical_signs_dvt", False)),
        pe_most_likely=bool(args.get("pe_most_likely", False)),
        heart_rate=int(args.get("heart_rate", 80)),
        immobilization_or_surgery=bool(args.get("immobilization_or_surgery", False)),
        prior_dvt_or_pe=bool(args.get("prior_dvt_or_pe", args.get("previous_dvt_pe", False))),
        hemoptysis=bool(args.get("hemoptysis", False)),
        active_malignancy=bool(args.get("active_malignancy", args.get("malignancy", False))),
    ),
    "check_drug_interactions": lambda args: check_drug_interactions(
        medications=args.get("medications", args.get("drugs", []))
    ),
    "check_contraindications": lambda args: check_contraindications(
        condition=args.get("condition", ""),
        medication=args.get("medication", args.get("drug", "")),
    ),
    "query_nstg_guidelines": lambda args: search_clinical_guidelines(
        query=args.get("query", ""),
        top_k=int(args.get("max_results", args.get("top_k", 3))),
    ),
    "search_literature": lambda args: search_biomedical_literature(
        query=args.get("query", ""),
        max_results=int(args.get("max_results", 3)),
    ),
    "explain_medical_terminology": lambda args: explain_medical_term(
        term=args.get("term", ""),
    ),
    "evaluate_clinical_case": lambda args: run_clinical_decision_support(
        case_presentation=args.get("case_presentation", ""),
        patient_age=int(args["patient_age"]) if args.get("patient_age") is not None else None,
        patient_sex=args.get("patient_sex"),
    ),
    "answer_medical_question": lambda args: run_medical_qa(
        question=args.get("question", ""),
    ),
    "synthesize_clinical_research": lambda args: run_medical_research_synthesis(
        topic=args.get("topic", ""),
    ),
    "generate_medical_news_brief": lambda args: run_medical_news_brief(
        topic=args.get("topic", "clinical cardiology"),
        category=args.get("category", "all"),
    ),
}

# ---------------------------------------------------------------------------
# Routes: Web UI
# ---------------------------------------------------------------------------
@app.route("/", methods=["GET"])
def index():
    """Render the primary state-of-the-art Clinical Decision Support dashboard."""
    return render_template("index.html")


@app.route("/api/auth/session", methods=["GET"])
def api_auth_session():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(32)
    auth_error = session.pop("auth_error", "")
    return jsonify({
        "status": "success",
        "user": _session_user(),
        "csrf_token": session["csrf_token"],
        "google_enabled": bool(os.environ.get("GOOGLE_CLIENT_ID") and os.environ.get("GOOGLE_CLIENT_SECRET")),
        "registration_open": app.config["REGISTRATION_OPEN"],
        "auth_error": auth_error,
    })


@app.route("/api/auth/register", methods=["POST"])
def api_auth_register():
    data = request.get_json(silent=True) or {}
    email = str(data.get("email", "")).strip().lower()
    name = str(data.get("name", "")).strip()[:100]
    password = str(data.get("password", ""))
    setup_token = str(data.get("admin_setup_token", ""))

    if not app.config["REGISTRATION_OPEN"]:
        return jsonify({"status": "error", "message": "Registration is currently closed."}), 403
    if len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        return jsonify({"status": "error", "message": "Enter a valid email address."}), 400
    if len(name) < 1:
        return jsonify({"status": "error", "message": "Enter your name."}), 400
    if len(password) < 12:
        return jsonify({"status": "error", "message": "Use a password with at least 12 characters."}), 400
    if len(password) > 1024:
        return jsonify({"status": "error", "message": "Password must be 1024 characters or fewer."}), 400

    configured_token = app.config["ADMIN_SETUP_TOKEN"]
    if setup_token and (
        not configured_token or not hmac.compare_digest(setup_token, configured_token)
    ):
        return jsonify({"status": "error", "message": "Admin setup token is invalid."}), 403

    try:
        user = accounts.create_password_account(
            email=email,
            name=name,
            password=password,
            request_admin=bool(setup_token and configured_token),
        )
    except sqlite3.IntegrityError:
        return jsonify({"status": "error", "message": "An account with this email already exists."}), 409

    if user["is_admin"]:
        migrated_count = memory.claim_legacy_conversations(user["id"])
        logger.info("Assigned %d legacy conversations to initial admin %s", migrated_count, email)
    _set_authenticated_user(user)
    return jsonify({
        "status": "success",
        "user": user,
        "csrf_token": session["csrf_token"],
    }), 201


@app.route("/api/auth/login", methods=["POST"])
def api_auth_login():
    data = request.get_json(silent=True) or {}
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))
    if len(email) > 254 or len(password) > 1024:
        return jsonify({"status": "error", "message": "Email or password is too long."}), 400
    user = accounts.authenticate_password(email, password)
    if not user:
        return jsonify({"status": "error", "message": "Email or password is incorrect."}), 401
    _set_authenticated_user(user)
    return jsonify({
        "status": "success",
        "user": user,
        "csrf_token": session["csrf_token"],
    })


@app.route("/api/auth/logout", methods=["POST"])
def api_auth_logout():
    session.clear()
    return jsonify({"status": "success"})


@app.route("/auth/google")
def google_oauth_start():
    client_id = os.environ.get("GOOGLE_CLIENT_ID")
    if not client_id or not os.environ.get("GOOGLE_CLIENT_SECRET"):
        return jsonify({"status": "error", "message": "Google sign-in is not configured."}), 503
    state = secrets.token_urlsafe(32)
    session["google_oauth_state"] = state
    redirect_uri = os.environ.get(
        "GOOGLE_OAUTH_REDIRECT_URI", url_for("google_oauth_callback", _external=True)
    )
    from urllib.parse import urlencode

    params = urlencode({
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "prompt": "select_account",
    })
    return redirect(f"https://accounts.google.com/o/oauth2/v2/auth?{params}")


@app.route("/auth/google/callback")
def google_oauth_callback():
    state = request.args.get("state", "")
    expected_state = session.pop("google_oauth_state", "")
    if not expected_state or not hmac.compare_digest(state, expected_state):
        session["auth_error"] = "Google sign-in could not be verified. Please try again."
        return redirect(url_for("index"))
    if request.args.get("error"):
        session["auth_error"] = "Google sign-in was cancelled or denied."
        return redirect(url_for("index"))

    client_id = os.environ.get("GOOGLE_CLIENT_ID", "")
    client_secret = os.environ.get("GOOGLE_CLIENT_SECRET", "")
    redirect_uri = os.environ.get(
        "GOOGLE_OAUTH_REDIRECT_URI", url_for("google_oauth_callback", _external=True)
    )
    try:
        token_response = requests.post(
            "https://oauth2.googleapis.com/token",
            data={
                "code": request.args.get("code", ""),
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            },
            timeout=15,
        )
        token_response.raise_for_status()
        access_token = token_response.json().get("access_token")
        if not access_token:
            raise ValueError("Google did not return an access token.")
        profile_response = requests.get(
            "https://openidconnect.googleapis.com/v1/userinfo",
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=15,
        )
        profile_response.raise_for_status()
        profile = profile_response.json()
        email = str(profile.get("email", "")).strip().lower()
        if not profile.get("email_verified") or not email or not profile.get("sub"):
            raise ValueError("Google account email is not verified.")
        existing = accounts.authenticate_google(
            email,
            str(profile.get("name") or email),
            str(profile["sub"]),
            allow_create=app.config["REGISTRATION_OPEN"],
        )
        _set_authenticated_user(existing)
    except (requests.RequestException, ValueError, sqlite3.IntegrityError) as exc:
        logger.warning("Google sign-in failed: %s", exc)
        session["auth_error"] = "Google sign-in failed. Check the account and try again."
    return redirect(url_for("index"))


# ---------------------------------------------------------------------------
# Routes: Clinical Consultation API
# ---------------------------------------------------------------------------
@app.route("/api/chat", methods=["POST"])
def api_chat():
    """
    Execute full clinical reasoning consultation with persistent multi-turn memory.
    """
    data = request.get_json(silent=True) or {}
    query = (data.get("query") or "").strip()
    context = (data.get("context") or "").strip()
    conv_id = (data.get("conversation_id") or "").strip()

    if not query:
        return jsonify({"status": "error", "message": "Clinical query cannot be empty."}), 400

    owner_id = g.user["id"]
    if conv_id and not memory.get_conversation(conv_id, owner_id=owner_id):
        return jsonify({"status": "error", "message": "Conversation not found."}), 404

    try:
        from config.llm_manager import use_user_llm_settings

        user_settings = _current_user_llm_settings()
        # Don't clutter Recent Cases memory with casual greetings ("hi", "hiii", "good day")
        if bridge.classify_intent(query) == "greeting":
            with use_user_llm_settings(user_settings):
                res = bridge.process_consultation_with_trace(query=query, context=context)
            return jsonify({
                "status": "success",
                "conversation_id": conv_id or None,
                "reply": res["reply"],
                "intent": res["intent"],
                "agent_trace": [],
            })

        if not conv_id:
            conv = memory.create_conversation(owner_id=owner_id)
            conv_id = conv["id"]

        prior_history = memory.build_context_summary(conv_id, owner_id=owner_id)
        combined_context = "\n\n".join(p for p in (context, prior_history) if p)

        memory.add_message(
            conv_id, role="user", sender="Clinician", text=query, owner_id=owner_id
        )
        with use_user_llm_settings(user_settings):
            result = bridge.process_consultation_with_trace(query=query, context=combined_context)

        trace = result.get("agent_trace", [])
        specialty = ""
        if trace and isinstance(trace[0], dict) and trace[0].get("agent") == "Specialty Router":
            specialty = trace[0].get("summary", "").replace("Routed to ", "")

        memory.add_message(
            conv_id,
            role="assistant",
            sender="VogueVital Multi-Agent CDSS",
            text=result["reply"],
            agent_trace=trace,
            specialty=specialty,
            owner_id=owner_id,
        )
        saved_conv = memory.get_conversation(conv_id, owner_id=owner_id) or {}

        return jsonify({
            "status": "success",
            "conversation_id": conv_id,
            "conversation_title": saved_conv.get("title", ""),
            "reply": result["reply"],
            "intent": result["intent"],
            "agent_trace": trace,
        })
    except Exception as exc:
        logger.exception(f"Error executing clinical consultation: {exc}")
        return jsonify({"status": "error", "message": str(exc)}), 500


@app.route("/api/chat/stream", methods=["POST"])
def api_chat_stream():
    """Stream real-time per-agent progress (SSE) followed by the final synthesized guidance."""
    import queue
    import threading
    from flask import stream_with_context

    data = request.get_json(silent=True) or {}
    query = (data.get("query") or "").strip()
    context = (data.get("context") or "").strip()
    conv_id = (data.get("conversation_id") or "").strip()

    if not query:
        return jsonify({"status": "error", "message": "Clinical query cannot be empty."}), 400

    owner_id = g.user["id"]
    if conv_id and not memory.get_conversation(conv_id, owner_id=owner_id):
        return jsonify({"status": "error", "message": "Conversation not found."}), 404
    try:
        user_settings = _current_user_llm_settings()
    except RuntimeError as exc:
        return jsonify({"status": "error", "message": str(exc)}), 500

    def generate():
        nonlocal conv_id
        from config.llm_manager import use_user_llm_settings

        if bridge.classify_intent(query) == "greeting":
            with use_user_llm_settings(user_settings):
                res = bridge.process_consultation_with_trace(query=query, context=context)
            payload = {"status": "success", "conversation_id": conv_id or None, "reply": res["reply"], "intent": res["intent"], "agent_trace": []}
            yield f"event: done\ndata: {json.dumps(payload)}\n\n"
            return

        if not conv_id:
            conv_id = memory.create_conversation(owner_id=owner_id)["id"]

        prior_history = memory.build_context_summary(conv_id, owner_id=owner_id)
        combined_context = "\n\n".join(p for p in (context, prior_history) if p)
        memory.add_message(
            conv_id, role="user", sender="Clinician", text=query, owner_id=owner_id
        )

        ev_q: "queue.Queue[Tuple[str, Any]]" = queue.Queue()

        def _worker():
            try:
                with use_user_llm_settings(user_settings):
                    result = bridge.process_consultation_with_trace(
                        query=query,
                        context=combined_context,
                        on_agent_done=lambda tr: ev_q.put(("agent", tr)),
                    )
                trace = result.get("agent_trace", [])
                specialty = ""
                if trace and isinstance(trace[0], dict) and trace[0].get("agent") == "Specialty Router":
                    specialty = trace[0].get("summary", "").replace("Routed to ", "")
                memory.add_message(
                    conv_id,
                    role="assistant",
                    sender="VogueVital Multi-Agent CDSS",
                    text=result["reply"],
                    agent_trace=trace,
                    specialty=specialty,
                    owner_id=owner_id,
                )
                saved = memory.get_conversation(conv_id, owner_id=owner_id) or {}
                ev_q.put(("done", {
                    "status": "success",
                    "conversation_id": conv_id,
                    "conversation_title": saved.get("title", ""),
                    "reply": result["reply"],
                    "intent": result["intent"],
                    "agent_trace": trace,
                }))
            except Exception as exc:
                ev_q.put(("error", {"status": "error", "message": str(exc)}))

        threading.Thread(target=_worker, daemon=True).start()
        while True:
            ev_type, payload = ev_q.get()
            yield f"event: {ev_type}\ndata: {json.dumps(payload)}\n\n"
            if ev_type in ("done", "error"):
                break

    return Response(stream_with_context(generate()), mimetype="text/event-stream")


# ---------------------------------------------------------------------------
# Routes: Persistent Conversation Memory API
# ---------------------------------------------------------------------------
@app.route("/api/conversations", methods=["GET", "POST"])
def api_conversations():
    """List saved clinical conversations or create a new one."""
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        conv = memory.create_conversation(title=data.get("title"), owner_id=g.user["id"])
        return jsonify({"status": "success", "conversation": conv}), 201

    limit = request.args.get("limit", default=40, type=int)
    convs = memory.list_conversations(limit=limit, owner_id=g.user["id"])
    return jsonify({"status": "success", "count": len(convs), "conversations": convs})


@app.route("/api/conversations/<conv_id>", methods=["GET", "DELETE"])
def api_conversation_detail(conv_id: str):
    """Retrieve or delete a saved clinical conversation."""
    if request.method == "DELETE":
        deleted = memory.delete_conversation(conv_id, owner_id=g.user["id"])
        if not deleted:
            return jsonify({"status": "error", "message": "Conversation not found."}), 404
        return jsonify({"status": "success", "deleted": conv_id})

    conv = memory.get_conversation(conv_id, owner_id=g.user["id"])
    if not conv:
        return jsonify({"status": "error", "message": "Conversation not found."}), 404
    return jsonify({"status": "success", "conversation": conv})


# ---------------------------------------------------------------------------
# Routes: MCP Tools API
# ---------------------------------------------------------------------------
@app.route("/api/tools", methods=["GET"])
def api_list_tools():
    """List all 12 registered FastMCP clinical tools."""
    tools_info = [
        {"name": "calculate_heart_score", "category": "Calculators", "description": "HEART score risk stratification for acute chest pain & MACE."},
        {"name": "calculate_cha2ds2_vasc", "category": "Calculators", "description": "CHA2DS2-VASc stroke risk assessment for non-valvular AFib."},
        {"name": "calculate_wells_pe_score", "category": "Calculators", "description": "Wells criteria for pre-test probability of Pulmonary Embolism."},
        {"name": "check_drug_interactions", "category": "Safety", "description": "High-risk drug-drug interaction checker with severity and mechanisms."},
        {"name": "check_contraindications", "category": "Safety", "description": "Screen drug contraindications against clinical conditions/pregnancy."},
        {"name": "query_nstg_guidelines", "category": "Guidelines", "description": "Query 270+ Nigerian Standard Treatment Guidelines 2022."},
        {"name": "search_literature", "category": "Research", "description": "PubMed and biomedical literature abstract retrieval."},
        {"name": "explain_medical_terminology", "category": "Education", "description": "Explain medical terms in clinician and plain-language forms."},
        {"name": "evaluate_clinical_case", "category": "Workflows", "description": "Comprehensive multi-agent clinical decision support evaluation."},
        {"name": "answer_medical_question", "category": "Workflows", "description": "Evidence-grounded medical question answering."},
        {"name": "synthesize_clinical_research", "category": "Workflows", "description": "Synthesize literature and clinical trial findings."},
        {"name": "generate_medical_news_brief", "category": "Workflows", "description": "Generate clinical practice updates and medical news briefs."},
    ]
    return jsonify({"status": "success", "count": len(tools_info), "tools": tools_info})


@app.route("/api/tools/call", methods=["POST"])
def api_call_tool():
    """Invoke any of the 12 FastMCP clinical tools."""
    data = request.get_json(silent=True) or {}
    tool_name = data.get("tool")
    args = data.get("arguments") or {}

    if not tool_name or tool_name not in TOOL_DISPATCHER:
        return jsonify({
            "status": "error",
            "message": f"Tool '{tool_name}' not found. Available tools: {list(TOOL_DISPATCHER.keys())}"
        }), 404

    try:
        func = TOOL_DISPATCHER[tool_name]
        from config.llm_manager import use_user_llm_settings

        with use_user_llm_settings(_current_user_llm_settings()):
            result = func(args)
        return jsonify({"status": "success", "tool": tool_name, "result": result})
    except Exception as exc:
        logger.exception(f"Error executing tool {tool_name}: {exc}")
        return jsonify({"status": "error", "tool": tool_name, "message": str(exc)}), 500


@app.route("/api/external-mcp/tools", methods=["GET"])
def api_list_external_mcp_tools():
    """Discover the explicitly allowlisted tools on configured remote MCP servers."""
    try:
        return jsonify(remote_mcp_client.list_tools_sync())
    except RemoteMCPConfigurationError as exc:
        logger.error("Invalid remote MCP configuration: %s", exc)
        return jsonify({"status": "error", "message": str(exc)}), 503


@app.route("/api/external-mcp/call", methods=["POST"])
def api_call_external_mcp_tool():
    """Invoke an allowlisted read-only remote tool after an explicit no-PHI confirmation."""
    if request.content_length is not None and request.content_length > 65_536:
        return jsonify({"status": "error", "message": "Request body exceeds 64 KiB."}), 413
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"status": "error", "message": "A JSON request body is required."}), 400
    if data.get("confirm_no_phi") is not True:
        return jsonify({
            "status": "error",
            "message": "Confirm that the query contains no identifiable patient information.",
        }), 400
    server_id = data.get("server_id")
    tool_name = data.get("tool")
    arguments = data.get("arguments", {})
    if not isinstance(server_id, str) or not isinstance(tool_name, str):
        return jsonify({"status": "error", "message": "server_id and tool are required."}), 400
    if not isinstance(arguments, dict):
        return jsonify({"status": "error", "message": "arguments must be a JSON object."}), 400

    try:
        result = remote_mcp_client.call_tool_sync(server_id, tool_name, arguments)
        return jsonify({"status": "success", **result})
    except RemoteMCPConfigurationError as exc:
        return jsonify({"status": "error", "message": str(exc)}), 400
    except RemoteMCPError as exc:
        logger.warning("External MCP call failed for %s/%s: %s", server_id, tool_name, exc)
        return jsonify({"status": "error", "message": str(exc)}), 502


@app.route("/api/mcp/research", methods=["POST"])
def api_mcp_research():
    """Run an LLM-hosted ReAct loop over discovered open medical MCP tools."""
    if request.content_length is not None and request.content_length > 16_384:
        return jsonify({"status": "error", "message": "Request body exceeds 16 KiB."}), 413
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"status": "error", "message": "A JSON request body is required."}), 400
    if data.get("confirm_no_phi") is not True:
        return jsonify({
            "status": "error",
            "message": "Confirm that this research query contains no identifiable patient information.",
        }), 400
    query = data.get("query")
    if not isinstance(query, str) or not query.strip() or len(query.strip()) > 500:
        return jsonify({"status": "error", "message": "query must contain 1-500 characters."}), 400

    try:
        from config.llm_manager import call_llm, use_user_llm_settings
        from clinical_engine.mcp_research_agent import MCPResearchError, run_mcp_research

        with use_user_llm_settings(_current_user_llm_settings()):
            result = asyncio.run(run_mcp_research(query.strip(), mcp, llm_call=call_llm))
        return jsonify(result)
    except RemoteMCPConfigurationError as exc:
        return jsonify({"status": "error", "message": str(exc)}), 503
    except MCPResearchError as exc:
        logger.warning("MCP research request failed: %s", exc)
        return jsonify({"status": "error", "message": str(exc)}), 502
    except (RuntimeError, ValueError) as exc:
        logger.warning("MCP research could not start: %s", exc)
        return jsonify({"status": "error", "message": str(exc)}), 503


# ---------------------------------------------------------------------------
# Routes: MCP Resources API
# ---------------------------------------------------------------------------
@app.route("/api/resources", methods=["GET"])
def api_list_resources():
    """List all registered FastMCP clinical resources."""
    resources_list = [
        {"uri": "guidelines://summary", "name": "Clinical Knowledge Base Summary (NSTG & EPFL)", "mimeType": "application/json"},
        {"uri": "guidelines://catalog", "name": "Delineated Guidelines Catalog (270 NSTG + EPFL Global)", "mimeType": "application/json"},
        {"uri": "guidelines://nstg/{condition_slug}", "name": "Nigerian Standard Treatment Guideline (NSTG 2022)", "mimeType": "text/markdown"},
        {"uri": "guidelines://epfl/{condition_slug}", "name": "EPFL-LLM Global Clinical Guideline (WHO/ESC/NICE)", "mimeType": "text/markdown"},
        {"uri": "guidelines://record/{record_id}", "name": "Guideline by stable record ID", "mimeType": "application/json"},
        {"uri": "schemas://catalog", "name": "Medical Schemas Catalog", "mimeType": "application/json"},
        {"uri": "schemas://{schema_name}", "name": "Structured Schema Definition", "mimeType": "application/json"},
        {"uri": "system://health", "name": "System Health & Diagnostics", "mimeType": "application/json"},
    ]
    return jsonify({"status": "success", "count": len(resources_list), "resources": resources_list})


@app.route("/api/resources/read", methods=["GET"])
def api_read_resource():
    """Read resource content by URI with dataset delineation."""
    uri = request.args.get("uri", "").strip()
    dataset = request.args.get("dataset")
    if not uri:
        return jsonify({"status": "error", "message": "Query parameter 'uri' is required."}), 400

    try:
        if uri == "guidelines://summary":
            return jsonify({"status": "success", "uri": uri, "content": get_guidelines_summary()})
        elif uri == "guidelines://catalog":
            search = request.args.get("search")
            limit = request.args.get("limit", type=int)
            offset = request.args.get("offset", default=0, type=int)
            return jsonify({
                "status": "success",
                "uri": uri,
                "content": get_guidelines_catalog(
                    dataset_filter=dataset,
                    search=search,
                    limit=limit,
                    offset=offset,
                ),
            })
        elif uri.startswith("guidelines://record/"):
            record_id = uri.replace("guidelines://record/", "", 1)
            content = get_guideline_by_id(record_id)
            if "error" in content:
                return jsonify({"status": "error", "uri": uri, "message": content["error"]}), 404
            return jsonify({"status": "success", "uri": uri, "content": content})
        elif uri.startswith("guidelines://nstg/"):
            return jsonify({"status": "success", "uri": uri, "content": get_guideline_by_uri(uri)})
        elif uri.startswith("guidelines://epfl/"):
            return jsonify({"status": "success", "uri": uri, "content": get_guideline_by_uri(uri)})
        elif uri == "schemas://catalog":
            return jsonify({"status": "success", "uri": uri, "content": get_schemas_catalog()})
        elif uri.startswith("schemas://"):
            schema_name = uri.replace("schemas://", "")
            return jsonify({"status": "success", "uri": uri, "content": get_schema(schema_name)})
        elif uri == "system://health":
            return jsonify({"status": "success", "uri": uri, "content": get_system_health()})
        else:
            return jsonify({"status": "error", "message": f"Resource URI '{uri}' not found."}), 404
    except Exception as exc:
        logger.exception(f"Error reading resource {uri}: {exc}")
        return jsonify({"status": "error", "uri": uri, "message": str(exc)}), 500


@app.route("/api/guidelines/<path:record_id>", methods=["GET"])
def api_get_guideline(record_id: str):
    """Read an effective guideline record by stable source or managed ID."""
    guideline = get_guideline_by_id(record_id)
    if "error" in guideline:
        return jsonify({"status": "error", "message": guideline["error"]}), 404
    return jsonify({"status": "success", "guideline": guideline})


@app.route("/api/admin/guidelines", methods=["POST"])
def api_create_guideline():
    """Create an app-managed guideline without changing source datasets."""
    if not g.user.get("is_admin"):
        return jsonify({"status": "error", "message": "Administrator access is required."}), 403

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"status": "error", "message": "A JSON request body is required."}), 400
    dataset = str(data.get("dataset", "")).strip().lower()
    payload = data.get("guideline", data)
    if dataset not in {"nstg", "epfl"} or not isinstance(payload, dict):
        return jsonify({
            "status": "error",
            "message": "Provide dataset ('nstg' or 'epfl') and a guideline object.",
        }), 400
    payload = {key: value for key, value in payload.items() if key != "dataset"}

    try:
        record = GuidelinePayload.validate_record(payload)
        record_id = guideline_store.new_record_id()
        guideline_store.save(record_id, dataset, record.model_dump(mode="json"))
    except (GuidelineValidationError, ValueError) as exc:
        return jsonify({"status": "error", "message": str(exc)}), 400

    logger.info("Admin %s created %s guideline %s", g.user["id"], dataset, record_id)
    return jsonify({
        "status": "success",
        "guideline": get_guideline_by_id(record_id),
    }), 201


@app.route("/api/admin/guidelines/deleted", methods=["GET"])
def api_list_deleted_guidelines():
    if not g.user.get("is_admin"):
        return jsonify({"status": "error", "message": "Administrator access is required."}), 403
    deleted = [
        {
            "record_id": record_id,
            "dataset": change["dataset"],
            "updated_at": change["updated_at"],
        }
        for record_id, change in guideline_store.list_changes().items()
        if change["operation"] == "delete" and not record_id.startswith("managed:")
    ]
    return jsonify({"status": "success", "count": len(deleted), "guidelines": deleted})


@app.route("/api/admin/guidelines/<path:record_id>/restore", methods=["POST"])
def api_restore_guideline(record_id: str):
    if not g.user.get("is_admin"):
        return jsonify({"status": "error", "message": "Administrator access is required."}), 403
    if not guideline_store.restore_source(record_id):
        return jsonify({"status": "error", "message": "No removed source guideline was found."}), 404
    logger.info("Admin %s restored guideline %s", g.user["id"], record_id)
    return jsonify({"status": "success", "guideline": get_guideline_by_id(record_id)})


@app.route("/api/admin/guidelines/<path:record_id>", methods=["PATCH", "DELETE"])
def api_change_guideline(record_id: str):
    """Update an effective guideline or remove it from the active knowledge base."""
    if not g.user.get("is_admin"):
        return jsonify({"status": "error", "message": "Administrator access is required."}), 403

    current = get_guideline_by_id(record_id)
    if "error" in current:
        return jsonify({"status": "error", "message": current["error"]}), 404
    dataset = current["dataset_id"]

    if request.method == "DELETE":
        data = request.get_json(silent=True) or {}
        if data.get("confirm") is not True:
            return jsonify({
                "status": "error",
                "message": "Set confirm to true to remove this guideline.",
            }), 400
        if record_id.startswith("managed:"):
            removed = guideline_store.remove_managed(record_id)
            if not removed:
                return jsonify({"status": "error", "message": "Guideline no longer exists."}), 404
        else:
            guideline_store.tombstone(record_id, dataset)
        logger.info("Admin %s removed %s guideline %s", g.user["id"], dataset, record_id)
        return jsonify({"status": "success", "removed_id": record_id})

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"status": "error", "message": "A JSON request body is required."}), 400
    payload = {**current["record"], **data}
    for field in ("id", "dataset", "dataset_id", "full_title", "slug", "uri", "source_file"):
        payload.pop(field, None)
    try:
        record = GuidelinePayload.validate_record(payload)
        guideline_store.save(record_id, dataset, record.model_dump(mode="json"))
    except (GuidelineValidationError, ValueError) as exc:
        return jsonify({"status": "error", "message": str(exc)}), 400

    logger.info("Admin %s updated %s guideline %s", g.user["id"], dataset, record_id)
    return jsonify({
        "status": "success",
        "guideline": get_guideline_by_id(record_id),
    })


# ---------------------------------------------------------------------------
# Routes: MCP Prompts API
# ---------------------------------------------------------------------------
@app.route("/api/prompts", methods=["GET"])
def api_list_prompts():
    """List registered FastMCP prompts."""
    return jsonify({"status": "success", "prompts": get_prompts_catalog()})


@app.route("/api/prompts/render", methods=["POST"])
def api_render_prompt():
    """Render structured clinical prompt template with arguments."""
    data = request.get_json(silent=True) or {}
    prompt_name = data.get("prompt_name")
    args = data.get("arguments") or {}

    if not prompt_name:
        return jsonify({"status": "error", "message": "Missing 'prompt_name'."}), 400

    try:
        rendered = render_prompt(prompt_name, args)
        rendered_text = ""
        if isinstance(rendered, dict):
            messages = rendered.get("messages", [])
            if messages and isinstance(messages[0], dict):
                content = messages[0].get("content", {})
                if isinstance(content, dict):
                    rendered_text = content.get("text", "")
                elif isinstance(content, str):
                    rendered_text = content
        if not rendered_text:
            rendered_text = str(rendered)

        return jsonify({
            "status": "success",
            "prompt_name": prompt_name,
            "rendered_prompt": rendered_text,
            "raw": rendered,
        })
    except Exception as exc:
        logger.exception(f"Error rendering prompt {prompt_name}: {exc}")
        return jsonify({"status": "error", "message": str(exc)}), 500


# ---------------------------------------------------------------------------
# Routes: LLM Multi-Provider Settings
# ---------------------------------------------------------------------------
MODEL_RECOMMENDATIONS = {
    "groq": {
        "openai/gpt-oss-120b",
        "openai/gpt-oss-20b",
        "llama-3.3-70b-versatile",
        "qwen/qwen3-32b",
    },
    "gemini": {"gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.0-flash"},
    "nvidia": {
        "nvidia/nemotron-3.5-bolt-e4b",
        "moonshotai/kimi-k2.5",
        "deepseek-ai/deepseek-r1",
    },
    "mistral": {
        "mistral-small-latest",
        "ministral-3-14b-latest",
        "devstral-small-latest",
    },
}
MODEL_CATALOG_ENDPOINTS = {
    "groq": "https://api.groq.com/openai/v1/models",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/models",
    "nvidia": "https://integrate.api.nvidia.com/v1/models",
    "mistral": "https://api.mistral.ai/v1/models",
}


def _provider_shared_key(provider: str) -> Optional[str]:
    from config.llm_manager import load_llm_config

    cfg = load_llm_config()
    key = cfg.get(f"{provider}_api_key") or os.environ.get(f"{provider.upper()}_API_KEY")
    if provider == "nvidia":
        key = key or os.environ.get("NVIDIA_NIM_API_KEY")
    return str(key).strip() if key else None


def _available_provider_models(provider: str, api_key: str) -> List[Dict[str, Any]]:
    endpoint = MODEL_CATALOG_ENDPOINTS[provider]
    headers = {"Authorization": f"Bearer {api_key}"}
    params = {}
    if provider == "gemini":
        headers = {}
        params = {"key": api_key}
    response = requests.get(endpoint, headers=headers, params=params, timeout=15)
    response.raise_for_status()
    payload = response.json()

    models: List[Dict[str, Any]] = []
    if provider == "gemini":
        for item in payload.get("models", []):
            if "generateContent" not in item.get("supportedGenerationMethods", []):
                continue
            model_id = str(item.get("name", "")).removeprefix("models/")
            if model_id:
                models.append({"id": model_id, "name": item.get("displayName") or model_id})
    else:
        for item in payload.get("data", []):
            model_id = item.get("id")
            if model_id:
                models.append({"id": str(model_id), "name": str(model_id)})

    recommendations = MODEL_RECOMMENDATIONS[provider]
    for model in models:
        model["recommended"] = model["id"] in recommendations
    return sorted(models, key=lambda model: (not model["recommended"], model["id"].lower()))


@app.route("/api/settings/llm", methods=["GET"])
def api_get_llm_settings():
    """Return shared-provider availability and the signed-in user's private preferences."""
    from config.llm_manager import (
        is_llm_available,
        get_active_provider_and_key,
        load_llm_config,
        use_user_llm_settings,
    )
    import os

    cfg = load_llm_config()
    saved_settings = accounts.get_llm_settings(g.user["id"])
    private_key_configured = bool(saved_settings.get("encrypted_api_key"))
    private_key_unreadable = False
    try:
        user_settings = _current_user_llm_settings()
    except RuntimeError:
        if not private_key_configured:
            raise
        logger.warning(
            "Saved LLM key cannot be decrypted for account %s; prompting for replacement",
            g.user["id"],
        )
        private_key_unreadable = True
        user_settings = {
            "provider": saved_settings.get("provider", ""),
            "model": saved_settings.get("model", ""),
            "api_key": "",
        }
    with use_user_llm_settings(user_settings):
        is_avail = is_llm_available()
        prov, key, model = get_active_provider_and_key()
    if private_key_unreadable:
        prov = user_settings["provider"] or prov
        model = user_settings["model"] or model

    return jsonify({
        "status": "success",
        "is_available": is_avail,
        "active_provider": prov or "none",
        "model": model or "none",
        "has_active_key": bool(key),
        "private_key_configured": private_key_configured,
        "private_key_unreadable": private_key_unreadable,
        "private_key_provider": saved_settings.get("provider", "") if private_key_configured else "",
        "shared_provider": cfg.get("active_provider", "auto"),
        "shared_model": cfg.get("custom_model", ""),
        "providers_configured": {
            "nvidia": bool(cfg.get("nvidia_api_key") or os.environ.get("NVIDIA_NIM_API_KEY")),
            "mistral": bool(cfg.get("mistral_api_key") or os.environ.get("MISTRAL_API_KEY")),
            "openai": bool(cfg.get("openai_api_key") or os.environ.get("OPENAI_API_KEY")),
            "gemini": bool(cfg.get("gemini_api_key") or os.environ.get("GEMINI_API_KEY")),
            "groq": bool(cfg.get("groq_api_key") or os.environ.get("GROQ_API_KEY")),
            "anthropic": bool(cfg.get("anthropic_api_key") or os.environ.get("ANTHROPIC_API_KEY")),
            "ollama": bool(cfg.get("ollama_base_url")),
        }
    })


@app.route("/api/settings/llm/models", methods=["POST"])
def api_list_provider_models():
    """List models returned by the selected provider for the supplied/effective key."""
    data = request.get_json(silent=True) or {}
    provider = str(data.get("provider", "")).strip().lower()
    if provider not in MODEL_CATALOG_ENDPOINTS:
        return jsonify({"status": "error", "message": "Model discovery is available for Groq, Gemini, NVIDIA, and Mistral."}), 400

    supplied_key = str(data.get("api_key", "")).strip()
    try:
        settings = {}
        if not supplied_key:
            try:
                settings = _current_user_llm_settings()
            except RuntimeError:
                return jsonify({
                    "status": "error",
                    "message": "Your saved private key cannot be decrypted. Enter a replacement key, then refresh the model list.",
                }), 400
        api_key = supplied_key or (
            settings.get("api_key") if settings.get("provider") == provider else ""
        ) or _provider_shared_key(provider)
        if not api_key:
            return jsonify({
                "status": "error",
                "message": "Add a private API key or ask your administrator to configure this provider.",
            }), 400
        models = _available_provider_models(provider, api_key)
    except requests.RequestException as exc:
        logger.warning(
            "Provider model discovery failed for %s (%s)",
            provider,
            type(exc).__name__,
        )
        return jsonify({
            "status": "error",
            "message": f"Could not load models from {provider}. Verify the key and provider access.",
        }), 502
    except (ValueError, RuntimeError) as exc:
        return jsonify({"status": "error", "message": str(exc)}), 500

    return jsonify({
        "status": "success",
        "provider": provider,
        "models": models,
        "recommendation_note": "🔥 marks a curated popular pick; pricing, free-tier access, and quotas vary by account.",
    })


@app.route("/api/settings/llm", methods=["POST"])
def api_save_llm_settings():
    """Save per-user provider preferences and an optional encrypted private key."""
    from config.llm_manager import call_llm, use_user_llm_settings

    data = request.get_json(silent=True) or {}
    provider = str(data.get("provider", "auto")).strip().lower()
    api_key = str(data.get("api_key", "")).strip()
    model = str(data.get("model", "")).strip()[:200]
    supported = {"auto", "nvidia", "mistral", "openai", "gemini", "groq", "anthropic", "ollama"}
    if provider not in supported:
        return jsonify({"status": "error", "message": "Select a supported LLM provider."}), 400
    if provider == "auto" and api_key:
        return jsonify({
            "status": "error",
            "message": "Choose a specific provider before saving a private API key.",
        }), 400

    previous = accounts.get_llm_settings(g.user["id"])
    encrypted_key = (
        previous.get("encrypted_api_key", "")
        if previous.get("provider") == provider
        else ""
    )
    effective_api_key = api_key
    if data.get("clear_private_key"):
        encrypted_key = ""
    elif api_key:
        try:
            encrypted_key = _get_keys_fernet().encrypt(api_key.encode("utf-8")).decode("ascii")
        except RuntimeError as exc:
            return jsonify({"status": "error", "message": str(exc)}), 503
    elif encrypted_key:
        try:
            effective_api_key = _get_keys_fernet().decrypt(
                encrypted_key.encode("ascii")
            ).decode("utf-8")
        except InvalidToken:
            return jsonify({
                "status": "error",
                "message": "Your saved private key cannot be decrypted. Enter a replacement key or remove the saved key.",
            }), 409
        except RuntimeError as exc:
            return jsonify({"status": "error", "message": str(exc)}), 503

    accounts.save_llm_settings(g.user["id"], provider, model, encrypted_key)
    user_settings = {"provider": provider, "model": model, "api_key": effective_api_key}

    test_message = "Personal LLM settings saved."
    if data.get("test_connection"):
        try:
            with use_user_llm_settings(user_settings):
                test_resp = call_llm(
                    prompt="Respond with only: LLM connection operational.",
                    system_prompt="Medical AI handshake.",
                    max_tokens=150,
                    provider=provider if provider != "auto" else None,
                    api_key=user_settings.get("api_key") or None,
                    model=model or None,
                    timeout=45,
                )
            clean_resp = (test_resp or "").strip()
            test_message = f"Connected successfully: {clean_resp or 'LLM responded (OK)'}"
        except Exception as exc:
            logger.warning(
                "LLM test failed for account %s (%s)",
                g.user["id"],
                type(exc).__name__,
            )
            return jsonify({
                "status": "warning",
                "message": "Settings were saved, but the connection test failed. Verify the key, model, and provider quota.",
                "provider": provider,
            })

    return jsonify({
        "status": "success",
        "message": test_message,
        "provider": provider,
        "private_key_configured": bool(encrypted_key),
    })


@app.route("/api/settings/llm/shared", methods=["POST"])
def api_save_shared_llm_settings():
    """Allow only an administrator to update server-wide LLM defaults."""
    if not g.user["is_admin"]:
        return jsonify({"status": "error", "message": "Administrator access is required."}), 403

    from config.llm_manager import call_llm, save_llm_config

    data = request.get_json(silent=True) or {}
    provider = str(data.get("provider", "auto")).strip().lower()
    model = str(data.get("model", "")).strip()[:200]
    api_key = str(data.get("api_key", "")).strip()
    clear_key = bool(data.get("clear_key", False))
    supported = {"auto", "nvidia", "mistral", "openai", "gemini", "groq", "anthropic", "ollama"}
    if provider not in supported:
        return jsonify({"status": "error", "message": "Select a supported LLM provider."}), 400
    if provider == "auto" and api_key:
        return jsonify({
            "status": "error",
            "message": "Choose a specific provider before saving a shared API key.",
        }), 400

    update_payload: Dict[str, Any] = {
        "active_provider": provider,
        "custom_model": model,
    }
    if api_key:
        update_payload[f"{provider}_api_key"] = api_key
    elif clear_key and provider != "auto":
        update_payload[f"{provider}_api_key"] = ""
    if not save_llm_config(update_payload):
        return jsonify({"status": "error", "message": "Failed to save shared configuration."}), 500

    message = "Shared server defaults saved."
    if data.get("test_connection"):
        try:
            call_llm(
                prompt="Respond with only: LLM connection operational.",
                system_prompt="Medical AI handshake.",
                max_tokens=100,
                provider=provider if provider != "auto" else None,
                api_key=api_key or None,
                model=model or None,
                timeout=45,
            )
            message = "Shared defaults saved and connection test succeeded."
        except Exception as exc:
            logger.warning(
                "Shared LLM test failed for admin %s (%s)",
                g.user["id"],
                type(exc).__name__,
            )
            return jsonify({
                "status": "warning",
                "message": "Shared defaults were saved, but the connection test failed. Verify the key, model, and provider quota.",
                "provider": provider,
            })
    return jsonify({"status": "success", "message": message, "provider": provider})


# ---------------------------------------------------------------------------
# Routes: Medical News Brief & Medical Q&A
# ---------------------------------------------------------------------------
@app.route("/api/news", methods=["GET", "POST"])
def api_medical_news():
    """Retrieve structured medical news brief and healthcare AI advances."""
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        category = data.get("category", "all")
        topic = data.get("topic", "")
    else:
        category = request.args.get("category", "all")
        topic = request.args.get("topic", "")

    from config.llm_manager import use_user_llm_settings

    with use_user_llm_settings(_current_user_llm_settings()):
        news_data = bridge.process_medical_news(category=category, topic=topic)
    return jsonify(news_data)


@app.route("/api/qa", methods=["POST"])
def api_medical_qa():
    """Execute evidence-based medical question answering with guideline grounding & illustrations."""
    from tools.agent_workflows import fetch_medical_illustrations

    data = request.get_json(silent=True) or {}
    question = data.get("question", "").strip()
    context = data.get("context", "").strip()

    if not question:
        return jsonify({"status": "error", "message": "Field 'question' is required."}), 400

    from config.llm_manager import use_user_llm_settings

    with use_user_llm_settings(_current_user_llm_settings()):
        answer = bridge.process_medical_qa(question=question, context=context)
    illustrations = fetch_medical_illustrations(question, max_images=3)
    return jsonify({
        "status": "success",
        "question": question,
        "answer": answer,
        "illustrations": illustrations,
    })


# ---------------------------------------------------------------------------
# Routes: Multimodal Vision (Report OCR) & Voice (Whisper STT)
# ---------------------------------------------------------------------------
@app.route("/api/vision/extract", methods=["POST"])
def api_vision_extract():
    """Extract structured clinical text & lab values from an uploaded medical image."""
    import base64
    from config.llm_manager import call_vision_llm

    image_b64 = ""
    mime_type = "image/png"
    custom_note = ""

    if "file" in request.files:
        f = request.files["file"]
        raw_bytes = f.read()
        if not raw_bytes:
            return jsonify({"status": "error", "message": "Uploaded image file is empty."}), 400
        image_b64 = base64.b64encode(raw_bytes).decode("ascii")
        mime_type = f.mimetype or "image/png"
        custom_note = (request.form.get("note") or "").strip()
    else:
        data = request.get_json(silent=True) or {}
        image_b64 = (data.get("image_base64") or "").strip()
        mime_type = data.get("mime_type") or "image/png"
        custom_note = (data.get("note") or "").strip()

    if not image_b64:
        return jsonify({"status": "error", "message": "Provide an image file or 'image_base64'."}), 400

    prompt = (
        "Extract ALL clinical text, patient demographics, vital signs, and laboratory/investigation "
        "results (with units, reference ranges, and abnormal flags) from this medical report/image. "
        "Format concisely with bullet points. Use plain Unicode (≥, ≤, ±), never LaTeX $."
    )
    if custom_note:
        prompt += f"\nClinician note: {custom_note}"

    try:
        res = call_vision_llm(image_b64=image_b64, mime_type=mime_type, prompt=prompt)
        return jsonify({
            "status": "success",
            "extracted_text": res["text"],
            "provider": res["provider"],
            "model": res["model"],
        })
    except Exception as exc:
        logger.warning(f"Vision extraction error: {exc}")
        return jsonify({"status": "error", "message": str(exc)}), 502


@app.route("/api/voice/transcribe", methods=["POST"])
def api_voice_transcribe():
    """Transcribe recorded clinical speech to text via Groq Whisper."""
    from config.llm_manager import transcribe_audio

    if "audio" not in request.files:
        return jsonify({"status": "error", "message": "Multipart field 'audio' is required."}), 400
    f = request.files["audio"]
    audio_bytes = f.read()
    if not audio_bytes:
        return jsonify({"status": "error", "message": "Audio recording is empty."}), 400

    try:
        res = transcribe_audio(
            audio_bytes=audio_bytes,
            filename=f.filename or "recording.webm",
            mime_type=f.mimetype or "audio/webm",
        )
        return jsonify({
            "status": "success",
            "text": res["text"],
            "provider": res["provider"],
            "model": res["model"],
        })
    except Exception as exc:
        logger.warning(f"Voice transcription error: {exc}")
        return jsonify({"status": "error", "message": str(exc)}), 502


@app.route("/api/voice/speak", methods=["POST"])
def api_voice_speak():
    """Synthesize natural neural AI speech audio from clinical text."""
    from config.llm_manager import synthesize_speech

    data = request.get_json(silent=True) or {}
    text = (data.get("text") or "").strip()
    voice = (data.get("voice") or "diana").strip()
    if not text:
        return jsonify({"status": "error", "message": "Field 'text' is required."}), 400

    try:
        audio_bytes, mime = synthesize_speech(text=text, voice=voice)
        return Response(audio_bytes, mimetype=mime)
    except Exception as exc:
        logger.warning(f"Neural TTS unavailable ({exc})")
        return jsonify({"status": "error", "message": str(exc)}), 502


# ---------------------------------------------------------------------------
# Routes: Health & Diagnostics
# ---------------------------------------------------------------------------
@app.route("/api/health", methods=["GET"])
def api_health():
    """Return comprehensive system health and FastMCP server status."""
    health = get_system_health()
    health["web_framework"] = "Flask"
    health["version"] = "1.0.0"
    health["architecture"] = "3-Folder App (templates, static, clinical_engine)"
    return jsonify({"status": "healthy", "diagnostics": health})


@app.route("/api/analytics", methods=["GET"])
def api_analytics():
    """Return Data Science & Pipeline Telemetry for the React dashboard."""
    from config.llm_manager import get_active_provider_and_key, is_llm_available
    from tools.guidelines_retrieval import _BM25_INDEX

    summary = get_guidelines_summary()
    _BM25_INDEX._ensure_fresh()
    prov, _, model = get_active_provider_and_key()

    checkpoint_path = PROJECT_ROOT / "1_structured_medical_data" / "guidelines" / "epfl" / "checkpoint.json"
    checkpoint_data: Dict[str, Any] = {}
    if checkpoint_path.exists():
        try:
            checkpoint_data = json.loads(checkpoint_path.read_text(encoding="utf-8"))
        except Exception:
            checkpoint_data = {}

    return jsonify({
        "status": "success",
        "corpus": {
            "total_guidelines": summary["total_clinical_guidelines"],
            "nstg_count": summary["nigerian_standard_treatment_guidelines_count"],
            "epfl_count": summary["epfl_global_guidelines_count"],
            "epfl_structured_jsonl_count": summary.get("epfl_structured_jsonl_count", 0),
            "epfl_source_breakdown": summary.get("epfl_source_breakdown", {}),
            "target_high_quality_epfl": 4912,
        },
        "retrieval": {
            "engine": "Okapi BM25 + Structured Field Index",
            "indexed_documents": len(_BM25_INDEX._docs),
            "vocabulary_size": len(_BM25_INDEX._idf),
            "avg_doc_length_tokens": round(_BM25_INDEX._avgdl, 1),
            "chroma_vector_db_active": summary.get("chroma_vector_db_active", False),
        },
        "pipeline_checkpoint": {
            "last_processed_index": checkpoint_data.get("last_processed_index", 0),
            "last_guideline_title": checkpoint_data.get("last_guideline_title", ""),
            "timestamp": checkpoint_data.get("timestamp", ""),
            "stats": checkpoint_data.get("stats", {}),
        },
        "llm": {
            "is_available": is_llm_available(),
            "active_provider": prov or "none",
            "model": model or "none",
        },
        "mcp": {
            "tools": 24,
            "resources": 8,
            "prompts": 4,
        },
    })


# ---------------------------------------------------------------------------
# CLI Entry Point
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="VogueVital Medical CDSS Flask Application")
    parser.add_argument("--host", default="0.0.0.0", help="Host interface (default: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=7860, help="Port to serve (default: 7860)")
    parser.add_argument("--debug", action="store_true", help="Enable Flask debug mode")
    args = parser.parse_args()

    print("=" * 70)
    print("  VogueVital Medical CDSS — FastMCP Platform (Flask)")
    print(f"  Interface running at: http://{args.host}:{args.port}")
    print(f"  3-Folder Architecture: templates/, static/, clinical_engine/")
    print(f"  Connected FastMCP Tools: 24 | Web Dispatcher Tools: 12 | Resources: 8 | Prompts: 4")
    print("=" * 70)

    app.run(host=args.host, port=args.port, debug=args.debug)


if __name__ == "__main__":
    main()
