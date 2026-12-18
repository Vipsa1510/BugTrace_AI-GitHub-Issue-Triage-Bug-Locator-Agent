"""Shared settings, the Ollama model and the Langfuse callback handler."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "gemma3:4b")
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
NUM_CTX = 8192
RECURSION_LIMIT = 6  # capstone rule: a run may use at most 6 graph steps

REPO_DIR = ROOT / "data" / "repos" / "click"
WORKTREES_DIR = ROOT / "data" / "repos" / "worktrees"
OUTPUT_DIR = ROOT / "outputs"


def get_llm():
    from langchain_ollama import ChatOllama

    options = dict(
        model=OLLAMA_MODEL,
        base_url=OLLAMA_BASE_URL,
        num_ctx=NUM_CTX,
        temperature=0,
        seed=42,
    )
    if OLLAMA_MODEL.startswith("qwen3"):
        options["reasoning"] = False  # skip the long <think> block
    return ChatOllama(**options)


def check_ollama() -> None:
    """Stop early with a clear message if Ollama or the model is missing."""
    import httpx

    try:
        answer = httpx.get(f"{OLLAMA_BASE_URL}/api/tags", timeout=10)
        models = [m["name"] for m in answer.json()["models"]]
    except (httpx.HTTPError, ValueError, KeyError):
        raise SystemExit(f"Ollama does not answer at {OLLAMA_BASE_URL}. Start the Ollama app first.")
    if OLLAMA_MODEL not in models and f"{OLLAMA_MODEL}:latest" not in models:
        raise SystemExit(f"Model not found. Run: ollama pull {OLLAMA_MODEL}")


def langfuse_enabled() -> bool:
    return bool(os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY"))


def run_config(session_id: str, tags: list[str], **metadata) -> dict:
    """LangChain config for one run. Adds Langfuse tracing when keys are set."""
    config: dict = {
        "recursion_limit": RECURSION_LIMIT,
        "run_name": "issue-triage",
        "metadata": {
            "langfuse_session_id": session_id,
            "langfuse_tags": tags,
            **metadata,
        },
    }
    if langfuse_enabled():
        from langfuse.langchain import CallbackHandler

        config["callbacks"] = [CallbackHandler()]
    return config


def flush_langfuse() -> None:
    if langfuse_enabled():
        from langfuse import get_client

        get_client().flush()
