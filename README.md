# VogueVital: Medical Clinical Decision Support System

A state-of-the-art medical AI system combining curated medical knowledge, text-first retrieval, specialized agents, and a production-ready interface.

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

# 2. List all 12 registered FastMCP clinical tools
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

## License

MB;BS(IBADAN)
MIT

## Contact

Email: ikechukwu.ue@gmail.com
Phone: +234 813 1888 262
