"""
EPFL-LLM Retry Pipeline
=======================

Standalone script to re-process failed guidelines.
It imports the main EPFLProcessor, safely moves the failed log to avoid 
read/write collisions, and attempts extraction again.
"""

import asyncio
import time
import shutil
from pathlib import Path
import sys

# Ensure Python can find your main processor file in the same directory
sys.path.insert(0, str(Path(__file__).resolve().parent))

# IMPORTANT: Ensure 'epfl_processor' matches the exact filename of your main script (without the .py)
from epfl_processor import EPFLProcessor

def retry_failed_guidelines():
    base_dir = Path(__file__).resolve().parent
    failed_file = base_dir / "guidelines" / "epfl" / "failed_guidelines.jsonl"
    retry_file = base_dir / "guidelines" / "epfl" / "failed_guidelines_retry.jsonl"

    if not failed_file.exists():
        print(f"No failed guidelines found at {failed_file}.")
        print("Everything looks clean. Nothing to retry!")
        return

    print(f"Found failed guidelines. Initiating retry pipeline...")
    
    # Safely move the file so the processor doesn't read and write to it simultaneously
    shutil.move(str(failed_file), str(retry_file))
    print(f"Backed up current failures to: {retry_file.name}")

    # Initialize the processor, pointing it directly to the isolated retry file
    processor = EPFLProcessor(
        epfl_source_file=str(retry_file),
        sample_size=None,
        batch_size=20,          # You can lower this if rate limits caused the failures
        concurrency_limit=3,    # Lower concurrency might help if APIs were overloaded
        llm_model="mistral-large-latest",
        llm_max_retries=5,
        max_text_chars=25000
    )
    
    # Force start index to 0 (bypass checkpointing) to process all items in the retry file
    processor.start_index = 0
    
    print("Starting LLM extraction for failed items...")
    start_time = time.time()
    
    # Run the async extraction
    asyncio.run(processor.process_all_async())
    
    elapsed = time.time() - start_time
    print(f"Completed retry run in {elapsed/60:.2f} minutes.")
    
    # Clean up the isolated retry file now that we're done
    # Any NEW failures will have already been written to a fresh 'failed_guidelines.jsonl'
    retry_file.unlink()
    print("Cleaned up temporary retry files.")

if __name__ == "__main__":
    retry_failed_guidelines()