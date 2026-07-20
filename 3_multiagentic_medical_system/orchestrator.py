"""
Orchestrator for VogueVital Multi-Agent Medical System
Implements ReAct (Reasoning + Acting) framework for agent coordination
"""
import sys
from pathlib import Path
from typing import Dict, Any, List, Optional
import logging
import time

# Adding project root directory to path to import configuration
project_root = Path(__file__).resolve().parent.parent
if str(project_root) not in sys.path:
    sys.path.append(str(project_root))

# Add the 2_multimodal_medical_rag directory to path to import RAG components
sys.path.append(str(project_root / "2_multimodal_medical_rag"))

from agent_coordinator import MedicalAgentCoordinator, create_medical_coordinator
from memory_manager import get_memory_manager, store_case_info, add_to_conversation
from medical_tools import MedicalTools
from config.llm_manager import get_llm_instance, get_crewai_llm
from rag_pipeline import MedicalRAGPipeline
from llm_parser import LLMClinicalParser, get_clinical_parser

logger = logging.getLogger(__name__)

class MedicalOrchestrator:
    """Orchestrates medical agents using ReAct framework"""
    
    def __init__(self, llm=None, tools=None, rag_pipeline=None):
        """
        Initialize the medical orchestrator

        Args:
            llm: CrewAI LLM instance (used as manager_llm for CrewAI workflows).
                 If None, falls back to a default CrewAI NVIDIA Nemotron instance.
            tools: List of tools available to agents
            rag_pipeline: For RAG retrieval
        """
        # Use the CrewAI-native LLM passed in (preferred), or fall back to a default.
        # CrewAI workflows require a CrewAI LLM instance (not a LangChain chat model).
        if llm is None:
            self.llm = get_crewai_llm("nvidia/llama-3.3-nemotron-super-49b-v1.5")
        else:
            self.llm = llm
        self.rag_pipeline = rag_pipeline or MedicalRAGPipeline()
        self.tools = tools or MedicalTools(rag=rag_pipeline).get_tool_instances()

        # Create agent coordinator (passes the CrewAI LLM through as manager_llm)
        self.agent_coordinator = create_medical_coordinator(
            llm=self.llm,
            tools=self.tools
        )
        
        # Initialize memory manager
        self.memory_manager = get_memory_manager()

        # Initialize LLM-based clinical parser (with regex fallback).
        # This replaces the brittle keyword-based extraction methods.
        self.clinical_parser = get_clinical_parser(
            fallback_parser=self._parse_clinical_markdown_sections
        )

        logger.info("MedicalOrchestrator initialized")
    
    def process_medical_query(self, query: str, context: str = "",
                              intent: str = "clinical_decision_support") -> Dict[str, Any]:
        """
        Process a medical query using the multi-agent system.
        Routes to the appropriate workflow based on intent.

        Args:
            query: User's medical query
            context: Additional context (patient history, etc.)
            intent: One of 'clinical_decision_support', 'medical_qa',
                    'research', 'news'

        Returns:
            Dictionary containing the orchestrated response
        """
        start_time = time.time()
        logger.info(f"Processing medical query [{intent}]: {query[:100]}...")

        # Store initial query in memory
        store_case_info("original_query", query, "user")
        if context:
            store_case_info("context", context, "user")

        # Add to conversation history
        add_to_conversation("user", "query_submitted", query, {"context": bool(context), "intent": intent})

        # Map intent to workflow method
        workflow_map = {
            "clinical_decision_support": self.agent_coordinator.run_medical_reasoning_workflow,
            "medical_qa": self.agent_coordinator.run_medical_qa_workflow,
            "research": self.agent_coordinator.run_medical_research_workflow,
            "news": self.agent_coordinator.run_medical_news_workflow,
        }

        workflow_fn = workflow_map.get(intent, self.agent_coordinator.run_medical_reasoning_workflow)

        try:
            # Run the appropriate workflow
            workflow_result = workflow_fn(query=query, context=context)

            # Process the result
            if workflow_result.get("workflow_status") == "completed":
                # Extract and format the final response
                final_response = self._format_final_response(
                    workflow_result,
                    query,
                    context
                )

                # Store final response in memory
                store_case_info("final_response", final_response, "orchestrator")
                add_to_conversation("orchestrator", "response_generated",
                                  str(final_response)[:200], {"processing_time": time.time() - start_time})

                return {
                    "success": True,
                    "query": query,
                    "context": context,
                    "response": final_response,
                    "processing_time": time.time() - start_time,
                    "workflow_details": workflow_result
                }
            else:
                # Handle workflow failure
                error_msg = workflow_result.get("error", "Unknown error in medical reasoning workflow")
                logger.error(f"Medical workflow [{intent}] failed: {error_msg}")

                add_to_conversation("orchestrator", "workflow_failed", error_msg,
                                  {"processing_time": time.time() - start_time})

                return {
                    "success": False,
                    "query": query,
                    "context": context,
                    "error": error_msg,
                    "processing_time": time.time() - start_time,
                    "workflow_details": workflow_result
                }

        except Exception as e:
            logger.error(f"Error in medical orchestrator: {str(e)}", exc_info=True)

            add_to_conversation("orchestrator", "exception_occurred", str(e),
                              {"processing_time": time.time() - start_time})

            return {
                "success": False,
                "query": query,
                "context": context,
                "error": f"Orchestrator error: {str(e)}",
                "processing_time": time.time() - start_time
            }
    
    def _format_final_response(self, workflow_result: Dict[str, Any],
                             query: str, context: str) -> Dict[str, Any]:
        """
        Format the final response from the workflow result with structured sections
        inspired by the notebook implementations.

        Uses the LLM-based clinical parser (`self.clinical_parser`) to extract
        structured fields from the CrewAI supervisor's markdown output. The
        parser uses Mistral Large with a few-shot prompt to robustly extract
        clinical_analysis, evidence_integration, diagnostic_assessment,
        safety_evaluation, patient_centered_care, and final_recommendations.

        Falls back to the regex-based parser if the LLM call fails.

        Args:
            workflow_result: Result from the agent coordinator workflow
            query: Original user query
            context: Original context

        Returns:
            Formatted response dictionary
        """
        # Extract results from workflow
        final_output = workflow_result.get("final_output", "") or ""

        # Use the LLM-based parser to extract structured fields from the
        # CrewAI supervisor's markdown. This replaces the brittle keyword-based
        # extraction methods that previously fragmented content.
        parsed = self.clinical_parser.parse(final_output)

        # Get case summary for additional context
        case_summary = self.memory_manager.get_case_summary()

        # Build the structured response. Each section gets its OWN parsed
        # content — no duplication.
        formatted_response = {
            "query": query,
            "context": context,
            "timestamp": time.time(),
            "session_id": case_summary.get("session_id"),
            "workflow_approach": workflow_result.get("workflow_approach", "hybrid_sequential_parallel"),
            "clinical_analysis": {
                "summary": parsed["clinical_analysis"].get("summary", ""),
                "key_findings": parsed["clinical_analysis"].get("key_findings", [])
            },
            "evidence_integration": {
                "guidelines": parsed["evidence_integration"].get("guidelines", ""),
                "research": parsed["evidence_integration"].get("research", ""),
                "reasoning_chain": parsed["evidence_integration"].get("reasoning_chain", []),
                "cited_sources": parsed["evidence_integration"].get("cited_sources", [])
            },
            "diagnostic_assessment": {
                "summary": parsed["diagnostic_assessment"].get("summary", ""),
                "differential_diagnosis": parsed["diagnostic_assessment"].get("differential_diagnosis", []),
                "recommended_workup": parsed["diagnostic_assessment"].get("recommended_workup", [])
            },
            "safety_evaluation": {
                "summary": parsed["safety_evaluation"].get("summary", ""),
                "contraindications": parsed["safety_evaluation"].get("contraindications", []),
                "monitoring_recommendations": parsed["safety_evaluation"].get("monitoring_recommendations", [])
            },
            "patient_centered_care": {
                "communication": parsed["patient_centered_care"].get("communication", ""),
                "shared_decision_elements": parsed["patient_centered_care"].get("shared_decision_elements", []),
                "health_literacy_considerations": parsed["patient_centered_care"].get("health_literacy_considerations", "")
            },
            "final_recommendations": {
                "summary": parsed["final_recommendations"].get("summary", "") or final_output,
                "key_recommendations": parsed["final_recommendations"].get("key_recommendations", []),
                "confidence_assessment": parsed["final_recommendations"].get("confidence_assessment", {
                    "level": "moderate", "score": 0.7, "basis": "Default"
                }),
                "limitations_and_next_steps": parsed["final_recommendations"].get("limitations_and_next_steps", {
                    "limitations": [], "next_steps": []
                })
            },
            "metadata": {
                "processing_approach": "multi_agent_hybrid_workflow",
                "agents_consulted": case_summary.get("agents_with_memory", []),
                "conversation_turns": case_summary.get("conversation_turns", 0),
                "context_items": case_summary.get("context_items", 0),
                "workflow_status": workflow_result.get("workflow_status", "unknown")
            }
        }

        return formatted_response

    def _parse_clinical_markdown_sections(self, markdown_text: str) -> Dict[str, str]:
        """
        Parse the structured sections out of the CrewAI supervisor's markdown output.

        The supervisor produces output with headers like:
            #### **1. Summary of Key Clinical Findings**
            ...content...
            #### **2. Evidence-Based Recommendations & Rationale**
            ...content...
            ...

        Returns a dict mapping semantic keys to the content under each section.
        Sections not found in the markdown are omitted from the result.
        """
        if not markdown_text:
            return {}

        import re

        # Map semantic keys to regex patterns that match the section headers.
        # We match both "#### **N. Title**" and "## N. Title" variants.
        section_patterns = [
            ("clinical_findings", r"(?:\d+\.\s*)?Summary of Key Clinical Findings"),
            ("evidence_recommendations", r"(?:\d+\.\s*)?Evidence[- ]Based Recommendations"),
            ("follow_up_monitoring", r"(?:\d+\.\s*)?Follow[- ]Up(?:\s*&\s*Monitoring|\s+and\s+Monitoring)?"),
            ("patient_communication", r"(?:\d+\.\s*)?Patient Communication"),
            ("limitations", r"(?:\d+\.\s*)?Limitations(?:\s*&\s*Uncertainties|\s+and\s+Uncertainties)?"),
            ("confidence_level", r"(?:\d+\.\s*)?Confidence Level"),
            ("final_recommendation", r"(?:\d+\.\s*)?Final Recommendation"),
        ]

        # Find all section header positions in the markdown.
        # Headers look like: "#### **1. Summary of Key Clinical Findings**"
        header_re = re.compile(
            r"^#{2,4}\s*\*?\*?\s*(?:\d+\.\s*)?([^*\n]+?)\*?\*?\s*$",
            re.MULTILINE
        )

        matches = []
        for m in header_re.finditer(markdown_text):
            title = m.group(1).strip()
            matches.append((m.start(), m.end(), title))

        # Map each match to a semantic key based on title content.
        sections: Dict[str, str] = {}
        for i, (start, end, title) in enumerate(matches):
            title_lower = title.lower()
            for key, pattern in section_patterns:
                if re.search(pattern, title, re.IGNORECASE):
                    # Content runs from end of this header to start of next header
                    # (or end of text).
                    content_start = end
                    content_end = matches[i + 1][0] if i + 1 < len(matches) else len(markdown_text)
                    content = markdown_text[content_start:content_end].strip()
                    # Only set if not already populated (first match wins).
                    if key not in sections:
                        sections[key] = content
                    break

        return sections
    
    def _gather_evidence_sources(self, workflow_result: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Gather evidence sources from workflow result and RAG pipeline"""
        sources = []

        # Extract from RAG retrieval results if available
        rag_results = workflow_result.get("rag_results", [])
        if rag_results:
            for result in rag_results[:5]:
                sources.append({
                    "type": result.get("source_type", "clinical_guidelines"),
                    "source": result.get("title", result.get("source", "Retrieved document")),
                    "relevance": result.get("relevance_score", "high"),
                    "citation": result.get("citation", ""),
                    "content_snippet": str(result.get("content", ""))[:200]
                })

        # Fallback: extract cited sources from final_output text
        if not sources:
            final_output = workflow_result.get("final_output", "")
            if final_output:
                sources.append({
                    "type": "clinical_guidelines",
                    "source": "Agent synthesis from knowledge base",
                    "relevance": "high",
                    "content_snippet": str(final_output)[:300]
                })

        # Ultimate fallback
        if not sources:
            sources.append({
                "type": "clinical_guidelines",
                "source": "Medical knowledge base",
                "relevance": "high",
                "note": "No specific citations extracted; consult healthcare provider"
            })

        return sources

# Convenience function for creating orchestrator
def create_medical_orchestrator(llm=None, tools=None, rag_pipeline=None):
    """
    Create a medical orchestrator instance

    Args:
        llm: Language model instance
        tools: List of tools available to agents
        rag_pipeline: RAG retrieval

    Returns:
        MedicalOrchestrator: Configured orchestrator instance
    """
    return MedicalOrchestrator(llm=llm, tools=tools, rag_pipeline=rag_pipeline)

# Example usage function
def example_medical_query():
    """Example of how to use the medical orchestrator"""
    # This would be called with actual LLM and knowledge store instances
    orchestrator = create_medical_orchestrator()
    
    # Example query
    query = "34-year-old woman with 3 weeks chest pain, normal EKG and troponin. What's next?"
    context = "Patient reports intermittent chest pain, worse with exertion. No significant past medical history."
    
    # Process the query
    result = orchestrator.process_medical_query(query, context)
    return result

if __name__ == "__main__":
    # For testing purposes
    result = example_medical_query()
    print(f"Medical query processing result: {result['success']}")
    if result['success']:
        print(f"Response generated in {result['processing_time']:.2f} seconds")
    else:
        print(f"Error: {result['error']}")