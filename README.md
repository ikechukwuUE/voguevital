# VogueVital: Medical Clinical Decision Support System

A state-of-the-art medical AI system combining curated medical knowledge, text-first retrieval, specialized agents, and a production-ready interface.

<p align="center">
  <img src="4_production_cdss_with_mcp/docs/showcase/01-clinical-workspace.png" alt="VogueVital clinical consultation workspace" width="900" />
</p>

VogueVital is an evidence-grounded clinical decision-support project focused on Nigerian Standard Treatment Guidelines (NSTG) alongside international guidance. It combines guideline retrieval, clinical calculators, medication safety checks, a multi-agent consultation workflow, and an in-app Model Context Protocol (MCP) research host.

> **Clinical safety:** VogueVital is a research and decision-support prototype, not a medical device or a substitute for clinical judgment. Verify recommendations against current primary sources and local protocols. Do not submit identifiable patient information to the research agent or external services.

## Product Showcase

The following captures come from an isolated demo account and contain no patient data. Counts reflect the prepared local guideline catalog and may vary when the corpus is updated.

### Point-of-care workspace

The consultation screen brings case entry, quick-start scenarios, voice/report actions, and Nigerian/global guideline attribution into one clinical workspace.

<p align="center">
  <img src="4_production_cdss_with_mcp/docs/showcase/01-clinical-workspace.png" alt="Clinical consultation screen with NSTG and EPFL source attribution" width="900" />
</p>

### Clinical consultation in action (6-agent board)

Live multi-agent clinical reasoning across a synthetic demo presentation — showing per-agent execution trace pills (`Specialty Router`, `Triage & Risk Specialist`, `Dual-Tier Evidence Agent`, `Specialty Consultant`, `Clinical Pharmacologist`, `Attending Physician Chief`), PICO summary, red-flag screening, and one-click `Print / PDF`, `Read`, and `Copy` controls.

<p align="center">
  <img src="4_production_cdss_with_mcp/docs/showcase/Screenshot_2026-12-24_10-04-40.png" alt="Live 6-agent clinical consultation showing agent trace pills, PICO summary, and red-flag screening" width="900" />
</p>

Side-by-side structured comparison of ranked **Differential Diagnoses** and **NSTG 2022 (Nigeria) vs EPFL Global** guideline recommendations for the same consultation.

<p align="center">
  <img src="4_production_cdss_with_mcp/docs/showcase/Screenshot_2026-12-24_10-09-36.png" alt="Side-by-side differential diagnoses table and NSTG 2022 vs EPFL Global guideline comparison" width="900" />
</p>

### Guideline library

Browse and filter the NSTG and EPFL collections, search condition names, and open a selected guideline alongside the catalog.

<p align="center">
  <img src="4_production_cdss_with_mcp/docs/showcase/03-guideline-library.png" alt="Searchable guideline library with NSTG and EPFL filters and a guideline reader" width="900" />
</p>

### Clinical calculators and safety checks

The Tools workspace includes HEART, CHA₂DS₂-VASc, and Wells PE calculators, plus medication-interaction and contraindication checks.

<p align="center">
  <img src="4_production_cdss_with_mcp/docs/showcase/04-clinical-tools.png" alt="Clinical calculator and medication-safety workspace" width="900" />
</p>

### In-app MCP research

The research agent discovers allowlisted tools through VogueVital's in-process FastMCP server, lets the configured model select relevant public sources, runs bounded read-only tool calls, and synthesizes the results. It supports guideline search, Europe PMC, ClinicalTrials.gov, NLM RxNorm, openFDA labels and aggregate FAERS signals, and explicitly configured remote MCP services. The interface requires an explicit confirmation that a query contains no patient details.

<p align="center">
  <img src="4_production_cdss_with_mcp/docs/showcase/02-mcp-research.png" alt="MCP research agent with general-topic input and no-patient-data confirmation" width="680" />
</p>

Public APIs may have rate limits or availability constraints; the configured LLM provider may charge for inference. FAERS reports do not establish causality or incidence, and trial registration does not establish efficacy.

See the [production MCP application guide](4_production_cdss_with_mcp/README.md) for architecture, setup, privacy, and configuration details.

## Project Structure

- `1_structured_medical_data/` - Processing of clinical guidelines and research data (NSTG & EPFL)
- `2_multimodal_medical_rag/` - Retrieval-augmented generation system (SentenceTransformers & Chroma DB)
- `3_multiagentic_medical_system/` - Multi-agent clinical reasoning system (CrewAI ReAct orchestrator & tools)
- `4_production_cdss_with_mcp/` - Production deployment with Model Context Protocol (MCP) server
- `config/` - Configuration files and LLM provider managers

## Key Features

- Evidence-grounded medical recommendations
- Text-first RAG over curated NSTG and EPFL guidelines
- Specialized AI agents for clinical reasoning
- Transparent reasoning chains with confidence scoring
- Safety guardrails and contraindication checking
- Nigerian/West African healthcare focus with global scope
- Standard Model Context Protocol (MCP) server for Continue, Claude Desktop, Cursor, and Antigravity

## Quickstart: Running the MCP Application

The fourth component module (`4_production_cdss_with_mcp/`) uses the official **FastMCP SDK** and includes a state-of-the-art **Flask Web Application** with a 3-folder architecture (`templates/`, `static/`, `clinical_engine/`):

```bash
# 1. Run the Flask Web Application in your browser (at http://localhost:7860)
python3 4_production_cdss_with_mcp/app.py

# 2. List registered FastMCP tools
python3 4_production_cdss_with_mcp/server.py --list-tools

# 3. Run the FastMCP server in stdio mode (for Continue, Claude Desktop, Cursor)
python3 4_production_cdss_with_mcp/server.py --transport stdio

# 4. Run the automated test suites
python3 4_production_cdss_with_mcp/test_mcp_server.py
python3 4_production_cdss_with_mcp/test_app.py

# 5. Run the reference client demo
python3 4_production_cdss_with_mcp/client_example.py
```

See [`4_production_cdss_with_mcp/README.md`](4_production_cdss_with_mcp/README.md) for full documentation and configuration guides.

## Rebuild the NSTG vector index

```bash
# Prepare the NSTG dataset and shared vector index for production.
.venv/bin/python 4_production_cdss_with_mcp/prepare_guidelines.py
```

The preparation command uses the linked [processed JSON dataset](https://github.com/Aybee5/nigeria-clinical-guidelines-dataset/tree/main/processed_json) when local input is missing, extracts PICO with the active configured LLM, and builds vectors from the completed NSTG data and available EPFL records. It reuses existing completed NSTG data and an existing vector index by default; use `--refresh-pico` to extract PICO again, or `--force-rebuild` only when the corpus or embedding model changes. PICO extraction is offline preparation; user queries make no LLM call and use the compact `all-MiniLM-L6-v2` model with a cached pipeline, with BM25 as fallback. To use another SentenceTransformer, pass `--model <model-id> --force-rebuild` and set `MEDICAL_EMBEDDING_MODEL` to that same model ID in every runtime.

## License

MB;BS(IBADAN)
MIT

## Contact

Email: ikechukwu.ue@gmail.com
Phone: +234 813 1888 262
