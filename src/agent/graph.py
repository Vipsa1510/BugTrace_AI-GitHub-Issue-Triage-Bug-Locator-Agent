"""LangGraph workflow: conditional router + retry.

classify -> crash_search | symbol_search -> (broad_search) -> diagnose -> draft
        \\-> draft (not a bug)             retry, when too few files were found
"""
from __future__ import annotations

import json
import os
import re
import sys
from contextlib import AsyncExitStack
from pathlib import Path
from typing import Any, TypedDict

from langchain_core.runnables import RunnableConfig
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.tools import load_mcp_tools
from langgraph.graph import END, START, StateGraph

from src import prompts
from src.agent import rules
from src.agent.schemas import COMPONENTS, Classification, Diagnosis
from src.config import OUTPUT_DIR, ROOT, get_llm, run_config

MIN_CANDIDATES = 3  # with fewer files than this, retry with a broader search
EXCEPTION = re.compile(r"\b[A-Z]\w*(?:Error|Exception)\b|\bTraceback\b")
ALLOWED_TOOLS = ("git_log", "git_show", "search_code_symbol", "draft_issue_json")


class TriageState(TypedDict, total=False):
    issue_id: str
    title: str
    body: str
    classification: dict
    candidates: list[dict]
    commits: list[str]
    diagnosis: dict
    report: dict
    path: list[str]  # the nodes that ran, for the UI and the evaluation
    warnings: list[str]


def tool_text(result: Any) -> str:
    """MCP tools return content blocks. Join the text parts."""
    if isinstance(result, str):
        return result
    return "\n".join(b["text"] for b in result if b.get("type") == "text")


def tool_json(result: Any) -> Any:
    text = tool_text(result)
    return json.loads(text) if text.strip() else []


def build_graph(tools: dict[str, Any], repo: Path, llm=None, enable_retry: bool = True):
    """llm=None uses the rules in rules.py in place of a model."""

    async def ask(schema, prompt: str, config: RunnableConfig):
        """Ask for JSON that fits the schema. Try twice, because small models slip."""
        model = llm.with_structured_output(schema, method="json_schema")
        try:
            answer = await model.ainvoke(prompt, config)
        except (ValueError, TypeError):  # covers parsing and validation errors
            answer = None
        if answer is None:
            answer = await model.ainvoke(prompt + "\n\nAnswer with valid JSON only.", config)
        return answer

    def step(state: TriageState, name: str, **update) -> dict:
        return {**update, "path": state.get("path", []) + [name]}

    async def classify(state: TriageState, config: RunnableConfig):
        if llm is None:
            result = rules.classify(state["title"], state["body"])
        else:
            listing = "\n".join(f"- {k}: {v}" for k, v in COMPONENTS.items())
            prompt = prompts.render(
                "triage-classify",
                components=listing,
                title=state["title"],
                body=state["body"][:6000],
            )
            result = await ask(Classification, prompt, config)
        data = result.model_dump()
        # "click.prompt()" -> "prompt"
        names = [re.sub(r"\(.*", "", s).strip("`@ ").split(".")[-1] for s in data["symbols"]]
        data["symbols"] = [n for n in dict.fromkeys(names) if n][:5]
        data["keywords"] = data["keywords"][:5]
        warnings = []
        if data["category"] == "not_a_bug" and EXCEPTION.search(f"{state['title']}\n{state['body']}"):
            # A small model sometimes dismisses a real crash. Dropping a bug costs more
            # than searching once too often, so a named exception always gets a search.
            data["category"] = "crash"
            warnings.append("model said not_a_bug, but the report names an exception")
        return step(state, "classify", classification=data, warnings=warnings)

    def route_by_category(state: TriageState) -> str:
        category = state["classification"]["category"]
        if category == "not_a_bug":
            return "draft"
        return "crash_search" if category == "crash" else "symbol_search"

    async def crash_search(state: TriageState, config: RunnableConfig):
        """For crashes: functions in the traceback come first, then the symbols."""
        frames = re.findall(r'File "[^"]+", line \d+, in (\w+)', state["body"])
        symbols = list(dict.fromkeys(frames[::-1] + state["classification"]["symbols"]))
        return step(state, "crash_search", candidates=await search(symbols, False, config))

    async def symbol_search(state: TriageState, config: RunnableConfig):
        symbols = state["classification"]["symbols"]
        return step(state, "symbol_search", candidates=await search(symbols, False, config))

    async def broad_search(state: TriageState, config: RunnableConfig):
        c = state["classification"]
        terms = c["symbols"] + c["keywords"] + c["component"].split("-")
        found = await search(terms, True, config)
        first = state["candidates"]  # exact matches stay on top
        known = {x["file"] for x in first}
        merged = (first + [x for x in found if x["file"] not in known])[:6]
        return step(state, "broad_search", candidates=merged)

    async def search(symbols: list[str], broad: bool, config: RunnableConfig) -> list[dict]:
        if not symbols:
            return []
        args = {"symbols": symbols[:10], "broad": broad}
        return tool_json(await tools["search_code_symbol"].ainvoke(args, config))

    def route_after_search(state: TriageState) -> str:
        if enable_retry and len(state["candidates"]) < MIN_CANDIDATES:
            return "broad_search"
        return "diagnose"

    async def related_commits(state: TriageState, config: RunnableConfig) -> list[str]:
        """Find up to two recent commits that mention the same symbols."""
        args = {"repo_path": str(repo), "max_count": 40}
        log = tool_text(await tools["git_log"].ainvoke(args, config))
        entries = re.findall(r"Commit: '?([0-9a-f]{7,40}).*?\nMessage: (.*?)(?=\n\nCommit: |\Z)", log, re.S)
        c = state["classification"]
        words = {w.lower() for w in c["symbols"] + c["keywords"] if len(w) > 4}
        commits = []
        for sha, message in entries:
            if any(w in message.lower() for w in words):
                show = {"repo_path": str(repo), "revision": sha}
                diff = tool_text(await tools["git_show"].ainvoke(show, config))
                files = re.findall(r"^\+\+\+ (?:b/)?(\S+\.py)$", diff, re.M)
                commits.append(f"{sha[:8]} {message.strip().splitlines()[0]} | {', '.join(files[:4])}")
            if len(commits) == 2:
                break
        return commits

    async def diagnose(state: TriageState, config: RunnableConfig):
        candidates = state["candidates"]
        if not candidates:
            return step(state, "diagnose", commits=[], diagnosis={})
        commits = await related_commits(state, config)
        if llm is None:
            found = rules.diagnose(candidates).model_dump()
            return step(state, "diagnose", commits=commits, diagnosis=found)
        blocks = []
        for c in candidates:
            hits = "\n".join(f"  line {h['line']}: {h['text']}  ({h['why']})" for h in c["hits"][:4])
            blocks.append(f"{c['file']}\n{hits}")
        prompt = prompts.render(
            "triage-diagnose",
            title=state["title"],
            body=state["body"][:6000],
            component=state["classification"]["component"],
            candidates="\n".join(blocks),
            commits="\n".join(commits) or "none",
        )
        result = await ask(Diagnosis, prompt, config)
        warnings = list(state.get("warnings", []))
        allowed = [c["file"] for c in candidates]
        if result.target_file not in allowed:
            # Guard against invented paths: accept a matching file name, or use the top hit.
            same = [f for f in allowed if Path(f).name == Path(result.target_file).name]
            warnings.append(f"model named an unknown file: {result.target_file}")
            result.target_file = same[0] if same else allowed[0]
            result.confidence = "low"
        return step(
            state, "diagnose", commits=commits, diagnosis=result.model_dump(), warnings=warnings
        )

    async def draft(state: TriageState, config: RunnableConfig):
        c, d = state["classification"], state.get("diagnosis") or {}
        chosen = next((x for x in state.get("candidates", []) if x["file"] == d.get("target_file")), None)
        evidence = [f"{chosen['file']}:{h['line']} {h['text']}" for h in chosen["hits"][:4]] if chosen else []
        missing = "Not a bug report." if c["category"] == "not_a_bug" else "No matching code was found."
        report = {
            "issue_id": state["issue_id"],
            "title": state["title"],
            "category": c["category"],
            "severity": c["severity"],
            "component": c["component"],
            "target_file": d.get("target_file"),
            "reason": d.get("reason", missing),
            "confidence": d.get("confidence", "low"),
            "evidence": evidence + [f"commit {x}" for x in state.get("commits", [])],
        }
        saved = tool_json(await tools["draft_issue_json"].ainvoke({"report": report}, config))
        return step(state, "draft", report=saved)

    graph = StateGraph(TriageState)
    for node in (classify, crash_search, symbol_search, broad_search, diagnose, draft):
        graph.add_node(node.__name__, node)
    graph.add_edge(START, "classify")
    graph.add_conditional_edges("classify", route_by_category, ["crash_search", "symbol_search", "draft"])
    for node in ("crash_search", "symbol_search"):
        graph.add_conditional_edges(node, route_after_search, ["broad_search", "diagnose"])
    graph.add_edge("broad_search", "diagnose")
    graph.add_edge("diagnose", "draft")
    graph.add_edge("draft", END)
    

    return graph.compile()
    


async def run_triage(
    title: str,
    body: str,
    repo: Path,
    issue_id: str = "demo",
    mode: str = "llm",
    enable_retry: bool = True,
    follow_calls: bool = True,
    session_id: str = "local",
    output_dir: Path = OUTPUT_DIR,
    llm=None,
) -> TriageState:
    """Run one bug report through the graph. mode is "llm" or "rules"."""
    repo = Path(repo).resolve()
    if not (repo / ".git").exists():
        raise FileNotFoundError(f"{repo} is not a Git repository. Run: python -m data.setup_repo")
    if mode == "llm" and llm is None:
        llm = get_llm()

    client = MultiServerMCPClient(
        {
            "git": {
                "transport": "stdio",
                "command": sys.executable,
                "args": ["-m", "mcp_server_git", "--repository", str(repo)],
                "env": {**os.environ, "PYTHONIOENCODING": "utf-8"},
            },
            "triage": {
                "transport": "stdio",
                "command": sys.executable,
                "args": [str(ROOT / "src" / "agent" / "mcp_server.py")],
                "env": {
                    **os.environ,
                    "TRIAGE_REPO": str(repo),
                    "TRIAGE_OUTPUT": str(output_dir),
                    "TRIAGE_FOLLOW_CALLS": "1" if follow_calls else "0",
                    "PYTHONIOENCODING": "utf-8",
                    "FASTMCP_LOG_LEVEL": "WARNING",
                },
            },
        }
    )
    async with AsyncExitStack() as stack:
        tools: dict[str, Any] = {}
        for server in ("git", "triage"):
            session = await stack.enter_async_context(client.session(server))
            for tool in await load_mcp_tools(session):
                if tool.name in ALLOWED_TOOLS:  # the Git server offers more than we need
                    tools[tool.name] = tool
        graph = build_graph(tools, repo, llm if mode == "llm" else None, enable_retry)
        config = run_config(session_id, ["issue-triage", mode], issue_id=issue_id)
        start: TriageState = {"issue_id": issue_id, "title": title, "body": body, "path": []}
        return await graph.ainvoke(start, config)