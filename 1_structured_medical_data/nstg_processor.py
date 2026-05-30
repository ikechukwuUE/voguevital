"""
NSTG 2022 Data Processor & Rescuer

Contains the original LLM extraction pipeline
and the fast merge_guidelines function to stitch PICO data with raw JSON.
"""

import json
import logging
import time
from pathlib import Path
from typing import Dict, List, Optional, Any
from datetime import datetime
import sys

from pydantic import ValidationError

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from medical_schemas import Guideline, EvidenceLevel, RecommendationGrade, PICOElements
from config.llm_manager import get_llm_instance

# =================================================================================
# ORIGINAL LLM EXTRACTION PIPELINE (COMMENTED OUT)
# =================================================================================

class NSTGProcessor:
    ROOT_DIR = Path(__file__).resolve().parent

    def __init__(
        self,
        nstg_source_dir: str = str(ROOT_DIR / "docs" / "nigerian-clinical" / "processed_json"),
        output_dir: str = str(ROOT_DIR / "guidelines" / "nstg"), 
        llm_model: str = "mistral-large-latest",
        llm_max_retries: int = 3,
        evidence_level: EvidenceLevel = EvidenceLevel.LEVEL_B,
        recommendation_grade: RecommendationGrade = RecommendationGrade.CLASS_I,
    ):
        self.source_dir = Path(nstg_source_dir)
        self.output_dir = Path(output_dir)
        self.llm_model = llm_model
        self.max_retries = llm_max_retries
        self.evidence_level = evidence_level
        self.recommendation_grade = recommendation_grade

        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.logger = self._setup_logger()
        self._llm = None

    def _setup_logger(self):
        logger = logging.getLogger("NSTGProcessor")
        logger.setLevel(logging.INFO)
        if not logger.handlers:
            handler = logging.StreamHandler()
            handler.setFormatter(logging.Formatter('%(asctime)s - %(levelname)s - %(message)s'))
            logger.addHandler(handler)
        return logger

    @property
    def llm(self):
        if self._llm is None:
            self._llm = get_llm_instance(self.llm_model)
        return self._llm

    def _call_llm(self, system_msg: str, user_msg: str) -> str:
        prompt = f"System message: {system_msg}\n\nUser message: {user_msg}\n\nAssistant:\n"
        
        while True:
            try:
                if hasattr(self.llm, "invoke"):
                    resp = self.llm.invoke(prompt)
                else:
                    resp = self.llm(prompt)
                    
                if hasattr(resp, "content"):
                    return resp.content
                if hasattr(resp, "text"):
                    return resp.text
                return str(resp)
                
            except Exception as e:
                error_str = str(e).lower()
                if "429" in error_str or "rate limit" in error_str:
                    self.logger.warning("API Rate Limit hit. Pausing for 15 seconds before trying again...")
                    time.sleep(15)
                else:
                    raise e

    def _pico_prompts(self, condition_name: str, clinical_features: str, treatment: str):
        sys_msg = '''You are a clinical informatics expert. Extract PICO elements from this Nigerian clinical guideline.
        
        Return ONLY a JSON object. Do not include markdown code blocks (like ```json (not an array, not wrapped in markdown) with these lowercase keys:

        - population: Brief description of patient characteristics and clinical condition
        - intervention: Primary treatment or management approach recommended
        - comparison: Alternative treatments mentioned in the guideline (use null if none)
        - outcome: Expected clinical outcomes or treatment goals'''
        
        user_msg = f'''
        Condition: {condition_name}
        Clinical Features: {clinical_features}
        Treatment: {treatment}

        Required JSON schema:
        {{
            "population": "Patient characteristics",
            "intervention": "Primary recommended treatment",
            "comparison": "Alternative treatments or null",
            "outcome": "Expected goals"
        }}
        '''
        return sys_msg, user_msg

    def _repair_prompts(self, bad_json: str, error_msg: str):
        sys_msg = '''You are a JSON repair assistant specializing in Pydantic schema errors.
        Fix the broken JSON. Return ONLY the repaired raw JSON object and nothing else. Do not include markdown code blocks or explanations. The JSON must be valid and match the required schema.'''
        
        user_msg = f'''
        BROKEN JSON:
        {bad_json}
        
        PYDANTIC VALIDATION ERROR:
        {error_msg}
        
        Fix the structure to match the validation requirements and return the clean JSON.
        '''
        return sys_msg, user_msg

    def extract_pico_with_llm(self, data: Dict) -> PICOElements:
        condition = data.get("condition_name", "Unknown")
        clin_feat = json.dumps(data.get("clinical_features", []))
        treat = json.dumps(data.get("treatment", {}))

        sys_msg, user_msg = self._pico_prompts(condition, clin_feat, treat)
        current_output = None 
        
        for attempt in range(self.max_retries):
            try:
                if current_output is None:
                    current_output = self._call_llm(sys_msg, user_msg)
                
                clean_json = current_output.strip().replace("```json", "").replace("```", "")
                pico_result = PICOElements.model_validate_json(clean_json)
                self.logger.info(f"[{condition}] PICO extracted successfully.")
                return pico_result

            except ValidationError as e:
                self.logger.warning(f"[{condition}] Validation failed (Attempt {attempt+1}). Repairing...")
                try:
                    rep_sys, rep_user = self._repair_prompts(current_output, str(e))
                    current_output = self._call_llm(rep_sys, rep_user)
                    time.sleep(2) 
                except Exception as inner_e:
                    self.logger.error(f"[{condition}] API Error during repair: {inner_e}")
                    current_output = None 
                    time.sleep(6) 
                
            except Exception as e:
                self.logger.error(f"[{condition}] LLM API Error (Attempt {attempt+1}): {e}")
                current_output = None 
                time.sleep(30) 

        self.logger.error(f"[{condition}] Failed to extract PICO after {self.max_retries} retries. Using fallback.")
        return PICOElements(
            population=condition,
            intervention="As per NSTG guidelines",
            comparison=None,
            outcome="Clinical improvement"
        )

    def process_all(self):
        json_files = list(self.source_dir.glob("*.json"))
        if not json_files:
            self.logger.error(f"No files found in {self.source_dir}. Aborting.")
            return

        self.logger.info(f"Starting processing of {len(json_files)} guidelines...")
        valid_guidelines = []

        for idx, file_path in enumerate(json_files, 1):
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)

                condition = data.get("condition_name", file_path.stem)
                self.logger.info(f"[{idx}/{len(json_files)}] Processing: {condition}")

                pico = self.extract_pico_with_llm(data)
                treat_data = data.get("treatment", {})
                
                guideline = Guideline(
                    title=condition, 
                    condition_name=condition,
                    introduction=data.get("introduction", ""),
                    pico_elements=pico,
                    clinical_features=data.get("clinical_features", []),
                    investigations=data.get("investigations", []),
                    treatment_plan={
                        "goals": treat_data.get("goals", []),
                        "non_drug": treat_data.get("non_drug", []),
                        "drug": treat_data.get("drug", []),
                        "adverse_reactions": treat_data.get("adverse_reactions_and_cautions", [])
                    },
                    differential_diagnoses=data.get("differential_diagnoses", []),
                    complications=data.get("complications", []),
                    prevention=data.get("prevention", []),
                    evidence_level=self.evidence_level,
                    recommendation_grade=self.recommendation_grade,
                    source="NSTG 2022 - CC BY 4.0",
                    source_url="[https://github.com/chisomrutherford/nigeria-clinical-guidelines-dataset](https://github.com/chisomrutherford/nigeria-clinical-guidelines-dataset)"
                )

                valid_guidelines.append(Guideline.model_validate(guideline.model_dump()))

            except Exception as e:
                self.logger.error(f"Fatal error processing {file_path.name}: {e}")

            time.sleep(12) 

        self._save_results(valid_guidelines)
        self.logger.info(f"Pipeline complete! Processed {len(valid_guidelines)} guidelines successfully.")

    def _save_results(self, guidelines: List[Guideline]):
        if not guidelines:
            return

        all_data = {
            "metadata": {"source": "NSTG 2022", "processed_date": datetime.now().isoformat()},
            "guidelines": [g.model_dump() for g in guidelines]
        }
        
        out_path = self.output_dir / "all_guidelines.json"
        with open(out_path, 'w', encoding='utf-8') as f:
            json.dump(all_data, f, indent=2)

# =================================================================================
# FAST MERGE SCRIPT (ACTIVE)
# =================================================================================

    def merge_guidelines():
        # Setup paths relative to this script
        base_dir = Path(__file__).resolve().parent
        old_guidelines_path = base_dir / "guidelines" / "nstg" / "all_guidelines.json"
        raw_json_dir = base_dir / "docs" / "nigerian-clinical" / "processed_json"
        output_path = base_dir / "guidelines" / "nstg" / "all_guidelines_complete.json"

        if not old_guidelines_path.exists():
            print(f"ERROR: Cannot find the extracted PICO data at {old_guidelines_path}")
            print("Please ensure you moved the file from the duplicate folder.")
            return

        print("Loading expensive PICO data...")
        with open(old_guidelines_path, 'r', encoding='utf-8') as f:
            old_data = json.load(f)
        
        # Create a dictionary mapping the disease title to its extracted PICO elements
        pico_map = {item['title']: item['pico_elements'] for item in old_data['guidelines']}

        valid_guidelines = []
        raw_files = list(raw_json_dir.glob("*.json"))
        
        print(f"Merging {len(raw_files)} raw files with PICO data...")
        
        for file_path in raw_files:
            with open(file_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
                
            # Fallback to the filename if the JSON key is missing
            condition = data.get("condition_name", file_path.stem)
            pico_dict = pico_map.get(condition)

            # If PICO exists, convert it back to the Pydantic model
            pico_model = PICOElements(**pico_dict) if pico_dict else PICOElements(
                population=condition, intervention="As per NSTG", comparison=None, outcome="Improvement"
            )

            treat_data = data.get("treatment", {})
            
            # --- NEW CLEANING STEP ---
            # Flatten clinical features if they are dictionaries
            raw_clinical_features = data.get("clinical_features", [])
            clean_clinical_features = []
            
            for item in raw_clinical_features:
                if isinstance(item, dict):
                    c_type = item.get('type', '')
                    c_feats = item.get('features', [])
                    
                    # Convert list of features to a comma-separated string
                    if isinstance(c_feats, list):
                        feat_str = ", ".join(str(f) for f in c_feats)
                    else:
                        feat_str = str(c_feats)
                    
                    # Combine type and features
                    if c_type:
                        clean_clinical_features.append(f"{c_type}: {feat_str}")
                    else:
                        clean_clinical_features.append(feat_str)
                else:
                    # If it's already a string, just add it
                    clean_clinical_features.append(str(item))
            # -------------------------

            # Build the FULL guideline now that the schema is updated
            try:
                guideline = Guideline(
                    title=condition,
                    condition_name=condition,  # Explicitly added condition_name mapping
                    introduction=data.get("introduction", ""),
                    pico_elements=pico_model,
                    clinical_features=clean_clinical_features, # Use our cleaned list here!
                    investigations=[str(i) for i in data.get("investigations", [])], # Defensively cast to string
                    treatment_plan={
                        "goals": treat_data.get("goals", []),
                        "non_drug": treat_data.get("non_drug", []),
                        "drug": treat_data.get("drug", []),
                        "adverse_reactions": treat_data.get("adverse_reactions_and_cautions", [])
                    },
                    differential_diagnoses=[str(d) for d in data.get("differential_diagnoses", [])],
                    complications=[str(c) for c in data.get("complications", [])],
                    prevention=[str(p) for p in data.get("prevention", [])],
                    evidence_level=EvidenceLevel.LEVEL_B,
                    recommendation_grade=RecommendationGrade.CLASS_I,
                    source="NSTG 2022 - CC BY 4.0",
                    source_url="[https://github.com/chisomrutherford/nigeria-clinical-guidelines-dataset](https://github.com/chisomrutherford/nigeria-clinical-guidelines-dataset)"
                )
                
                valid_guidelines.append(guideline.model_dump())
            except Exception as e:
                print(f"Skipping {condition} due to schema mismatch: {e}")

        # Save the final, complete dataset
        final_data = {
            "metadata": {"source": "NSTG 2022", "processed_date": datetime.now().isoformat()},
            "guidelines": valid_guidelines
        }
        
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(final_data, f, indent=2)
            
        print(f"Success! Rescued {len(valid_guidelines)} complete guidelines to 'all_guidelines_complete.json'")

if __name__ == "__main__":
    processor = NSTGProcessor()
    processor.process_all()