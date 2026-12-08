"""
EPFL-LLM Clinical Guideline Processor
===================================

Streams clinical guidelines from HuggingFace `epfl-llm/guidelines`
(auto-downloading if missing), extracts structured `Guideline` objects via
VogueVital's multi-provider LLM manager, and saves incremental JSONL + `.txt`
files with checkpoint resume, deduplication, and source filtering.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import logging
import os
import random
import re
import shutil
import signal
import sys
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Generator, List, Optional, Set, Tuple

from pydantic import BaseModel, Field, ValidationError

ROOT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT_DIR.parent))

from config.llm_manager import call_llm, is_llm_available, load_llm_config
from medical_schemas import (
    EvidenceLevel,
    Guideline,
    PICOElements,
    RecommendationGrade,
)

try:
    from rich.console import Console
    from rich.progress import (
        BarColumn,
        MofNCompleteColumn,
        Progress,
        SpinnerColumn,
        TextColumn,
        TimeElapsedColumn,
        TimeRemainingColumn,
    )
    RICH_AVAILABLE = True
except ImportError:
    RICH_AVAILABLE = False

HF_DATASET_ID = "epfl-llm/guidelines"

SOURCE_MAPPING: Dict[str, str] = {
    "cco": "Cancer Care Ontario (CCO)",
    "cdc": "Centers for Disease Control (CDC)",
    "nice": "National Institute for Health & Care Excellence (NICE)",
    "who": "World Health Organization (WHO)",
    "wikidoc": "WikiDoc",
    "icrc": "International Committee of the Red Cross (ICRC)",
    "cma": "Canadian Medical Association (CMA)",
    "spor": "Strategy for Patient-Oriented Research (SPOR)",
    "pubmed": "PubMed / NLM",
}

# Excludes WikiDoc (33,058 / 37,970 entries) by default; use --all-sources to include.
HIGH_QUALITY_SOURCES = ["who", "nice", "cdc", "cco", "cma", "spor", "icrc", "pubmed"]

# Verified live fast NVIDIA NIM models: bolt-e4b is non-reasoning (instant JSON).
FAST_NVIDIA_MODELS = [
    "nvidia/nemotron-3.5-bolt-e4b",
    "nvidia/nemotron-3.5-super-vl-120b-a12b",
    "nvidia/nemotron-3.5-lightning-30b-a3b",
]
DEFAULT_EXTRACTION_MODEL = FAST_NVIDIA_MODELS[0]


class GuidelineExtraction(BaseModel):
    condition_name: Optional[str] = None
    clinical_features: List[str] = Field(default_factory=list)
    investigations: List[str] = Field(default_factory=list)
    treatment_plan: Dict[str, Any] = Field(
        default_factory=lambda: {
            "goals": [],
            "non_drug": [],
            "drug": [],
            "adverse_reactions": [],
            "supportive_measures": [],
            "monitoring": [],
        }
    )
    differential_diagnoses: List[str] = Field(default_factory=list)
    complications: List[str] = Field(default_factory=list)
    prevention: List[str] = Field(default_factory=list)
    contraindications: List[str] = Field(default_factory=list)
    safety_alerts: List[str] = Field(default_factory=list)
    other_investigations: Optional[str] = None
    definitive_treatment: Optional[str] = None
    prognosis: Optional[str] = None
    pico_elements: Optional[PICOElements] = None


def slugify(text: str, max_length: int = 80) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[^\w\s-]", "", text).strip().upper()
    return re.sub(r"[-\s]+", " ", text)[:max_length].strip()


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def clean_guideline_text(raw_text: str) -> str:
    if not raw_text:
        return ""
    text = unicodedata.normalize("NFKC", raw_text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"^[\u2022\u2023\u25E6\u2043\u2219]\s*", "- ", text, flags=re.MULTILINE)
    return "\n".join(line.rstrip() for line in text.splitlines()).strip()


def smart_truncate(text: str, max_chars: int) -> str:
    """Keep 60% head (intro/context) + 40% tail (conclusions/recommendations)."""
    if not text or len(text) <= max_chars:
        return text
    head_budget = int(max_chars * 0.60)
    tail_budget = max_chars - head_budget - 60
    head = text[:head_budget]
    last_para = head.rfind("\n\n")
    if last_para > head_budget * 0.7:
        head = head[:last_para]
    tail = text[-tail_budget:]
    first_para = tail.find("\n\n")
    if 0 <= first_para < tail_budget * 0.3:
        tail = tail[first_para + 2:]
    return f"{head}\n\n[... middle sections omitted ...]\n\n{tail}"


def extract_json_object(raw: str) -> str:
    cleaned = raw.replace("```json", "").replace("```JSON", "").replace("```", "").strip()
    if not cleaned.startswith("{"):
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start != -1 and end > start:
            cleaned = cleaned[start : end + 1]
    return cleaned


class EPFLProcessor:
    def __init__(
        self,
        *,
        epfl_source_file: Optional[str] = None,
        output_dir: Optional[str] = None,
        llm_model: Optional[str] = None,
        llm_max_retries: int = 4,
        llm_timeout: int = 90,
        base_delay: float = 2.0,
        max_delay: float = 45.0,
        evidence_level: EvidenceLevel = EvidenceLevel.LEVEL_B,
        recommendation_grade: RecommendationGrade = RecommendationGrade.CLASS_I,
        sample_size: Optional[int] = None,
        batch_size: int = 18,
        concurrency_limit: int = 6,
        max_text_chars: int = 10_000,
        source_filter: Optional[List[str]] = None,
        all_sources: bool = False,
        dry_run: bool = False,
        skip_txt: bool = False,
        skip_preflight: bool = False,
        llm_temperature: float = 0.1,
        llm_max_tokens: int = 4096,
    ):
        self.source_file = Path(
            epfl_source_file or str(ROOT_DIR / "docs" / "epfl-llm" / "open_guidelines.jsonl")
        )
        self.output_dir = Path(output_dir or str(ROOT_DIR / "guidelines" / "epfl"))
        self.output_dir.mkdir(parents=True, exist_ok=True)

        self.output_jsonl = self.output_dir / "all_guidelines.jsonl"
        self.failed_jsonl = self.output_dir / "failed_guidelines.jsonl"
        self.checkpoint_file = self.output_dir / "checkpoint.json"

        self._model_explicit = llm_model is not None
        self.llm_model = llm_model or DEFAULT_EXTRACTION_MODEL
        self.max_retries = llm_max_retries
        self.llm_timeout = llm_timeout
        self.base_delay = base_delay
        self.max_delay = max_delay
        self.llm_temperature = llm_temperature
        self.llm_max_tokens = llm_max_tokens

        # Multi-provider pool for round-robin load balancing & instant 429 failover
        self._provider_pool: List[Dict[str, Any]] = []
        self._pool_cursor: int = 0
        self._min_provider_interval: float = 1.0  # gentle pacing per provider

        self.evidence_level = evidence_level
        self.recommendation_grade = recommendation_grade
        self.sample_size = sample_size
        self.batch_size = batch_size
        self.concurrency_limit = concurrency_limit
        self.max_text_chars = max_text_chars
        self.source_filter = (
            [s.lower().strip() for s in source_filter]
            if source_filter
            else (None if all_sources else HIGH_QUALITY_SOURCES)
        )
        self.dry_run = dry_run
        self.skip_txt = skip_txt
        self.skip_preflight = skip_preflight

        self.start_index = 0
        self._shutdown_requested = False
        self._processed_hashes: Set[str] = set()
        self.stats = {
            "total_seen": 0,
            "processed_ok": 0,
            "failed": 0,
            "skipped_duplicate": 0,
            "skipped_filter": 0,
            "skipped_resume": 0,
        }
        self.logger = self._setup_logger()

    @staticmethod
    def _setup_logger() -> logging.Logger:
        logger = logging.getLogger("EPFLProcessor")
        logger.setLevel(logging.INFO)
        if not logger.handlers:
            handler = logging.StreamHandler()
            handler.setFormatter(
                logging.Formatter("%(asctime)s │ %(levelname)-7s │ %(message)s", datefmt="%H:%M:%S")
            )
            logger.addHandler(handler)
        return logger

    def _register_signal_handlers(self) -> None:
        def _handler(signum: int, frame: Any) -> None:
            self.logger.warning("Shutdown signal received — stopping after active calls...")
            self._shutdown_requested = True

        signal.signal(signal.SIGINT, _handler)
        signal.signal(signal.SIGTERM, _handler)

    def _ensure_source_data(self) -> None:
        if self.source_file.exists():
            size_mb = self.source_file.stat().st_size / (1024 * 1024)
            self.logger.info(f"Source file: {self.source_file} ({size_mb:.1f} MB)")
            return

        self.logger.info(f"Downloading {HF_DATASET_ID} to {self.source_file}...")
        self.source_file.parent.mkdir(parents=True, exist_ok=True)
        try:
            from huggingface_hub import hf_hub_download

            downloaded = Path(
                hf_hub_download(
                    repo_id=HF_DATASET_ID,
                    filename="open_guidelines.jsonl",
                    repo_type="dataset",
                    local_dir=str(self.source_file.parent),
                )
            )
            if downloaded != self.source_file and downloaded.exists():
                shutil.move(str(downloaded), str(self.source_file))
            if self.source_file.exists():
                return
        except Exception as e:
            self.logger.warning(f"huggingface_hub download failed: {e}")

        try:
            from datasets import load_dataset

            ds = load_dataset(HF_DATASET_ID, split="train")
            with open(self.source_file, "w", encoding="utf-8") as f:
                for row in ds:
                    json.dump(dict(row), f, ensure_ascii=False)
                    f.write("\n")
            return
        except Exception as e:
            self.logger.error(
                f"Could not download {HF_DATASET_ID} ({e}). "
                f"Download open_guidelines.jsonl manually to {self.source_file}."
            )
            sys.exit(1)

    def _load_checkpoint(self) -> int:
        if not self.checkpoint_file.exists():
            return 0
        try:
            data = json.loads(self.checkpoint_file.read_text(encoding="utf-8"))
            self._processed_hashes.update(data.get("processed_hashes", []))
            return int(data.get("last_processed_index", 0))
        except Exception as e:
            self.logger.warning(f"Could not load checkpoint: {e}")
            return 0

    def _save_checkpoint(self, idx: int, title: str) -> None:
        payload = {
            "last_processed_index": idx,
            "last_guideline_title": title,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "stats": self.stats,
            "processed_hashes": list(self._processed_hashes),
        }
        tmp_path = self.checkpoint_file.with_suffix(".tmp")
        try:
            tmp_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
            tmp_path.replace(self.checkpoint_file)
        except Exception as e:
            self.logger.warning(f"Checkpoint save failed: {e}")

    def _append_jsonl(self, path: Path, payload: Dict[str, Any]) -> None:
        with open(path, "a", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False)
            f.write("\n")

    def _save_as_txt(self, guideline: Guideline, extraction: GuidelineExtraction) -> None:
        title = guideline.title or extraction.condition_name or "UNTITLED"
        source = guideline.source or "EPFL"
        filepath = self.output_dir / f"{slugify(title)} ({source}).txt"

        lines = [
            title.upper(),
            "=" * len(title),
            f"Source: {source} | Evidence: {guideline.evidence_level.value} | Grade: {guideline.recommendation_grade.value}",
            "",
        ]
        if guideline.introduction:
            lines += ["INTRODUCTION", "-" * 40, guideline.introduction, ""]
        for attr, heading in [
            ("clinical_features", "CLINICAL FEATURES"),
            ("investigations", "INVESTIGATIONS"),
        ]:
            items = getattr(guideline, attr, [])
            if items:
                lines += [heading, "-" * 40, *(f"  - {i}" for i in items), ""]

        tp = guideline.treatment_plan or {}
        if any(tp.values()):
            lines += ["TREATMENT PLAN", "-" * 40]
            for key, label in [
                ("goals", "Goals"),
                ("non_drug", "Non-Drug"),
                ("drug", "Drug Therapy"),
                ("adverse_reactions", "Adverse Reactions"),
                ("supportive_measures", "Supportive Measures"),
                ("monitoring", "Monitoring"),
            ]:
                if tp.get(key):
                    lines += [f"  [{label}]", *(f"    - {i}" for i in tp[key])]
            lines.append("")

        for attr, heading in [
            ("differential_diagnoses", "DIFFERENTIAL DIAGNOSES"),
            ("complications", "COMPLICATIONS"),
            ("prevention", "PREVENTION"),
            ("contraindications", "CONTRAINDICATIONS"),
            ("safety_alerts", "SAFETY ALERTS"),
        ]:
            items = getattr(guideline, attr, [])
            if items:
                lines += [heading, "-" * 40, *(f"  - {i}" for i in items), ""]

        for attr, heading in [
            ("other_investigations", "OTHER INVESTIGATIONS"),
            ("definitive_treatment", "DEFINITIVE TREATMENT"),
            ("prognosis", "PROGNOSIS"),
        ]:
            val = getattr(guideline, attr, None)
            if val:
                lines += [heading, "-" * 40, f"  {val}", ""]

        if guideline.pico_elements:
            p = guideline.pico_elements
            lines += [
                "PICO ELEMENTS",
                "-" * 40,
                f"  Population:   {p.population}",
                f"  Intervention: {p.intervention}",
                f"  Comparison:   {p.comparison or 'N/A'}",
                f"  Outcome:      {p.outcome}",
                "",
            ]
        if guideline.source_url:
            lines.append(f"Source URL: {guideline.source_url}")

        try:
            filepath.write_text("\n".join(lines), encoding="utf-8")
        except Exception as e:
            self.logger.warning(f"Could not write .txt for '{title}': {e}")

    def _build_provider_pool(self) -> List[Dict[str, Any]]:
        """Discover all configured LLM providers for load balancing & 429 failover."""
        cfg = load_llm_config()
        candidates = [
            ("groq", cfg.get("groq_api_key") or os.environ.get("GROQ_API_KEY"), "openai/gpt-oss-120b"),
            ("nvidia", cfg.get("nvidia_api_key") or os.environ.get("NVIDIA_NIM_API_KEY") or os.environ.get("NVIDIA_API_KEY"), self.llm_model),
            ("gemini", cfg.get("gemini_api_key") or os.environ.get("GEMINI_API_KEY"), "gemini-2.5-flash"),
            ("mistral", cfg.get("mistral_api_key") or os.environ.get("MISTRAL_API_KEY"), "mistral-small-latest"),
            ("openai", cfg.get("openai_api_key") or os.environ.get("OPENAI_API_KEY"), "gpt-4o-mini"),
        ]
        pool = []
        for prov, key, model in candidates:
            if key and str(key).strip():
                pool.append({
                    "provider": prov,
                    "api_key": str(key).strip(),
                    "model": model,
                    "cooldown_until": 0.0,
                    "last_call": 0.0,
                })
        return pool

    def _pick_provider_slot(self) -> Optional[Dict[str, Any]]:
        """Pick the next ready provider slot (round-robin, skipping cooled-down providers)."""
        if not self._provider_pool:
            return None
        now = time.time()
        n = len(self._provider_pool)
        for offset in range(n):
            idx = (self._pool_cursor + offset) % n
            slot = self._provider_pool[idx]
            if slot["cooldown_until"] <= now:
                self._pool_cursor = (idx + 1) % n
                return slot
        # All in cooldown: pick the one that recovers soonest
        return min(self._provider_pool, key=lambda s: s["cooldown_until"])

    async def _call_llm(self, system_msg: str, user_msg: str) -> str:
        loop = asyncio.get_running_loop()
        if not self._provider_pool:
            self._provider_pool = self._build_provider_pool()

        for attempt in range(self.max_retries):
            if self._shutdown_requested:
                raise InterruptedError("Shutdown requested")

            slot = self._pick_provider_slot()
            now = time.time()
            if slot:
                if slot["cooldown_until"] > now:
                    wait_s = min(slot["cooldown_until"] - now, 20.0)
                    await asyncio.sleep(wait_s)
                since_last = time.time() - slot["last_call"]
                if since_last < self._min_provider_interval:
                    await asyncio.sleep(self._min_provider_interval - since_last)
                slot["last_call"] = time.time()

            prov = slot["provider"] if slot else None
            key = slot["api_key"] if slot else None
            model = slot["model"] if slot else self.llm_model

            try:
                response = await loop.run_in_executor(
                    None,
                    lambda p=prov, k=key, m=model: call_llm(
                        prompt=user_msg,
                        system_prompt=system_msg,
                        temperature=self.llm_temperature,
                        max_tokens=self.llm_max_tokens,
                        provider=p,
                        api_key=k,
                        model=m,
                        timeout=self.llm_timeout,
                    ),
                )
                return (response or "").strip()
            except Exception as e:
                if self._shutdown_requested:
                    raise InterruptedError("Shutdown requested") from e
                err_lower = str(e).lower()
                is_rate_limit = "429" in err_lower or "rate limit" in err_lower or "too many requests" in err_lower
                retryable = is_rate_limit or any(
                    k in err_lower
                    for k in ("timeout", "503", "502", "500", "connection", "timed out")
                )
                if is_rate_limit and slot:
                    # Rest this provider for 15s and immediately fail over to backup if available
                    slot["cooldown_until"] = time.time() + 15.0
                if retryable and attempt < self.max_retries - 1:
                    has_ready_backup = any(
                        s["cooldown_until"] <= time.time() for s in self._provider_pool
                    )
                    delay = 0.2 if (is_rate_limit and has_ready_backup) else (
                        min(self.base_delay * (2 ** attempt), self.max_delay) * (0.5 + random.random() * 0.5)
                    )
                    self.logger.warning(
                        f"Retryable error ({attempt + 1}/{self.max_retries}) [{prov or 'default'}]: "
                        f"{str(e).replace(chr(10), ' ')[:200]} → {delay:.1f}s"
                    )
                    await asyncio.sleep(delay)
                else:
                    raise
        raise RuntimeError("LLM call failed after retries")

    def _build_extraction_prompt(
        self, guideline_text: str, title: str = "", overview: str = ""
    ) -> Tuple[str, str]:
        schema_json = json.dumps(GuidelineExtraction.model_json_schema(), separators=(",", ":"))
        system_msg = (
            "You are a clinical guideline structuring engine. Extract all clinically relevant "
            f"facts into ONE valid JSON object matching this schema:\n{schema_json}\n\n"
            "Rules:\n"
            "- Return ONLY raw JSON (no markdown fences, no commentary).\n"
            "- Never hallucinate or invent medications/evidence.\n"
            "- Put monitoring schedules/follow-up intervals in treatment_plan['monitoring'].\n"
            "- Use [] for empty lists and null for missing optional fields."
        )
        user_msg = (
            f"TITLE: {title or 'N/A'}\n"
            f"OVERVIEW: {overview or 'N/A'}\n"
            f"GUIDELINE TEXT:\n{smart_truncate(guideline_text, self.max_text_chars)}"
        )
        return system_msg, user_msg

    async def extract_guideline_with_llm(self, guideline_data: Dict[str, Any]) -> GuidelineExtraction:
        title = guideline_data.get("title") or ""
        overview = guideline_data.get("overview") or ""
        clean_text = guideline_data.get("clean_text") or ""
        system_msg, user_msg = self._build_extraction_prompt(clean_text, title, overview)

        raw_output: Optional[str] = None
        last_error: Optional[str] = None

        for attempt in range(self.max_retries):
            try:
                if raw_output is None:
                    raw_output = await self._call_llm(system_msg, user_msg)
                    if not raw_output:
                        raise RuntimeError("LLM returned empty response")
                return GuidelineExtraction.model_validate_json(extract_json_object(raw_output))
            except (ValidationError, json.JSONDecodeError) as e:
                last_error = str(e)
                if attempt >= self.max_retries - 1:
                    break
                repair_sys = "Fix the malformed JSON so it matches the schema. Return ONLY raw JSON."
                repair_usr = f"BROKEN JSON:\n{(raw_output or '')[:6000]}\n\nERROR:\n{last_error[:1500]}"
                raw_output = await self._call_llm(repair_sys, repair_usr)
            except InterruptedError:
                raise
            except Exception as e:
                last_error = str(e)
                raw_output = None
                if attempt >= self.max_retries - 1:
                    break
                await asyncio.sleep(min(self.base_delay * (2 ** attempt), self.max_delay))

        raise RuntimeError(f"Extraction failed after {self.max_retries} attempts: {last_error}")

    def _load_guidelines_stream(self) -> Generator[Dict[str, Any], None, None]:
        with open(self.source_file, "r", encoding="utf-8") as f:
            for line_num, line in enumerate(f, 1):
                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    data = json.loads(stripped)
                    clean_text = clean_guideline_text(
                        data.get("clean_text") or data.get("raw_text") or data.get("text") or ""
                    )
                    if len(clean_text) < 50:
                        continue
                    raw_title = str(data.get("title") or "").strip()
                    clean_title = "" if raw_title.lower() in ("none", "null", "nan", "n/a") else raw_title
                    yield {
                        "id": data.get("id", f"epfl-{line_num}"),
                        "source": data.get("source") or "unknown",
                        "title": clean_title,
                        "url": data.get("url") or "",
                        "overview": data.get("overview") or "",
                        "clean_text": clean_text,
                    }
                except json.JSONDecodeError as e:
                    self.logger.warning(f"Invalid JSON on line {line_num}: {e}")

    def _count_total_guidelines(self) -> int:
        try:
            with open(self.source_file, "r", encoding="utf-8") as f:
                return sum(1 for line in f if line.strip())
        except Exception:
            return 0

    async def process_single_guideline(
        self, idx: int, guideline_data: Dict[str, Any], semaphore: asyncio.Semaphore
    ) -> Optional[Guideline]:
        async with semaphore:
            title = guideline_data.get("title") or f"Guideline #{idx}"
            try:
                if self.dry_run:
                    self.logger.info(f"[DRY] [{idx}] {title} ({guideline_data.get('source', '?')})")
                    self.stats["processed_ok"] += 1
                    return None

                extraction = await self.extract_guideline_with_llm(guideline_data)

                tp_raw = extraction.treatment_plan or {}
                treatment_plan = {
                    k: (tp_raw.get(k) if isinstance(tp_raw.get(k), list) else [])
                    for k in ("goals", "non_drug", "drug", "adverse_reactions", "supportive_measures", "monitoring")
                }

                src_tag = (guideline_data.get("source") or "").lower()
                source_name = SOURCE_MAPPING.get(src_tag, src_tag.upper() or "EPFL")
                resolved_title = guideline_data.get("title") or extraction.condition_name or title

                pico = extraction.pico_elements or PICOElements(
                    population=extraction.condition_name or resolved_title,
                    intervention="Guideline-directed management",
                    comparison=None,
                    outcome="Improved clinical outcomes",
                )

                guideline = Guideline(
                    title=resolved_title,
                    condition_name=extraction.condition_name,
                    evidence_level=self.evidence_level,
                    recommendation_grade=self.recommendation_grade,
                    pico_elements=pico,
                    introduction=guideline_data.get("overview") or "",
                    clinical_features=extraction.clinical_features,
                    investigations=extraction.investigations,
                    treatment_plan=treatment_plan,
                    differential_diagnoses=extraction.differential_diagnoses,
                    complications=extraction.complications,
                    prevention=extraction.prevention,
                    contraindications=extraction.contraindications,
                    safety_alerts=extraction.safety_alerts,
                    other_investigations=extraction.other_investigations,
                    definitive_treatment=extraction.definitive_treatment,
                    prognosis=extraction.prognosis,
                    source=source_name,
                    source_url=guideline_data.get("url") or None,
                )

                self._append_jsonl(self.output_jsonl, guideline.model_dump())
                if not self.skip_txt:
                    self._save_as_txt(guideline, extraction)

                self._processed_hashes.add(content_hash(guideline_data.get("clean_text", "")))
                self._save_checkpoint(idx + 1, resolved_title)
                self.stats["processed_ok"] += 1
                self.logger.info(f"✓ [{idx}] {resolved_title} ({source_name})")
                return guideline

            except InterruptedError:
                return None
            except Exception as e:
                self.stats["failed"] += 1
                self.logger.error(f"✗ [{idx}] {title}: {e}")
                self._append_jsonl(
                    self.failed_jsonl,
                    {
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "title": title,
                        "source": guideline_data.get("source", "unknown"),
                        "error": str(e),
                    },
                )
                self._save_checkpoint(idx + 1, title)
                return None

    async def process_all_async(self) -> List[Guideline]:
        semaphore = asyncio.Semaphore(self.concurrency_limit)
        guidelines: List[Guideline] = []
        tasks: List[asyncio.Task] = []
        total = self.sample_size or self._count_total_guidelines()

        progress = None
        task_id = None
        if RICH_AVAILABLE and not self.dry_run:
            progress = Progress(
                SpinnerColumn(),
                TextColumn("[bold blue]{task.description}"),
                BarColumn(bar_width=36),
                MofNCompleteColumn(),
                TextColumn("│"),
                TimeElapsedColumn(),
                TextColumn("│"),
                TimeRemainingColumn(),
                console=Console(),
            )
            progress.start()
            task_id = progress.add_task("Processing EPFL guidelines", total=total)

        try:
            queued = 0
            for idx, guideline_data in enumerate(self._load_guidelines_stream()):
                self.stats["total_seen"] += 1
                if self._shutdown_requested:
                    break
                if idx < self.start_index:
                    self.stats["skipped_resume"] += 1
                    continue
                if self.source_filter and guideline_data.get("source", "").lower() not in self.source_filter:
                    self.stats["skipped_filter"] += 1
                    continue
                if content_hash(guideline_data.get("clean_text", "")) in self._processed_hashes:
                    self.stats["skipped_duplicate"] += 1
                    continue
                if self.sample_size and queued >= self.sample_size:
                    break

                tasks.append(
                    asyncio.create_task(self.process_single_guideline(idx, guideline_data, semaphore))
                )
                queued += 1

                if len(tasks) >= self.batch_size or (self.sample_size and queued >= self.sample_size):
                    batch_len = len(tasks)
                    results = await asyncio.gather(*tasks, return_exceptions=True)
                    guidelines.extend(r for r in results if isinstance(r, Guideline))
                    tasks = []
                    if progress and task_id is not None:
                        progress.advance(task_id, advance=batch_len)
                    self.logger.info(
                        f"Batch complete │ OK: {self.stats['processed_ok']} │ Failed: {self.stats['failed']}"
                    )
                    if self.sample_size and queued >= self.sample_size:
                        break

            if tasks:
                results = await asyncio.gather(*tasks, return_exceptions=True)
                guidelines.extend(r for r in results if isinstance(r, Guideline))
                if progress and task_id is not None:
                    progress.advance(task_id, advance=len(tasks))
        finally:
            if progress:
                progress.stop()

        return guidelines

    def _preflight_check(self) -> None:
        """Test all providers in the pool and keep every healthy one for parallel load balancing."""
        if not self._provider_pool:
            self._provider_pool = self._build_provider_pool()
        healthy: List[Dict[str, Any]] = []
        for slot in self._provider_pool:
            prov, key, model = slot["provider"], slot["api_key"], slot["model"]
            t0 = time.time()
            try:
                reply = call_llm(
                    prompt='Return ONLY this JSON: {"status":"ok"}',
                    system_prompt="Return raw JSON only.",
                    temperature=0.0,
                    max_tokens=128,
                    provider=prov,
                    api_key=key,
                    model=model,
                    timeout=20,
                )
                elapsed = time.time() - t0
                cleaned = extract_json_object(reply or "")
                if cleaned.startswith("{") and '"status"' in cleaned:
                    self.logger.info(f"✓ Preflight OK [{prov}] ({model}) in {elapsed:.1f}s")
                    healthy.append(slot)
                else:
                    self.logger.warning(f"⚠ Preflight non-JSON [{prov}] ({model}): {cleaned[:60]!r}")
            except Exception as e:
                self.logger.warning(f"✗ Preflight disabled [{prov}] ({model}) in {time.time() - t0:.1f}s: {str(e)[:140]}")

        if not healthy:
            self.logger.error("✗ No healthy LLM providers available after preflight.")
            sys.exit(1)
        self._provider_pool = healthy
        self.logger.info(f"Active healthy pool ({len(healthy)}): {', '.join(s['provider'] for s in healthy)}")

    def run(self) -> List[Guideline]:
        self._register_signal_handlers()
        self._ensure_source_data()

        if not self.dry_run:
            if not is_llm_available():
                self.logger.error("No LLM provider configured in config/llm_config.json.")
                sys.exit(1)
            self._provider_pool = self._build_provider_pool()
            pool_desc = ", ".join(f"{s['provider']} ({s['model']})" for s in self._provider_pool) or "default"
            self.logger.info(
                f"Provider Pool: {pool_desc} │ Timeout: {self.llm_timeout}s"
            )
            if not self.skip_preflight:
                self._preflight_check()

        self.start_index = self._load_checkpoint()
        self.logger.info(
            f"Resume index: {self.start_index} │ Batch: {self.batch_size} │ "
            f"Concurrency: {self.concurrency_limit} │ Max chars: {self.max_text_chars}"
        )
        if self.source_filter:
            self.logger.info(f"Sources: {', '.join(self.source_filter)}")
        if self.dry_run:
            self.logger.info("DRY RUN MODE — no LLM calls")

        t0 = time.time()
        try:
            guidelines = asyncio.run(self.process_all_async())
        except KeyboardInterrupt:
            guidelines = []

        self.logger.info(
            f"Done in {(time.time() - t0) / 60:.2f}m │ OK: {self.stats['processed_ok']} │ "
            f"Failed: {self.stats['failed']} │ Skipped(filter={self.stats['skipped_filter']}, "
            f"resume={self.stats['skipped_resume']}, dedup={self.stats['skipped_duplicate']})"
        )
        return guidelines


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="epfl_processor",
        description="VogueVital EPFL-LLM Clinical Guideline Processor",
    )
    parser.add_argument("--source", type=str, default=None, help="Path to open_guidelines.jsonl")
    parser.add_argument("--output", type=str, default=None, help="Output directory")
    parser.add_argument("--model", type=str, default=None, help=f"LLM model (default: {DEFAULT_EXTRACTION_MODEL})")
    parser.add_argument("--timeout", type=int, default=90, help="LLM read timeout in seconds (default: 90)")
    parser.add_argument("--sample", type=int, default=None, help="Process only N guidelines")
    parser.add_argument("--batch-size", type=int, default=18, help="Async batch size (default: 18)")
    parser.add_argument("--concurrency", type=int, default=6, help="Max concurrent LLM calls (default: 6)")
    parser.add_argument("--max-chars", type=int, default=10_000, help="Max chars sent to LLM (default: 10000)")
    parser.add_argument("--max-retries", type=int, default=4, help="Max LLM retries per guideline (default: 4)")
    parser.add_argument("--sources", nargs="+", type=str, default=None, help="Filter sources (e.g. who nice cdc)")
    parser.add_argument("--all-sources", action="store_true", help="Include WikiDoc (33k+ entries)")
    parser.add_argument("--dry-run", action="store_true", help="Validate pipeline without LLM calls")
    parser.add_argument("--skip-txt", action="store_true", help="Skip generating .txt files")
    parser.add_argument("--skip-preflight", action="store_true", help="Skip startup LLM check")
    parser.add_argument("--temperature", type=float, default=0.1, help="LLM temperature (default: 0.1)")
    parser.add_argument("--max-tokens", type=int, default=4096, help="LLM max tokens (default: 4096)")
    parser.add_argument("--reset", action="store_true", help="Delete checkpoint and start fresh")
    return parser


if __name__ == "__main__":
    args = build_parser().parse_args()
    if args.reset:
        cp = (Path(args.output) if args.output else ROOT_DIR / "guidelines" / "epfl") / "checkpoint.json"
        if cp.exists():
            cp.unlink()
            print(f"Checkpoint deleted: {cp}")

    EPFLProcessor(
        epfl_source_file=args.source,
        output_dir=args.output,
        llm_model=args.model,
        llm_timeout=args.timeout,
        sample_size=args.sample,
        batch_size=args.batch_size,
        concurrency_limit=args.concurrency,
        max_text_chars=args.max_chars,
        llm_max_retries=args.max_retries,
        source_filter=args.sources,
        all_sources=args.all_sources,
        dry_run=args.dry_run,
        skip_txt=args.skip_txt,
        skip_preflight=args.skip_preflight,
        llm_temperature=args.temperature,
        llm_max_tokens=args.max_tokens,
    ).run()
