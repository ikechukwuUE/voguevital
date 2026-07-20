"""
Medical Chatbot Application for VogueVital
Implements a Gradio-based chatbot interface that integrates the multi-agent medical system
"""

import os
import sys
import json
import warnings
from pathlib import Path
import gradio as gr
from typing import List, Tuple, Dict, Any
from langchain_core.messages import HumanMessage, SystemMessage
from medical_agents import MedicalAgents
from orchestrator import MedicalOrchestrator

# Suppress noisy deprecation warnings from Gradio's internal Starlette dependency
# (HTTP_422_UNPROCESSABLE_ENTITY → HTTP_422_UNPROCESSABLE_CONTENT rename)
warnings.filterwarnings("ignore", message=".*HTTP_422_UNPROCESSABLE_ENTITY.*")
warnings.filterwarnings("ignore", category=DeprecationWarning, module="gradio")

# Adding project root directory to path to import configuration
project_root = Path(__file__).resolve().parent.parent
if str(project_root) not in sys.path:
    sys.path.append(str(project_root))

from config.llm_manager import get_llm_instance, get_crewai_llm

# Add the 2_multimodal_medical_rag directory to path to import RAG components
sys.path.append(str(project_root / "2_multimodal_medical_rag"))

from rag_pipeline import MedicalRAGPipeline
from medical_tools import create_medical_tools
from orchestrator import create_medical_orchestrator


class MedicalChatbot:
    def __init__(self):
        """Initialize the medical chatbot with LLM, RAG system, and agent factory"""
        # Initialize Mistral, Stepfun Flash and Nvidia Llama/Nemotron LLM using the llm_manager
        # Langchain llm instances
        self.llm_mistral = get_llm_instance("mistral-large-latest")
        self.llm_stepfun = get_llm_instance("stepfun-ai/step-3.7-flash")
        self.llm_nvidia = get_llm_instance("nvidia/llama-3.3-nemotron-super-49b-v1.5")

        # CrewAI llm instances
        self.crew_mistral = get_crewai_llm("mistral-large-latest")
        self.crew_stepfun = get_crewai_llm("stepfun-ai/step-3.7-flash")
        self.crew_nvidia = get_crewai_llm("nvidia/llama-3.3-nemotron-super-49b-v1.5")
        
        # Initialize a shared RAG pipeline for retrieval-based workflows and tools
        self.rag_pipeline = MedicalRAGPipeline()

        # Initialize medical tools for agent use
        self.tools = create_medical_tools(rag=self.rag_pipeline)
        # Initialize agent factory with LLM and tools
        self.agents_factory = MedicalAgents(llm=self.crew_stepfun, tools=self.tools)
        # Initialize orchestrator for real multi-agent workflow execution
        # Pass the CrewAI-native LLM (self.crew_nvidia) so the hierarchical CrewAI
        # workflow has a valid manager_llm. LangChain models are still used for
        # non-agentic tasks (intent classification, clinical context extraction).
        self.orchestrator = MedicalOrchestrator(
            llm=self.crew_nvidia,
            tools=self.tools,
            rag_pipeline=self.rag_pipeline
        )
        print("MedicalChatbot initialized successfully with RAG integration and multi-agent orchestration")
    
    def classify_intent(self, user_message: str) -> str:
        """
        Classify user intent using the LLM with proper prompting
        
        Args:
            user_message: The user's input message
            
        Returns:
            Intent classification string
        """
        system_prompt = """You are an expert intent classifier for the VogueVital medical AI system.
Your task is to analyze user messages and classify them into exactly one of five categories:

1. "greeting" - User is saying hello, asking about capabilities, making casual conversation, or expressing thanks. These are NON-MEDICAL social interactions. Examples: "Hello", "Hi there", "What can you do?", "What medical topics can you help me with?", "Thanks for your help", "How are you?", "Good morning"

2. "clinical_decision_support" - User wants PERSONAL medical advice, diagnosis, treatment recommendations, or clinical guidance about their own health or someone they know. Examples: "I have chest pain, what should I do?", "My child has fever and rash", "What medication should I take for hypertension?"

3. "news" - User wants RECENT MEDICAL NEWS, research breakthroughs, health trend updates, or announcements about medical advances. Examples: "What are the latest cancer treatments?", "Tell me about recent Alzheimer's research", "Any updates on COVID-19 variants?"

4. "medical_qa" - User has SPECIFIC MEDICAL QUESTIONS seeking factual, educational information (not personal medical advice). Examples: "What is the normal hemoglobin range?", "How does insulin work?", "Define myocardial infarction", "What are the symptoms of diabetes?"

5. "research" - User wants to SEARCH MEDICAL LITERATURE, studies, or research papers on a specific topic. Examples: "Find recent studies on metformin for PCOS", "Show me clinical trials for new hypertension drugs", "What does the literature say about diet and heart disease?"

CONSTRAINTS:
- Respond with ONLY the classification label (exactly one of the five options above)
- Do not add any explanation, punctuation, or additional text
- If uncertain, choose "medical_qa" as the safest default
- Focus on the user's PRIMARY intent
- Greetings and capability questions ("what can you do?") are ALWAYS "greeting", NOT "medical_qa"

FEW-SHOT EXAMPLES:
Input: "Hello, what can you help me with?"
Output: greeting

Input: "Hi there!"
Output: greeting

Input: "What medical topics can you discuss?"
Output: greeting

Input: "I have been having headaches for a week, what could be causing them?"
Output: clinical_decision_support

Input: "What are the latest breakthroughs in immunotherapy for lung cancer?"
Output: news

Input: "What is the normal range for blood pressure in adults?"
Output: medical_qa

Input: "Find recent randomized controlled trials on vitamin D supplementation"
Output: research

Now classify the following user message:"""
        
        try:
            # Prepare messages for the LLM
            messages = [
                SystemMessage(content=system_prompt),
                HumanMessage(content=user_message)
            ]
            
            # Get response from LLM
            response = self.llm_mistral.invoke(messages)
            intent = response.content.strip().lower()
            
            # Validate intent
            valid_intents = ["greeting", "clinical_decision_support", "news", "medical_qa", "research"]
            if intent in valid_intents:
                return intent
            else:
                # If LLM returns invalid response, default to medical_qa
                print(f"Warning: LLM returned invalid intent '{intent}', defaulting to medical_qa")
                return "medical_qa"
                
        except Exception as e:
            print(f"Error in LLM intent classification: {e}")
            # Fallback to medical_qa on any error
            return "medical_qa"

    def format_clinical_response(self, raw_response: str) -> str:
        """
        Format clinical response for display in chat interface.
        Accepts either a raw string (legacy) or a structured dict from the orchestrator.

        Args:
            raw_response: Raw response from clinical workflow (str or dict)

        Returns:
            Formatted response string
        """
        # If we got a structured dict from the orchestrator, render it beautifully
        if isinstance(raw_response, dict):
            return self._render_structured_response(raw_response)

        # Legacy fallback: raw string
        return f"""🩺 **VogueVital Medical Guidance**

{raw_response}

---
*Disclaimer: This AI-generated medical information is for educational purposes only and should not be considered as professional medical advice. Always consult with qualified healthcare providers for diagnosis and treatment.*"""

    def _render_structured_response(self, response: Dict[str, Any]) -> str:
        """
        Render a structured orchestrator response dict into a beautiful markdown display.

        Args:
            response: Structured response dict from orchestrator._format_final_response

        Returns:
            Formatted markdown string
        """
        parts = ["🩺 **VogueVital Medical Guidance**\n"]

        # --- Clinical Analysis ---
        clinical = response.get("clinical_analysis", {})
        if isinstance(clinical, dict):
            summary = clinical.get("summary", "")
            findings = clinical.get("key_findings", [])
            if summary:
                parts.append("## 📋 Clinical Analysis\n")
                parts.append(f"{summary}\n")
            if findings:
                parts.append("**Key Findings:**\n")
                for f in findings:
                    parts.append(f"- {f}\n")
                parts.append("")

        # --- Evidence Integration ---
        evidence = response.get("evidence_integration", {})
        if isinstance(evidence, dict):
            guidelines = evidence.get("guidelines", "")
            research = evidence.get("research", "")
            chain = evidence.get("reasoning_chain", [])
            if guidelines or research:
                parts.append("## 📚 Evidence Integration\n")
                if guidelines:
                    parts.append(f"**Guidelines:** {guidelines}\n")
                if research:
                    parts.append(f"**Research:** {research}\n")
                if chain:
                    parts.append("**Reasoning Chain:**\n")
                    for step in chain:
                        phase = step.get("phase", "")
                        content = step.get("content_summary", "")
                        parts.append(f"- *{phase}*: {content}\n")
                parts.append("")

        # --- Diagnostic Assessment ---
        diagnostic = response.get("diagnostic_assessment", {})
        if isinstance(diagnostic, dict):
            summary = diagnostic.get("summary", "")
            differential = diagnostic.get("differential_diagnosis", [])
            workup = diagnostic.get("recommended_workup", [])
            if summary or differential or workup:
                parts.append("## 🔬 Diagnostic Assessment\n")
                if summary:
                    parts.append(f"{summary}\n")
                if differential:
                    parts.append("**Differential Diagnosis:**\n")
                    for d in differential:
                        parts.append(f"- {d}\n")
                    parts.append("")
                if workup:
                    parts.append("**Recommended Workup:**\n")
                    for w in workup:
                        parts.append(f"- {w}\n")
                    parts.append("")

        # --- Safety Evaluation ---
        safety = response.get("safety_evaluation", {})
        if isinstance(safety, dict):
            summary = safety.get("summary", "")
            contraindications = safety.get("contraindications", [])
            monitoring = safety.get("monitoring_recommendations", [])
            if summary or contraindications or monitoring:
                parts.append("## ⚠️ Safety Evaluation\n")
                if summary:
                    parts.append(f"{summary}\n")
                if contraindications:
                    parts.append("**Contraindications:**\n")
                    for c in contraindications:
                        parts.append(f"- 🚫 {c}\n")
                    parts.append("")
                if monitoring:
                    parts.append("**Monitoring Recommendations:**\n")
                    for m in monitoring:
                        parts.append(f"- 📊 {m}\n")
                    parts.append("")

        # --- Patient-Centered Care ---
        patient = response.get("patient_centered_care", {})
        if isinstance(patient, dict):
            comm = patient.get("communication", "")
            shared = patient.get("shared_decision_elements", [])
            if comm or shared:
                parts.append("## 💬 Patient-Centered Care\n")
                if comm:
                    parts.append(f"{comm}\n")
                if shared:
                    parts.append("**Shared Decision Points:**\n")
                    for s in shared:
                        parts.append(f"- {s}\n")
                    parts.append("")

        # --- Final Recommendations ---
        final = response.get("final_recommendations", {})
        if isinstance(final, dict):
            summary = final.get("summary", "")
            recs = final.get("key_recommendations", [])
            confidence = final.get("confidence_assessment", {})
            limits = final.get("limitations_and_next_steps", {})
            if summary or recs:
                parts.append("## ✅ Final Recommendations\n")
                if summary:
                    parts.append(f"{summary}\n")
                if recs:
                    parts.append("**Key Recommendations:**\n")
                    for r in recs:
                        parts.append(f"- {r}\n")
                    parts.append("")
                if isinstance(confidence, dict):
                    level = confidence.get("level", "unknown").upper()
                    score = confidence.get("score", 0)
                    parts.append(f"**Confidence:** {level} ({score:.0%})\n")
                if isinstance(limits, dict):
                    next_steps = limits.get("next_steps", [])
                    if next_steps:
                        parts.append("**Next Steps:**\n")
                        for ns in next_steps:
                            parts.append(f"- {ns}\n")
                parts.append("")

        # --- Metadata ---
        meta = response.get("metadata", {})
        if isinstance(meta, dict):
            agents = meta.get("agents_consulted", [])
            if agents:
                parts.append("---\n*Agents consulted: ")
                parts.append(", ".join(agents))
                parts.append("*\n")

        parts.append("\n---\n*Disclaimer: This AI-generated medical information is for educational purposes only and should not be considered as professional medical advice. Always consult with qualified healthcare providers for diagnosis and treatment.*")

        return "".join(parts)

    def chat_response(self, message: str, history: List[Tuple[str, str]]) -> str:
        """
        Main chatbot function that processes user messages and returns appropriate responses.
        Routes through the orchestrator for structured response formatting.

        Args:
            message: User's input message
            history: Chat history as list of tuples (user_message, bot_response)

        Returns:
            Bot's response message
        """
        try:
            # Classify the user's intent
            intent = self.classify_intent(message)

            # Route ALL intents through the orchestrator for structured output
            # (greeting is handled locally for speed)
            if intent == "greeting":
                return self._handle_greeting(message)

            # All medical intents go through orchestrator.process_medical_query()
            # which applies _format_final_response() for structured dict output
            result = self.orchestrator.process_medical_query(
                query=message,
                intent=intent
            )

            if not result.get("success"):
                return f"I encountered an error while processing your request: {result.get('error', 'Unknown error')}. Please try again."

            response = result.get("response", "")
            return self.format_clinical_response(response)

        except Exception as e:
            return f"I encountered an error: {str(e)}. Please make sure you have set your Nvidia or Mistral API key."
        
    @staticmethod
    def _truncate_for_display(text: Any, max_chars: int = 2000) -> str:
        """Render retrieved text compactly, breaking at sentence boundaries."""
        if text is None:
            return ""
        cleaned = " ".join(str(text).split())
        if len(cleaned) <= max_chars:
            return cleaned
        truncated = cleaned[:max_chars]
        last_period = max(truncated.rfind("."), truncated.rfind("。"))
        if last_period > max_chars * 0.6:
            return truncated[:last_period + 1]
        return truncated.rstrip() + "..."

    def _handle_greeting(self, message: str) -> str:
        """Handle greeting and casual conversation without invoking the agentic system"""
        return """👋 **Welcome to VogueVital — Your AI-Powered Medical Clinical Decision Support System!**

I'm here to assist with evidence-grounded medical guidance. Here's what I can help you with:

🔬 **Medical Q&A** — Ask me factual medical questions like:
- *"What are the symptoms of diabetes?"*
- *"How does metformin work?"*
- *"What is the normal hemoglobin range?"*

🩺 **Clinical Decision Support** — Get evidence-based clinical guidance for patient cases:
- *"A 45-year-old with chest pain and hypertension..."*
- *"What's the differential diagnosis for acute abdominal pain?"*

📚 **Medical Research** — Search and synthesize medical literature:
- *"Find recent RCTs on SGLT2 inhibitors in heart failure"*
- *"What does the literature say about vitamin D and COVID-19?"*

📰 **Medical News** — Stay updated on recent medical breakthroughs and trends:
- *"What are the latest advances in cancer immunotherapy?"*

🌍 **Focus Areas**: Nigerian & West African healthcare context, with global scope across internal medicine, cardiology, emergency medicine, and more.

⚠️ **Important**: I provide evidence-grounded information for educational and clinical reference purposes. Always verify critical decisions with current guidelines and clinical judgment.

How can I assist you today?"""


def create_gradio_interface():
    """Create and configure the Gradio interface for the medical chatbot"""
    
    # Initialize the chatbot
    chatbot = MedicalChatbot()
    
    # Create the interface with blocks for more control
    with gr.Blocks(title="VogueVital Medical AI Assistant", theme=gr.themes.Soft()) as demo:
        
        # Header
        gr.Markdown("""
        # 🏥 VogueVital Medical AI Assistant
        
        **An evidence-grounded medical AI system** combining:
        - Curated medical knowledge (NSTG guidelines, research literature)
        - Intelligent retrieval (RAG system with medical focus)
        - Specialized AI agents (Clinical Analyzer, Diagnostic Reasoner, Safety Manager, etc.)
        - Patient-centered communication and education
        
        *Focus: Nigerian/West African healthcare with global applicability*
        """)
        
        with gr.Tabs():
            
            # Tab 1: Chat Interface
            with gr.Tab("💬 Medical Consultation"):
                gr.Markdown("""
                Ask medical questions, request clinical guidance, or get updates on medical news.
                The system uses a multi-agent AI approach to provide evidence-based responses.
                """)
                
                chatbot_interface = gr.ChatInterface(
                    fn=chatbot.chat_response,
                    examples=[
                        "What are the early symptoms of hypertension?",
                        "Tell me about recent advances in malaria treatment",
                        "I have a headache and fever, what could it be?",
                        "What are the latest WHO guidelines on tuberculosis management?",
                        "Hello, what medical topics can you help me with?"
                    ],
                    title="VogueVital Medical Consultant",
                    description="Describe your medical concern or ask for medical information. I'll use multi-agent reasoning to provide evidence-based guidance."
                )
            
            # Tab 2: About / Help
            with gr.Tab("ℹ️ About VogueVital"):
                gr.Markdown("""
                ## About VogueVital Medical AI System
                
                VogueVital is a state-of-the-art Medical Clinical Decision Support System designed to assist healthcare professionals with evidence-based medical guidance.
                
                ### 🏗️ Architecture Overview
                VogueVital follows a 4-module architecture:
                
                **Module 1: Structured Medical Data Processing**
                - Processes clinical guidelines (NSTG, EPFL, etc.) into machine-readable knowledge
                - Extracts PICO elements using LLMs
                - Validates data with Pydantic models
                
                **Module 2: Multimodal Medical RAG System**
                - Retrieves relevant medical information using vector databases
                - Implements hybrid search (dense + keyword + medical reranking)
                - Returns ranked, cited evidence with confidence scores
                
                **Module 3: Multi-Agent Medical Decision System**
                - Specialized agents for different aspects of medical reasoning:
                  * Clinical Question Analyzer (PICO framework)
                  * Guideline Advisor (evidence-based recommendations)
                  * Diagnostic Reasoner (differential diagnosis)
                  * Safety & Risk Manager (contraindications, interactions)
                  * Patient Communication Assistant (plain language explanations)
                  * And more...
                - Orchestrated by a Supervisor agent using CrewAI/LangGraph
                
                **Module 4: Production MCP Agent + Real-World Integration**
                - Gradio UI for clinician interaction
                - FastAPI backend for async processing
                - MCP server for standardized tool access
                - Knowledge updater for continuous learning
                
                ### 🔬 Key Features
                - **Evidence-Grounded**: All recommendations tied to retrieved medical evidence
                - **Safety-First**: Explicit contraindications and risk assessments
                - **Transparent Reasoning**: Visible chains of medical logic
                - **Context-Aware**: Optimized for Nigerian/West African healthcare settings
                - **Continuously Learning**: Regular updates from latest medical literature
                
                ### ⚠️ Important Disclaimer
                VogueVital is designed as a **clinical decision support tool**, not a replacement for professional medical judgment. 
                All AI-generated medical information should be reviewed and validated by qualified healthcare providers.
                The system assists with information gathering and preliminary analysis but does not make autonomous medical decisions.
                
                ### 📞 Contact & Support
                For technical issues or questions about the system, please refer to the project documentation.
                """)
    
    return demo

# Launch function
def launch_medical_chatbot(share: bool = False):
    """
    Launch the medical chatbot interface
    
    Args:
        share: Whether to create a public link (for sharing)
    """
    demo = create_gradio_interface()
    demo.launch(
        share=share,
        server_name="0.0.0.0" if share else None,
        server_port=7860,
        show_error=True
    )

if __name__ == "__main__":
    # For direct execution
    launch_medical_chatbot(share=False)