"""
Gradio Web Application for VogueVital FastMCP Server.
Exposes MCP Tools, Resources, Prompts, and Multi-Agent Clinical Chatbot in a browser UI.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any, Dict, List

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


def create_gradio_ui():
    """Build the multi-tab Gradio UI connected to the FastMCP server."""
    try:
        import gradio as gr
    except ImportError:
        raise ImportError("Gradio is not installed in the current environment.")

    with gr.Blocks(title="VogueVital Medical CDSS - FastMCP Interface") as demo:
        gr.Markdown("""
        # 🏥 VogueVital Medical CDSS — FastMCP Web Interface
        **Evidence-Grounded Clinical Decision Support System** powered by FastMCP, 270+ Nigerian Standard Treatment Guidelines (NSTG), Multimodal RAG, and ReAct Multi-Agent Clinical Reasoning.
        """)

        with gr.Tabs():
            # =================================================================
            # TAB 1: Clinical AI Chatbot
            # =================================================================
            with gr.Tab("💬 Clinical Chat & CDSS"):
                gr.Markdown("### Interactive Clinical Decision Support Chatbot")
                gr.Markdown("Ask clinical questions, present patient cases, or query medication safety. Responses are synthesized from guidelines and validated medical tools.")

                def chat_handler(message: str, history: List[Dict[str, str]]) -> str:
                    msg_lower = message.strip().lower()
                    if not msg_lower:
                        return "Please enter a clinical question or presentation."

                    # Greetings
                    if any(g in msg_lower for g in ["hello", "hi", "hey", "good morning", "what can you do"]):
                        return (
                            "👋 **Welcome to VogueVital Medical CDSS!**\n\n"
                            "I am your evidence-grounded clinical decision support assistant connected to 270+ clinical guidelines and real-time medical tools.\n\n"
                            "**How I can assist:**\n"
                            "- 🩺 **Clinical Workup:** Present a case (e.g. *'55M with substernal chest pain, diaphoresis, and hypertension'*)\n"
                            "- 💊 **Drug Safety:** Ask about drug interactions (e.g. *'Can I prescribe Warfarin and Aspirin together?'*)\n"
                            "- 📚 **Guideline Search:** Query Nigerian or global guidelines (e.g. *'First-line treatment for malaria in pregnancy'*)\n"
                            "- 🧮 **Clinical Risk Scores:** Calculate HEART, CHA2DS2-VASc, or Wells criteria in the **MCP Tools** tab."
                        )

                    # Route through CDSS MCP workflow
                    res = run_clinical_decision_support(query=message)
                    if res.get("status") == "completed":
                        guidance = res.get("clinical_guidance", {})
                        out = [
                            f"### 📋 Clinical Assessment for: *{message}*\n",
                            f"**Triage Assessment**: {guidance.get('triage_assessment', 'Evaluated against clinical guidelines.')}\n",
                        ]
                        guidelines = guidance.get("matched_guidelines", [])
                        if guidelines:
                            out.append("**Matched Clinical Guidelines:**")
                            for g in guidelines[:3]:
                                out.append(f"- **{g.get('title', 'Guideline')}** ({g.get('source', 'NSTG')})")
                                excerpt = g.get("excerpt", "")[:300]
                                if excerpt:
                                    out.append(f"  > *\"{excerpt}...\"*")
                            out.append("")

                        out.append(f"**Safety Guardrails:** {guidance.get('safety_guardrails', 'Screened.')}")
                        out.append(f"**Recommendations:** {guidance.get('recommendation', 'Consult clinical protocols.')}")
                        return "\n".join(out)

                    return f"Clinical report:\n```json\n{json.dumps(res, indent=2)}\n```"

                gr.ChatInterface(
                    fn=chat_handler,
                    examples=[
                        "What is the first-line treatment for uncomplicated malaria in pregnancy according to NSTG?",
                        "58-year-old male presenting with acute crushing retrosternal chest pain radiating to left jaw.",
                        "Are ACE inhibitors contraindicated in second trimester pregnancy?",
                        "What are the diagnostic criteria and management of severe pre-eclampsia?",
                    ],
                )

            # =================================================================
            # TAB 2: MCP Tools Runner
            # =================================================================
            with gr.Tab("🛠️ MCP Tools Runner"):
                gr.Markdown("### Live FastMCP Tool Execution")
                gr.Markdown("Directly execute validated clinical calculators, drug interaction screeners, and guideline retrieval tools.")

                with gr.Accordion("🧮 HEART Score (Chest Pain Risk)", open=True):
                    with gr.Row():
                        h_in = gr.Slider(0, 2, value=1, step=1, label="History (0=Slightly, 1=Moderately, 2=Highly Suspicious)")
                        e_in = gr.Slider(0, 2, value=1, step=1, label="ECG (0=Normal, 1=Non-specific, 2=ST Deviation)")
                        a_in = gr.Slider(0, 2, value=1, step=1, label="Age (0=<45y, 1=45-64y, 2=>=65y)")
                        r_in = gr.Slider(0, 2, value=1, step=1, label="Risk Factors (0=None, 1=1-2, 2=>=3 or Atherosclerosis)")
                        t_in = gr.Slider(0, 2, value=1, step=1, label="Troponin (0=<=Normal, 1=1-2x Normal, 2=>2x Normal)")
                    heart_btn = gr.Button("Calculate HEART Score", variant="primary")
                    heart_out = gr.JSON(label="HEART Score Stratification Output")
                    heart_btn.click(
                        fn=lambda h, e, a, r, t: calculate_hearts_score(h, e, a, r, t),
                        inputs=[h_in, e_in, a_in, r_in, t_in],
                        outputs=heart_out,
                    )

                with gr.Accordion("🧮 CHA2DS2-VASc Score (AFib Stroke Risk)", open=False):
                    with gr.Row():
                        chads_age = gr.Number(value=68, label="Age (years)")
                        chads_sex = gr.Dropdown(["M", "F"], value="M", label="Sex")
                        chads_chf = gr.Checkbox(label="Heart Failure (CHF)")
                        chads_htn = gr.Checkbox(value=True, label="Hypertension")
                        chads_dm = gr.Checkbox(label="Diabetes")
                        chads_stroke = gr.Checkbox(label="Prior Stroke/TIA")
                        chads_vasc = gr.Checkbox(label="Vascular Disease")
                    chads_btn = gr.Button("Calculate CHA2DS2-VASc Score", variant="primary")
                    chads_out = gr.JSON(label="CHA2DS2-VASc Risk Output")
                    chads_btn.click(
                        fn=lambda age, sex, chf, htn, dm, s, v: calculate_chads2vasc(int(age), sex, chf, htn, dm, s, v),
                        inputs=[chads_age, chads_sex, chads_chf, chads_htn, chads_dm, chads_stroke, chads_vasc],
                        outputs=chads_out,
                    )

                with gr.Accordion("💊 Drug Interaction & Contraindication Screener", open=False):
                    with gr.Row():
                        meds_input = gr.Textbox(value="Warfarin, Aspirin, Lisinopril", label="Medications List (comma-separated)")
                        cond_input = gr.Textbox(value="Pregnancy 20 weeks", label="Condition / Physiological State")
                    with gr.Row():
                        drug_btn = gr.Button("Check Drug Interactions")
                        contra_btn = gr.Button("Check Contraindication")
                    safety_out = gr.JSON(label="Pharmacovigilance Output")
                    drug_btn.click(
                        fn=lambda m: check_drug_interactions([x.strip() for x in m.split(",") if x.strip()]),
                        inputs=meds_input,
                        outputs=safety_out,
                    )
                    contra_btn.click(
                        fn=lambda c, m: check_contraindications(c, m.split(",")[0].strip() if "," in m else m),
                        inputs=[cond_input, meds_input],
                        outputs=safety_out,
                    )

                with gr.Accordion("🔍 Clinical Guidelines & Literature Search", open=False):
                    with gr.Row():
                        search_q = gr.Textbox(value="management of acute asthma", label="Clinical Query")
                        search_filter = gr.Dropdown([None, "nstg", "epfl"], value=None, label="Dataset Filter")
                        search_k = gr.Slider(1, 10, value=3, step=1, label="Results Count")
                    search_btn = gr.Button("Search Guidelines", variant="primary")
                    search_out = gr.JSON(label="Guideline Search Results")
                    search_btn.click(
                        fn=lambda q, k, f: search_clinical_guidelines(q, int(k), f),
                        inputs=[search_q, search_k, search_filter],
                        outputs=search_out,
                    )

            # =================================================================
            # TAB 3: MCP Resources Browser
            # =================================================================
            with gr.Tab("📚 MCP Resources"):
                gr.Markdown("### Browse and Read FastMCP Clinical Resources")
                with gr.Row():
                    res_btn_summary = gr.Button("guidelines://summary")
                    res_btn_health = gr.Button("system://health")
                    res_btn_schemas = gr.Button("schemas://catalog")
                res_display = gr.JSON(label="Resource JSON")
                res_btn_summary.click(fn=get_guidelines_summary, outputs=res_display)
                res_btn_health.click(fn=get_system_health, outputs=res_display)
                res_btn_schemas.click(fn=get_schemas_catalog, outputs=res_display)

                gr.Markdown("#### Read Full NSTG Condition Guideline (`guidelines://nstg/{condition_slug}`)")
                with gr.Row():
                    guideline_slug_in = gr.Textbox(value="acute-coronary-syndrome", label="Condition Slug (e.g. malaria, hypertension, acute-abdomen)")
                    read_guideline_btn = gr.Button("Read Guideline", variant="primary")
                guideline_text_out = gr.Textbox(lines=15, label="Full Clinical Guideline Text")
                read_guideline_btn.click(
                    fn=lambda slug: get_nstg_guideline(slug).get("full_text", "Not found"),
                    inputs=guideline_slug_in,
                    outputs=guideline_text_out,
                )

            # =================================================================
            # TAB 4: MCP Prompts Studio
            # =================================================================
            with gr.Tab("📝 MCP Prompts"):
                gr.Markdown("### Standardized Clinical Prompt Templates")
                gr.Markdown("Generate structured clinical prompts formulated using evidence-based medical frameworks.")

                with gr.Row():
                    prompt_choice = gr.Dropdown(
                        choices=[
                            "clinical_case_intake",
                            "differential_diagnosis_reasoning",
                            "pharmacotherapy_safety_audit",
                            "patient_communication_translator",
                        ],
                        value="clinical_case_intake",
                        label="Select MCP Prompt Template",
                    )
                with gr.Row():
                    p_arg1 = gr.Textbox(value="Crushing retrosternal chest pain with nausea", label="Argument 1 (Chief Complaint / Presentation / Condition / Plan)")
                    p_arg2 = gr.Textbox(value="62", label="Argument 2 (Age / Positives / Medications)")
                    p_arg3 = gr.Textbox(value="Male", label="Argument 3 (Sex / Negatives / Comorbidities)")
                gen_prompt_btn = gr.Button("Render MCP Prompt", variant="primary")
                rendered_prompt_out = gr.Textbox(lines=12, label="Rendered Prompt (for AI Reasoning)")

                def render_selected_prompt(p_name: str, a1: str, a2: str, a3: str) -> str:
                    if p_name == "clinical_case_intake":
                        res = render_prompt("clinical_case_intake", {"chief_complaint": a1, "patient_age": a2, "sex": a3})
                    elif p_name == "differential_diagnosis_reasoning":
                        res = render_prompt("differential_diagnosis_reasoning", {"presentation": a1, "pertinent_positives": a2, "pertinent_negatives": a3})
                    elif p_name == "pharmacotherapy_safety_audit":
                        res = render_prompt("pharmacotherapy_safety_audit", {"diagnosed_condition": a1, "proposed_medications": a2, "comorbidities": a3})
                    else:
                        res = render_prompt("patient_communication_translator", {"clinical_plan": a1, "target_reading_level": a2 or "6th grade"})
                    return res["messages"][0]["content"]["text"]

                gen_prompt_btn.click(
                    fn=render_selected_prompt,
                    inputs=[prompt_choice, p_arg1, p_arg2, p_arg3],
                    outputs=rendered_prompt_out,
                )

            # =================================================================
            # TAB 5: MCP Server Info & Setup
            # =================================================================
            with gr.Tab("ℹ️ MCP Server Info & Setup"):
                gr.Markdown("""
                ### FastMCP Server Connection Guide
                
                The FastMCP server exposes all clinical tools and resources over standard JSON-RPC 2.0.
                
                #### Continue in VS Code
                Ensure `.continue/mcpServers/voguevital_mcp.yaml` is present:
                ```yaml
                name: VogueVital Medical CDSS
                version: 1.0.0
                schema: v1
                mcpServers:
                  - name: voguevital-cdss
                    command: python3
                    args:
                      - 4_production_cdss_with_mcp/server.py
                      - --transport
                      - stdio
                ```

                #### Anthropic Claude Desktop
                Add to your `claude_desktop_config.json`:
                ```json
                {
                  "mcpServers": {
                    "voguevital": {
                      "command": "python3",
                      "args": [
                        "/path/to/voguevital/4_production_cdss_with_mcp/server.py",
                        "--transport",
                        "stdio"
                      ]
                    }
                  }
                }
                ```
                """)

    return demo


if __name__ == "__main__":
    demo = create_gradio_ui()
    demo.launch(server_name="0.0.0.0", server_port=7860, share=False)
