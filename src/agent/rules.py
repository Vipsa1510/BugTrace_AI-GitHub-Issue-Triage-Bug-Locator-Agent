"""A simple rule-based stand-in for the model.

It has two jobs: it is the baseline that the model has to beat in the evaluation,
and it lets you run the whole graph without Ollama (mode="rules").
"""
from __future__ import annotations

import re

from src.agent.schemas import Classification, Diagnosis

COMPONENT_WORDS = {
    "shell-completion": ["completion", "zsh", "bash", "fish", "tab"],
    "testing": ["clirunner", "invoke", "test result"],
    "help-formatting": ["formatter", "write_usage", "wrap"],
    "terminal-ui": ["prompt", "confirm", "pager", "progress", "style"],
    "param-types": ["click.path", "choice", "paramtype", "parameter type"],
    "decorators": ["version_option", "decorator"],
    "streams-utils": ["echo", "open_file", "stdin", "stdout", "glob"],
    "parser": ["nargs", "command line"],
}
NOT_NAMES = {"cli", "main", "print", "str", "int", "self", "pathlib", "readline", "repr"}


def classify(title: str, body: str) -> Classification:
    text = f"{title}\n{body}"
    low = text.lower()
    if re.search(r"\w+(Error|Exception)\b|traceback|crash|hang", text):
        category, severity = "crash", "high"
    elif re.match(r"\s*(how|can i|is it possible|feature|please add)\b", low):
        category, severity = "not_a_bug", "low"
    elif "windows" in low or "macos" in low:
        category, severity = "platform", "medium"
    else:
        category, severity = "wrong_behavior", "medium"

    counts = {c: sum(low.count(w) for w in ws) for c, ws in COMPONENT_WORDS.items()}
    best = max(counts, key=counts.get)
    component = best if counts[best] else "command-core"

    code = " ".join(re.findall(r"`([^`]+)`", text))
    names = re.findall(r"([A-Za-z_]\w*)\s*\(", code) + re.findall(r"\.([A-Za-z_]\w+)", code)
    names += re.findall(r"\b([a-z]+_[a-z_]+)\b", text)
    symbols = [n for n in dict.fromkeys(names) if n not in NOT_NAMES and not n.endswith("Error")]
    words = re.findall(r"[a-z]{5,}", title.lower())
    return Classification(
        category=category,
        severity=severity,
        component=component,
        symbols=symbols[:5],
        keywords=words[:5],
    )


def diagnose(candidates: list[dict]) -> Diagnosis:
    best = candidates[0]
    return Diagnosis(
        target_file=best["file"],
        reason=f"Highest search score ({best['score']}).",
        confidence="low",
    )
