"""
Clinical Engine Package.
Bridges 1_structured_medical_data, 2_multimodal_medical_rag, and 3_multiagentic_medical_system
into the unified MCP and Flask application.
"""
from .bridge import ClinicalEngineBridge

__all__ = ["ClinicalEngineBridge"]
