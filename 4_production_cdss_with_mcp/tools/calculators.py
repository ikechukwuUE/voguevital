"""
Clinical Risk Calculators for VogueVital MCP Server.
Implements validated, evidence-based clinical risk stratification scores.
"""
from typing import Dict, Any


def calculate_chads2vasc(
    age: int,
    sex: str,
    chf: bool = False,
    hypertension: bool = False,
    diabetes: bool = False,
    stroke: bool = False,
    vascular_disease: bool = False,
) -> Dict[str, Any]:
    """
    Calculate the CHA2DS2-VASc score for stroke risk stratification in patients with atrial fibrillation.

    Args:
        age: Patient age in years.
        sex: Patient biological sex ('M', 'Male', 'F', or 'Female').
        chf: History of Congestive Heart Failure / LV dysfunction (1 point).
        hypertension: History of Hypertension (1 point).
        diabetes: History of Diabetes Mellitus (1 point).
        stroke: Prior Stroke, TIA, or Thromboembolism (2 points).
        vascular_disease: Prior MI, Peripheral Artery Disease, or Aortic Plaque (1 point).

    Returns:
        Dict containing total score, stroke risk level, annual stroke rate estimation, and clinical recommendation.
    """
    score = 0
    components = {}

    # Age criteria
    if age >= 75:
        score += 2
        components["age_ge_75"] = True
        components["age_65_74"] = False
    elif age >= 65:
        score += 1
        components["age_ge_75"] = False
        components["age_65_74"] = True
    else:
        components["age_ge_75"] = False
        components["age_65_74"] = False

    # Sex category (Female = 1)
    is_female = sex.strip().upper() in ["F", "FEMALE"]
    if is_female:
        score += 1
    components["female_sex"] = is_female

    # Clinical factors
    if chf:
        score += 1
    components["congestive_heart_failure"] = bool(chf)

    if hypertension:
        score += 1
    components["hypertension"] = bool(hypertension)

    if diabetes:
        score += 1
    components["diabetes_mellitus"] = bool(diabetes)

    if stroke:
        score += 2
    components["prior_stroke_or_tia"] = bool(stroke)

    if vascular_disease:
        score += 1
    components["vascular_disease"] = bool(vascular_disease)

    # Risk level & recommendations according to ESC / AHA guidelines
    # (Note: In males, score 0 is low risk; in females, score 1 is low risk due to sex alone)
    effective_score = score - (1 if is_female else 0)

    if effective_score == 0:
        risk_level = "Low Risk"
        recommendation = "No antithrombotic therapy recommended."
        annual_risk = "< 1.0% per year"
    elif effective_score == 1:
        risk_level = "Intermediate / Low-Moderate Risk"
        recommendation = "Oral anticoagulation (DOAC preferred over Warfarin) should be considered based on clinical judgment and bleeding risk."
        annual_risk = "~ 1.3% - 2.2% per year"
    else:
        risk_level = "High Risk"
        recommendation = "Oral anticoagulation (DOAC preferred over Warfarin) is recommended unless strictly contraindicated."
        annual_risk = f"~ {min(15.0, 2.2 + (score - 2) * 1.5):.1f}% per year"

    return {
        "calculator": "CHA2DS2-VASc",
        "score": score,
        "effective_non_sex_score": effective_score,
        "risk_level": risk_level,
        "estimated_annual_stroke_risk": annual_risk,
        "clinical_recommendation": recommendation,
        "components": components,
    }


def calculate_hearts_score(
    history: int,
    ekg: int,
    age: int,
    risk_factors: int,
    troponin: int,
) -> Dict[str, Any]:
    """
    Calculate HEART score for chest pain risk stratification in emergency/acute settings.

    Args:
        history: History of present illness (0 = slightly suspicious, 1 = moderately suspicious, 2 = highly suspicious).
        ekg: Electrocardiogram (0 = normal, 1 = non-specific repolarization disturbance, 2 = significant ST deviation).
        age: Patient age score (0 = <45 years, 1 = 45-64 years, 2 = >=65 years).
        risk_factors: Cardiac risk factors (0 = no known risk factors, 1 = 1-2 risk factors, 2 = >=3 risk factors or history of atherosclerotic disease).
        troponin: Initial Troponin level (0 = <= normal limit, 1 = 1-2x normal limit, 2 = >2x normal limit).

    Returns:
        Dict containing total HEART score, risk category, 6-week MACE probability, and management pathway.
    """
    # Clamp inputs to valid 0-2 range
    h = max(0, min(2, int(history)))
    e = max(0, min(2, int(ekg)))
    a = max(0, min(2, int(age)))
    r = max(0, min(2, int(risk_factors)))
    t = max(0, min(2, int(troponin)))

    total = h + e + a + r + t

    if total <= 3:
        risk_level = "Low Risk"
        mace_rate = "0.9% - 1.7% (6-week risk of Major Adverse Cardiac Events)"
        recommendation = "Candidate for early discharge and outpatient stress/imaging testing or clinical follow-up."
    elif total <= 6:
        risk_level = "Moderate Risk"
        mace_rate = "12.0% - 16.6% (6-week risk of Major Adverse Cardiac Events)"
        recommendation = "Admit to observation unit or telemetry. Serial troponins, continuous ECG monitoring, and non-invasive ischemia testing recommended."
    else:
        risk_level = "High Risk"
        mace_rate = "50.0% - 65.0% (6-week risk of Major Adverse Cardiac Events)"
        recommendation = "High risk for acute coronary syndrome. Immediate cardiology consultation, early invasive strategy (cardiac catheterization), and aggressive medical therapy indicated."

    return {
        "calculator": "HEART Score",
        "score": total,
        "risk_level": risk_level,
        "mace_probability_6_week": mace_rate,
        "clinical_recommendation": recommendation,
        "score_breakdown": {
            "history": h,
            "ekg": e,
            "age": a,
            "risk_factors": r,
            "troponin": t,
        },
    }


def calculate_wells_pe(
    clinical_signs_dvt: bool = False,
    pe_most_likely: bool = False,
    heart_rate: int = 80,
    immobilization_or_surgery: bool = False,
    prior_dvt_or_pe: bool = False,
    hemoptysis: bool = False,
    active_malignancy: bool = False,
) -> Dict[str, Any]:
    """
    Calculate Wells' Criteria for suspected Pulmonary Embolism (PE) risk stratification.

    Args:
        clinical_signs_dvt: Signs/symptoms of DVT (leg swelling, tenderness) (+3.0 points).
        pe_most_likely: An alternative diagnosis is less likely than PE (+3.0 points).
        heart_rate: Heart rate in beats per minute (>100 bpm: +1.5 points).
        immobilization_or_surgery: Immobilization >=3 days or surgery in past 4 weeks (+1.5 points).
        prior_dvt_or_pe: Previous objectively diagnosed DVT or PE (+1.5 points).
        hemoptysis: Coughing up blood (+1.0 point).
        active_malignancy: Malignancy with treatment within 6 months or palliative (+1.0 point).

    Returns:
        Dict containing score, probability tiers (two-tier and three-tier model), and recommended diagnostic strategy.
    """
    score = 0.0
    components = {}

    if clinical_signs_dvt:
        score += 3.0
    components["clinical_signs_dvt"] = bool(clinical_signs_dvt)

    if pe_most_likely:
        score += 3.0
    components["pe_most_likely_diagnosis"] = bool(pe_most_likely)

    tachycardia = heart_rate > 100
    if tachycardia:
        score += 1.5
    components["tachycardia_gt_100"] = tachycardia

    if immobilization_or_surgery:
        score += 1.5
    components["immobilization_or_recent_surgery"] = bool(immobilization_or_surgery)

    if prior_dvt_or_pe:
        score += 1.5
    components["prior_dvt_or_pe"] = bool(prior_dvt_or_pe)

    if hemoptysis:
        score += 1.0
    components["hemoptysis"] = bool(hemoptysis)

    if active_malignancy:
        score += 1.0
    components["active_malignancy"] = bool(active_malignancy)

    # Two-tier model (PE Unlikely vs Likely)
    pe_likely = score > 4.0
    two_tier_status = "PE Likely" if pe_likely else "PE Unlikely"

    # Three-tier model
    if score < 2.0:
        three_tier_risk = "Low Risk (incidence ~1.3% - 3.4%)"
        recommendation = "PE unlikely. Apply PERC rule or obtain high-sensitivity D-dimer. If negative, safely rule out PE without imaging."
    elif score <= 6.0:
        three_tier_risk = "Moderate Risk (incidence ~16.2% - 27.8%)"
        recommendation = "Consider high-sensitivity D-dimer testing or proceed directly to CT Pulmonary Angiography (CTPA) if high clinical suspicion."
    else:
        three_tier_risk = "High Risk (incidence ~37.5% - 78.4%)"
        recommendation = "PE highly likely. Proceed directly to CT Pulmonary Angiography (CTPA) or V/Q scan. D-dimer is not recommended as it cannot rule out PE in high-risk patients. Initiate empiric anticoagulation if not contraindicated."

    return {
        "calculator": "Wells Criteria for PE",
        "score": score,
        "two_tier_category": two_tier_status,
        "three_tier_category": three_tier_risk,
        "pe_likely_threshold_met": pe_likely,
        "clinical_recommendation": recommendation,
        "components": components,
    }
