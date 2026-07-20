from pathlib import Path
import json
import os
from langchain_mistralai.chat_models import ChatMistralAI
from langchain_nvidia_ai_endpoints import ChatNVIDIA # <-- New integration
from crewai import LLM as CrewAILLM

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
        model_name: Name of the model to use
    Returns:
        Configured LLM instance (Mistral or NVIDIA)
    """
    config = load_llm_config()
    
    # Find the specified model in config
    for model in config["models"]:
        if model["name"] == model_name:
            
            # Safely get the provider, defaulting to mistral so your old configs don't break
            provider = model.get("provider", "mistral")
            
            if provider == "nvidia":
                api_key = config.get('nvidia_api_key')
                if not api_key:
                    raise ValueError("NVIDIA API key not configured in llm_config.json")
                
                # Initialize the NVIDIA NIM model
                return ChatNVIDIA(
                    api_key=api_key,
                    model=model["name"],
                    temperature=model.get("temperature", 0.0),
                    max_completion_tokens=model.get("max_tokens", 4096)
                )
                
            elif provider == "mistral":
                api_key = config.get('api_key')
                if not api_key:
                    raise ValueError("Mistral API key not configured in llm_config.json")
                
                # Initialize the Mistral model
                return ChatMistralAI(
                    api_key=api_key,
                    model=model["name"],
                    temperature=model.get("temperature", 0.0),
                    max_tokens=model.get("max_tokens", 4096)
                )
                
            else:
                raise ValueError(f"Unsupported provider '{provider}' for model '{model_name}'")
    
    raise ValueError(f"Model '{model_name}' not found in config")

def get_crewai_llm(model_name): 
    """
    Get a CrewAI-native LLM instance for a specific model
    Args:
        model_name: Name of the model to use
    Returns:
        Configured CrewAI LLM instance
    """ 
    config = load_llm_config() 
    
    for model in config["models"]: 
        if model["name"] == model_name: 
            provider = model.get("provider", "mistral") 
            
            if provider == "nvidia": 
                api_key = config.get("nvidia_api_key") or os.environ.get("NVIDIA_NIM_API_KEY") 
                if not api_key: 
                    raise ValueError("NVIDIA API key not configured for CrewAI LLM") 
                
                # LiteLLM (used by CrewAI under the hood) looks for NVIDIA_NIM_API_KEY
                # in the environment. Set it here to ensure it's always available.
                os.environ.setdefault("NVIDIA_NIM_API_KEY", api_key)
                
                # FIX: Keep the entire original model string (including nvidia/ or stepfun-ai/)
                # and just prepend LiteLLM's required nvidia_nim/ routing prefix.
                raw_name = model["name"]
                crewai_model = f"nvidia_nim/{raw_name}" if not raw_name.startswith("nvidia_nim/") else raw_name

                return CrewAILLM(
                    model=crewai_model,
                    api_key=api_key,
                    temperature=model.get("temperature", 0.0),
                    max_tokens=model.get("max_tokens", 4096)
                )
                
            elif provider == "mistral": 
                api_key = config.get("api_key") or os.environ.get("MISTRAL_API_KEY") 
                if not api_key: 
                    raise ValueError("Mistral API key not configured for CrewAI LLM") 
                
                # Mistral setup remains the same (this worked!)
                raw_name = model["name"]
                crewai_model = f"mistral/{raw_name}" if not raw_name.startswith("mistral/") else raw_name
                
                return CrewAILLM(
                    model=crewai_model,
                    api_key=api_key,
                    temperature=model.get("temperature", 0.0),
                    max_tokens=model.get("max_tokens", 4096)
                ) 
            
            else:
                raise ValueError(f"Unsupported provider '{provider}' for model '{model_name}'") 
                
    raise ValueError(f"Model '{model_name}' not found in config")

# # Example usage
if __name__ == "__main__":
    print("=== Testing LangChain Instances ===")
    
    try:
        # Test Mistral (LangChain)
        llm_mistral = get_llm_instance("mistral-large-latest")
        print(f"Using Mistral model: {llm_mistral.model}") 
        response = llm_mistral.invoke("Hello, are you working?")
        print(response.content)
    except Exception as e:
        print(f"Mistral LangChain Error: {e}")

    try:
        # Test NVIDIA Nemotron (LangChain)
        llm_nvidia = get_llm_instance("nvidia/llama-3.3-nemotron-super-49b-v1.5")
        print(f"\nUsing NVIDIA model: {llm_nvidia.model}") 
        response = llm_nvidia.invoke("Hello, are you working?")
        print(response.content)
    except Exception as e:
        print(f"Nemotron LangChain Error: {e}")

    try:
        # Test StepFun (LangChain) - Replaced Kimi
        llm_stepfun = get_llm_instance("stepfun-ai/step-3.7-flash")
        print(f"\nUsing NVIDIA model: {llm_stepfun.model}")
        response = llm_stepfun.invoke("Hello, are you working?")
        print(response.content) 
    except Exception as e:
        print(f"StepFun LangChain Error: {e}")

    print("\n=======================================")
    print("=== Testing CrewAI Native Instances ===")
    print("=======================================\n")
    
    try:
        # Test Mistral (CrewAI)
        crew_mistral = get_crewai_llm("mistral-large-latest")
        print(f"Using CrewAI model: {crew_mistral.model}")
        crew_response = crew_mistral.call([{"role": "user", "content": "Hello, are you working ?"}])
        print(crew_response)
    except Exception as e:
        print(f"Mistral CrewAI Error: {e}")

    try:
        # Test NVIDIA Nemotron (CrewAI)
        crew_nemotron = get_crewai_llm("nvidia/llama-3.3-nemotron-super-49b-v1.5")
        print(f"\nUsing CrewAI model: {crew_nemotron.model}")
        crew_response = crew_nemotron.call([{"role": "user", "content": "Hello, are you working ?"}])
        print(crew_response)
    except Exception as e:
        print(f"Nemotron CrewAI Error: {e}")

    try:
        # Test StepFun (CrewAI) - Replaced Kimi
        crew_stepfun = get_crewai_llm("stepfun-ai/step-3.7-flash")
        print(f"\nUsing CrewAI model: {crew_stepfun.model}")
        crew_response = crew_stepfun.call([{"role": "user", "content": "Hello, are you working ?"}])
        print(crew_response)
    except Exception as e:
        print(f"StepFun CrewAI Error: {e}")