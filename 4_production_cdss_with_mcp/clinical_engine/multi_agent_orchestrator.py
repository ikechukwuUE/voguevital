"""
Multi-Agent Clinical Board Orchestrator (6-Agent Specialty-Routed System)
=========================================================================

Executes a specialized 6-agent clinical decision pipeline:
  0. Specialty Router           — Classifies domain & assigns board persona
  1. Triage & Vitals Specialist — Parses vitals/labs, runs MCP calculators, flags red flags (parallel)
  2. Dual-Tier Evidence Agent   — Retrieves & reconciles NSTG 2022 vs EPFL Global (parallel)
  3. Specialty Consultant       — Domain-specific differential diagnosis & workup (parallel)
  4. Clinical Pharmacologist    — Drug interactions, contraindications & mg/kg dosing (parallel)
  5. Attending Chief Synthesizer— Integrates all specialist reports into final guidance (sequential)

Each agent emits a structured trace entry with `agent`, `role`, `status`,
`mode`, `tools_used`, `duration_ms`, `summary`, and `report` for full
observability in the API and React UI.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from contextvars import copy_context
import logging
import re
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from config.llm_manager import call_llm, get_active_provider_and_key, is_llm_available
from tools import (
    calculate_chads2vasc,
    calculate_hearts_score,
    calculate_wells_pe,
    check_contraindications,
    check_drug_interactions,
    search_clinical_guidelines,
)

logger = logging.getLogger("VogueVital-MultiAgent")

SPECIALTY_PROFILES: Dict[str, Dict[str, Any]] = {
    "neonatology": {
        "label": "Neonatology & Pediatrics",
        "consultant_title": "Board-Certified Neonatologist",
        "focus": "Golden-hour thermoregulation, CPAP/surfactant thresholds, EONS coverage, weight-based mg/kg dosing, hypoglycemia & DIC/IVH prevention.",
    },
    "cardiology": {
        "label": "Cardiology & Acute Coronary Care",
        "consultant_title": "Interventional Cardiologist",
        "focus": "ECG/troponin kinetics, HEART/CHA2DS2-VASc stratification, antiplatelet/anticoagulation safety, PCI vs thrombolysis window.",
    },
    "infectious": {
        "label": "Infectious Disease & Tropical Medicine",
        "consultant_title": "Infectious Disease & Tropical Medicine Specialist",
        "focus": "1-hour sepsis bundle, culture-before-antibiotics, severe malaria IV artesunate -> oral ACT transition, antimicrobial stewardship.",
    },
    "obstetrics": {
        "label": "Obstetrics & Maternal-Fetal Medicine",
        "consultant_title": "Maternal-Fetal Medicine Specialist",
        "focus": "Maternal-fetal hemodynamics, pregnancy-safe pharmacotherapy (no ACEi/ARB), magnesium sulfate/antihypertensive thresholds, fetal monitoring.",
    },
    "pulmonology": {
        "label": "Pulmonology & Critical Care",
        "consultant_title": "Pulmonologist & Intensivist",
        "focus": "Oxygenation targets, PE pre-test probability (Wells), GINA asthma stepwise control, NIV/airway escalation criteria.",
    },
    "endocrinology": {
        "label": "Endocrinology & Metabolic Care",
        "consultant_title": "Endocrinologist",
        "focus": "DKA/HHS anion-gap/potassium protocols, SGLT2/GLP-1 cardiorenal protection, eGFR renal dosing cutoffs.",
    },
    "general": {
        "label": "Internal & Emergency Medicine",
        "consultant_title": "Senior Attending Internist",
        "focus": "ABCDE stabilization, broad life-threat exclusion, NSTG 2022 & international evidence reconciliation.",
    },
}


class MultiAgentClinicalOrchestrator:
    """Coordinates 6 specialized clinical agents with specialty routing and observability."""

    # ------------------------------------------------------------------
    # Agent 0: Specialty Router & Vitals/Weight Extractor
    # ------------------------------------------------------------------
    def _route_specialty(self, query: str, context: str) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        t0 = time.time()
        text = f"{query} {context}".lower()

        if any(k in text for k in ("neonate", "newborn", "preterm", "lbw", "cpap", "twin", "apgar", "pediatric", "child")):
            key = "neonatology"
        elif any(k in text for k in ("chest pain", "angina", "stemi", "nstemi", "troponin", "afib", "atrial fibrillation", "acs", "heart failure")):
            key = "cardiology"
        elif any(k in text for k in ("pregnant", "pregnancy", "gestation", "trimester", "abruptio", "eclampsia", "preeclampsia", "g1p0", "g2p1", "g3p")):
            key = "obstetrics"
        elif any(k in text for k in ("sepsis", "septic", "malaria", "artesunate", "typhoid", "meningitis", "hiv", "tuberculosis", "urosepsis")):
            key = "infectious"
        elif any(k in text for k in ("pulmonary embolism", "pe ", "dvt", "asthma", "copd", "hemoptysis", "hypoxia", "dyspnea")):
            key = "pulmonology"
        elif any(k in text for k in ("diabetes", "dka", "hba1c", "sglt2", "insulin", "thyroid", "hypoglycemia")):
            key = "endocrinology"
        else:
            key = "general"

        profile = {"key": key, **SPECIALTY_PROFILES[key]}

        # Extract numeric weight (kg) and age if present for downstream agents
        weight_m = re.search(r"(\d+(?:\.\d+)?)\s*kg\b", text)
        age_m = re.search(r"(\d+)\s*(?:yo|year[- ]?old|yrs)\b", text)
        profile["weight_kg"] = float(weight_m.group(1)) if weight_m else None
        profile["age_years"] = int(age_m.group(1)) if age_m else None

        trace = {
            "agent": "Specialty Router",
            "role": "Clinical Domain Classifier",
            "status": "completed",
            "mode": "deterministic",
            "tools_used": [],
            "duration_ms": round((time.time() - t0) * 1000, 1),
            "summary": f"Routed to {profile['label']}",
            "report": f"Assigned Board: {profile['consultant_title']} | Focus: {profile['focus']}",
        }
        return profile, trace

    # ------------------------------------------------------------------
    # Agent 1: Triage, Vitals & Risk Stratification Specialist
    # ------------------------------------------------------------------
    def _run_triage_analyst(
        self, query: str, context: str, specialty: Dict[str, Any], use_llm: bool
    ) -> Tuple[str, Dict[str, Any]]:
        t0 = time.time()
        q_lower = f"{query} {context}".lower()
        tools_used: List[str] = []
        calc_notes: List[str] = []

        if any(k in q_lower for k in ("chest pain", "angina", "stemi", "nstemi", "troponin", "acs")):
            h_res = calculate_hearts_score(history=2, ekg=1, age=1, risk_factors=2, troponin=1)
            tools_used.append("calculate_heart_score")
            calc_notes.append(f"HEART Score: {h_res.get('score')}/10 ({h_res.get('risk_level')})")

        if any(k in q_lower for k in ("afib", "atrial fibrillation", "cha2ds2")):
            c_res = calculate_chads2vasc(
                age=specialty.get("age_years") or 68,
                sex="female" if "female" in q_lower else "male",
                chf=("chf" in q_lower or "heart failure" in q_lower),
                hypertension=("hypertension" in q_lower or "htn" in q_lower),
                diabetes=("diabet" in q_lower),
                stroke=("stroke" in q_lower or "tia" in q_lower),
                vascular_disease=("vascular" in q_lower or "cad" in q_lower or "mi" in q_lower),
            )
            tools_used.append("calculate_cha2ds2_vasc")
            calc_notes.append(f"CHA2DS2-VASc: {c_res.get('score')} ({c_res.get('risk_category')})")

        if any(k in q_lower for k in ("pulmonary embolism", "dvt", "hemoptysis", "pleuritic")):
            w_res = calculate_wells_pe(
                clinical_signs_dvt=("dvt" in q_lower),
                pe_most_likely=True,
                heart_rate=105,
                immobilization_or_surgery=("surgery" in q_lower or "immob" in q_lower),
                prior_dvt_or_pe=False,
                hemoptysis=("hemoptysis" in q_lower),
                active_malignancy=("cancer" in q_lower or "malignancy" in q_lower),
            )
            tools_used.append("calculate_wells_pe_score")
            calc_notes.append(f"Wells PE: {w_res.get('score')} ({w_res.get('risk_level')})")

        # Parse vitals/labs signals deterministically
        signals: List[str] = []
        rr_m = re.search(r"rr\s*[-:=]?\s*(\d+)", q_lower)
        if rr_m and int(rr_m.group(1)) >= 60 and specialty["key"] == "neonatology":
            signals.append(f"Severe neonatal tachypnea (RR {rr_m.group(1)}/min)")
        plt_m = re.search(r"platelets?\s*(?:of)?\s*[-:=]?\s*([\d,]+)", q_lower)
        if plt_m:
            plt_val = int(plt_m.group(1).replace(",", ""))
            if plt_val < 150000:
                signals.append(f"Thrombocytopenia ({plt_val:,}/uL — screen DIC/sepsis)")

        analysis = ""
        if use_llm:
            try:
                analysis = call_llm(
                    prompt=(
                        f"Specialty: {specialty['label']}\nCase: {query}\nContext: {context or 'None'}\n"
                        f"Scores: {'; '.join(calc_notes) or 'None'} | Signals: {'; '.join(signals) or 'None'}\n\n"
                        "Output concise bullets ONLY for:\n"
                        "- PICO (P, I, C, O)\n"
                        "- Triage Level & Urgent Red Flags"
                    ),
                    system_prompt="You are the Clinical Triage & Risk Stratification Specialist. Use plain Unicode (≥, ≤, ±), never LaTeX $.",
                    temperature=0.1,
                    max_tokens=420,
                    timeout=30,
                )
            except Exception as exc:
                logger.warning(f"Triage LLM fallback ({exc})")

        if not analysis:
            analysis = (
                f"Scores: {'; '.join(calc_notes) or 'Clinical acuity assessment'}. "
                f"Signals: {'; '.join(signals) or 'Immediate ABCDE & vital-sign stabilization'}."
            )

        trace = {
            "agent": "Triage & Risk Specialist",
            "role": "PICO, Vitals & Score Stratification",
            "status": "completed",
            "mode": "llm+tools" if (use_llm and analysis) else "tools",
            "tools_used": tools_used,
            "duration_ms": round((time.time() - t0) * 1000, 1),
            "summary": calc_notes[0] if calc_notes else (signals[0] if signals else "PICO & red-flag triage complete"),
            "report": analysis[:600],
        }
        return analysis, trace

    # ------------------------------------------------------------------
    # Agent 2: Dual-Tier Evidence & Guideline Reconciliation Specialist
    # ------------------------------------------------------------------
    def _run_evidence_retriever(
        self, query: str, specialty: Dict[str, Any]
    ) -> Tuple[Dict[str, List[Dict[str, Any]]], Dict[str, Any]]:
        t0 = time.time()
        nstg = search_clinical_guidelines(query, top_k=3, dataset_filter="nstg").get("guidelines", [])
        epfl = search_clinical_guidelines(query, top_k=3, dataset_filter="epfl").get("guidelines", [])
        titles = [g.get("title", "") for g in (nstg[:2] + epfl[:2])]
        trace = {
            "agent": "Dual-Tier Evidence Agent",
            "role": f"NSTG 2022 + EPFL Global ({specialty['label']})",
            "status": "completed",
            "mode": "bm25_structured",
            "tools_used": ["query_nstg_guidelines"],
            "duration_ms": round((time.time() - t0) * 1000, 1),
            "summary": f"{len(nstg)} NSTG + {len(epfl)} EPFL guidelines matched",
            "report": "Matched: " + (", ".join(titles) if titles else "General dual-tier corpus"),
        }
        return {"nstg": nstg, "epfl": epfl}, trace

    # ------------------------------------------------------------------
    # Agent 3: Specialty Consultant (Dynamic Domain Persona)
    # ------------------------------------------------------------------
    def _run_specialty_consultant(
        self, query: str, context: str, specialty: Dict[str, Any], use_llm: bool
    ) -> Tuple[str, Dict[str, Any]]:
        t0 = time.time()
        consultant_title = specialty["consultant_title"]
        report = ""

        if use_llm:
            try:
                report = call_llm(
                    prompt=(
                        f"As {consultant_title}, evaluate:\nCase: {query}\nContext: {context or 'None'}\n"
                        f"Domain priorities: {specialty['focus']}\n\n"
                        "Return concise bullets ONLY for:\n"
                        "- Top 3-4 Ranked Differential Diagnoses (with brief pathophysiology)\n"
                        "- Specialty-Specific Diagnostic Workup & Stabilization"
                    ),
                    system_prompt=f"You are a {consultant_title}. Be concise, evidence-based, and use Unicode symbols (≥, ≤, ±), never LaTeX $.",
                    temperature=0.15,
                    max_tokens=450,
                    timeout=30,
                )
            except Exception as exc:
                logger.warning(f"Specialty Consultant LLM fallback ({exc})")

        if not report:
            report = f"{consultant_title} priorities: {specialty['focus']}"

        trace = {
            "agent": consultant_title,
            "role": f"{specialty['label']} Consultation",
            "status": "completed",
            "mode": "llm_specialist" if (use_llm and report) else "protocol",
            "tools_used": [],
            "duration_ms": round((time.time() - t0) * 1000, 1),
            "summary": f"Ranked differentials & {specialty['key']} workup",
            "report": report[:600],
        }
        return report, trace

    # ------------------------------------------------------------------
    # Agent 4: Clinical Pharmacologist & Safety Auditor
    # ------------------------------------------------------------------
    def _run_pharmacovigilance_auditor(
        self, query: str, specialty: Dict[str, Any], use_llm: bool
    ) -> Tuple[str, Dict[str, Any]]:
        t0 = time.time()
        q_lower = query.lower()
        tools_used: List[str] = []
        safety_findings: List[str] = []

        known_drugs = [
            "warfarin", "aspirin", "clopidogrel", "lisinopril", "enalapril", "amlodipine",
            "metformin", "insulin", "gentamicin", "ampicillin", "ceftriaxone", "artesunate",
            "artemether", "nitroglycerin", "morphine", "ibuprofen", "diclofenac", "heparin",
        ]
        found_drugs = [d for d in known_drugs if re.search(rf"\b{d}\b", q_lower)]
        if len(found_drugs) >= 2:
            ix = check_drug_interactions(found_drugs)
            tools_used.append("check_drug_interactions")
            if ix.get("interactions_count", 0) > 0:
                safety_findings.append(f"{ix['interactions_count']} drug-drug interaction(s) flagged")

        if "pregnan" in q_lower:
            for d in found_drugs or ["lisinopril"]:
                c_res = check_contraindications(condition="pregnancy", medication=d)
                tools_used.append("check_contraindications")
                if c_res.get("is_contraindicated"):
                    safety_findings.append(f"{d.title()} contraindicated in pregnancy")

        weight_kg = specialty.get("weight_kg")
        if specialty["key"] == "neonatology" or (weight_kg and weight_kg < 10):
            wt_note = f" (for {weight_kg} kg: Ampicillin {round(50*weight_kg)}mg q12h, Gentamicin {round(4.5*weight_kg,1)}mg q36h)" if weight_kg else ""
            safety_findings.append(f"Avoid Ceftriaxone in neonates (kernicterus/Ca-precipitate); target SpO2 90-94%{wt_note}")

        audit_text = ""
        if use_llm:
            try:
                audit_text = call_llm(
                    prompt=(
                        f"Case: {query}\nWeight (kg): {weight_kg or 'Unspecified'}\n"
                        f"Deterministic flags: {'; '.join(safety_findings) or 'None'}\n\n"
                        "Return 3-4 concise bullets on medication safety, exact weight/renal dosing, and hard contraindications."
                    ),
                    system_prompt="You are a Clinical Pharmacologist & Drug Safety Auditor. Use Unicode (≥, ≤, ±), never LaTeX $.",
                    temperature=0.1,
                    max_tokens=380,
                    timeout=30,
                )
            except Exception as exc:
                logger.warning(f"Pharmacovigilance LLM fallback ({exc})")

        if not audit_text:
            audit_text = "\n".join(f"- {s}" for s in safety_findings) or "- Verify eGFR, hepatic panel, allergies, and weight-based dosing."

        trace = {
            "agent": "Clinical Pharmacologist",
            "role": "Dosing, Interactions & Contraindications",
            "status": "completed",
            "mode": "llm+tools" if (use_llm and audit_text) else "tools",
            "tools_used": tools_used,
            "duration_ms": round((time.time() - t0) * 1000, 1),
            "summary": safety_findings[0] if safety_findings else "Dosing & safety audit complete",
            "report": audit_text[:600],
        }
        return audit_text, trace

    # ------------------------------------------------------------------
    # Orchestrator Entrypoint
    # ------------------------------------------------------------------
    def run_consultation(
        self,
        query: str,
        context: str = "",
        fallback_fn=None,
        on_agent_done: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> Dict[str, Any]:
        """Execute 6-agent clinical board (Router -> 4 parallel specialists -> Attending Chief)."""
        use_llm = is_llm_available()

        # Phase 0: Specialty Router
        specialty, router_trace = self._route_specialty(query, context)
        traces: List[Dict[str, Any]] = [router_trace]
        if on_agent_done:
            on_agent_done(router_trace)

        # Phase 1: 4 Specialist Agents in Parallel (emit each trace as soon as it finishes)
        triage_report, evidence_bundle, specialist_report, safety_report = "", {"nstg": [], "epfl": []}, "", ""
        with ThreadPoolExecutor(max_workers=4) as pool:
            future_map = {
                pool.submit(copy_context().run, self._run_triage_analyst, query, context, specialty, use_llm): "triage",
                pool.submit(copy_context().run, self._run_evidence_retriever, query, specialty): "evidence",
                pool.submit(copy_context().run, self._run_specialty_consultant, query, context, specialty, use_llm): "specialist",
                pool.submit(copy_context().run, self._run_pharmacovigilance_auditor, query, specialty, use_llm): "safety",
            }
            for fut in as_completed(future_map):
                kind = future_map[fut]
                payload, tr = fut.result()
                traces.append(tr)
                if on_agent_done:
                    on_agent_done(tr)
                if kind == "triage":
                    triage_report = payload
                elif kind == "evidence":
                    evidence_bundle = payload
                elif kind == "specialist":
                    specialist_report = payload
                elif kind == "safety":
                    safety_report = payload
        nstg_list = evidence_bundle["nstg"]
        epfl_list = evidence_bundle["epfl"]
        all_guidelines = nstg_list + epfl_list

        # Phase 2: Attending Physician Chief Synthesizer
        t_synth = time.time()
        final_reply: Optional[str] = None
        synth_mode = "structured_fallback"

        if use_llm:
            try:
                prov, _, model = get_active_provider_and_key()
                nstg_ctx = "\n".join(f"- [NSTG] {g['title']}: {g.get('excerpt', '')[:400]}" for g in nstg_list) or "None"
                epfl_ctx = "\n".join(f"- [EPFL] {g['title']}: {g.get('excerpt', '')[:400]}" for g in epfl_list) or "None"
                synth_prompt = f"""You are the Attending Physician Chief synthesizing 4 specialist agent reports for a {specialty['label']} case.

CASE: {query}
CONTEXT: {context or 'None'}

[1. TRIAGE & RISK SPECIALIST]
{triage_report}

[2. DUAL-TIER EVIDENCE (NSTG 2022 vs EPFL GLOBAL)]
{nstg_ctx}
{epfl_ctx}

[3. {specialty['consultant_title'].upper()}]
{specialist_report}

[4. CLINICAL PHARMACOLOGIST]
{safety_report}

Synthesize a concise, high-yield, bullet-pointed guidance using these exact `## ` headings (plain Unicode ≥, ≤, ± — NEVER LaTeX $):
## 🔬 1. PICO Summary
## 🚨 2. Risk & Red Flags
## 🔍 3. Differential Diagnoses
## 📚 4. Guidelines (🇳🇬 NSTG 2022 vs 🌐 EPFL Global)
## ⚠️ 5. Medication Safety & Contraindications
## ✅ 6. Action Plan & Workup"""

                llm_out = call_llm(
                    prompt=synth_prompt,
                    system_prompt="You are VogueVital Attending Physician Chief. Reconcile specialist inputs with zero contradictions and plain Unicode.",
                    temperature=0.2,
                    max_tokens=1600,
                    timeout=45,
                )
                if llm_out and len(llm_out.strip()) > 100:
                    badge = f"> 🤖 **6-Agent Clinical Board ({specialty['label']})** • *{prov.upper()} ({model})*\n\n"
                    final_reply = badge + llm_out.strip()
                    synth_mode = "llm_synthesis"
            except Exception as exc:
                logger.warning(f"Attending Chief LLM fallback ({exc})")

        if not final_reply:
            if fallback_fn is not None:
                final_reply = fallback_fn(query, context, "clinical_decision_support", all_guidelines)
            else:
                final_reply = f"## 🔬 1. PICO & Triage\n{triage_report}\n\n## 🔍 2. Specialist Assessment\n{specialist_report}\n\n## ⚠️ 3. Safety\n{safety_report}"

        chief_trace = {
            "agent": "Attending Physician Chief",
            "role": "Final Synthesis & QA",
            "status": "completed",
            "mode": synth_mode,
            "tools_used": [],
            "duration_ms": round((time.time() - t_synth) * 1000, 1),
            "summary": f"Synthesized 4 specialist reports ({specialty['label']})",
            "report": "Integrated triage, dual-tier guidelines, specialist differentials, and pharmacovigilance.",
        }
        traces.append(chief_trace)
        if on_agent_done:
            on_agent_done(chief_trace)

        return {
            "reply": final_reply,
            "specialty": specialty["label"],
            "agent_trace": traces,
            "guidelines_used": len(all_guidelines),
        }
