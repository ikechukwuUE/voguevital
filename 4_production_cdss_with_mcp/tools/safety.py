"""
Patient Safety and Medication Checking Tools for VogueVital MCP Server.
Covers clinically significant drug-drug interactions, contraindications in special populations,
and pharmacovigilance guardrails.
"""
from typing import List, Dict, Any


# Standard reference table of major clinical drug-drug interactions
_INTERACTION_RULES = [
    {
        "pair": {"warfarin", "aspirin"},
        "severity": "Major",
        "interaction": "Markedly increased bleeding risk through additive antithrombotic mechanisms.",
        "management": "Avoid combination unless clearly indicated (e.g. recent ACS/stent); monitor INR frequently and consider gastric protection (PPI).",
    },
    {
        "pair": {"warfarin", "nsaid"},
        "severity": "Major",
        "interaction": "High risk of severe gastrointestinal bleeding, ulceration, and platelet inhibition.",
        "management": "Contraindicated in routine care. Use paracetamol/acetaminophen or topical agents as alternatives.",
    },
    {
        "pair": {"lisinopril", "spironolactone"},
        "severity": "Moderate to Severe",
        "interaction": "Significant risk of life-threatening hyperkalemia, especially in renal impairment.",
        "management": "Close monitoring of serum potassium and creatinine within 1-2 weeks of initiation and dose changes.",
    },
    {
        "pair": {"ace inhibitor", "arb"},
        "severity": "Major",
        "interaction": "Dual RAAS blockade increases risks of hypotension, hyperkalemia, and acute renal failure without clinical benefit.",
        "management": "Combination is generally not recommended.",
    },
    {
        "pair": {"methotrexate", "nsaid"},
        "severity": "Major",
        "interaction": "NSAIDs decrease renal clearance of methotrexate, potentially causing lethal bone marrow suppression and renal failure.",
        "management": "Avoid NSAIDs during high-dose methotrexate; monitor blood counts carefully in low-dose regimens.",
    },
    {
        "pair": {"sildenafil", "nitroglycerin"},
        "severity": "Severe / Life-Threatening",
        "interaction": "Synergistic vasodilation producing severe, refractory, potentially fatal hypotension.",
        "management": "Strictly contraindicated. Do not administer nitrates within 24 hours of sildenafil (48 hours of tadalafil).",
    },
    {
        "pair": {"ssri", "maoi"},
        "severity": "Severe / Life-Threatening",
        "interaction": "Precipitates Serotonin Syndrome (hyperthermia, autonomic instability, neuromuscular rigidity, coma).",
        "management": "Contraindicated. Maintain a minimum 2-week washout period (5 weeks for fluoxetine).",
    },
    {
        "pair": {"clarithromycin", "simvastatin"},
        "severity": "Major",
        "interaction": "Potent CYP3A4 inhibition elevates statin concentrations, markedly increasing rhabdomyolysis risk.",
        "management": "Suspend simvastatin during clarithromycin therapy or switch to pravastatin/rosuvastatin.",
    },
    {
        "pair": {"ciprofloxacin", "theophylline"},
        "severity": "Major",
        "interaction": "Ciprofloxacin inhibits CYP1A2, elevating theophylline levels and causing neuro/cardiotoxicity.",
        "management": "Avoid or reduce theophylline dose by 50% with therapeutic drug monitoring.",
    },
    {
        "pair": {"amiodarone", "digoxin"},
        "severity": "Major",
        "interaction": "Amiodarone increases serum digoxin concentration by ~70-100% via P-glycoprotein inhibition.",
        "management": "Reduce digoxin maintenance dose by 50% and monitor ECG/levels.",
    },
]

# Standard reference table of clinical contraindications
_CONTRAINDICATION_RULES = [
    {
        "condition_terms": ["pregnancy", "pregnant", "gestation"],
        "drug_terms": ["ace inhibitor", "arb", "lisinopril", "enalapril", "losartan", "valsartan", "statin", "atorvastatin", "warfarin", "methotrexate", "tetracycline", "doxycycline", "isotretinoin"],
        "has_contraindication": True,
        "severity": "Contraindicated (Teratogenic / Fetal Toxicity)",
        "details": "High risk of fetal malformation, renal dysgenesis, skeletal deformities, or fetal demise.",
        "recommendation": "Discontinue immediately. Switch to pregnancy-safe alternatives (e.g. Methyldopa, Labetalol, or Nifedipine for hypertension; Low Molecular Weight Heparin for anticoagulation).",
    },
    {
        "condition_terms": ["renal failure", "ckd", "kidney failure", "acute kidney injury", "aki", "creatinine elevation"],
        "drug_terms": ["nsaid", "ibuprofen", "diclofenac", "naproxen", "metformin", "gentamicin"],
        "has_contraindication": True,
        "severity": "Contraindicated / High Risk",
        "details": "NSAIDs induce renal vasoconstriction and worsen renal hypoperfusion. Metformin risks lactic acidosis when eGFR < 30 mL/min.",
        "recommendation": "Avoid NSAIDs. Adjust metformin dose or discontinue if eGFR < 30. Use acetaminophen/paracetamol or renal-adjusted opioids for analgesia.",
    },
    {
        "condition_terms": ["asthma", "bronchospasm", "copd with reactive airway"],
        "drug_terms": ["beta-blocker", "propranolol", "timolol", "atenolol", "aspirin", "nsaid"],
        "has_contraindication": True,
        "severity": "Contraindicated / Precaution",
        "details": "Non-selective beta-blockers may precipitate severe, refractory bronchospasm. Aspirin may trigger aspirin-exacerbated respiratory disease (AERD).",
        "recommendation": "Use cardioselective beta-1 blockers (e.g., bisoprolol, metoprolol) only if compelling cardiac indication; monitor spirometry and peak flow.",
    },
    {
        "condition_terms": ["peptic ulcer", "gi bleed", "gastritis"],
        "drug_terms": ["nsaid", "aspirin", "ibuprofen", "diclofenac", "corticosteroid", "prednisolone"],
        "has_contraindication": True,
        "severity": "Contraindicated",
        "details": "Inhibits protective gastric prostaglandins and exacerbates mucosal injury and active hemorrhage.",
        "recommendation": "Avoid non-selective NSAIDs. Co-prescribe PPI if antiplatelet therapy is mandatory for cardiovascular preservation.",
    },
    {
        "condition_terms": ["liver failure", "hepatic impairment", "cirrhosis"],
        "drug_terms": ["paracetamol", "acetaminophen", "methotrexate", "statins", "valproate"],
        "has_contraindication": True,
        "severity": "Contraindicated / Dose Reduction",
        "details": "Risk of drug-induced hepatotoxicity and impaired hepatic metabolism causing drug accumulation.",
        "recommendation": "Avoid hepatotoxic agents. Limit acetaminophen to < 2g/day in stable chronic liver disease; avoid entirely in acute hepatic decompensation.",
    },
]


def check_drug_interactions(medications: List[str]) -> Dict[str, Any]:
    """
    Screen a list of medications for clinically significant drug-drug interactions.

    Args:
        medications: List of generic or trade medication names (e.g. ['warfarin', 'aspirin', 'lisinopril']).

    Returns:
        Dict containing interaction list, detected severity, clinical descriptions, and management guidance.
    """
    clean_meds = [m.strip().lower() for m in medications if m and m.strip()]
    detected = []

    for rule in _INTERACTION_RULES:
        pair = list(rule["pair"])
        first, second = pair[0], pair[1]

        # Check if both drugs or drug classes appear in the patient's medication list
        first_match = any(first in med or med in first for med in clean_meds)
        second_match = any(second in med or med in second for med in clean_meds)

        if first_match and second_match:
            detected.append({
                "drugs": [first, second],
                "severity": rule["severity"],
                "interaction": rule["interaction"],
                "management": rule["management"],
            })

    return {
        "status": "success",
        "checked_medications": clean_meds,
        "interactions_count": len(detected),
        "has_major_interactions": any(d["severity"] in ["Major", "Severe / Life-Threatening"] for d in detected),
        "interactions": detected,
    }


def check_contraindications(condition: str, medication: str) -> Dict[str, Any]:
    """
    Check if a specific medication is contraindicated in a given clinical condition or patient population.

    Args:
        condition: Clinical condition or physiological state (e.g., 'Pregnancy', 'Renal Failure', 'Severe Asthma').
        medication: Medication to check (e.g., 'Lisinopril', 'Ibuprofen', 'Propranolol').

    Returns:
        Dict with contraindication status, severity tier, underlying mechanism, and safer alternatives.
    """
    c_lower = condition.strip().lower()
    m_lower = medication.strip().lower()

    for rule in _CONTRAINDICATION_RULES:
        cond_matches = any(term in c_lower for term in rule["condition_terms"])
        drug_matches = any(term in m_lower for term in rule["drug_terms"])

        if cond_matches and drug_matches:
            return {
                "condition": condition,
                "medication": medication,
                "has_contraindication": True,
                "severity": rule["severity"],
                "mechanism_details": rule["details"],
                "clinical_recommendation": rule["recommendation"],
            }

    # Default if no specific contraindication found in safety database
    return {
        "condition": condition,
        "medication": medication,
        "has_contraindication": False,
        "severity": "None Identified in Core Database",
        "mechanism_details": "No direct high-risk contraindication found in standard reference rules.",
        "clinical_recommendation": "Proceed with standard patient-specific precautions, baseline lab monitoring, and renal/hepatic dosing evaluation.",
    }
