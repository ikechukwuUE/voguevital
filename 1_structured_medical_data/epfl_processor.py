"""
EPFL-LLM Clinical Guideline Processor
====================================

Production-grade processor for extracting structured clinical
guideline knowledge from the EPFL-LLM dataset using a single-pass
LLM extraction pipeline.

Features
--------
- Single-pass structured extraction
- Full Guideline schema support
- Async concurrent processing
- Robust JSON repair loop
- Checkpoint resume support
- Incremental JSONL saving
- Failed guideline tracking
- Streaming JSONL loading
- Optimized for large-scale EPFL processing

Author: ikechukwu.ue
"""

import asyncio
import json
import logging
import random
import time
import sys

from pathlib import Path
from datetime import datetime
from typing import (
    Dict,
    List,
    Optional,
    Any,
    Generator
)

from pydantic import (
    BaseModel,
    ValidationError,
    Field
)

# ============================================================
# PROJECT IMPORTS
# ============================================================

sys.path.insert(
    0,
    str(Path(__file__).resolve().parent.parent)
)

from medical_schemas import (
    Guideline,
    EvidenceLevel,
    RecommendationGrade,
    PICOElements
)

from config.llm_manager import get_llm_instance


# ============================================================
# EXTRACTION SCHEMA
# ============================================================

class GuidelineExtraction(BaseModel):

    condition_name: Optional[str] = None

    clinical_features: List[str] = Field(default=[])

    investigations: List[str] = Field(default=[])

    treatment_plan: Dict[str, Any] = Field(
        default={
            "goals": [],
            "non_drug": [],
            "drug": [],
            "adverse_reactions": [],
            "supportive_measures": [],
            "monitoring": []
        }
    )

    differential_diagnoses: List[str] = Field(default=[])

    complications: List[str] = Field(default=[])

    prevention: List[str] = Field(default=[])

    contraindications: List[str] = Field(default=[])

    safety_alerts: List[str] = Field(default=[])

    other_investigations: Optional[str] = None

    definitive_treatment: Optional[str] = None

    prognosis: Optional[str] = None

    pico_elements: PICOElements


# ============================================================
# MAIN PROCESSOR
# ============================================================

class EPFLProcessor:

    ROOT_DIR = Path(__file__).resolve().parent

    def __init__(
        self,

        epfl_source_file: str = str(
            ROOT_DIR /
            "docs" /
            "epfl-llm" /
            "open_guidelines.jsonl"
        ),

        output_dir: str = str(
            ROOT_DIR /
            "guidelines" /
            "epfl"
        ),

        llm_model: str = "mistral-large-latest",

        llm_max_retries: int = 5,

        base_delay: float = 2.0,

        max_delay: float = 60.0,

        exponential_base: float = 2.0,

        jitter: bool = True,

        evidence_level: EvidenceLevel = EvidenceLevel.LEVEL_B,

        recommendation_grade: RecommendationGrade = RecommendationGrade.CLASS_I,

        sample_size: Optional[int] = None,

        batch_size: int = 50,

        concurrency_limit: int = 12,

        max_text_chars: int = 50000
    ):

        self.source_file = Path(epfl_source_file)

        self.output_dir = Path(output_dir)

        self.output_dir.mkdir(
            parents=True,
            exist_ok=True
        )

        # Incremental outputs
        self.output_jsonl = (
            self.output_dir /
            "all_guidelines.jsonl"
        )

        self.failed_jsonl = (
            self.output_dir /
            "failed_guidelines.jsonl"
        )

        self.checkpoint_file = (
            self.output_dir /
            "checkpoint.json"
        )

        self.llm_model = llm_model

        self.max_retries = llm_max_retries

        self.base_delay = base_delay

        self.max_delay = max_delay

        self.exponential_base = exponential_base

        self.jitter = jitter

        self.evidence_level = evidence_level

        self.recommendation_grade = recommendation_grade

        self.sample_size = sample_size

        self.batch_size = batch_size

        self.concurrency_limit = concurrency_limit

        self.max_text_chars = max_text_chars

        self._llm = None

        self.logger = self._setup_logger()

        self.start_index = 0

    # ========================================================
    # LOGGER
    # ========================================================

    def _setup_logger(self):

        logger = logging.getLogger("EPFLProcessor")

        logger.setLevel(logging.INFO)

        if not logger.handlers:

            handler = logging.StreamHandler()

            formatter = logging.Formatter(
                "%(asctime)s - %(levelname)s - %(message)s"
            )

            handler.setFormatter(formatter)

            logger.addHandler(handler)

        return logger

    # ========================================================
    # LLM
    # ========================================================

    @property
    def llm(self):

        if self._llm is None:
            self._llm = get_llm_instance(
                self.llm_model
            )

        return self._llm

    # ========================================================
    # CHECKPOINT LOADING
    # ========================================================

    def _load_checkpoint(self):

        if not self.checkpoint_file.exists():
            return 0

        try:

            with open(
                self.checkpoint_file,
                "r",
                encoding="utf-8"
            ) as f:

                data = json.load(f)

            return data.get(
                "last_processed_index",
                0
            )

        except Exception as e:

            self.logger.warning(
                f"Could not load checkpoint: {e}",
            )

            return 0

    # ========================================================
    # SAVE CHECKPOINT
    # ========================================================

    def _save_checkpoint(
        self,
        idx: int,
        title: str
    ):

        payload = {
            "last_processed_index": idx,
            "last_guideline_title": title,
            "timestamp": datetime.now().isoformat()
        }

        with open(
            self.checkpoint_file,
            "w",
            encoding="utf-8"
        ) as f:

            json.dump(
                payload,
                f,
                indent=2
            )

    # ========================================================
    # APPEND SUCCESSFUL GUIDELINE
    # ========================================================

    def _append_guideline(
        self,
        guideline: Guideline
    ):

        with open(
            self.output_jsonl,
            "a",
            encoding="utf-8"
        ) as f:

            json.dump(
                guideline.model_dump(),
                f,
                ensure_ascii=False
            )

            f.write("\n")

    # ========================================================
    # APPEND FAILED GUIDELINE
    # ========================================================

    def _append_failed(
        self,
        guideline_data: Dict,
        error: str
    ):

        payload = {
            "title": guideline_data.get("title"),
            "error": error,
            "guideline": guideline_data
        }

        with open(
            self.failed_jsonl,
            "a",
            encoding="utf-8"
        ) as f:

            json.dump(
                payload,
                f,
                ensure_ascii=False
            )

            f.write("\n")

    # ========================================================
    # RETRY DELAY
    # ========================================================

    def _calculate_delay(
        self,
        attempt: int
    ):

        delay = min(
            self.base_delay *
            (self.exponential_base ** attempt),
            self.max_delay
        )

        if self.jitter:
            delay *= (
                0.5 + random.random() * 0.5
            )

        return delay

    # ========================================================
    # ASYNC LLM CALL
    # ========================================================

    async def _call_llm(
        self,
        system_msg: str,
        user_msg: str
    ) -> str:

        prompt = f"""
System Message:
{system_msg}

User Message:
{user_msg}

Assistant:
"""

        for attempt in range(self.max_retries):

            try:

                if hasattr(self.llm, "ainvoke"):

                    response = await self.llm.ainvoke(prompt)

                elif hasattr(self.llm, "invoke"):

                    response = await asyncio.to_thread(
                        self.llm.invoke,
                        prompt
                    )

                else:

                    response = await asyncio.to_thread(
                        self.llm,
                        prompt
                    )

                if hasattr(response, "content"):
                    return response.content

                if hasattr(response, "text"):
                    return response.text

                return str(response)

            except Exception as e:

                error_str = str(e).lower()

                retryable = any([
                    "429" in error_str,
                    "rate limit" in error_str,
                    "timeout" in error_str,
                    "503" in error_str,
                    "502" in error_str,
                    "500" in error_str,
                    "connection" in error_str
                ])

                if (
                    retryable and
                    attempt < self.max_retries - 1
                ):

                    delay = self._calculate_delay(
                        attempt
                    )

                    self.logger.warning(
                        f"Retryable error: {e} | "
                        f"Retrying in {delay:.2f}s",
                    )

                    await asyncio.sleep(delay)

                else:

                    raise e

    # ========================================================
    # PROMPTS
    # ========================================================

    def _guideline_prompts(
        self,
        guideline_text: str,
        title: str = "",
        overview: str = ""
    ):

        schema_json = json.dumps(
            GuidelineExtraction.model_json_schema(),
            indent=2
        )

        system_msg = f"""
You are a senior physician, biomedical NLP specialist,
and clinical guideline structuring engine.

====================================================
1. ROLE DEFINITION PROMPTING
====================================================

You are an expert clinical information extraction system trained to transform
unstructured clinical practice guidelines into structured medical knowledge.

You specialize in:
- Evidence-based medicine
- Board-certified physician/specialist
- Clinical decision support systems
- Biomedical text extraction
- Guideline interpretation
- PICO extraction
- Structured healthcare ontologies

You must behave like a precise medical data extraction engine.

====================================================
2. TASK INSTRUCTIONS
====================================================

Your task is to extract ALL clinically relevant information
from the provided guideline text.

You must identify and structure:

- condition_name
- clinical_features
- investigations
- treatment_plan
- differential_diagnoses
- complications
- prevention
- contraindications
- safety_alerts
- other_investigations
- definitive_treatment
- prognosis
- pico_elements

Monitoring schedules, surveillance intervals,
follow-up imaging protocols,
and longitudinal testing recommendations
MUST be captured under:

treatment_plan["monitoring"]

====================================================
3. INPUT UNDERSTANDING
====================================================

You will receive:
- Guideline title
- Guideline overview
- Full clean guideline text

The guideline may contain:
- Narrative recommendations
- Tables converted to text
- Bulleted recommendations
- Surveillance schedules
- Toxicity discussions
- Recurrence management
- Longitudinal monitoring pathways
- Diagnostic pathways
- Evidence summaries
- Risk stratification

You must synthesize information across the entire document.

====================================================
4. STRUCTURED OUTPUT GENERATION
====================================================

Return ONLY ONE VALID JSON OBJECT.

DO NOT:
- Return markdown
- Use ```json
- Explain reasoning
- Add commentary
- Add introductory text
- Add closing text

The output MUST validate against this schema:

{schema_json}

Required treatment_plan structure:

"treatment_plan": {{
    "goals": [],
    "non_drug": [],
    "drug": [],
    "adverse_reactions": [],
    "supportive_measures": [],
    "monitoring": []
}}

====================================================
5. CONSTRAINTS PROMPTING
====================================================

STRICT RULES:

- NEVER hallucinate information
- NEVER invent medications
- NEVER invent contraindications
- NEVER create unsupported prognosis
- NEVER fabricate investigations
- NEVER fabricate evidence

If absent:
- Use [] for lists
- Use null for optional fields

Safety alerts include:
- toxicity risks
- cardiac risks
- secondary malignancy risks
- fertility concerns
- imaging appropriateness cautions
- treatment escalation warnings

Keep outputs:
- concise
- clinically meaningful
- medically precise

PICO rules:
- population → patient group
- intervention → main intervention
- comparison → alternative or null
- outcome → intended clinical outcome

====================================================
6. FEW-SHOT PROMPTING
====================================================

EXAMPLE INPUT:

# TARGET POPULATION
Prostate cancer patients who have undergone curative-intent treatment.

# RECOMMENDATIONS
Every three months in year 1
Every six months in year 2
Annually thereafter

If PSA levels become detectable,
more frequent surveillance may be appropriate.

Potential quality of life issues include:
- sexual dysfunction
- urinary symptoms
- bowel symptoms
- fatigue

EXAMPLE OUTPUT:

{{
  "condition_name": "Prostate Cancer",

  "clinical_features": [
    "Biochemical recurrence",
    "Sexual dysfunction",
    "Urinary symptoms",
    "Bowel symptoms",
    "Fatigue"
  ],

  "investigations": [
    "PSA testing",
    "Diagnostic imaging"
  ],

  "treatment_plan": {{
    "goals": [
      "Monitor for recurrence",
      "Optimize quality of life"
    ],

    "non_drug": [
      "Psychosocial support",
      "Support group referral"
    ],

    "drug": [],

    "adverse_reactions": [],

    "supportive_measures": [
      "Quality of life monitoring"
    ],

    "monitoring": [
      "PSA every three months in year 1",
      "PSA every six months in year 2",
      "Annual PSA thereafter"
    ]
  }},

  "differential_diagnoses": [],

  "complications": [
    "Biochemical recurrence",
    "Sexual dysfunction",
    "Urinary dysfunction",
    "Bowel dysfunction",
    "Fatigue"
  ],

  "prevention": [],

  "contraindications": [],

  "safety_alerts": [
    "Imaging should only be ordered if it changes management"
  ],

  "other_investigations": null,

  "definitive_treatment": null,

  "prognosis": null,

  "pico_elements": {{
    "population": "Patients treated with curative-intent therapy for prostate cancer",

    "intervention": "PSA surveillance and survivorship follow-up",

    "comparison": null,

    "outcome": "Early detection of recurrence and optimization of quality of life"
  }}
}}

Return ONLY valid JSON.
"""

        user_msg = f"""
GUIDELINE TITLE:
{title}

GUIDELINE OVERVIEW:
{overview}

GUIDELINE CLEAN TEXT:
{guideline_text[:self.max_text_chars]}
"""

        return system_msg, user_msg

    # ========================================================
    # JSON REPAIR PROMPTS
    # ========================================================

    def _repair_prompts(
        self,
        broken_json: str,
        error_msg: str
    ):

        system_msg = """
You are a medical JSON repair assistant.

Repair malformed JSON.

Return ONLY valid JSON.
"""

        user_msg = f"""
BROKEN JSON:
{broken_json}

VALIDATION ERROR:
{error_msg}

Repair the JSON.
"""

        return system_msg, user_msg

    # ========================================================
    # EXTRACTION
    # ========================================================

    async def extract_guideline_with_llm(
        self,
        guideline_data: Dict
    ) -> GuidelineExtraction:

        title = guideline_data.get("title", "")

        overview = guideline_data.get(
            "overview",
            ""
        )

        clean_text = guideline_data.get(
            "clean_text",
            ""
        )

        system_msg, user_msg = (
            self._guideline_prompts(
                clean_text,
                title,
                overview
            )
        )

        current_output = None

        for attempt in range(self.max_retries):

            try:

                if current_output is None:

                    current_output = await (
                        self._call_llm(
                            system_msg,
                            user_msg
                        )
                    )

                cleaned = (
                    current_output
                    .replace("```json", "")
                    .replace("```", "")
                    .strip()
                )

                extraction = (
                    GuidelineExtraction
                    .model_validate_json(cleaned)
                )

                return extraction

            except ValidationError as e:

                repair_system, repair_user = (
                    self._repair_prompts(
                        current_output,
                        str(e)
                    )
                )

                current_output = await (
                    self._call_llm(
                        repair_system,
                        repair_user
                    )
                )

            except Exception as e:

                if attempt < self.max_retries - 1:

                    delay = self._calculate_delay(
                        attempt
                    )

                    await asyncio.sleep(delay)

        raise RuntimeError(
            "Failed extraction after retries."
        )

    # ========================================================
    # STREAM LOADER
    # ========================================================

    def _load_guidelines_stream(
        self
    ) -> Generator[Dict, None, None]:

        with open(
            self.source_file,
            "r",
            encoding="utf-8"
        ) as f:

            for line_num, line in enumerate(f, 1):

                try:

                    yield json.loads(line.strip())

                except Exception as e:

                    self.logger.warning(
                        f"Invalid JSON line "
                        f"{line_num}: {e}"
                    )

    # ========================================================
    # PROCESS SINGLE GUIDELINE
    # ========================================================

    async def process_single_guideline(
        self,
        idx: int,
        guideline_data: Dict,
        semaphore: asyncio.Semaphore
    ) -> Optional[Guideline]:

        async with semaphore:

            try:

                extraction = await (
                    self.extract_guideline_with_llm(
                        guideline_data
                    )
                )

                treatment_plan = {
                    "goals": extraction.treatment_plan.get(
                        "goals",
                        []
                    ),

                    "non_drug": extraction.treatment_plan.get(
                        "non_drug",
                        []
                    ),

                    "drug": extraction.treatment_plan.get(
                        "drug",
                        []
                    ),

                    "adverse_reactions": extraction.treatment_plan.get(
                        "adverse_reactions",
                        []
                    ),

                    "supportive_measures": extraction.treatment_plan.get(
                        "supportive_measures",
                        []
                    ),

                    "monitoring": extraction.treatment_plan.get(
                        "monitoring",
                        []
                    )
                }

                source_tag = guideline_data.get(
                    "source",
                    ""
                )

                source_mapping = {
                    "cco": "Cancer Care Ontario",
                    "cdc": "CDC",
                    "nice": "NICE",
                    "who": "WHO",
                    "wikidoc": "WikiDoc"
                }

                source_name = source_mapping.get(
                    source_tag,
                    source_tag.upper()
                )

                guideline = Guideline(

                    title=guideline_data.get(
                        "title",
                        extraction.condition_name
                    ),

                    condition_name=(
                        extraction.condition_name
                    ),

                    evidence_level=(
                        self.evidence_level
                    ),

                    recommendation_grade=(
                        self.recommendation_grade
                    ),

                    pico_elements=(
                        extraction.pico_elements
                    ),

                    introduction=guideline_data.get(
                        "overview",
                        ""
                    ),

                    clinical_features=(
                        extraction.clinical_features
                    ),

                    investigations=(
                        extraction.investigations
                    ),

                    treatment_plan=treatment_plan,

                    differential_diagnoses=(
                        extraction.differential_diagnoses
                    ),

                    complications=(
                        extraction.complications
                    ),

                    prevention=(
                        extraction.prevention
                    ),

                    contraindications=(
                        extraction.contraindications
                    ),

                    safety_alerts=(
                        extraction.safety_alerts
                    ),

                    other_investigations=(
                        extraction.other_investigations
                    ),

                    definitive_treatment=(
                        extraction.definitive_treatment
                    ),

                    prognosis=(
                        extraction.prognosis
                    ),

                    source=source_name,

                    source_url=guideline_data.get(
                        "url",
                        None
                    )
                )

                validated = Guideline.model_validate(
                    guideline.model_dump()
                )

                # SAVE IMMEDIATELY
                self._append_guideline(validated)

                # SAVE CHECKPOINT
                self._save_checkpoint(
                    idx,
                    validated.title
                )

                self.logger.info(
                    f"Processed [{idx}] "
                    f"{validated.title}",
                )

                return validated

            except Exception as e:

                self.logger.error(
                    f"Failed guideline "
                    f"[{idx}]: {e}",
                )

                self._append_failed(
                    guideline_data,
                    str(e)
                )

                return None

    # ========================================================
    # MAIN PROCESSING LOOP
    # ========================================================

    async def process_all_async(self):

        semaphore = asyncio.Semaphore(
            self.concurrency_limit
        )

        guidelines = []

        tasks = []

        for idx, guideline_data in enumerate(
            self._load_guidelines_stream()
        ):

            # Resume support
            if idx < self.start_index:
                continue

            # Optional sample size
            if (
                self.sample_size and
                len(guidelines) >= self.sample_size
            ):
                break

            task = asyncio.create_task(
                self.process_single_guideline(
                    idx,
                    guideline_data,
                    semaphore
                )
            )

            tasks.append(task)

            # Batch execution
            if len(tasks) >= self.batch_size:

                batch_results = await asyncio.gather(
                    *tasks
                )

                valid = [
                    r for r in batch_results
                    if r is not None
                ]

                guidelines.extend(valid)

                self.logger.info(
                    f"Completed batch | "
                    f"Total processed: "
                    f"{len(guidelines)}",
                )

                tasks = []

        # Final batch
        if tasks:

            batch_results = await asyncio.gather(
                *tasks
            )

            valid = [
                r for r in batch_results
                if r is not None
            ]

            guidelines.extend(valid)

        return guidelines

    # ========================================================
    # RUNNER
    # ========================================================

    def run(self):

        self.start_index = (
            self._load_checkpoint()
        )

        self.logger.info(
            f"Resuming from index "
            f"{self.start_index}",
        )

        start = time.time()

        guidelines = asyncio.run(
            self.process_all_async()
        )

        elapsed = time.time() - start

        self.logger.info(
            f"Completed "
            f"{len(guidelines)} guidelines "
            f"in {elapsed/60:.2f} minutes",
        )

        return guidelines


# ============================================================
# MAIN
# ============================================================

if __name__ == "__main__":

    processor = EPFLProcessor(

        sample_size=None,

        batch_size=20,

        concurrency_limit=4,

        llm_model="mistral-large-latest",

        llm_max_retries=5,

        max_text_chars=25000
    )

    processor.run()