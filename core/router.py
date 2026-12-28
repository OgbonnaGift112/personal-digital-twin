import os
import socket
import requests
from pathlib import Path
from dotenv import load_dotenv

import os
import streamlit as st

def _get_env(name: str, default: str = "") -> str:
    val = os.getenv(name, "")
    if not val:
        try:
            val = st.secrets.get(name, "")
        except Exception:
            val = ""
    return val or default

# Always load .env from the project root
ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(ENV_PATH)

GEMINI_API_KEY = _get_env("GEMINI_API_KEY")
GROQ_API_KEY = _get_env("GROQ_API_KEY")

GEMINI_FAST_MODEL = _get_env("GEMINI_FAST_MODEL", "gemini-2.5-flash")
GEMINI_HEAVY_MODEL = _get_env("GEMINI_HEAVY_MODEL", "gemini-helium")

GROQ_MODEL = _get_env("GROQ_MODEL", "openai/gpt-oss-120b")

OLLAMA_MODEL = _get_env("OLLAMA_MODEL", "llama3.2:1b")
OLLAMA_HOST = _get_env("OLLAMA_HOST", "http://localhost:11434").rstrip("/")

# Task-based routing table (first working provider/model wins)
TASK_ROUTES = {
    # Quick chats, timers, triage, simple summaries
    "light":   [("gemini", GEMINI_FAST_MODEL), ("groq", GROQ_MODEL), ("ollama", OLLAMA_MODEL)],
    # Coding, debugging, ML validation, deep reasoning, weekly reviews
    "heavy":   [("gemini", GEMINI_HEAVY_MODEL), ("groq", GROQ_MODEL), ("gemini", GEMINI_FAST_MODEL), ("ollama", OLLAMA_MODEL)],
    # Screenshots / multimodal tasks
    "vision":  [("gemini", GEMINI_HEAVY_MODEL), ("gemini", GEMINI_FAST_MODEL)],
    # Force 100% offline / private local execution
    "offline": [("ollama", OLLAMA_MODEL)],
}


def is_online(timeout: float = 2.0) -> bool:
    """Fast connectivity check without burning mobile data."""
    try:
        with socket.create_connection(("8.8.8.8", 53), timeout=timeout):
            return True
    except OSError:
        return False


def _call_groq(prompt: str, system: str, model: str) -> str:
    from groq import Groq
    client = Groq(api_key=GROQ_API_KEY)
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})

    resp = client.chat.completions.create(
        model=model,
        messages=messages,
    )
    return resp.choices[0].message.content.strip()


def _call_gemini(prompt: str, system: str, model: str) -> str:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=GEMINI_API_KEY)
    config = types.GenerateContentConfig(
        system_instruction=system if system else None
    )
    resp = client.models.generate_content(
        model=model,
        contents=prompt,
        config=config,
    )
    return (resp.text or "").strip()


def _call_ollama(prompt: str, system: str, model: str) -> str:
    url = f"{OLLAMA_HOST}/api/generate"
    payload = {
        "model": model,
        "prompt": f"{system}\n\n{prompt}" if system else prompt,
        "stream": False,
    }
    resp = requests.post(url, json=payload, timeout=120)
    resp.raise_for_status()
    return resp.json().get("response", "").strip()


def ask_llm(prompt: str, system: str = "", task: str = "light") -> dict:
    """
    Task-based Hybrid Brain.
    task: 'light' | 'heavy' | 'vision' | 'offline'
    Returns: {'provider': str, 'model': str, 'task': str, 'text': str}
    """
    online = is_online()
    route = TASK_ROUTES["offline"] if (task == "offline" or not online) else TASK_ROUTES.get(task, TASK_ROUTES["light"])

    errors = []
    for provider, model in route:
        try:
            if provider == "gemini" and GEMINI_API_KEY:
                return {"provider": "gemini", "model": model, "task": task, "text": _call_gemini(prompt, system, model)}
            if provider == "groq" and GROQ_API_KEY:
                return {"provider": "groq", "model": model, "task": task, "text": _call_groq(prompt, system, model)}
            if provider == "ollama":
                return {"provider": "ollama", "model": model, "task": task, "text": _call_ollama(prompt, system, model)}
        except Exception as e:
            errors.append(f"{provider}/{model}: {e}")

    return {
        "provider": "none",
        "model": "none",
        "task": task,
        "text": f"[Router Error] Online={online}. Details: {' | '.join(errors) or 'No API keys set in .env and Ollama is not running.'}",
    }


if __name__ == "__main__":
    print(f"Internet status: {'ONLINE' if is_online() else 'OFFLINE'}\n")

    print("--- Testing LIGHT task ---")
    light = ask_llm("Reply in one short sentence confirming light routing works.", task="light")
    print(f"Provider: {light['provider']} ({light['model']})")
    print(f"Response: {light['text']}\n")

    print("--- Testing HEAVY task ---")
    heavy = ask_llm("Reply in one short sentence confirming heavy routing works.", task="heavy")
    print(f"Provider: {heavy['provider']} ({heavy['model']})")
    print(f"Response: {heavy['text']}")