"""
End-to-end test for the VogueVital medical chatbot.
Tests the full pipeline: intent classification → orchestrator → agent coordinator → LLM parser → display.
"""
import sys
from pathlib import Path

# Ensure the 3_multiagentic_medical_system directory is on the path
project_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(project_root / "3_multiagentic_medical_system"))

from medical_chatbot import MedicalChatbot

def test_chatbot():
    print("=" * 80)
    print("INITIALIZING MedicalChatbot...")
    print("=" * 80)
    
    chatbot = MedicalChatbot()
    
    print("\n" + "=" * 80)
    print("TEST 1: Greeting intent")
    print("=" * 80)
    response = chatbot.chat_response("Hello, what can you help me with?", [])
    print(f"Response length: {len(response)} chars")
    print(f"Response preview: {response[:300]}...")
    
    print("\n" + "=" * 80)
    print("TEST 2: Clinical query - headache and fever")
    print("=" * 80)
    response = chatbot.chat_response(
        "I have a severe headache and fever for 3 days with neck stiffness. What should I do?",
        []
    )
    print(f"Response length: {len(response)} chars")
    print(response)
    
    print("\n" + "=" * 80)
    print("TEST 3: Medical QA")
    print("=" * 80)
    response = chatbot.chat_response("What is the normal hemoglobin range for adult males?", [])
    print(f"Response length: {len(response)} chars")
    print(response[:500])
    
    print("\n" + "=" * 80)
    print("ALL TESTS COMPLETE")
    print("=" * 80)

if __name__ == "__main__":
    test_chatbot()