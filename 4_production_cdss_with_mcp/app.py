"""
VogueVital Medical CDSS — Production FastMCP Web Application.

A modern, clinical-grade Flask application built with a 3-folder architecture:
- templates/: HTML templates (index.html)
- static/: Clinical design system (CSS, JS)
- clinical_engine/: Core clinical decision support bridge integrating Module 1, Module 2, and Module 3

Exposes:
- Interactive Clinical Reasoning Consultation
- 12 MCP Clinical Tools (HEART, CHA2DS2-VASc, Wells, Drug Safety, Guidelines, etc.)
- 6 MCP Clinical Resources (guidelines://, schemas://, system://)
- 4 MCP Clinical Prompts (PICO Intake, Differential, Drug Audit, Translation)
- Complete FastMCP stdio/SSE interoperability
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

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
from flask import Flask, jsonify, render_template, request, Response

from clinical_engine.bridge import ClinicalEngineBridge
from clinical_engine.conversation_memory import ConversationMemory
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

# Initialize unified clinical engine bridge & persistent conversation memory
bridge = ClinicalEngineBridge()
memory = ConversationMemory()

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

    try:
        # Don't clutter Recent Cases memory with casual greetings ("hi", "hiii", "good day")
        if bridge.classify_intent(query) == "greeting":
            res = bridge.process_consultation_with_trace(query=query, context=context)
            return jsonify({
                "status": "success",
                "conversation_id": conv_id or None,
                "reply": res["reply"],
                "intent": res["intent"],
                "agent_trace": [],
            })

        if not conv_id:
            conv = memory.create_conversation()
            conv_id = conv["id"]
        elif not memory.get_conversation(conv_id):
            conv = memory.create_conversation()
            conv_id = conv["id"]

        prior_history = memory.build_context_summary(conv_id)
        combined_context = "\n\n".join(p for p in (context, prior_history) if p)

        memory.add_message(conv_id, role="user", sender="Clinician", text=query)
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
        )
        saved_conv = memory.get_conversation(conv_id) or {}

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

    def generate():
        nonlocal conv_id
        if bridge.classify_intent(query) == "greeting":
            res = bridge.process_consultation_with_trace(query=query, context=context)
            payload = {"status": "success", "conversation_id": conv_id or None, "reply": res["reply"], "intent": res["intent"], "agent_trace": []}
            yield f"event: done\ndata: {json.dumps(payload)}\n\n"
            return

        if not conv_id:
            conv_id = memory.create_conversation()["id"]
        elif not memory.get_conversation(conv_id):
            conv_id = memory.create_conversation()["id"]

        prior_history = memory.build_context_summary(conv_id)
        combined_context = "\n\n".join(p for p in (context, prior_history) if p)
        memory.add_message(conv_id, role="user", sender="Clinician", text=query)

        ev_q: "queue.Queue[Tuple[str, Any]]" = queue.Queue()

        def _worker():
            try:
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
                )
                saved = memory.get_conversation(conv_id) or {}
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
        conv = memory.create_conversation(title=data.get("title"))
        return jsonify({"status": "success", "conversation": conv}), 201

    limit = request.args.get("limit", default=40, type=int)
    convs = memory.list_conversations(limit=limit)
    return jsonify({"status": "success", "count": len(convs), "conversations": convs})


@app.route("/api/conversations/<conv_id>", methods=["GET", "DELETE"])
def api_conversation_detail(conv_id: str):
    """Retrieve or delete a saved clinical conversation."""
    if request.method == "DELETE":
        deleted = memory.delete_conversation(conv_id)
        if not deleted:
            return jsonify({"status": "error", "message": "Conversation not found."}), 404
        return jsonify({"status": "success", "deleted": conv_id})

    conv = memory.get_conversation(conv_id)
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
        result = func(args)
        return jsonify({"status": "success", "tool": tool_name, "result": result})
    except Exception as exc:
        logger.exception(f"Error executing tool {tool_name}: {exc}")
        return jsonify({"status": "error", "tool": tool_name, "message": str(exc)}), 500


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
        elif uri.startswith("guidelines://nstg/"):
            slug = uri.replace("guidelines://nstg/", "")
            return jsonify({"status": "success", "uri": uri, "content": get_nstg_guideline(slug)})
        elif uri.startswith("guidelines://epfl/"):
            slug = uri.replace("guidelines://epfl/", "")
            return jsonify({"status": "success", "uri": uri, "content": get_epfl_guideline(slug)})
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
@app.route("/api/settings/llm", methods=["GET"])
def api_get_llm_settings():
    """Get active LLM provider configuration status."""
    from config.llm_manager import is_llm_available, get_active_provider_and_key, load_llm_config
    import os

    cfg = load_llm_config()
    is_avail = is_llm_available()
    prov, key, model = get_active_provider_and_key()

    return jsonify({
        "status": "success",
        "is_available": is_avail,
        "active_provider": prov or "none",
        "model": model or "none",
        "has_active_key": bool(key),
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


@app.route("/api/settings/llm", methods=["POST"])
def api_save_llm_settings():
    """Save updated LLM provider configuration and API keys."""
    from config.llm_manager import save_llm_config, call_llm

    data = request.get_json(silent=True) or {}
    provider = data.get("provider", "auto")
    api_key = data.get("api_key", "").strip()
    custom_model = data.get("model", "").strip()

    update_payload = {"active_provider": provider}
    if custom_model:
        update_payload["custom_model"] = custom_model
    if api_key:
        update_payload[f"{provider}_api_key"] = api_key

    success = save_llm_config(update_payload)
    if not success:
        return jsonify({"status": "error", "message": "Failed to save configuration to disk."}), 500

    test_message = "Configuration saved successfully."
    if data.get("test_connection") and api_key:
        try:
            test_resp = call_llm(
                prompt="Respond with only: LLM connection operational.",
                system_prompt="Medical AI handshake.",
                max_tokens=150,
                provider=provider,
                api_key=api_key,
                model=custom_model or None,
                timeout=120,
            )
            clean_resp = (test_resp or "").strip()
            test_message = f"Connected successfully: {clean_resp or 'LLM responded (OK)'}"
        except Exception as exc:
            return jsonify({
                "status": "warning",
                "message": f"Saved, but connection test failed: {exc}",
                "provider": provider,
            })

    return jsonify({
        "status": "success",
        "message": test_message,
        "provider": provider,
    })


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
            "tools": len(TOOL_DISPATCHER),
            "resources": 7,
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
    print(f"  Connected FastMCP Tools: 12 | Resources: 6 | Prompts: 4")
    print("=" * 70)

    app.run(host=args.host, port=args.port, debug=args.debug)


if __name__ == "__main__":
    main()
