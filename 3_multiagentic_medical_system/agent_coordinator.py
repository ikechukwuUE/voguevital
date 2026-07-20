"""
Agent Coordinator for VogueVital Multi-Agent Medical System
Orchestrates specialized medical agents using CrewAI framework
"""

from crewai import Task, Crew, Process
from typing import List, Dict, Any, Optional
import logging
import os

logger = logging.getLogger(__name__)

class MedicalAgentCoordinator:
    """Coordinates medical agents for clinical reasoning tasks"""
    
    def __init__(self, agents: Dict[str, Any] = None, llm=None):
        """
        Initialize the agent coordinator
        
        Args:
            agents: Dictionary of agent instances keyed by role
            llm: Language model instance for hierarchical process manager
        """
        self.agents = agents or {}
        self.llm = llm
        logger.info("MedicalAgentCoordinator initialized")
    
        
    def create_clinical_question_task(self, query: str, context: str = "") -> Task:
        """
        Create a task for the Clinical Question Analyzer
        
        Args:
            query: User's medical query
            context: Additional context (patient history, etc.)
            
        Returns:
            Task: Configured CrewAI task
        """
        description = f"""
        Analyze the following medical query to extract key clinical information:
        
        Query: {query}
        Context: {context}
        
        Your analysis should include:
        1. Key clinical symptoms and signs mentioned, investigations done
        2. Patient demographics (age, gender if available)
        3. Relevant medical history mentioned
        4. Urgent/emergency red flags to identify
        5. Missing information needed for safe decision-making
        6. Suggested routing to specialist agents in ONE PHRASE ONLY AND NOTHING ELSE but highly specific including the supraspecialty e.g interventional cardiologist, interventional radiologist, neuropediatrician, renal internal physician, general surgeon, neurosurgeon, nuclear medicine physician.
        
        Return your analysis in a structured format that can be used by other agents.
        """
        
        expected_output = """Structured analysis containing:
        - Extracted clinical features (symptoms, signs, demographics)
        - Identified red flags or urgent concerns
        - List of missing information needed
        - Recommended specialist agents for consultation
        - Confidence level in the analysis"""
        
        return Task(
            description=description,
            expected_output=expected_output,
            agent=self.agents.get('clinical_question_analyzer')
        )

    def create_rag_retrieval_task(self, clinical_analysis: str, query: str = "") -> Task:
        """
        Create a task for the RAG retrieval
        
        Args:
            clinical_analysis: Output from Clinical Question Analyzer
            query: Original user query
            
        Returns:
            Task: Configured CrewAI task
        """
        description = f"""
        Based on the clinical analysis, and user query retrieve relevant ranked guidelines:
        
        Clinical Analysis: {clinical_analysis}
        Original Query: {query}
        
        Your task is to just one:
        Identify and retrieve totally, relevant clinical guidelines for the presented condition and/or user query using our RAG pipeline.
        
        Focus on guidelines from local Nigerian context ( NSTG) then major medical societies ( AHA/ACC, WHO, NICE, etc.)
        """
        
        expected_output = """Structured clinical guidelines object in JSON ONLY and nothing else"""
        
        return Task(
            description=description,
            expected_output=expected_output,
            agent=self.agents.get('rag_retriever')
        )
    
    def create_guideline_advisor_task(self, rag_retrieval_result: str, clinical_analysis: str, query: str = "") -> Task:
        """
        Create a task for the Guideline Advisor
        
        Args:
            rag_retrieval_result: Output from the RAG retriever
            clinical_analysis: Output from Clinical Question Analyzer
            query: Original user query
            
        Returns:
            Task: Configured CrewAI task
        """
        description = f"""
        Based on the clinical analysis, retrieved guidelies, synthesize personalized guideline recommendations:
        
        Clinical Analysis: {clinical_analysis}
        Original Query: {query}
        RAG retrieval results: {rag_retrieval_result}
        
        Your task is to:
        1. Extract key recommendations from these guidelines
        2. Match patient characteristics to guideline criteria
        3. Highlight any contraindications or special population considerations
        4. Provide evidence-based diagnostic/treatment pathways
        
        Focus on guidelines from local Nigerian context ( NSTG) then major medical societies ( AHA/ACC, WHO, NICE, etc.)
        """
        
        expected_output = """Structured guideline recommendations including:
        - List of relevant clinical guidelines identified
        - Key recommendations matching the clinical scenario
        - Patient-guideline matching assessment
        - Contraindications and special considerations noted
        - Evidence strength and quality assessment"""
        
        return Task(
            description=description,
            expected_output=expected_output,
            agent=self.agents.get('guideline_advisor')
        )

    def create_specialist_task(self, clinical_analysis: str, rag_retrieval_result: str = "", guideline_input: str = "", query: str = "") -> Task:
        """
        Create a task for a Specialist Agent
        
        Args:
            clinical_analysis: Output from Clinical Question Analyzer
            rag_retrieval_result: Output from RAG retriver
            guideline_input: Output from Guideline Advisor
            query: Original user query
        
        Returns:
            Task: Configured CrewAI task
        """
        description = f"""
        Give highly-specialised recommendations and insights based on clinical analysis, guideline input and user query
    
        Clinical Analysis: {clinical_analysis}
        RAG retrieval result: {rag_retrieval_result}
        Guideline Input: {guideline_input}
        Original Query: {query}

        IMPORTANT: The Clinical Analysis above includes a recommended specialist routing (point 6).
        You MUST adopt the role of that recommended specialist for this task. For example, if the
        analysis recommends "interventional cardiologist", you respond as a board-certified
        interventional cardiologist. If it recommends "neurosurgeon", you respond as a
        board-certified neurosurgeon. Apply the clinical expertise of that specific specialty.

        Your task is to:
        1. Inform specialised personalised care tailored to clinical analysis from the patient, guidelines and user's query.
        2. Provide evidence-based recommendations that are evidence-based, aligned with current medical standards.
        """

        expected_output = """
        High-quality specialist recommendation containing:
        1. Specialist qualifications
        2. Specialist recommendation and insights to improve personalised patient care bordering around what additional history and physical examination could be done; what further investigations could be done as well.
        """

        return Task(
            description=description,
            expected_output=expected_output,
            agent=self.agents.get('specialist')
        )
    
    def create_research_synthesizer_task(self, clinical_analysis: str, rag_retrieval_result: str = "", guideline_input: str = "", specialist_insights: str = "", query: str = "") -> Task:
        """
        Create a task for the Research Synthesizer
        
        Args:
            clinical_analysis: Output from Clinical Question Analyzer
            rag_retrieval_result: Output from the RAG retriever
            guideline_input: Output from Guideline Advisor
            specialist_insights: Specialist insights
            query: Original user query
            
        Returns:
            Task: Configured CrewAI task
        """
        description = f"""
        Perform literature search and synthesis to answer complex aspects of the clinical question:
        
        Clinical Analysis: {clinical_analysis}
        RAG Retrieved Results: {rag_retrieval_result}
        Guideline Input: {guideline_input}
        Specialist Insights: {specialist_insights}
        Original Query: {query}
        
        Your task is to:
        1. Identify key clinical questions requiring literature evidence
        2. Search for relevant recent studies and systematic reviews
        3. Synthesize findings from multiple sources
        4. Compare treatment options using NNT/NNH where applicable
        5. Identify evidence gaps and areas of uncertainty
        6. Assess quality and relevance of available evidence
        7. Prefer studies published within the last 5-10 years unless landmark trials
        8. Cite every claim with PMID, DOI, or guideline reference
        9. Distinguish statistically significant from clinically meaningful results.
        10. Report absolute risk reduction (ARR), relative risk (RR), hazard ratio (HR), and confidence intervals when available.
        11. Flag contradictory evidence and explain possible reasons.
        12. Separate evidence from expert opinion . 
        13. Explicitly mention when evidence is insufficient.
        
        Prioritize high-quality evidence (RCTs, meta-analyses, systematic reviews)
        """
        
        expected_output = """Structured research synthesis including:
        - Key clinical questions addressed through literature
        - Summary of relevant study findings
        - Comparison of treatment options with effect measures
        - Evidence quality assessment (GRADE or similar)
        - Identified evidence gaps and uncertainty areas
        - Clinical applicability of findings
        - Structured references to support"""
        
        return Task(
            description=description,
            expected_output=expected_output,
            agent=self.agents.get('research_synthesizer')
        )
    
    def create_diagnostic_reasoner_task(self, clinical_analysis: str, rag_retrieval_result: str= "", guideline_input: str = "", specialist_insights: str = "", query: str = "") -> Task:
        """
        Create a task for the Diagnostic Reasoner
        
        Args:
            clinical_analysis: Output from Clinical Question Analyzer
            RAG retrieved result: Output from the RAG retriever
            guideline_input: Output from Guideline Advisor
            specialist_insights: Specialist insights
            query: Original user query
            
        Returns:
            Task: Configured CrewAI task
        """
        description = f"""
        Generate differential diagnosis and recommend diagnostic workup:
        
        Clinical Analysis: {clinical_analysis}
        RAG retrieved results: {rag_retrieval_result}
        Guideline Input: {guideline_input}
        Specialist Insights: {specialist_insights}
        Original Query: {query}
        
        Your task is to:
        1. Generate structured differential diagnosis ranked by probability
        2. Apply Bayesian reasoning using clinical probabilities
        3. Recommend next diagnostic steps (imaging, labs, specialist referral)
        4. Integrate any available multimodal data considerations
        5. Estimate post-test probabilities for leading diagnoses
        6. Suggest diagnostic thresholds and decision points
        
        Consider epidemiology, clinical presentation patterns, and test characteristics.
        """
        
        expected_output = """Structured diagnostic reasoning including:
        - Ranked differential diagnosis with probability estimates
        - Bayesian reasoning explanation
        - Recommended diagnostic workup with rationale
        - Integration of multimodal data considerations
        - Diagnostic thresholds and decision points
        - Follow-up recommendations based on test results"""
        
        return Task(
            description=description,
            expected_output=expected_output,
            agent=self.agents.get('diagnostic_reasoner')
        )
    
    def create_safety_risk_manager_task(self, clinical_analysis: str, rag_retrieval_result: str= "", guideline_input: str = "", specialist_insights: str = "", query: str = "") -> Task:
        """
        Create a task for the Safety & Risk Manager
        
        Args:
            clinical_analysis: Output from Clinical Question Analyzer
            RAG retrieved result: Output from the RAG retriever
            guideline_input: Output from Guideline Advisor
            specialist_insights: Specialist insights
            query: Original user query
            
        Returns:
            Task: Configured CrewAI task
        """
        description = f"""
        Identify safety risks, contraindications, and special considerations:
        
        Clinical Analysis: {clinical_analysis}
        RAG retrieved results: {rag_retrieval_result}
        Guideline Input: {guideline_input}
        Specialist Insights: {specialist_insights}
        Original Query: {query}
        
        Your task is to:
        1. Identify medication contraindications and interactions
        2. Flag vulnerable populations (pregnancy, renal/hepatic impairment, elderly, etc.)
        3. Warn of rare but serious adverse effects from recommended interventions
        4. Recommend monitoring parameters and frequency
        5. Suggest follow-up timing and urgency
        6. Identify any safety concerns with recommended diagnostic steps
        
        Focus on patient safety and risk mitigation strategies.
        """
        
        expected_output = """Structured safety assessment including:
        - Medication contraindications and drug interactions
        - Vulnerable population considerations
        - Serious adverse effects to monitor
        - Recommended monitoring parameters and schedule
        - Follow-up recommendations with urgency levels
        - Safety considerations for diagnostic procedures
        - Risk mitigation strategies"""
        
        return Task(
            description=description,
            expected_output=expected_output,
            agent=self.agents.get('safety_risk_manager')
        )
    
    def create_patient_communication_task(self, clinical_analysis: str, rag_retrieval_result: str = "", guideline_input: str = "", specialist_insights: str = "", research_input: str = "", diagnostic_input: str = "",
                                        safety_input: str = "", query: str = "") -> Task:
        """
        Create a task for the Patient Communication Assistant
        
        Args:
            clinical_analysis: Output from Clinical Question Analyzer
            rag_retrieval_result: Output from the RAG retriever
            guideline_input: Output from Guideline Advisor
            research_input: Output from Research Synthesizer
            diagnostic_input: Output from Diagnostic Reasoner
            safety_input: Output from Safety & Risk Manager
            query: Original user query
            
        Returns:
            Task: Configured CrewAI task
        """
        description = f"""
        Translate medical recommendations into patient-friendly language:
        
        Clinical Analysis: {clinical_analysis}
        RAG Retrieved Results: {rag_retrieval_result}
        Guideline Input: {guideline_input}
        Specialist Insights: {specialist_insights}
        Research Input: {research_input}
        Diagnostic Input: {diagnostic_input}
        Safety Input: {safety_input}
        Original Query: {query}
        
        Your task is to:
        1. Create a clear, understandable summary of findings and recommendations
        2. Generate shared decision-making resources
        3. Explain complex medical concepts in simple terms
        4. Create visual aid descriptions if helpful
        5. Address patient concerns and questions
        6. Provide actionable next steps for the patient
        
        Use plain language appropriate for the patient's education level.
        Avoid medical jargon or explain it when necessary.
        """
        
        expected_output = """Patient-friendly communication including:
        - Clear summary of clinical findings and recommendations
        - Shared decision-making discussion points
        - Explanations of medical concepts in plain language
        - Visual aid suggestions for complex ideas
        - Addressed patient concerns and questions
        - Actionable next steps for patient
        - Resources for further information"""
        
        return Task(
            description=description,
            expected_output=expected_output,
            agent=self.agents.get('patient_communication_assistant')
        )
    
    def create_supervisor_task(self, query: str, context: str = "") -> Task:
        """
        Create a task for the Supervisor agent (orchestrator)
        
        Args:
            query: User's medical query
            context: Additional context
            
        Returns:
            Task: Configured CrewAI task
        """
        description = f"""
        Orchestrate the medical reasoning process and synthesize final recommendations:
        
        Query: {query}
        Context: {context}
        
        Your responsibilities include:
        1. Reviewing inputs from all specialist agents
        2. Identifying areas of agreement and disagreement
        3. Synthesizing a coherent, evidence-based recommendation
        4. Ensuring all aspects of patient care are addressed
        5. Balancing benefits, risks, and patient preferences
        6. Providing clear next steps with rationale
        7. Communicating uncertainty when appropriate
        
        Create a final response that integrates all specialist input into actionable clinical guidance.
        """
        
        expected_output = """#### **1. Summary of Key Clinical Findings**
[Provide a 2-4 sentence summary of the patient's presentation and key clinical findings]

#### **2. Evidence-Based Recommendations & Rationale**
[Provide the complete, full text of evidence-based recommendations and rationale, preserving all bullet points, numbering, and exact wording]

#### **3. Follow-Up & Monitoring**
[Provide monitoring and follow-up recommendations exactly as written]

#### **4. Patient Communication Considerations**
[Provide the complete, full text of patient communication considerations, preserving all wording, bullet points, and formatting]

#### **5. Limitations & Uncertainties**
[Provide limitations and uncertainties exactly as written]

#### **6. Confidence Level**
[State the confidence level: High, Moderate, or Low, with a brief basis]

#### **7. Final Recommendation**
[Provide the complete, full text of the final recommendation, preserving all wording and bullet points]"""
        
        return Task(
            description=description,
            expected_output=expected_output,
            agent=self.agents.get('supervisor')
        )
    
    def run_medical_reasoning_workflow(self, query: str, context: str = "") -> Dict[str, Any]:
        """
        Execute the complete medical reasoning workflow using CrewAI hierarchical process
        for real parallel execution where dependencies allow.

        Args:
            query: User's medical query
            context: Additional context (patient history, etc.)

        Returns:
            Dict: Results from all agent tasks
        """
        logger.info(f"Starting medical reasoning workflow for query: {query[:100]}...")

        try:
            tasks = []
            all_agents = []

            # Phase 1: Clinical Question Analysis (always first, no dependencies)
            clinical_agent = self.agents.get('clinical_question_analyzer')
            if not clinical_agent:
                return {"error": "Clinical Question Analyzer not available"}
            clinical_task = self.create_clinical_question_task(query, context)
            tasks.append(clinical_task)
            all_agents.append(clinical_agent)

            # Phase 2: RAG Retrieval (depends on clinical analysis)
            rag_agent = self.agents.get('rag_retriever')
            if rag_agent:
                rag_task = self.create_rag_retrieval_task("{clinical_analysis}", query)
                rag_task.context = [clinical_task]
                tasks.append(rag_task)
                all_agents.append(rag_agent)

            # Phase 3: Guideline Advisor (depends on RAG + clinical analysis)
            guideline_agent = self.agents.get('guideline_advisor')
            if guideline_agent:
                guideline_task = self.create_guideline_advisor_task("{rag_retrieval_result}", "{clinical_analysis}", query)
                guideline_task.context = [t for t in [clinical_task, rag_task] if t]
                tasks.append(guideline_task)
                all_agents.append(guideline_agent)

            # Phase 4: Specialist (depends on clinical + RAG + guideline)
            specialist_agent = self.agents.get('specialist')
            if specialist_agent:
                specialist_task = self.create_specialist_task("{clinical_analysis}", "{rag_retrieval_result}", "{guideline_input}", query)
                specialist_task.context = [t for t in [clinical_task, rag_task, guideline_task] if t]
                tasks.append(specialist_task)
                all_agents.append(specialist_agent)

            # Phase 5: Parallel — Research, Diagnostic, Safety (all depend on same upstream tasks)
            # Using Process.sequential with async_execution=True for true parallel execution
            research_agent = self.agents.get('research_synthesizer')
            diagnostic_agent = self.agents.get('diagnostic_reasoner')
            safety_agent = self.agents.get('safety_risk_manager')

            upstream_for_parallel = [t for t in [clinical_task, rag_task, guideline_task, specialist_task] if t]

            research_task = None
            diagnostic_task = None
            safety_task = None

            if research_agent:
                research_task = self.create_research_synthesizer_task("{clinical_analysis}", "{rag_retrieval_result}", "{guideline_input}", "{specialist_insights}", query)
                research_task.context = upstream_for_parallel
                research_task.async_execution = True
                tasks.append(research_task)
                all_agents.append(research_agent)

            if diagnostic_agent:
                diagnostic_task = self.create_diagnostic_reasoner_task("{clinical_analysis}", "{rag_retrieval_result}", "{guideline_input}", "{specialist_insights}", query)
                diagnostic_task.context = upstream_for_parallel
                diagnostic_task.async_execution = True
                tasks.append(diagnostic_task)
                all_agents.append(diagnostic_agent)

            if safety_agent:
                safety_task = self.create_safety_risk_manager_task("{clinical_analysis}", "{rag_retrieval_result}", "{guideline_input}", "{specialist_insights}", query)
                safety_task.context = upstream_for_parallel
                safety_task.async_execution = True
                tasks.append(safety_task)
                all_agents.append(safety_agent)

            # Phase 6: Patient Communication + Supervisor (depend on all upstream)
            comm_agent = self.agents.get('patient_communication_assistant')
            supervisor_agent = self.agents.get('supervisor')

            all_parallel_outputs = [t for t in [research_task, diagnostic_task, safety_task] if t]

            if comm_agent:
                comm_task = self.create_patient_communication_task(
                    "{clinical_analysis}", "{rag_retrieval_result}", "{guideline_input}",
                    "{specialist_insights}", "{research_input}", "{diagnostic_input}", "{safety_input}", query
                )
                comm_task.context = upstream_for_parallel + all_parallel_outputs
                tasks.append(comm_task)
                all_agents.append(comm_agent)

            if supervisor_agent:
                supervisor_task = self.create_supervisor_task(query, context)
                supervisor_task.context = [t for t in [clinical_task, rag_task, guideline_task, specialist_task] + all_parallel_outputs + [comm_task] if t]
                tasks.append(supervisor_task)
                all_agents.append(supervisor_agent)

            if not tasks:
                return {"error": "No tasks could be created"}

            # Use Process.sequential with async_execution=True on independent tasks
            # for true parallel execution. CrewAI's sequential process runs async tasks
            # concurrently when they share the same dependency context.
            crew = Crew(
                agents=all_agents,
                tasks=tasks,
                verbose=True,
                process=Process.sequential
            )

            result = crew.kickoff()
            logger.info("Medical reasoning workflow completed successfully")

            return {
                "query": query,
                "context": context,
                "final_output": str(result),
                "workflow_status": "completed",
                "workflow_approach": "sequential_async_parallel"
            }

        except Exception as e:
            logger.error(f"Medical reasoning workflow failed: {e}", exc_info=True)
            return {"error": str(e), "workflow_status": "failed"}

    def run_medical_qa_workflow(self, query: str, context: str = "") -> Dict[str, Any]:
        """
        Medical Q&A workflow: rag_retriever → guideline_advisor (sequential),
        both parallel with research_synthesizer.

        Args:
            query: User's medical question
            context: Additional context

        Returns:
            Dict: Results from all agent tasks
        """
        logger.info(f"Starting medical Q&A workflow for query: {query[:100]}...")

        try:
            tasks = []
            all_agents = []

            rag_agent = self.agents.get('rag_retriever')
            guideline_agent = self.agents.get('guideline_advisor')
            research_agent = self.agents.get('research_synthesizer')

            if not rag_agent:
                return {"error": "RAG Retriever not available"}

            # QA workflow: clinical_analysis is the user's query itself (no separate analyzer step)
            rag_task = self.create_rag_retrieval_task(query, query)
            tasks.append(rag_task)
            all_agents.append(rag_agent)

            if guideline_agent:
                guideline_task = self.create_guideline_advisor_task("{rag_retrieval_result}", query, query)
                guideline_task.context = [rag_task]
                tasks.append(guideline_task)
                all_agents.append(guideline_agent)

            if research_agent:
                research_task = self.create_research_synthesizer_task(query, "{rag_retrieval_result}", "{guideline_input}", "", query)
                research_task.context = [rag_task]
                research_task.async_execution = True
                tasks.append(research_task)
                all_agents.append(research_agent)

            if not tasks:
                return {"error": "No tasks could be created"}

            crew = Crew(
                agents=all_agents,
                tasks=tasks,
                verbose=True,
                process=Process.sequential
            )

            result = crew.kickoff()
            logger.info("Medical Q&A workflow completed successfully")

            return {
                "query": query,
                "context": context,
                "final_output": str(result),
                "workflow_status": "completed",
                "workflow_approach": "qa_sequential_async"
            }

        except Exception as e:
            logger.error(f"Medical Q&A workflow failed: {e}", exc_info=True)
            return {"error": str(e), "workflow_status": "failed"}

    def run_medical_research_workflow(self, query: str, context: str = "") -> Dict[str, Any]:
        """
        Medical Research workflow: rag_retriever (PUBMED preference) parallel with research_synthesizer.

        Args:
            query: User's research query
            context: Additional context

        Returns:
            Dict: Results from all agent tasks
        """
        logger.info(f"Starting medical research workflow for query: {query[:100]}...")

        try:
            tasks = []
            all_agents = []

            rag_agent = self.agents.get('rag_retriever')
            research_agent = self.agents.get('research_synthesizer')

            if not rag_agent and not research_agent:
                return {"error": "No research agents available"}

            if rag_agent:
                rag_task = self.create_rag_retrieval_task(query, query)
                tasks.append(rag_task)
                all_agents.append(rag_agent)

            if research_agent:
                # Research workflow: clinical_analysis is the user's query itself
                research_task = self.create_research_synthesizer_task(query, "{rag_retrieval_result}", "", "", query)
                research_task.context = [t for t in [rag_task] if t]
                research_task.async_execution = True
                tasks.append(research_task)
                all_agents.append(research_agent)

            if not tasks:
                return {"error": "No tasks could be created"}

            crew = Crew(
                agents=all_agents,
                tasks=tasks,
                verbose=True,
                process=Process.sequential
            )

            result = crew.kickoff()
            logger.info("Medical research workflow completed successfully")

            return {
                "query": query,
                "context": context,
                "final_output": str(result),
                "workflow_status": "completed",
                "workflow_approach": "research_sequential_async"
            }

        except Exception as e:
            logger.error(f"Medical research workflow failed: {e}", exc_info=True)
            return {"error": str(e), "workflow_status": "failed"}

    def run_medical_news_workflow(self, query: str, context: str = "") -> Dict[str, Any]:
        """
        Medical News workflow: medical_news agent only.

        Args:
            query: User's news query
            context: Additional context

        Returns:
            Dict: Results from the news agent
        """
        logger.info(f"Starting medical news workflow for query: {query[:100]}...")

        try:
            news_agent = self.agents.get('medical_news_reporter')
            if not news_agent:
                return {"error": "Medical News Reporter not available"}

            task = Task(
                description=f"""
                Report on the latest medical news and developments related to this query:

                Query: {query}
                Context: {context}

                Provide a concise, informative medical news update covering:
                1. Recent relevant developments and breakthroughs
                2. Clinical significance and implications
                3. Context on why this matters for healthcare practice
                4. Any relevant public health or policy angles

                Keep it factual, neutral, and suitable for a clinical decision support context.
                """,
                expected_output="""Structured medical news report including:
                - Topic headline
                - Recent developments with context
                - Clinical significance
                - Implications for practice
                - Sources and limitations noted""",
                agent=news_agent
            )

            crew = Crew(
                agents=[news_agent],
                tasks=[task],
                verbose=True,
                process=Process.sequential
            )

            result = crew.kickoff()
            logger.info("Medical news workflow completed successfully")

            return {
                "query": query,
                "context": context,
                "final_output": str(result),
                "workflow_status": "completed",
                "workflow_approach": "news_single_agent"
            }

        except Exception as e:
            logger.error(f"Medical news workflow failed: {e}", exc_info=True)
            return {"error": str(e), "workflow_status": "failed"}

# Convenience function for creating coordinator with standard agents
def create_medical_coordinator(llm=None, tools=None):
    """
    Create a medical agent coordinator with standard set of agents
    
    Args:
        llm: Language model instance
        tools: List of tools available to agents
        
    Returns:
        MedicalAgentCoordinator: Configured coordinator instance
    """
    from medical_agents import MedicalAgents
    
    # Create agent factory
    agent_factory = MedicalAgents(llm=llm, tools=tools)
    
    # Create all standard agents
    agents = {
        'clinical_question_analyzer': agent_factory.clinical_question_analyzer(),
        'rag_retriever': agent_factory.rag_retriever(),
        'guideline_advisor': agent_factory.guideline_advisor(),
        'specialist': agent_factory.specialist("General Physician"),
        'research_synthesizer': agent_factory.research_synthesizer(),
        'diagnostic_reasoner': agent_factory.diagnostic_reasoner(),
        'safety_risk_manager': agent_factory.safety_risk_manager(),
        'patient_communication_assistant': agent_factory.patient_communication_assistant(),
        'medical_news_reporter': agent_factory.medical_news_reporter(),
        'supervisor': agent_factory.supervisor()
    }
    
    # Create and return coordinator
    return MedicalAgentCoordinator(agents=agents, llm=llm)
