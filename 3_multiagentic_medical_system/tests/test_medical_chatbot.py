import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))

from medical_chatbot import MedicalChatbot


def test_truncate_for_display_preserves_content_under_limit():
    text = "Hypertension often causes headache and dizziness."
    assert MedicalChatbot._truncate_for_display(text, max_chars=200) == text


def test_truncate_for_display_adds_ellipsis_when_needed():
    text = "Hypertension can present with headache, dizziness, blurred vision, and chest discomfort."
    result = MedicalChatbot._truncate_for_display(text, max_chars=40)
    assert result.endswith("...")
    assert len(result) <= 43
