"""
Medical Tools for VogueVital Multi-Agent System
Provides tools that agents can use for RAG retrieval, calculations, risk scores, and APIs
"""
import sys
from typing import List, Dict, Any
import logging
from pathlib import Path

from crewai.tools import tool

base_path = Path(__file__).resolve().parent

# Add the 2_multimodal_medical_rag directory to path to import RAG components
sys.path.append(str(Path(base_path.parent / "2_multimodal_medical_rag")))

from rag_pipeline import MedicalRAGPipeline

logger = logging.getLogger(__name__)

class MedicalTools:
    """Collection of tools available to medical agents"""
    
    def __init__(self, rag):
        """
        Initialize medical tools
        
        Args:
            llm_manager: Instance of LLM manager for language model access
        """
        self.rag = rag or MedicalRAGPipeline()
    
        logger.info("MedicalTools initialized")
    
    def get_tool_instances(self) -> List[Any]:
        """Return CrewAI-compatible tool instances for this medical toolset."""

        @tool("Retrieve relevant clinical practice guidelines from the medical RAG pipeline")
        def retrieve_guidelines_tool(query: str, top_k: int = 5, where: dict | None = None) -> List[Dict[str, Any]]:
            """Retrieve relevant clinical practice guidelines from the medical RAG pipeline."""
            return self.retrieve_guidelines(query, top_k, where)

        @tool("Retrieve relevant medical research literature")
        def retrieve_research_tool(query: str, top_k: int = 5, where: dict | None = None) -> List[Dict[str, Any]]:
            """Retrieve relevant medical research literature from the medical knowledge base."""
            return self.retrieve_research(query, top_k, where)

        @tool("Calculate CHA2DS2-VASc stroke risk score for atrial fibrillation")
        def calculate_chads2vasc_tool(age: int, sex: str, chf: bool, hypertension: bool,
                                     diabetes: bool, stroke: bool, vascular_disease: bool) -> Dict[str, Any]:
            """Calculate the CHA2DS2-VASc stroke risk score for a patient with atrial fibrillation."""
            return self.calculate_chads2vasc(age, sex, chf, hypertension, diabetes, stroke, vascular_disease)

        @tool("Calculate HEART score for chest pain risk stratification")
        def calculate_hearts_tool(history: int, ekg: int, age: int, risk_factors: int, troponin: int) -> Dict[str, Any]:
            """Calculate the HEART score for chest pain risk stratification."""
            return self.calculate_hearts_score(history, ekg, age, risk_factors, troponin)

        @tool("Calculate Wells criteria for pulmonary embolism")
        def calculate_wells_pe_tool(clinical_signs: bool, pe_likely: bool, heart_rate: int,
                                    immobilization: bool, prior_dvt_pe: bool, hemoptysis: bool,
                                    malignancy: bool) -> Dict[str, Any]:
            """Calculate the Wells criteria score for suspected pulmonary embolism."""
            return self.calculate_wells_pe(clinical_signs, pe_likely, heart_rate, immobilization, prior_dvt_pe, hemoptysis, malignancy)

        @tool("Check for potential drug interactions between medications")
        def get_drug_interactions_tool(medications: List[str]) -> List[Dict[str, Any]]:
            """Check for potential drug interactions between a list of medications."""
            return self.get_drug_interactions(medications)

        @tool("Check contraindications for a medication in a specific condition")
        def get_contraindications_tool(condition: str, medication: str) -> Dict[str, Any]:
            """Check contraindications for a medication in a specified clinical condition."""
            return self.get_contraindications(condition, medication)

        @tool("Search recent medical news and developments")
        def search_medical_news_tool(query: str, days_back: int = 30) -> List[Dict[str, Any]]:
            """Search recent medical news and developments for a topic."""
            return self.search_medical_news(query, days_back)

        @tool("Explain a medical term in plain language")
        def explain_medical_term_tool(term: str) -> Dict[str, Any]:
            """Explain a medical term in plain language for patient education."""
            return self.explain_medical_term(term)

        return [
            retrieve_guidelines_tool,
            retrieve_research_tool,
            calculate_chads2vasc_tool,
            calculate_hearts_tool,
            calculate_wells_pe_tool,
            get_drug_interactions_tool,
            get_contraindications_tool,
            search_medical_news_tool,
            explain_medical_term_tool,
        ]

    def retrieve_guidelines(self, query: str, top_k: int = 5, where: dict | None = None) -> List[Dict[str, Any]]:
        """
        Retrieve relevant clinical practice guideline
        A tool wrap for our rag guidelines retrieval function.
        
        Args:
            query: Search query for guidelines
            top_k: Number of results to return
            where: Filter for guidelines
            
        Returns:
            List of guideline documents with metadata
        """
        
        try:
            # this would interface with our rag system;
            ids, docs, metas, sims = self.rag.retrieve_guidelines(query, top_k, where)
            results = []
            for i in range(len(ids)):
                results.append({
                    "id": ids[i],
                    "document": docs[i],
                    "metadata": metas[i],
                    "similarity": sims[i]
                })
            logger.info(f"Retrieved {len(results)} guidelines for query: {query[:50]}...")
            return results
        except Exception as e:
            logger.error(f"Error retrieving guidelines: {str(e)}")
            return []
    
    def retrieve_research(self, query: str, top_k: int = 5, where: dict | None = None) -> List[Dict[str, Any]]:
        """
        Retrieve relevant medical research literature
        
        Args:
            query: Search query for research
            top_k: Number of results to return
            where: Limiting our research retrieval to only PUBMED articles from the database

            
        Returns:
            List of research documents with metadata
        """
        
        try:
            # this would interface with our rag system and search existing literature
            ids, docs, metas, sims = self.rag.retrieve_guidelines(query, top_k, where)
            results = []
            for i in range(len(ids)):
                results.append({
                    "id": ids[i],
                    "document": docs[i],
                    "metadata": metas[i],
                    "similarity": sims[i]
                })
            logger.info(f"Retrieved {len(results)} research articles for query: {query[:50]}...")
            return results
        except Exception as e:
            logger.error(f"Error retrieving research: {str(e)}")
            return []
    
    def calculate_chads2vasc(self, age: int, sex: str, chf: bool, hypertension: bool, 
                           diabetes: bool, stroke: bool, vascular_disease: bool) -> Dict[str, Any]:
        """
        Calculate CHA2DS2-VASc score for stroke risk in atrial fibrillation
        
        Args:
            age: Patient age in years
            sex: Patient sex ('M' or 'F')
            chf: Congestive heart failure
            hypertension: Hypertension
            diabetes: Diabetes mellitus
            stroke: Prior stroke/TIA/thromboembolism
            vascular_disease: Vascular disease (prior MI, PAD, aortic plaque)
            
        Returns:
            Dictionary with score and risk interpretation
        """
        score = 0
        
        # Age >= 75: 2 points
        if age >= 75:
            score += 2
        # Age 65-74: 1 point
        elif age >= 65:
            score += 1
            
        # Sex female: 1 point
        if sex.upper() == 'F':
            score += 1
            
        # CHF: 1 point
        if chf:
            score += 1
            
        # Hypertension: 1 point
        if hypertension:
            score += 1
            
        # Diabetes: 1 point
        if diabetes:
            score += 1
            
        # Stroke/TIA/thromboembolism: 2 points
        if stroke:
            score += 2
            
        # Vascular disease: 1 point
        if vascular_disease:
            score += 1
        
        # Risk interpretation
        if score == 0:
            risk = "Low"
            recommendation = "No antithrombotic therapy"
        elif score == 1:
            risk = "Low-Moderate"
            recommendation = "Consider oral anticoagulant"
        else:
            risk = "Moderate-High"
            recommendation = "Oral anticoagulant recommended"
        
        result = {
            "score": score,
            "risk_level": risk,
            "recommendation": recommendation,
            "components": {
                "age_75_plus": age >= 75,
                "age_65_74": 65 <= age < 75,
                "female_sex": sex.upper() == 'F',
                "chf": chf,
                "hypertension": hypertension,
                "diabetes": diabetes,
                "stroke_history": stroke,
                "vascular_disease": vascular_disease
            }
        }
        
        logger.info(f"CHA2DS2-VASc calculated: {score} ({risk})")
        return result
    
    def calculate_hearts_score(self, history: int, ekg: int, age: int, risk_factors: int, 
                             troponin: int) -> Dict[str, Any]:
        """
        Calculate HEART score for chest pain risk stratification
        
        Args:
            history: History score (0-2)
            ekg: ECG score (0-2)
            age: Age score (0-2)
            risk_factors: Risk factors score (0-2)
            troponin: Troponin score (0-2)
            
        Returns:
            Dictionary with score and risk interpretation
        """
        score = history + ekg + age + risk_factors + troponin
        
        # Risk stratification
        if score <= 3:
            risk_level = "Low"
            perc_mi = "0.9-1.7%"
            recommendation = "Early discharge possible"
        elif score <= 6:
            risk_level = "Moderate"
            perc_mi = "12-16.5%"
            recommendation = "Observation and further testing"
        else:
            risk_level = "High"
            perc_mi = "50-65%"
            recommendation = "Invasive strategy recommended"
        
        result = {
            "score": score,
            "risk_level": risk_level,
            "estimated_mi_probability": perc_mi,
            "recommendation": recommendation,
            "components": {
                "history": history,
                "ekg": ekg,
                "age": age,
                "risk_factors": risk_factors,
                "troponin": troponin
            }
        }
        
        logger.info(f"HEART score calculated: {score} ({risk_level})")
        return result
    
    def calculate_wells_pe(self, clinical_signs: bool, pe_likely: bool, heart_rate: int,
                          immobilization: bool, prior_dvt_pe: bool, hemoptysis: bool,
                          malignancy: bool) -> Dict[str, Any]:
        """
        Calculate Wells' criteria for pulmonary embolism
        
        Args:
            clinical_signs: Clinical signs of DVT
            pe_likely: PE is #1 diagnosis
            heart_rate: Heart rate > 100 bpm
            immobilization: Immobilization or surgery in past 4 weeks
            prior_dvt_pe: History of DVT or PE
            hemoptysis: Hemoptysis
            malignancy: Active malignancy
            
        Returns:
            Dictionary with score and probability interpretation
        """
        score = 0
        
        if clinical_signs:
            score += 3
        if pe_likely:
            score += 3
        if heart_rate > 100:
            score += 1.5
        if immobilization:
            score += 1.5
        if prior_dvt_pe:
            score += 1.5
        if hemoptysis:
            score += 1
        if malignancy:
            score += 1
        
        # Probability interpretation
        if score < 2.0:
            probability = "Low"
            pe_likely = False
        elif score < 6.0:
            probability = "Moderate"
            pe_likely = "Possible"
        else:
            probability = "High"
            pe_likely = True
        
        result = {
            "score": score,
            "probability_level": probability,
            "pe_likely": pe_likely,
            "recommendation": "Consider PE rule-out criteria or imaging based on probability",
            "components": {
                "clinical_signs_dvt": clinical_signs,
                "pe_likely_diagnosis": pe_likely,
                "tachycardia": heart_rate > 100,
                "immobilization": immobilization,
                "prior_dvt_pe": prior_dvt_pe,
                "hemoptysis": hemoptysis,
                "malignancy": malignancy
            }
        }
        
        logger.info(f"Wells' PE score calculated: {score} ({probability})")
        return result
    
    def get_drug_interactions(self, medications: List[str]) -> List[Dict[str, Any]]:
        """
        Check for potential drug interactions
        
        Args:
            medications: List of medication names
            
        Returns:
            List of potential interactions with severity
        """
        # Placeholder implementation - would interface with drug interaction database
        logger.info(f"Checking drug interactions for: {medications}")
        
        # Simulate some common interactions for demonstration
        interactions = []
        
        # Example interaction checks
        med_set = set([med.lower() for med in medications])
        
        if 'warfarin' in med_set and 'aspirin' in med_set:
            interactions.append({
                "drugs": ["warfarin", "aspirin"],
                "interaction": "Increased bleeding risk",
                "severity": "Major",
                "recommendation": "Monitor INR closely, consider alternative"
            })
        
        if 'lisinopril' in med_set and 'spironolactone' in med_set:
            interactions.append({
                "drugs": ["lisinopril", "spironolactone"],
                "interaction": "Increased risk of hyperkalemia",
                "severity": "Moderate",
                "recommendation": "Monitor potassium levels"
            })
        
        return interactions
    
    def get_contraindications(self, condition: str, medication: str) -> Dict[str, Any]:
        """
        Check contraindications for a medication in a specific condition
        
        Args:
            condition: Medical condition
            medication: Medication name
            
        Returns:
            Dictionary with contraindication information
        """
        logger.info(f"Checking contraindications for {medication} in {condition}")
        
        # Placeholder implementation
        contraindications = {
            "condition": condition,
            "medication": medication,
            "has_contraindication": False,
            "details": "",
            "recommendation": "Proceed with standard precautions"
        }
        
        # Example contraindications
        condition_lower = condition.lower()
        med_lower = medication.lower()
        
        if 'pregnancy' in condition_lower and med_lower in ['ace inhibitor', 'arb', 'statin']:
            contraindications.update({
                "has_contraindication": True,
                "details": "Medication contraindicated in pregnancy",
                "recommendation": "Discontinue and switch to pregnancy-safe alternative"
            })
        
        if 'renal failure' in condition_lower and med_lower in ['nsaid', 'ace inhibitor']:
            contraindications.update({
                "has_contraindication": True,
                "details": "Medication may worsen renal function",
                "recommendation": "Avoid or use with extreme caution, monitor renal function"
            })
        
        return contraindications
    
    def search_medical_news(self, query: str, days_back: int = 30) -> List[Dict[str, Any]]:
        """
        Search for recent medical news and updates
        
        Args:
            query: Search query for medical news
            days_back: Number of days to look back
            
        Returns:
            List of medical news articles
        """
        logger.info(f"Searching medical news for: {query} (last {days_back} days)")
        
        # Placeholder implementation - would interface with medical news APIs
        # For now, returning structured placeholder
        news_articles = [
            {
                "title": f"Latest developments in {query}",
                "source": "Medical News Today",
                "date": "2026-06-01",
                "summary": f"Recent advances and updates related to {query}",
                "url": "https://example.com/medical-news",
                "relevance_score": 0.85
            }
        ]
        
        return news_articles
    
    def explain_medical_term(self, term: str) -> Dict[str, Any]:
        """
        Provide plain language explanation of medical terms
        
        Args:
            term: Medical term to explain
            
        Returns:
            Dictionary with explanation in plain language
        """
        logger.info(f"Explaining medical term: {term}")
        
        # Placeholder implementation - would interface with medical glossary
        explanations = {
            "myocardial infarction": "Heart attack - when blood flow to part of the heart is blocked",
            "hypertension": "High blood pressure - when the force of blood against artery walls is too high",
            "diabetes mellitus": "Condition where blood sugar levels are too high",
            "atrial fibrillation": "Irregular and often rapid heart rhythm",
            "chronic obstructive pulmonary disease": "Lung disease that makes it hard to breathe",
            "pulmonary embolism": "Blood clot in the lungs",
            "deep vein thrombosis": "Blood clot in a deep vein, usually in the leg",
            "stroke": "When blood supply to part of the brain is interrupted",
            "cholesterol": "Waxy substance in blood that can build up in arteries",
            "inflammation": "Body's response to injury or infection"
        }
        
        term_lower = term.lower().strip()
        explanation = explanations.get(term_lower, 
                                    f"Medical term: {term}. Please consult a healthcare provider for detailed explanation.")
        
        return {
            "term": term,
            "plain_language_explanation": explanation,
            "definition_source": "VogueVital Medical Glossary",
            "note": "For educational purposes only. Consult healthcare provider for medical advice."
        }

# Tool instances for easy access
def create_medical_tools(rag):
    """
    Create medical tools instance
    
    Args:
        rag: RAG pipeline for medical information retrieval
        
    Returns:
        MedicalTools: Configured tools instance
    """
    return MedicalTools(rag=rag)

# Individual tool functions for direct use (if needed)
def retrieve_guidelines_tool(query: str, top_k: int, where: dict | None = None) -> List[Dict[str, Any]]:
    """
    Retrieve clinical guidelines using the RAG pipeline.
    
    Args:
        query: Search query string
        top_k: Number of results to return
        where: Optional filter conditions for metadata filtering
        
    Returns:
        List of guideline dictionaries with relevance scores
    """
    tools = MedicalTools(rag=None)
    return tools.retrieve_guidelines(query, top_k, where)

def retrieve_research_tool(query: str, top_k: int, where: dict | None = None) -> List[Dict[str, Any]]:
    tools = MedicalTools(rag=None)
    return tools.retrieve_research(query, top_k, where)

def calculate_chads2vasc_tool(age: int, sex: str, chf: bool, hypertension: bool, 
                            diabetes: bool, stroke: bool, vascular_disease: bool) -> Dict[str, Any]:
    tools = MedicalTools()
    return tools.calculate_chads2vasc(age, sex, chf, hypertension, diabetes, stroke, vascular_disease)

def calculate_hearts_tool(history: int, ekg: int, age: int, risk_factors: int, troponin: int) -> Dict[str, Any]:
    tools = MedicalTools()
    return tools.calculate_hearts_score(history, ekg, age, risk_factors, troponin)

def explain_term_tool(term: str) -> Dict[str, Any]:
    tools = MedicalTools()
    return tools.explain_medical_term(term)