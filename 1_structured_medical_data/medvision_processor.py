import os
from pathlib import Path
from datasets import load_dataset

# 1. SET MANDATORY ENVIRONMENTAL VARIABLES REQUIRED BY MEDVISION SCRIPT
os.environ["MedVision_PLANNER_VERSION"] = "1.1.0"
os.environ["MedVision_DATA_DIR"] = str(Path(__file__).resolve().parent / "medvision_cache")

# 2. Setup your target directories using Path objects safely
ROOT_DIR = Path(__file__).resolve().parent
medvision_source_dir = ROOT_DIR / "docs" / "medvision"

# Ensure the output directory physically exists on your disk
medvision_source_dir.mkdir(parents=True, exist_ok=True)

# 3. CHOOSE THE BRATS24 BRAIN MRI CONFIGURATION
# This pulls the Axial view training split for Task 01
config_name = "BraTS24_MaskSize_Task01_Axial_Train"

print(f"Connecting to stream for {config_name}... parsing metadata...")

# Pass the BraTS24 config name as the second parameter
dataset_stream = load_dataset(
    "YongchengYAO/MedVision", 
    config_name, 
    streaming=True, 
    trust_remote_code=True
)

# 4. Take a small portion (100 samples) from the stream
small_subset = dataset_stream["train"].take(100)

# 5. Loop through and save each MRI image safely
for index, sample in enumerate(small_subset):
    img = sample["image"] 
    filename = f"brain_mri_{index}.png"
    filepath = medvision_source_dir / filename
    
    # Save the file to your hard disk
    img.save(filepath)
    print(f"Saved Brain MRI: {filepath}")
print("Finished saving 100 Brain MRI images to the medvision source directory.")