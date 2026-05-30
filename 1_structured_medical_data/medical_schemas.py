# Medical Data Schemas

from pydantic import BaseModel, Field, validator
from typing import List, Optional, Dict, Any
from enum import Enum

# ============ GUIDELINE SCHEMAS ============

class EvidenceLevel(str, Enum):
    LEVEL_A = "Level A"  # Multiple RCTs, meta-analyses
    LEVEL_B = "Level B"  # Single RCT
    LEVEL_C = "Level C"  # Observational studies
    LEVEL_X = "Level X"  # Insufficient evidence

class RecommendationGrade(str, Enum):
    CLASS_I = "Class I"      # Should be performed
    CLASS_IIA = "Class IIA"  # Recommended
    CLASS_IIB = "Class IIB"  # May be considered
    CLASS_IIC = "Class IIC"  # Not recommended
    CLASS_III = "Class III"  # Not recommended

class PICOElements(BaseModel):
    population: str = Field(..., description="Target population")
    intervention: str = Field(..., description="Clinical intervention or test")
    comparison: Optional[str] = Field(None, description="Alternative intervention or test")
    outcome: str = Field(..., description="Measured result")
    
class Guideline(BaseModel):
    """
    Clinical practice guideline.

    Attributes:
        title: The title of the guideline document.
        condition_name: The medical condition the guideline is about (e.g., "Hypertension", "Diabetes").
        evidence_level: The evidence level supporting the guideline (Level A, B, C, or X).
        recommendation_grade: The strength of the recommendation (Class I, IIa, IIb, IIc, or III).
        pico_elements: The Population, Intervention, Comparison, Outcome elements extracted from the guideline.
        introduction: An optional introduction or background to the guideline.
        clinical_features: List of clinical features associated with the condition.
        investigations: List of recommended investigations or tests.
        treatment_plan: A dictionary containing keys for goals, non_drug, drug, adverse_reactions, and supportive_measures.
        differential_diagnoses: List of alternative conditions to consider.
        complications: List of potential complications of the condition.
        prevention: List of preventive measures.
        contraindications: List of situations where the treatment should not be used.
        safety_alerts: List of important safety considerations.
        source: The organization or source that published the guideline.
        source_url: URL to the original guideline source.
        other_investigations: Additional investigations mentioned in the guideline (if any).
        definitive_treatment: The definitive treatment mentioned in the guideline (if any).
        prognosis: Information about the prognosis of the condition (if any).
    """

    title: str
    condition_name: Optional[str] = None
    evidence_level: EvidenceLevel
    recommendation_grade: RecommendationGrade
    pico_elements: PICOElements
    introduction: Optional[str] = None
    clinical_features: List[str] = Field(default=[])
    investigations: List[str] = Field(default=[])
    treatment_plan: Dict[str, Any] = Field(default={})
    differential_diagnoses: List[str] = Field(default=[])
    complications: List[str] = Field(default=[])
    prevention: List[str] = Field(default=[])
    contraindications: List[str] = Field(default=[])
    safety_alerts: List[str] = Field(default=[])
    source: Optional[str] = None
    source_url: Optional[str] = None
    other_investigations: Optional[str] = None
    definitive_treatment: Optional[str] = None
    prognosis: Optional[str] = None

# ============ RESEARCH ARTICLE SCHEMAS ============

class ResearchStudy(BaseModel):
    title: str
    indexed_date: str
    study_design: str  # RCT, Cohort, Case-Control, etc.
    sample_size: int
    primary_outcome: str
    key_findings: List[str]
    clinical_applicability: bool

# ============ PATIENT DATA SCHEMAS ============

class ClinicalFinding(BaseModel):
    finding: str
    date_observed: Optional[str] = None

class LabValue(BaseModel):
    test_name: str
    value: float
    reference_range: str
    date_tested: str
    interpretation: str

class PatientCase(BaseModel):
    patient_id: str  # De-identified
    indexed_date: str
    chief_complaint: str
    history_of_present_illness: str
    physical_exam: Dict[str, str]
    lab_results: List[LabValue]
    imaging_findings: List[Dict[str, str]]
    diagnosis: Optional[str] = None

# ============ IMAGING METADATA SCHEMAS ============

class ImagingFinding(BaseModel):
    study_id: str
    modality: str  # CT, MRI, X-ray, etc.
    finding_description: str
    differential_considerations: List[str] = Field(default=[])
    date_acquired: str

class ImagingStudy(BaseModel):
    patient_id: str  # De-identified
    study_id: str
    modality: str
    protocol: str
    date_acquired: str
    findings: List[ImagingFinding]

# Example usage
# guideline = Guideline(
#     title="2023 ACC/AHA Chest Pain Guidelines",
#     condition_name="Chest Pain",
#     evidence_level=EvidenceLevel.LEVEL_A,
#     recommendation_grade=RecommendationGrade.CLASS_I,
#     pico_elements=PICOElements(
#         population="Adults with chest pain",
#         intervention="Stress testing",
#         comparison="No stress testing",
#         outcome="Reduced mortality"
#     ),
#     introduction="Guidelines for the evaluation and diagnosis of chest pain.",
#     clinical_features=["Substernal chest pain", "Diaphoresis", "Nausea"],
#     investigations=["ECG", "Troponin levels", "Chest X-ray"],
#     treatment_plan={
#         "goals": ["Relieve pain", "Prevent myocardial infarction"],
#         "non_drug": ["Oxygen", "Aspirin", "Nitroglycerin"],
#         "drug": ["Morphine", "Beta-blockers"],
#         "adverse_reactions": ["Hypotension", "Bradycardia"],
#         "supportive_measures": ["Continuous cardiac monitoring"]
#     },
#     differential_diagnoses=["Musculoskeletal pain", "Gastroesophageal reflux"],
#     complications=["Myocardial infarction", "Arrhythmias"],
#     prevention=["Risk factor modification"],
#     contraindications=["Severe hypotension", "Known allergy to aspirin"],
#     safety_alerts=["Monitor for signs of bleeding"],
#     source="American College of Cardiology",
#     source_url="https://www.acc.org/latest-in-cardiology/guidelines",
#     other_investigations=None,
#     definitive_treatment=None,
#     prognosis=None
# )
#
# research = ResearchStudy(
#     title="2024 Meta-Analysis of Serial Troponin Strategies",
#     indexed_date="2024-03-15",
#     study_design="Meta-analysis",
#     sample_size=1200,
#     primary_outcome="Time to diagnosis",
#     key_findings=["Negative troponin at 3 hours rules out ACS in 95% of cases"],
#     clinical_applicability=True
# )
#
# patient = PatientCase(
#     patient_id="CASE-001",
#     indexed_date="2026-05-20",
#     chief_complaint="Substernal chest pain",
#     history_of_present_illness="3 weeks of substernal pain, no radiation",
#     physical_exam="Normal vital signs, no murmurs",
#     lab_results=[LabValue(
#         test_name="Troponin I",
#         value=0.1,
#         reference_range="0-0.04 ng/mL",
#         date_tested="2026-05-15",
#         interpretation="Normal"
#     )],
#     imaging_findings=[{
#         "modality": "ECG",
#         "finding": "Normal sinus rhythm"
#     }]
# )
#
# imaging_study = ImagingStudy(
#     patient_id="CASE-001",
#     study_id="IMG-2026-05-20",
#     modality="ECG",
#     protocol="12-lead",
#     date_acquired="2026-05-20",
#     findings=[ImagingFinding(
#         study_id="IMG-2026-05-20",
#         modality="ECG",
#         finding_description="Normal sinus rhythm",
#         differential_considerations=["No ischemia detected"]
#     )]
# )
