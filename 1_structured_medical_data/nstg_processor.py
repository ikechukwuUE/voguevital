"""
NSTG 2022 Data Processor & Rescuer

Contains the original LLM extraction pipeline
and the fast merge_guidelines function to stitch PICO data with raw JSON.
"""

import io
import json
import logging
import shutil
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Any
from datetime import datetime
import sys

from pydantic import ValidationError

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from medical_schemas import Guideline, EvidenceLevel, RecommendationGrade, PICOElements
from config.llm_manager import call_llm

NSTG_DATASET_ARCHIVE_URL = (
    "https://github.com/Aybee5/nigeria-clinical-guidelines-dataset/"
    "archive/refs/heads/main.zip"
)


def _normalize_clinical_features(items: Any) -> List[str]:
    if not isinstance(items, list):
        return [str(items)] if items else []

    features: List[str] = []
    for item in items:
        if not isinstance(item, dict):
            features.append(str(item))
            continue

        raw_features = item.get("features", [])
        if isinstance(raw_features, list):
            feature_text = ", ".join(str(feature) for feature in raw_features)
        else:
            feature_text = str(raw_features) if raw_features else ""
        feature_type = str(item.get("type") or "").strip()
        features.append(f"{feature_type}: {feature_text}" if feature_type else feature_text)

    return [feature for feature in features if feature]


def _normalize_optional_text(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, list):
        text = "; ".join(str(item) for item in value if item)
        return text or None
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


# =================================================================================
# ORIGINAL LLM EXTRACTION PIPELINE (COMMENTED OUT)
# =================================================================================

class NSTGProcessor:
    ROOT_DIR = Path(__file__).resolve().parent

    def __init__(
        self,
        nstg_source_dir: Optional[str] = None,
        output_dir: str = str(ROOT_DIR / "guidelines" / "nstg"), 
        llm_model: Optional[str] = None,
        llm_max_retries: int = 3,
        llm_delay_seconds: float = 12.0,
        evidence_level: EvidenceLevel = EvidenceLevel.LEVEL_B,
        recommendation_grade: RecommendationGrade = RecommendationGrade.CLASS_I,
    ):
        self._use_default_source_dir = nstg_source_dir is None
        self.source_dir = Path(
            nstg_source_dir
            or self.ROOT_DIR / "docs" / "nigerian-clinical" / "processed_json"
        )
        self.output_dir = Path(output_dir)
        self.llm_model = llm_model
        self.max_retries = llm_max_retries
        self.llm_delay_seconds = llm_delay_seconds
        self.evidence_level = evidence_level
        self.recommendation_grade = recommendation_grade

        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.logger = self._setup_logger()

    def _setup_logger(self):
        logger = logging.getLogger("NSTGProcessor")
        logger.setLevel(logging.INFO)
        if not logger.handlers:
            handler = logging.StreamHandler()
            handler.setFormatter(logging.Formatter('%(asctime)s - %(levelname)s - %(message)s'))
            logger.addHandler(handler)
        return logger

    def _call_llm(self, system_msg: str, user_msg: str) -> str:
        response = call_llm(
            prompt=user_msg,
            system_prompt=system_msg,
            temperature=0.1,
            max_tokens=1024,
            model=self.llm_model,
        )
        return response.strip()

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

    def _download_source_files(self) -> None:
        self.logger.info(
            "No local NSTG JSON files found. Downloading processed_json from the "
            "NSTG dataset repository..."
        )
        self.source_dir.parent.mkdir(parents=True, exist_ok=True)

        try:
            with urllib.request.urlopen(NSTG_DATASET_ARCHIVE_URL, timeout=60) as response:
                archive_data = response.read()

            with tempfile.TemporaryDirectory(prefix="nstg-processed-json-") as temp_dir:
                staged_dir = Path(temp_dir)
                with zipfile.ZipFile(io.BytesIO(archive_data)) as archive:
                    members = sorted(
                        name
                        for name in archive.namelist()
                        if Path(name).parent.name == "processed_json"
                        and Path(name).suffix.lower() == ".json"
                    )
                    if not members:
                        raise RuntimeError(
                            "The downloaded NSTG archive contains no processed_json files."
                        )

                    for member in members:
                        target = staged_dir / Path(member).name
                        with archive.open(member) as source, target.open("wb") as output:
                            shutil.copyfileobj(source, output)

                self.source_dir.mkdir(parents=True, exist_ok=True)
                for staged_file in staged_dir.glob("*.json"):
                    shutil.copy2(staged_file, self.source_dir / staged_file.name)
        except (OSError, zipfile.BadZipFile) as exc:
            raise RuntimeError(
                f"Could not download NSTG processed JSON files from "
                f"{NSTG_DATASET_ARCHIVE_URL}: {exc}"
            ) from exc

        self.logger.info(
            "Downloaded %s NSTG JSON files to %s.",
            len(list(self.source_dir.glob("*.json"))),
            self.source_dir,
        )

    def _get_source_files(self) -> List[Path]:
        json_files = sorted(self.source_dir.glob("*.json"))
        if not json_files and self._use_default_source_dir:
            self._download_source_files()
            json_files = sorted(self.source_dir.glob("*.json"))
        return json_files

    def process_all(self) -> bool:
        json_files = self._get_source_files()
        if not json_files:
            self.logger.error(
                "No JSON files found in %s. Restore the processed_json dataset or "
                "pass its directory as nstg_source_dir.",
                self.source_dir,
            )
            return False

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
                    clinical_features=_normalize_clinical_features(
                        data.get("clinical_features", [])
                    ),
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
                    source="NSTG 2022",
                    source_url="https://github.com/Aybee5/nigeria-clinical-guidelines-dataset",
                )

                valid_guidelines.append(Guideline.model_validate(guideline.model_dump()))

            except Exception as e:
                self.logger.error(f"Fatal error processing {file_path.name}: {e}")

            if self.llm_delay_seconds > 0:
                time.sleep(self.llm_delay_seconds)

        self._save_results(valid_guidelines)
        self.logger.info(f"Pipeline complete! Processed {len(valid_guidelines)} guidelines successfully.")
        return bool(valid_guidelines)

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

    def merge_guidelines(self) -> Path:
        old_guidelines_path = self.output_dir / "all_guidelines.json"
        output_path = self.output_dir / "all_guidelines_complete.json"

        if not old_guidelines_path.exists():
            raise FileNotFoundError(
                f"Cannot find extracted PICO data at {old_guidelines_path}. "
                "Run process_all() successfully before merging."
            )

        self.logger.info("Loading extracted PICO data...")
        with open(old_guidelines_path, 'r', encoding='utf-8') as f:
            old_data = json.load(f)
        
        # Create a dictionary mapping the disease title to its extracted PICO elements
        pico_map = {item['title']: item['pico_elements'] for item in old_data['guidelines']}

        valid_guidelines = []
        raw_files = self._get_source_files()
        
        if not raw_files:
            raise FileNotFoundError(f"No source JSON files found in {self.source_dir}.")

        self.logger.info("Merging %s raw files with PICO data...", len(raw_files))
        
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
            try:
                guideline = Guideline(
                    title=condition,
                    condition_name=condition,
                    introduction=data.get("introduction", ""),
                    pico_elements=pico_model,
                    clinical_features=_normalize_clinical_features(
                        data.get("clinical_features", [])
                    ),
                    investigations=[str(i) for i in data.get("investigations", [])],
                    treatment_plan={
                        "goals": treat_data.get("goals", []),
                        "non_drug": treat_data.get("non_drug", []),
                        "drug": treat_data.get("drug", []),
                        "adverse_reactions": treat_data.get("adverse_reactions_and_cautions", [])
                    },
                    differential_diagnoses=[str(d) for d in data.get("differential_diagnoses", [])],
                    complications=[str(c) for c in data.get("complications", [])],
                    prevention=[str(p) for p in data.get("prevention", [])],
                    contraindications=[str(c) for c in data.get("contraindications", [])],
                    safety_alerts=[str(a) for a in data.get("safety_alerts", [])],
                    evidence_level=EvidenceLevel.LEVEL_B,
                    recommendation_grade=RecommendationGrade.CLASS_I,
                    source="NSTG 2022",
                    source_url="https://github.com/Aybee5/nigeria-clinical-guidelines-dataset",
                    other_investigations=_normalize_optional_text(
                        data.get("other_investigations")
                    ),
                    definitive_treatment=_normalize_optional_text(
                        data.get("definitive_treatment")
                    ),
                    prognosis=_normalize_optional_text(data.get("prognosis")),
                )
                
                valid_guidelines.append(guideline.model_dump())
            except Exception as e:
                self.logger.error("Skipping %s due to schema mismatch: %s", condition, e)

        if not valid_guidelines:
            raise RuntimeError("No complete NSTG guidelines could be merged.")

        final_data = {
            "metadata": {
                "source": "NSTG 2022",
                "dataset_url": "https://github.com/Aybee5/nigeria-clinical-guidelines-dataset",
                "dataset_license": "MIT",
                "processed_date": datetime.now().isoformat(),
            },
            "guidelines": valid_guidelines
        }
        
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(final_data, f, indent=2)
            
        self.logger.info(
            "Merged %s complete guidelines to %s",
            len(valid_guidelines),
            output_path,
        )
        return output_path

if __name__ == "__main__":
    processor = NSTGProcessor()
    if processor.process_all():
        processor.merge_guidelines()