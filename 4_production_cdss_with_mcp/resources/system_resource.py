"""
System Health and Diagnostics MCP Resource Provider.
"""
from pathlib import Path
import sys
from typing import Dict, Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


def get_system_health() -> Dict[str, Any]:
    """Returns server health, loaded modules, and component status."""
    chroma_dir = PROJECT_ROOT / "2_multimodal_medical_rag" / "chroma_db"
    nstg_dir = PROJECT_ROOT / "1_structured_medical_data" / "guidelines" / "nstg" / "raw text"

    return {
        "status": "healthy",
        "service": "VogueVital Medical Clinical Decision Support System",
        "protocol": "Model Context Protocol (MCP)",
        "version": "1.0.0",
        "python_runtime": sys.version,
        "components": {
            "structured_guidelines": {
                "active": nstg_dir.exists(),
                "file_count": len(list(nstg_dir.glob("*.txt"))) if nstg_dir.exists() else 0
            },
            "vector_rag_chroma": {
                "active": chroma_dir.exists(),
                "database_path": str(chroma_dir)
            },
            "multiagent_system": {
                "agents_defined": 10,
                "framework": "CrewAI ReAct Multi-Agent Architecture"
            }
        }
    }
