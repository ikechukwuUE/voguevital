# VogueVital Medical CDSS: Model Context Protocol (MCP) Server

Production-ready **Model Context Protocol (MCP)** server providing unified access to VogueVital's evidence-based Clinical Decision Support System (CDSS), clinical risk calculators, pharmacovigilance safety checks, 270+ clinical guidelines (NSTG 2022 & Global), and multi-agent clinical workflows.

---

## Architecture Overview

```
                                +---------------------------+
                                |  AI Clients / IDEs        |
                                |  - Continue (VS Code)     |
                                |  - Anthropic Claude       |
                                |  - Cursor / Antigravity   |
                                +-------------+-------------+
                                              | stdio / SSE (FastMCP Protocol)
                                              v
                      +-----------------------------------------------+
                      |   4_production_cdss_with_mcp/server.py        |
                      |   - Pure FastMCP SDK Server                   |
                      |   - Auto-generated JSON Schemas               |
                      +-------+---------------+---------------+-------+
                              |               |               |
              +---------------+       +-------+-------+       +---------------+
              |                       |                       |               |
              v                       v                       v               v
       [ @mcp.tool() ]        [ @mcp.resource() ]      [ @mcp.prompt() ]   [ Workflows ]
     - CHA2DS2-VASc          - guidelines://...       - Case Intake      - Multi-Agent CDSS
     - HEART Score           - schemas://...          - Differential Dx  - Medical QA
     - Wells PE              - system://health        - Safety Audit     - Literature Synthesis
     - Drug Interactions                              - Translation      - Medical News Brief
     - Contraindications
     - Guidelines Search
```

---

## Exposed MCP Primitives

### 1. Clinical Tools
| Tool Name | Parameters | Description |
|---|---|---|
| `calculate_chads2vasc` | `age`, `sex`, `chf`, `hypertension`, `diabetes`, `stroke`, `vascular_disease` | Calculates CHA2DS2-VASc stroke risk in AF and gives anticoagulation guidance. |
| `calculate_hearts_score` | `history`, `ekg`, `age`, `risk_factors`, `troponin` | Stratifies chest pain risk (0-10) and 6-week MACE probability in acute care. |
| `calculate_wells_pe` | `clinical_signs_dvt`, `pe_most_likely`, `heart_rate`, `immobilization_or_surgery`, `prior_dvt_or_pe`, `hemoptysis`, `active_malignancy` | Calculates Wells criteria score for pulmonary embolism risk and diagnostic pathway. |
| `check_drug_interactions` | `medications: list[str]` | Screens medication combinations for severe/major pharmacokinetic & pharmacodynamic interactions. |
| `check_contraindications` | `condition: str`, `medication: str` | Checks whether a drug is contraindicated in a clinical state (e.g. pregnancy, renal failure, asthma). |
| `search_clinical_guidelines` | `query: str`, `top_k: int`, `dataset_filter: str` | Vector and structured text search over 270+ Nigerian Standard Treatment Guidelines (NSTG). |
| `search_biomedical_literature`| `query: str`, `max_results: int` | Searches PubMed / Europe PMC for peer-reviewed studies and clinical trials. |
| `explain_medical_term` | `term: str` | Plain-language explanation with analogies for patient communication and health literacy. |
| `run_clinical_decision_support`| `query: str`, `patient_context: str` | Runs the full 10-agent ReAct CDSS multi-agent workflow. |
| `run_medical_qa` | `question: str` | Evidence-based question answering grounded in clinical guidelines. |
| `run_medical_research_synthesis`| `research_topic: str` | Systematic literature synthesis across clinical evidence. |
| `run_medical_news_brief` | `topic: str` | Medical advances, breakthroughs, and health policy updates. |

### 2. Clinical Resources
| URI | Name | Description |
|---|---|---|
| `guidelines://summary` | Guidelines Summary | Statistics and dataset metadata (270 NSTG guidelines, vector index status). |
| `guidelines://catalog` | Guidelines Catalog | Full index of all 270+ medical conditions covered in the NSTG dataset. |
| `guidelines://nstg/{condition_slug}` | NSTG Condition Guideline | Direct full-text access to the clinical treatment guideline for any condition slug. |
| `schemas://catalog` | Medical Schemas Catalog | Catalog of Pydantic clinical models (`Guideline`, `PatientCase`, `ResearchStudy`). |
| `schemas://{schema_name}` | Schema JSON Schema | Returns the formal JSON Schema specification for a clinical model. |
| `system://health` | CDSS System Health | Uptime, runtime diagnostics, and component status. |

### 3. Standardized Clinical Prompts
| Prompt Name | Arguments | Clinical Purpose |
|---|---|---|
| `clinical_case_intake` | `chief_complaint`, `patient_age`, `sex`, `vital_signs` | Guides PICO structuring, triage, red-flag screening, and initial rule application. |
| `differential_diagnosis_reasoning` | `presentation`, `pertinent_positives`, `pertinent_negatives` | Bayesian ranked differential diagnosis ranking life-threatening vs common conditions. |
| `pharmacotherapy_safety_audit` | `diagnosed_condition`, `proposed_medications`, `comorbidities` | Pre-prescribing audit for renal dosing, pregnancy risk, and adverse interactions. |
| `patient_communication_translator` | `clinical_plan`, `target_reading_level` | Translates physician plans into 6th-grade empathetic patient education instructions. |

---

## Setup & Running the Application

### 1. Requirements & Dependencies
All dependencies are installed in `.venv` (Python 3.12):
```bash
# Core MCP & Web Application dependencies
fastmcp>=4.2.0
mcp>=2.3.0
flask>=3.1.0
gradio>=6.30.0
pydantic>=2.14.0
requests>=2.34.0
```

### 2. Running the State-of-the-Art Flask Web Application
The application follows a clean 3-folder architecture (`templates/`, `static/`, `clinical_engine/`):
```bash
# Using python3 directly (automatically connects to .venv site-packages)
python3 4_production_cdss_with_mcp/app.py

# Or explicitly via the project virtualenv:
.venv/bin/python 4_production_cdss_with_mcp/app.py --port 7860
```
Open **`http://localhost:7860`** in any web browser.

The 5-tab web dashboard features:
1. **🩺 Clinical Consultation:** Interactive clinical intake evaluating cases against 270+ NSTG guidelines with PICO breakdown, HEART/Wells scoring, prioritized differentials, and contraindications.
2. **🛠️ MCP Tools Studio:** Live interactive runners for all 12 MCP clinical tools (HEART score, CHA2DS2-VASc, Wells PE, Drug Safety, Contraindications, Guidelines Search).
3. **📚 MCP Resources Explorer:** Live browser for `guidelines://`, `schemas://`, and `system://` endpoints.
4. **📝 MCP Prompts Studio:** Template renderer for standard clinical prompts with one-click injection into the consultation feed.
5. **ℹ️ System Diagnostics:** Real-time diagnostics and client setup instructions.

### 3. Running the FastMCP Server (for IDEs / MCP Clients)
To run the server in standard I/O (stdio) mode for Claude Desktop, Continue, or Cursor:
```bash
python3 4_production_cdss_with_mcp/server.py --transport stdio
```

### 4. Running the Test Suites
```bash
# Run FastMCP server tests (18 tests)
python3 4_production_cdss_with_mcp/test_mcp_server.py

# Run Flask Web Application tests (14 tests)
python3 4_production_cdss_with_mcp/test_app.py

# Run MCP stdio client demo
python3 4_production_cdss_with_mcp/client_example.py
```
```bash
pip install -r 4_production_cdss_with_mcp/requirements.txt
```

### 2. Running the Interactive Web Application (Browser UI)
To launch the unified browser application exposing all MCP tools, prompts, resources, and chatbot:
```bash
.venv/bin/python 4_production_cdss_with_mcp/app.py
```
- Open in your browser: **`http://localhost:7860`**
- Runs the native Gradio Blocks interface with live FastMCP tool execution, guideline reader, prompt studio, and clinical chatbot.

### 3. Running in stdio Mode (For Continue / Claude Desktop / Cursor)
```bash
.venv/bin/python 4_production_cdss_with_mcp/server.py --transport stdio
```

### 4. Listing Registered Tools
```bash
.venv/bin/python 4_production_cdss_with_mcp/server.py --list-tools
```

---

## Client Integration

### Continue (VS Code / JetBrains)
Add or verify `.continue/mcpServers/voguevital_mcp.yaml`:
```yaml
name: VogueVital Medical CDSS
version: 1.0.0
schema: v1
mcpServers:
  - name: voguevital-cdss
    command: .venv/bin/python
    args:
      - 4_production_cdss_with_mcp/server.py
      - --transport
      - stdio
    env:
      PYTHONPATH: "."
```

### Anthropic Claude Desktop
Add to your `claude_desktop_config.json`:
```json
{
  "mcpServers": {
    "voguevital": {
      "command": "/home/dr.ikechukwu.ue/Desktop/voguevital/.venv/bin/python",
      "args": [
        "/home/dr.ikechukwu.ue/Desktop/voguevital/4_production_cdss_with_mcp/server.py",
        "--transport",
        "stdio"
      ],
      "env": {
        "PYTHONPATH": "/home/dr.ikechukwu.ue/Desktop/voguevital"
      }
    }
  }
}
```

### Cursor & Antigravity
Configure an MCP stdio server with:
- **Command**: `python3`
- **Args**: `["4_production_cdss_with_mcp/server.py", "--transport", "stdio"]`

---

## Testing & Verification

Run the automated test suite:
```bash
python3 4_production_cdss_with_mcp/test_mcp_server.py
```

Run the end-to-end client demonstration:
```bash
python3 4_production_cdss_with_mcp/client_example.py
```
