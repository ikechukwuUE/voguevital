"""Prepare NSTG data and the shared vector index for production retrieval."""

import argparse
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [
    str(PROJECT_ROOT / "1_structured_medical_data"),
    str(PROJECT_ROOT / "2_multimodal_medical_rag"),
    str(PROJECT_ROOT),
]

from config.llm_manager import is_llm_available
from medical_rag import index_building
from nstg_processor import NSTGProcessor


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Prepare NSTG PICO data and build the production vector index."
    )
    parser.add_argument(
        "--skip-pico",
        action="store_true",
        help="Use the existing all_guidelines_complete.json without rerunning extraction",
    )
    parser.add_argument(
        "--refresh-pico",
        action="store_true",
        help="Rerun PICO extraction even when completed NSTG data already exists",
    )
    parser.add_argument(
        "--force-rebuild",
        action="store_true",
        help="Replace the existing Chroma index before indexing",
    )
    parser.add_argument(
        "--model",
        default=os.environ.get("MEDICAL_EMBEDDING_MODEL", "all-MiniLM-L6-v2"),
        help="SentenceTransformer model used for the index and subsequent queries",
    )
    parser.add_argument(
        "--delay-seconds",
        type=float,
        default=12.0,
        help="Pause between NSTG LLM requests to respect provider rate limits",
    )
    args = parser.parse_args()

    if args.skip_pico and args.refresh_pico:
        parser.error("--skip-pico and --refresh-pico cannot be used together")
    if args.delay_seconds < 0:
        parser.error("--delay-seconds must be non-negative")

    nstg_output = (
        PROJECT_ROOT
        / "1_structured_medical_data"
        / "guidelines"
        / "nstg"
        / "all_guidelines_complete.json"
    )
    pico_output = nstg_output.with_name("all_guidelines.json")
    processor = NSTGProcessor(llm_delay_seconds=args.delay_seconds)

    if args.skip_pico:
        if not nstg_output.exists():
            parser.error(f"Completed NSTG data not found: {nstg_output}")
    elif args.refresh_pico:
        if not is_llm_available():
            parser.error("Configure an LLM provider before running PICO extraction.")
        if not processor.process_all():
            return 1
        processor.merge_guidelines()
    elif nstg_output.exists():
        print(f"Using completed NSTG data: {nstg_output}")
    elif pico_output.exists():
        print(f"Reusing saved PICO data: {pico_output}")
        processor.merge_guidelines()
    else:
        if not is_llm_available():
            parser.error("Configure an LLM provider before running PICO extraction.")
        if not processor.process_all():
            return 1
        processor.merge_guidelines()

    os.environ["MEDICAL_EMBEDDING_MODEL"] = args.model
    index_building(force_rebuild=args.force_rebuild, model_name=args.model)
    print("Production guideline data and vector index are ready.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
