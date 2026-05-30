from pathlib import Path
import json
from langchain_mistralai.chat_models import ChatMistralAI 

def load_llm_config():
    """Load LLM configuration from JSON file"""
    # Resolve path relative to this script's location, not execution directory
    config_path = Path(__file__).parent / "llm_config.json"
    with open(config_path) as f:
        return json.load(f)
    
def get_llm_instance(model_name):
    """
    Get an LLM instance for a specific model
    Args:
        model_name: Name of the model to use (e.g., "mistral-large-latest")
    Returns:
        Configured Mistral instance
    """
    config = load_llm_config()
    api_key = config["api_key"]
    
    # Find the specified model in config
    for model in config["models"]:
        if model["name"] == model_name:
            # Initialize with configuration parameters directly
            llm = ChatMistralAI(
                api_key=api_key,
                model=model["name"],
                temperature=model["temperature"],
                max_tokens=model["max_tokens"]
            )
            return llm
    
    raise ValueError(f"Model '{model_name}' not found in config")


# # Example usage
# if __name__ == "__main__":
#     try:
#         llm = get_llm_instance("mistral-large-latest")
#         # Use .model_name to read the active model
#         print(f"Using model: {llm.model}") 
#     except Exception as e:
#         print(f"Error: {e}")
