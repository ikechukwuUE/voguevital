"""
VogueVital Medical CDSS — Multi-Provider LLM Integration Manager.

Supports:
- NVIDIA NIM (moonshotai/kimi-k3.1-pro, mistralai/mistral-large-4-1t-a52b)
- Mistral AI (mistral-large-latest, codestral-latest)
- OpenAI (gpt-4o, gpt-4o-mini)
- Google Gemini (gemini-2.5-flash, gemini-1.5-pro)
- Anthropic (claude-3-7-sonnet, claude-3-5-sonnet)
- Groq (llama-3.3-70b-versatile)
- Ollama / Local LLM (localhost:11434)

Zero-dependency HTTP calling using requests/httpx with resilient fallback.
"""
from __future__ import annotations

import json
import logging
import os
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

import requests

logger = logging.getLogger("VogueVital-LLMManager")

_user_llm_settings: ContextVar[Optional[Dict[str, str]]] = ContextVar(
    "voguevital_user_llm_settings", default=None
)

CONFIG_PATH = Path(__file__).resolve().parent / "llm_config.json"

DEFAULT_MODELS = {
    "nvidia": "nvidia/nemotron-3.5-bolt-e4b",
    "mistral": "mistral-small-latest",
    "openai": "gpt-4o-mini",
    "groq": "openai/gpt-oss-120b",
    "gemini": "gemini-2.5-flash",
    "anthropic": "claude-3-5-sonnet-20241022",
    "ollama": "llama3.2",
}

# NVIDIA NIM fallback chain — fast non-reasoning models first
NVIDIA_FALLBACK_MODELS = [
    "nvidia/nemotron-3.5-bolt-e4b",
    "nvidia/nemotron-3.5-super-vl-120b-a12b",
    "moonshotai/kimi-k3.1-pro",
]

# Models known to have reached end-of-life on NVIDIA NIM
_NVIDIA_DEPRECATED = {
    "nvidia/llama-3.3-nemotron-super-49b-v1.5",
    "meta/llama-3.3-70b-instruct",
}

API_ENDPOINTS = {
    "nvidia": "https://integrate.api.nvidia.com/v1/chat/completions",
    "mistral": "https://api.mistral.ai/v1/chat/completions",
    "openai": "https://api.openai.com/v1/chat/completions",
    "groq": "https://api.groq.com/openai/v1/chat/completions",
    "ollama": "http://localhost:11434/v1/chat/completions",
    "anthropic": "https://api.anthropic.com/v1/messages",
}


def load_llm_config() -> Dict[str, Any]:
    """Load configuration from config/llm_config.json, creating a template if missing."""
    if not CONFIG_PATH.exists():
        template = {
            "active_provider": "auto",
            "nvidia_api_key": os.environ.get("NVIDIA_NIM_API_KEY", ""),
            "mistral_api_key": os.environ.get("MISTRAL_API_KEY", ""),
            "openai_api_key": os.environ.get("OPENAI_API_KEY", ""),
            "gemini_api_key": os.environ.get("GEMINI_API_KEY", ""),
            "groq_api_key": os.environ.get("GROQ_API_KEY", ""),
            "anthropic_api_key": os.environ.get("ANTHROPIC_API_KEY", ""),
            "custom_model": "",
            "ollama_base_url": "http://localhost:11434",
        }
        try:
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(template, f, indent=2)
        except Exception as e:
            logger.warning(f"Could not create {CONFIG_PATH}: {e}")
        return template

    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        logger.error(f"Error reading {CONFIG_PATH}: {e}")
        return {}


def save_llm_config(data: Dict[str, Any]) -> bool:
    """Save updated LLM configuration to disk."""
    try:
        current = load_llm_config()
        current.update(data)
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(current, f, indent=2)
        return True
    except Exception as e:
        logger.error(f"Error saving {CONFIG_PATH}: {e}")
        return False


@contextmanager
def use_user_llm_settings(settings: Optional[Dict[str, str]]) -> Iterator[None]:
    """Apply one authenticated user's provider preferences for the current request."""
    token = _user_llm_settings.set(settings)
    try:
        yield
    finally:
        _user_llm_settings.reset(token)


def get_active_provider_and_key() -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """
    Determine the active LLM provider, API key, and model name.
    Checks environment variables first, then config/llm_config.json.
    """
    cfg = load_llm_config()
    user_settings = _user_llm_settings.get()
    if user_settings and user_settings.get("provider") not in {"", "auto", None}:
        provider = user_settings["provider"]
        key = user_settings.get("api_key") or cfg.get(f"{provider}_api_key")
        key = key or os.environ.get(f"{provider.upper()}_API_KEY")
        if provider == "nvidia":
            key = key or os.environ.get("NVIDIA_NIM_API_KEY") or os.environ.get("NVIDIA_API_KEY")
        model = user_settings.get("model") or DEFAULT_MODELS.get(provider)
        return provider, key, model

    active = cfg.get("active_provider", "auto")
    custom_model = cfg.get("custom_model")

    # Priority 1: Explicit provider choice
    if active and active != "auto":
        key = cfg.get(f"{active}_api_key") or os.environ.get(f"{active.upper()}_API_KEY")
        if active == "nvidia":
            key = key or os.environ.get("NVIDIA_NIM_API_KEY")
        model = custom_model or DEFAULT_MODELS.get(active, "gpt-4o-mini")
        return active, key, model

    # Priority 2: Auto-detect available keys (Groq 120B, Gemini Flash, NVIDIA, OpenAI, Anthropic, Mistral)
    providers = [
        ("groq", cfg.get("groq_api_key") or os.environ.get("GROQ_API_KEY")),
        ("gemini", cfg.get("gemini_api_key") or os.environ.get("GEMINI_API_KEY")),
        ("nvidia", cfg.get("nvidia_api_key") or os.environ.get("NVIDIA_NIM_API_KEY") or os.environ.get("NVIDIA_API_KEY")),
        ("openai", cfg.get("openai_api_key") or os.environ.get("OPENAI_API_KEY")),
        ("anthropic", cfg.get("anthropic_api_key") or os.environ.get("ANTHROPIC_API_KEY")),
        ("mistral", cfg.get("mistral_api_key") or os.environ.get("MISTRAL_API_KEY")),
    ]

    for prov, k in providers:
        if k and str(k).strip():
            # Use custom_model only if it looks compatible with this provider
            m = DEFAULT_MODELS.get(prov)
            if custom_model and (prov == "nvidia" or "/" not in custom_model):
                m = custom_model
            return prov, str(k).strip(), m

    return None, None, None


def _get_configured_failover_chain(primary_prov: str, primary_key: Optional[str], primary_model: Optional[str]) -> List[Tuple[str, Optional[str], Optional[str]]]:
    """Build ordered list of (provider, api_key, model) for automatic cross-provider failover."""
    cfg = load_llm_config()
    chain: List[Tuple[str, Optional[str], Optional[str]]] = [(primary_prov, primary_key, primary_model)]
    candidates = [
        ("groq", cfg.get("groq_api_key") or os.environ.get("GROQ_API_KEY")),
        ("gemini", cfg.get("gemini_api_key") or os.environ.get("GEMINI_API_KEY")),
        ("nvidia", cfg.get("nvidia_api_key") or os.environ.get("NVIDIA_NIM_API_KEY") or os.environ.get("NVIDIA_API_KEY")),
        ("openai", cfg.get("openai_api_key") or os.environ.get("OPENAI_API_KEY")),
        ("anthropic", cfg.get("anthropic_api_key") or os.environ.get("ANTHROPIC_API_KEY")),
        ("mistral", cfg.get("mistral_api_key") or os.environ.get("MISTRAL_API_KEY")),
    ]
    for p, k in candidates:
        if p != primary_prov and k and str(k).strip():
            chain.append((p, str(k).strip(), DEFAULT_MODELS.get(p)))
    return chain


def is_llm_available() -> bool:
    """Return True if an LLM API key or active local model is configured."""
    prov, key, _ = get_active_provider_and_key()
    return bool(prov and (key or prov == "ollama"))


def call_llm(
    prompt: str,
    system_prompt: Optional[str] = None,
    temperature: float = 0.2,
    max_tokens: int = 3500,
    provider: Optional[str] = None,
    api_key: Optional[str] = None,
    model: Optional[str] = None,
    timeout: int = 90,
) -> str:
    """
    Call the active LLM provider using direct HTTPS JSON API calls,
    with automatic cross-provider failover when `provider` is not pinned.
    """
    active_prov, active_key, default_model = get_active_provider_and_key()
    prov = provider or active_prov
    key = api_key or active_key
    selected_model = model or default_model

    if not prov or (not key and prov != "ollama"):
        raise ValueError(
            "No LLM provider or API key configured. Please set NVIDIA_NIM_API_KEY, "
            "GROQ_API_KEY, GEMINI_API_KEY, or configure config/llm_config.json."
        )

    sys_text = system_prompt or (
        "You are VogueVital, an evidence-grounded Clinical Decision Support System (CDSS) "
        "physician assistant. Provide thorough, structured, guideline-directed medical recommendations. "
        "Use plain Unicode symbols (≥, ≤, ±, °C, →) and NEVER use LaTeX $...$ math delimiters."
    )

    # If provider was explicitly pinned by caller, only try that one; otherwise fail over across configured providers.
    attempts = (
        [(prov, key, selected_model)]
        if provider is not None
        else _get_configured_failover_chain(prov, key, selected_model)
    )

    last_exc: Optional[Exception] = None
    for idx, (cur_prov, cur_key, cur_model) in enumerate(attempts):
        try:
            return _call_single_provider(
                prompt=prompt,
                sys_text=sys_text,
                temperature=temperature,
                max_tokens=max_tokens,
                prov=cur_prov,
                key=cur_key,
                selected_model=cur_model,
                timeout=timeout,
            )
        except Exception as exc:
            last_exc = exc
            if idx < len(attempts) - 1:
                logger.warning(f"Provider '{cur_prov}' failed ({exc}). Failing over to '{attempts[idx + 1][0]}'...")
                continue
            raise

    raise last_exc or RuntimeError("All LLM providers failed.")


def _call_single_provider(
    prompt: str,
    sys_text: str,
    temperature: float,
    max_tokens: int,
    prov: str,
    key: Optional[str],
    selected_model: Optional[str],
    timeout: int,
) -> str:

    # 1. Google Gemini API
    if prov == "gemini":
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{selected_model}:generateContent?key={key}"
        payload = {
            "contents": [
                {"role": "user", "parts": [{"text": f"{sys_text}\n\nClinical Query:\n{prompt}"}]}
            ],
            "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens},
        }
        resp = requests.post(url, json=payload, timeout=(15, timeout))
        if resp.status_code != 200:
            raise RuntimeError(f"Gemini API error ({resp.status_code}): {resp.text}")
        data = resp.json()
        candidates = data.get("candidates", [])
        if candidates:
            parts = candidates[0].get("content", {}).get("parts", [])
            if parts:
                return (parts[0].get("text") or "").strip()
        return ""

    # 2. Anthropic API
    if prov == "anthropic":
        url = API_ENDPOINTS["anthropic"]
        headers = {
            "x-api-key": key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        payload = {
            "model": selected_model,
            "system": sys_text,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        resp = requests.post(url, headers=headers, json=payload, timeout=(15, timeout))
        if resp.status_code != 200:
            raise RuntimeError(f"Anthropic API error ({resp.status_code}): {resp.text}")
        data = resp.json()
        content = data.get("content", [])
        if content and isinstance(content, list):
            for block in content:
                if isinstance(block, dict) and block.get("type") == "text":
                    return (block.get("text") or "").strip()
            first = content[0]
            if isinstance(first, dict):
                return (first.get("text") or "").strip()
        return ""

    # Auto-migrate deprecated EOL NVIDIA models to active models
    if prov == "nvidia" and (
        not selected_model
        or selected_model in _NVIDIA_DEPRECATED
    ):
        new_model = NVIDIA_FALLBACK_MODELS[0]
        logger.info(f"Auto-migrating deprecated NVIDIA model '{selected_model}' -> '{new_model}'")
        selected_model = new_model

    # 3. Standard OpenAI-Compatible Endpoints (NVIDIA, Mistral, OpenAI, Groq, Ollama)
    endpoint = API_ENDPOINTS.get(prov, API_ENDPOINTS["openai"])
    if prov == "ollama":
        cfg = load_llm_config()
        base = cfg.get("ollama_base_url", "http://localhost:11434")
        endpoint = f"{base}/v1/chat/completions"

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {key}" if key else "",
    }
    payload = {
        "model": selected_model,
        "messages": [
            {"role": "system", "content": sys_text},
            {"role": "user", "content": prompt},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
    }

    # Use tuple timeout: (connect_seconds, read_seconds) — fast connect, generous read
    req_timeout = (15, timeout)

    try:
        resp = requests.post(endpoint, headers=headers, json=payload, timeout=req_timeout)
        # Automatic failover: try every NVIDIA_FALLBACK_MODELS on 410/404
        if resp.status_code in (410, 404) and prov == "nvidia":
            current_model = payload["model"]
            for fallback in NVIDIA_FALLBACK_MODELS:
                if fallback == current_model:
                    continue
                logger.warning(f"NVIDIA model '{current_model}' returned {resp.status_code}. Trying '{fallback}'...")
                payload["model"] = fallback
                resp = requests.post(endpoint, headers=headers, json=payload, timeout=req_timeout)
                if resp.status_code == 200:
                    break

        if resp.status_code != 200:
            raise RuntimeError(f"{prov.upper()} API returned status {resp.status_code}: {resp.text}")
        data = resp.json()
        choices = data.get("choices", [])
        if choices:
            msg = choices[0].get("message", {})
            content = msg.get("content")
            # If content is None or empty, check reasoning_content (Kimi, DeepSeek, etc.)
            if not content and msg.get("reasoning_content"):
                content = msg.get("reasoning_content")
            # Or if legacy completions text format
            if not content and choices[0].get("text"):
                content = choices[0].get("text")
            return (content or "").strip()
        return ""
    except requests.RequestException as e:
        raise RuntimeError(f"Failed to communicate with {prov.upper()} endpoint: {e}")


def call_vision_llm(
    image_b64: str,
    mime_type: str = "image/png",
    prompt: str = (
        "Extract ALL clinical text, patient demographics, vital signs, and laboratory/investigation "
        "values (with units and reference ranges) from this medical image. Flag any abnormal values. "
        "Use plain Unicode symbols (≥, ≤, ±), never LaTeX $."
    ),
    max_tokens: int = 2400,
    timeout: int = 60,
) -> Dict[str, str]:
    """
    Multimodal Image-to-Text extraction using free VLM endpoints with automatic failover:
    1. NVIDIA NIM (`nvidia/nemotron-3.5-super-vl-120b-a12b`)
    2. Google Gemini (`gemini-2.5-flash`)
    Returns dict with `text`, `provider`, `model`.
    """
    cfg = load_llm_config()
    nvidia_key = cfg.get("nvidia_api_key") or os.environ.get("NVIDIA_NIM_API_KEY") or os.environ.get("NVIDIA_API_KEY")
    gemini_key = cfg.get("gemini_api_key") or os.environ.get("GEMINI_API_KEY")

    # Strip optional data URL prefix if caller included it
    clean_b64 = image_b64.split(",", 1)[1] if "," in image_b64 and image_b64.startswith("data:") else image_b64
    errors: List[str] = []

    if nvidia_key and str(nvidia_key).strip():
        model = "nvidia/nemotron-3.5-super-vl-120b-a12b"
        try:
            resp = requests.post(
                API_ENDPOINTS["nvidia"],
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {str(nvidia_key).strip()}"},
                json={
                    "model": model,
                    "messages": [
                        {
                            "role": "user",
                            "content": [
                                {"type": "text", "text": prompt},
                                {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{clean_b64}"}},
                            ],
                        }
                    ],
                    "temperature": 0.1,
                    "max_tokens": max_tokens,
                },
                timeout=(15, timeout),
            )
            if resp.status_code == 200:
                msg = resp.json().get("choices", [{}])[0].get("message", {})
                text = (msg.get("content") or "").strip()
                if text:
                    return {"text": text, "provider": "nvidia", "model": model}
                errors.append("nvidia returned empty content")
            else:
                errors.append(f"nvidia HTTP {resp.status_code}: {resp.text[:160]}")
        except Exception as exc:
            errors.append(f"nvidia error: {exc}")

    if gemini_key and str(gemini_key).strip():
        model = "gemini-2.5-flash"
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={str(gemini_key).strip()}"
            resp = requests.post(
                url,
                json={
                    "contents": [
                        {
                            "role": "user",
                            "parts": [
                                {"text": prompt},
                                {"inline_data": {"mime_type": mime_type, "data": clean_b64}},
                            ],
                        }
                    ],
                    "generationConfig": {"temperature": 0.1, "maxOutputTokens": max_tokens},
                },
                timeout=(15, timeout),
            )
            if resp.status_code == 200:
                parts = resp.json().get("candidates", [{}])[0].get("content", {}).get("parts", [])
                if parts and parts[0].get("text"):
                    return {"text": parts[0]["text"].strip(), "provider": "gemini", "model": model}
                errors.append("gemini returned empty parts")
            else:
                errors.append(f"gemini HTTP {resp.status_code}: {resp.text[:160]}")
        except Exception as exc:
            errors.append(f"gemini error: {exc}")

    raise RuntimeError("Vision extraction failed: " + (" | ".join(errors) or "No vision provider key configured."))


def transcribe_audio(
    audio_bytes: bytes,
    filename: str = "recording.webm",
    mime_type: str = "audio/webm",
    timeout: int = 45,
) -> Dict[str, str]:
    """
    Transcribe clinical voice audio using Groq Whisper (`whisper-large-v3-turbo`).
    Returns dict with `text`, `provider`, `model`.
    """
    cfg = load_llm_config()
    groq_key = cfg.get("groq_api_key") or os.environ.get("GROQ_API_KEY")
    if not groq_key or not str(groq_key).strip():
        raise ValueError("Groq API key not configured for Whisper speech-to-text.")

    model = "whisper-large-v3-turbo"
    resp = requests.post(
        "https://api.groq.com/openai/v1/audio/transcriptions",
        headers={"Authorization": f"Bearer {str(groq_key).strip()}"},
        files={"file": (filename, audio_bytes, mime_type)},
        data={
            "model": model,
            "prompt": "Clinical medical consultation, vitals, SpO2, BP, HbA1c, FBC, malaria, NSTG.",
        },
        timeout=(15, timeout),
    )
    if resp.status_code != 200:
        raise RuntimeError(f"Groq Whisper error ({resp.status_code}): {resp.text[:200]}")
    text = (resp.json().get("text") or "").strip()
    return {"text": text, "provider": "groq", "model": model}


def _chunk_text_for_tts(text: str, max_chars: int = 180) -> List[str]:
    """Split text into sentence-aware chunks small enough for Groq Orpheus TTS (avoids HTTP 413)."""
    import re as _re

    sentences = _re.split(r"(?<=[.!?])\s+", text.strip())
    chunks: List[str] = []
    current = ""
    for sent in sentences:
        sent = sent.strip()
        if not sent:
            continue
        if len(sent) > max_chars:
            # Hard-split overly long sentences on whitespace
            words = sent.split()
            for w in words:
                candidate = f"{current} {w}".strip() if current else w
                if len(candidate) <= max_chars:
                    current = candidate
                else:
                    if current:
                        chunks.append(current)
                    current = w
        elif not current:
            current = sent
        elif len(current) + 1 + len(sent) <= max_chars:
            current = f"{current} {sent}"
        else:
            chunks.append(current)
            current = sent
    if current:
        chunks.append(current)
    return chunks


def _concatenate_wav_chunks(wav_list: List[bytes]) -> bytes:
    """Concatenate multiple WAV byte buffers sharing compatible PCM headers into a single WAV."""
    import io
    import wave

    if len(wav_list) == 1:
        return wav_list[0]

    out_buf = io.BytesIO()
    params = None
    with wave.open(out_buf, "wb") as out_wav:
        for raw in wav_list:
            with wave.open(io.BytesIO(raw), "rb") as in_wav:
                if params is None:
                    params = in_wav.getparams()
                    out_wav.setparams(params)
                out_wav.writeframes(in_wav.readframes(in_wav.getnframes()))
    return out_buf.getvalue()


def synthesize_speech(
    text: str,
    voice: str = "en-NG-EzinneNeural",
    timeout: int = 30,
) -> Tuple[bytes, str]:
    """
    Convert clinical text into natural neural AI speech audio.
    Priority:
      1. `edge_tts` Nigerian English neural voice (`en-NG-EzinneNeural` / `en-NG-AbeoNeural`)
      2. Chunked Groq Orpheus Neural TTS (`canopylabs/orpheus-v1-english`) with WAV concatenation
    Returns (audio_bytes, content_type).
    """
    clean_text = " ".join(str(text or "").split())[:2400]
    if not clean_text:
        raise ValueError("Text for speech synthesis cannot be empty.")

    voice_map = {
        "ezinne": "en-NG-EzinneNeural",
        "abeo": "en-NG-AbeoNeural",
        "diana": "en-NG-EzinneNeural",
        "autumn": "en-NG-EzinneNeural",
        "hannah": "en-NG-EzinneNeural",
    }
    edge_voice = voice_map.get((voice or "").lower(), voice if "Neural" in (voice or "") else "en-NG-EzinneNeural")
    errors: List[str] = []

    # 1. Preferred: edge-tts Nigerian English neural voice (free, clear, zero 413 payload limits)
    try:
        import asyncio
        import edge_tts

        async def _edge() -> bytes:
            comm = edge_tts.Communicate(clean_text, edge_voice)
            chunks: List[bytes] = []
            async for chunk in comm.stream():
                if chunk.get("type") == "audio":
                    chunks.append(chunk["data"])
            return b"".join(chunks)

        audio = asyncio.run(_edge())
        if audio:
            return audio, "audio/mpeg"
        errors.append("edge-tts returned empty audio")
    except ImportError:
        errors.append("edge-tts not installed")
    except Exception as exc:
        errors.append(f"edge-tts error: {exc}")

    # 2. Fallback: Chunked Groq Orpheus Neural TTS with WAV concatenation
    cfg = load_llm_config()
    groq_key = cfg.get("groq_api_key") or os.environ.get("GROQ_API_KEY")
    if groq_key and str(groq_key).strip():
        groq_voice = voice.lower() if (voice or "").lower() in {"autumn", "diana", "hannah", "austin", "daniel", "troy"} else "diana"
        wav_chunks: List[bytes] = []
        try:
            for part in _chunk_text_for_tts(clean_text, max_chars=180):
                resp = requests.post(
                    "https://api.groq.com/openai/v1/audio/speech",
                    headers={
                        "Authorization": f"Bearer {str(groq_key).strip()}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": "canopylabs/orpheus-v1-english",
                        "input": part,
                        "voice": groq_voice,
                        "response_format": "wav",
                    },
                    timeout=(10, timeout),
                )
                if resp.status_code != 200 or not resp.content:
                    raise RuntimeError(f"Groq Orpheus HTTP {resp.status_code}: {resp.text[:160]}")
                wav_chunks.append(resp.content)
            if wav_chunks:
                return _concatenate_wav_chunks(wav_chunks), "audio/wav"
        except Exception as exc:
            errors.append(f"Groq Orpheus chunked error: {exc}")

    raise RuntimeError("Neural TTS unavailable: " + " | ".join(errors))


# Legacy compatibility functions for Module 3 (medical_chatbot / agent_coordinator)
def get_llm_instance(model_name: str):
    """LangChain compatibility helper."""
    try:
        from langchain_mistralai.chat_models import ChatMistralAI
        from langchain_nvidia_ai_endpoints import ChatNVIDIA
        cfg = load_llm_config()
        if "nvidia" in model_name or "step" in model_name:
            k = cfg.get("nvidia_api_key") or os.environ.get("NVIDIA_NIM_API_KEY")
            return ChatNVIDIA(api_key=k, model=model_name)
        k = cfg.get("mistral_api_key") or os.environ.get("MISTRAL_API_KEY")
        return ChatMistralAI(api_key=k, model=model_name)
    except Exception as e:
        logger.warning(f"LangChain instance initialization bypassed ({e}). Using direct HTTP API.")
        return None


def get_crewai_llm(model_name: str):
    """CrewAI compatibility helper."""
    try:
        from crewai import LLM as CrewAILLM
        cfg = load_llm_config()
        if "nvidia" in model_name or "step" in model_name:
            k = cfg.get("nvidia_api_key") or os.environ.get("NVIDIA_NIM_API_KEY")
            return CrewAILLM(model=f"nvidia_nim/{model_name}", api_key=k)
        k = cfg.get("mistral_api_key") or os.environ.get("MISTRAL_API_KEY")
        return CrewAILLM(model=f"mistral/{model_name}", api_key=k)
    except Exception as e:
        logger.warning(f"CrewAI LLM initialization bypassed ({e}). Using direct HTTP API.")
        return None
