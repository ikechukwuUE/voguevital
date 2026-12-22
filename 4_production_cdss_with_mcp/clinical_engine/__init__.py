"""
Clinical Engine Package.
Bridges 1_structured_medical_data, 2_multimodal_medical_rag, and 3_multiagentic_medical_system
into the unified MCP and Flask application.
"""
__all__ = ["ClinicalEngineBridge"]


def __getattr__(name: str):
    if name == "ClinicalEngineBridge":
        from .bridge import ClinicalEngineBridge

        return ClinicalEngineBridge
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
