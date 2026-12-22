# VogueVital Medical CDSS: Model Context Protocol (MCP) Server

Production-ready **Model Context Protocol (MCP)** server providing unified access to VogueVital's evidence-based Clinical Decision Support System (CDSS), clinical risk calculators, pharmacovigilance safety checks, 270+ clinical guidelines (NSTG 2022 & Global), and multi-agent clinical workflows.

## Product Showcase

Screenshots below were captured from an isolated demo account and contain no patient data.

<p align="center">
  <img src="docs/showcase/01-clinical-workspace.png" alt="VogueVital clinical consultation workspace" width="900" />
</p>

<p align="center">
  <img src="docs/showcase/03-guideline-library.png" alt="NSTG and global guideline library" width="440" />
  <img src="docs/showcase/04-clinical-tools.png" alt="Clinical calculators and medication safety tools" width="440" />
</p>

<p align="center">
  <img src="docs/showcase/02-mcp-research.png" alt="In-app MCP research agent and privacy confirmation" width="680" />
</p>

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
| `search_clinical_guidelines` | `query: str`, `top_k: int`, `dataset_filter: str` | Uses the persisted Chroma index when available, with a cached BM25/structured-text fallback over NSTG and EPFL guidelines. |
| `search_biomedical_literature`| `query: str`, `max_results: int` | Searches PubMed / Europe PMC for peer-reviewed studies and clinical trials. |
| `explain_medical_term` | `term: str` | Plain-language explanation with analogies for patient communication and health literacy. |
| `run_clinical_decision_support`| `query: str`, `patient_context: str` | Runs the full 10-agent ReAct CDSS multi-agent workflow. |
| `run_medical_qa` | `question: str` | Evidence-based question answering grounded in clinical guidelines. |
| `run_medical_research_synthesis`| `research_topic: str` | Systematic literature synthesis across clinical evidence. |
| `run_medical_news_brief` | `topic: str` | Medical advances, breakthroughs, and health policy updates. |
| `list_external_mcp_tools_tool` | — | Discover configured, allowlisted tools on Tavily and configured external MCP services. |
| `call_external_mcp_tool_tool` | `server_id`, `tool_name`, `arguments_json`, `confirm_no_phi` | Call an allowlisted remote read tool after confirming arguments contain no identifiable patient data. |
| `search_clinical_trials_tool` | `query`, `max_results` | Search the public ClinicalTrials.gov study registry. |
| `search_rxnorm_medications_tool` | `query`, `max_results` | Normalize drug names using the U.S. National Library of Medicine RxNorm API. |
| `search_fda_drug_labels_tool` | `medication_name`, `max_results` | Retrieve selected indications, warnings, dosage, and contraindications from openFDA labeling. |
| `search_fda_adverse_event_signals_tool` | `medication_name`, `max_results` | Return aggregate FAERS reaction-report counts without patient-level records. |

### Guideline knowledge management tools
| Tool Name | Parameters | Description |
|---|---|---|
| `list_guidelines_tool` | `dataset_filter`, `search`, `limit`, `offset` | List and filter active NSTG and EPFL guidelines. |
| `get_guideline_tool` | `record_id` | Read a guideline by the stable ID returned from the catalog. |
| `create_guideline_tool` | `dataset`, `guideline_json`, `confirmed` | Add an app-managed guideline. |
| `update_guideline_tool` | `record_id`, `guideline_json`, `confirmed` | Update a source or app-managed guideline. |
| `delete_guideline_tool` | `record_id`, `confirmed` | Remove an app-managed guideline or hide a source guideline. |
| `restore_guideline_tool` | `record_id`, `confirmed` | Restore a source guideline hidden by a deletion. |

The MCP server exposes 24 tools in total. The MCP Research Agent discovers tools from the in-process FastMCP server, asks the configured model to select tools, executes bounded calls through MCP, then synthesizes the returned evidence. It does not launch a separate MCP service. Included tools query Europe PMC, ClinicalTrials.gov, NLM RxNorm, and openFDA; local NSTG/EPFL search and explicitly configured remote MCP tools such as Tavily are also discoverable. Public services have usage limits and may be unavailable; LLM inference may incur provider charges. Guideline mutation tools are disabled by default; enable them only for a trusted local stdio process by setting `VOGUEVITAL_MCP_GUIDELINE_WRITES=1`. Each mutation also requires `confirmed=true`. Writes are not enabled for SSE/remote MCP sessions. The Flask admin interface requires an authenticated administrator and confirmation for removals.

### 2. Clinical Resources
| URI | Name | Description |
|---|---|---|
| `guidelines://summary` | Guidelines Summary | Statistics and dataset metadata (270 NSTG guidelines, vector index status). |
| `guidelines://catalog` | Guidelines Catalog | Full index of all 270+ medical conditions covered in the NSTG dataset. |
| `guidelines://nstg/{condition_slug}` | NSTG Condition Guideline | Direct full-text access to the clinical treatment guideline for any condition slug. |
| `guidelines://epfl/{condition_slug}` | EPFL Global Guideline | Direct access to a global guideline. |
| `guidelines://record/{record_id}` | Guideline by ID | Read a source or app-managed guideline by its stable catalog ID. |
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
Install the production app and vector-retrieval dependencies into the project virtualenv:
```bash
.venv/bin/python -m pip install -r 4_production_cdss_with_mcp/requirements.txt
```

### 2. Preparing Guideline Data (first run or after updates)
The preparation command downloads the NSTG processed JSON when needed, extracts PICO with the active configured LLM, merges the completed NSTG dataset, and builds the shared Chroma index:
```bash
.venv/bin/python 4_production_cdss_with_mcp/prepare_guidelines.py
```

The first PICO run makes one LLM request per NSTG guideline and pauses between requests to respect provider rate limits; this is an offline preparation step, not part of user queries. Subsequent runs reuse `all_guidelines_complete.json` and an existing vector index. Use `--refresh-pico` to re-extract PICO, `--skip-pico` to build vectors from existing completed data, or `--force-rebuild` only when the corpus or embedding model changes.

**Query latency:** guideline searches make no LLM call. They use the persisted Chroma vector index when it is initialized; otherwise the cached BM25/structured index provides the fallback. Keep the same embedding model for index building and every runtime. Changing it requires `--model <model-id> --force-rebuild` and setting `MEDICAL_EMBEDDING_MODEL` to that model ID in the MCP and multi-agent runtime environments.

### 3. Running the State-of-the-Art Flask Web Application
The application follows a clean 3-folder architecture (`templates/`, `static/`, `clinical_engine/`):
```bash
# Using python3 directly (automatically connects to .venv site-packages)
python3 4_production_cdss_with_mcp/app.py

# Or explicitly via the project virtualenv:
.venv/bin/python 4_production_cdss_with_mcp/app.py --port 7860
```
Open **`http://localhost:7860`** in any web browser.

The dashboard is organized into six workspaces:
1. **🩺 Consult:** Clinical case intake with source attribution, quick-start scenarios, report-image and voice entry, and multi-agent clinical reasoning.
2. **💬 Q&A:** A separate interface for general medical questions.
3. **📚 Guidelines:** Searchable, filterable NSTG and EPFL catalog with a guideline reader and administrator-managed changes.
4. **📰 News:** Medical news and evidence updates.
5. **🛠️ Tools:** HEART, CHA₂DS₂-VASc and Wells PE calculators; medication safety checks; an in-app MCP research agent; and optional remote MCP discovery/invocation. Research accepts only general, explicitly confirmed non-identifying queries.
6. **📊 Telemetry:** Service health and application diagnostics.

### Account, Privacy, and LLM Configuration

The web dashboard supports open email/password registration and optional Google sign-in. Account passwords are stored as salted hashes; conversations are assigned to their creator and are not visible across accounts. Google sign-in requires OAuth credentials in the Google Cloud Console:

```bash
export VOGUEVITAL_SECRET_KEY="<stable-random-secret>"
export GOOGLE_CLIENT_ID="<oauth-client-id>"
export GOOGLE_CLIENT_SECRET="<oauth-client-secret>"
export GOOGLE_OAUTH_REDIRECT_URI="http://localhost:7860/auth/google/callback"
```

Use HTTPS in production and set `VOGUEVITAL_COOKIE_SECURE=true`. Keep the same `VOGUEVITAL_SECRET_KEY` across restarts: it signs sessions and derives encryption for personal provider keys. Never commit secrets or enter them into source control.

Open registration is enabled by default; set `VOGUEVITAL_REGISTRATION_OPEN=false` to close it. To claim initial administrator access and assign any pre-account conversations to that account, configure `VOGUEVITAL_ADMIN_SETUP_TOKEN` before registering the administrator and enter that token during registration. Do not expose this deployment token. The first valid claim is the only one that creates an administrator.

LLM settings start with shared server-configured keys (`config/llm_config.json` or provider environment variables). Each clinician may optionally save a private key, encrypted at rest. The model picker queries the selected provider using the effective key so it lists models available to that key. The 🔥 badge is a curated popular-pick marker, not a live trend ranking; free-tier eligibility, pricing, and quotas vary by account and can change.

Account data is stored in `4_production_cdss_with_mcp/data/accounts.db`; conversation ownership is migrated in `4_production_cdss_with_mcp/data/conversations.db`.

### In-App MCP Research and Optional External MCP Sources

No separate MCP deployment is needed for the built-in research sources. VogueVital's own FastMCP server exposes tools for local NSTG/EPFL guideline retrieval and free public APIs: Europe PMC, ClinicalTrials.gov, NLM RxNorm, and FDA openFDA (drug labels and aggregate FAERS reaction counts). The research-agent UI dynamically discovers these via an in-process FastMCP client and lets the configured model select a bounded set of read-only tools. The public data API calls do not require keys, but have service limits; your configured LLM provider may charge for each research-agent inference.

The research agent is separate from case consultation. It never uses chat history or patient context. The user must confirm each research query contains no identifiable patient information before any query is sent to the configured LLM or public sources. Do not send PHI. FAERS reports do not establish causality or incidence, and registered trials do not establish efficacy. Validate all clinical claims against primary sources and current local guidance.

VogueVital can also discover/invoke Tavily and compatible external MCP services you separately configure. Remote requests occur only when a user explicitly requests discovery or invocation. Both remote-MCP flows require an explicit no-identifiable-patient-data confirmation, and returned web/service content is unverified.

Tavily is available by default in keyless search/extract mode. To use a Tavily API key instead, configure it server-side:

```bash
export VOGUEVITAL_TAVILY_API_KEY="<tavily-api-key>"
```

**Optional, not needed for the in-app open-data tools:** Google Cloud Healthcare API itself does not provide an MCP endpoint. It provides APIs such as FHIR, DICOMweb, and HL7v2; connecting it requires a compatible adapter you choose/build and deploy. Cloud Run may incur charges, so this is not part of the free-first setup.

After deploying a compatible adapter as a **private** Cloud Run service, get its service URL and grant your VogueVital runtime service account permission to invoke it:

```bash
gcloud run services describe MCP_SERVICE \
  --project PROJECT_ID \
  --region REGION \
  --format='value(status.url)'

gcloud run services add-iam-policy-binding MCP_SERVICE \
  --project PROJECT_ID \
  --region REGION \
  --member='serviceAccount:VOGUEVITAL_RUNTIME_SA_EMAIL' \
  --role='roles/run.invoker'
```

Use the URL printed by the first command as the Cloud Run audience, and append `/mcp` for the MCP endpoint:

```bash
export VOGUEVITAL_HCLS_MCP_SERVERS_JSON='{
  "pubmed": {
    "url": "https://YOUR-PUBMED-SERVICE.run.app/mcp",
    "audience": "https://YOUR-PUBMED-SERVICE.run.app",
    "allowed_tools": ["search_pubmed", "get_article"]
  },
  "rxnorm": {
    "url": "https://YOUR-RXNORM-SERVICE.run.app/mcp"
  }
}'
```

For production, run VogueVital with that service account as its Cloud Run runtime identity; Google Auth then obtains ID tokens from the Cloud Run metadata service. Local development also needs ADC capable of minting an ID token for the audience. Supported service keys and default tool allowlists are defined in `clinical_engine/remote_mcp.py`. The configuration rejects unknown services, non-HTTPS URLs, and tools outside those read-only allowlists. Tavily and Cloud Run credentials remain on the server and are never returned by tool discovery. The Tools Studio provides the connection status and JSON input schema for available tools.

### Guideline Management

Administrators can add, edit, and remove guidelines from the Knowledge Base view. Changes are stored in `4_production_cdss_with_mcp/data/guidelines.db` as an overlay; upstream NSTG/EPFL files remain unchanged. Removing an upstream record hides it with a tombstone, and administrators can list removed source records and restore them through the admin API. App-managed records are removed from the overlay.

### 4. Running the FastMCP Server (for IDEs / MCP Clients)
To run the server in standard I/O (stdio) mode for Claude Desktop, Continue, or Cursor:
```bash
python3 4_production_cdss_with_mcp/server.py --transport stdio
```

### 5. Running the Test Suites
```bash
# Run FastMCP server tests
python3 4_production_cdss_with_mcp/test_mcp_server.py

# Run Flask Web Application tests
python3 4_production_cdss_with_mcp/test_app.py

# Run external MCP configuration and safety tests
python3 4_production_cdss_with_mcp/test_remote_mcp.py

# Run free public-source tool and in-app MCP host tests
python3 4_production_cdss_with_mcp/test_open_medical_sources.py
python3 4_production_cdss_with_mcp/test_mcp_research_agent.py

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
