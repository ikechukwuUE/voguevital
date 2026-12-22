"""
Exposed MCP Resources for VogueVital.
"""
from .guidelines_resource import (
    get_guidelines_summary,
    get_guidelines_catalog,
    get_nstg_guideline,
    get_epfl_guideline,
    get_guideline_by_uri,
    get_guideline_by_id,
)
from .schemas_resource import (
    get_schemas_catalog,
    get_schema,
)
from .system_resource import (
    get_system_health,
)

__all__ = [
    "get_guidelines_summary",
    "get_guidelines_catalog",
    "get_nstg_guideline",
    "get_epfl_guideline",
    "get_guideline_by_uri",
    "get_guideline_by_id",
    "get_schemas_catalog",
    "get_schema",
    "get_system_health",
]
