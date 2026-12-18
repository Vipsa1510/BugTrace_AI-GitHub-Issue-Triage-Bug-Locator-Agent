"""Fast tests with a scripted model. They need Git, but not Ollama or Langfuse."""
from __future__ import annotations

import asyncio
import json
import subprocess

import pytest

from src import prompts
from src.agent.graph import run_triage
from src.agent.schemas import Classification, Diagnosis


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    (root / "src").mkdir(parents=True)
    (root / "src" / "api.py").write_text(
        "from .impl import write_rows\n\ndef export_table(rows):\n    return write_rows(rows)\n"
    )
    (root / "src" / "impl.py").write_text("def write_rows(rows):\n    return rows[0]\n")
    (root / "src" / "colors.py").write_text("def paint(text):\n    return text\n")
    run = ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run([*run, "init", "-q"], check=True)
    subprocess.run([*run, "add", "."], check=True)
    subprocess.run([*run, "commit", "-qm", "add export_table"], check=True)
    return root


class ScriptedModel:
    def __init__(self, classification: dict, target: str = "src/impl.py"):
        base = {"category": "crash", "severity": "high", "component": "streams-utils"}
        self.answers = {
            Classification: Classification(**{**base, **classification}),
            Diagnosis: Diagnosis(target_file=target, reason="test", confidence="high"),
        }

    def with_structured_output(self, schema, **_):
        answer = self.answers[schema]

        class Model:
            async def ainvoke(self, prompt, config=None):
                return answer.model_copy()

        return Model()


def triage(repo, tmp_path, model, **kwargs):
    return asyncio.run(
        run_triage("Export fails", "IndexError", repo, llm=model, output_dir=tmp_path / "out", **kwargs)
    )


def test_finds_helper_behind_public_function(repo, tmp_path):
    state = triage(repo, tmp_path, ScriptedModel({"symbols": ["export_table()"]}))
    assert state["report"]["target_file"] == "src/impl.py"
    assert state["path"][:2] == ["classify", "crash_search"]
    assert state["commits"] and "add export_table" in state["commits"][0]
    assert json.loads((tmp_path / "out" / "demo.json").read_text())["severity"] == "high"


def test_retry_when_symbol_is_unknown(repo, tmp_path):
    model = ScriptedModel({"category": "wrong_behavior", "symbols": ["nope"], "keywords": ["rows"]})
    state = triage(repo, tmp_path, model)
    assert state["path"] == ["classify", "symbol_search", "broad_search", "diagnose", "draft"]
    assert state["report"]["target_file"] == "src/impl.py"


def test_without_retry_nothing_is_found(repo, tmp_path):
    state = triage(repo, tmp_path, ScriptedModel({"symbols": ["nope"]}), enable_retry=False)
    assert state["report"]["target_file"] is None


def test_question_skips_the_search(repo, tmp_path):
    model = ScriptedModel({"category": "not_a_bug"})
    run = run_triage("How do I export?", "Is there a guide?", repo, llm=model, output_dir=tmp_path / "out")
    assert asyncio.run(run)["path"] == ["classify", "draft"]


def test_named_exception_is_never_dismissed(repo, tmp_path):
    model = ScriptedModel({"category": "not_a_bug", "symbols": ["export_table"]})
    state = triage(repo, tmp_path, model)  # the report names an IndexError
    assert state["report"]["category"] == "crash"
    assert state["report"]["target_file"] == "src/impl.py"
    assert state["warnings"]


def test_invented_file_is_replaced(repo, tmp_path):
    state = triage(repo, tmp_path, ScriptedModel({"symbols": ["export_table"]}, target="made/up.py"))
    assert state["report"]["target_file"] == "src/api.py"
    assert state["report"]["confidence"] == "low"
    assert state["warnings"]


def test_braces_in_a_report_are_left_alone(monkeypatch):
    monkeypatch.setattr(prompts, "langfuse_enabled", lambda: False)
    text = prompts.render("triage-classify", title="{body}", body="{x: 1}", components="c")
    assert "Title: {body}" in text and "{x: 1}" in text