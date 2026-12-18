"""Local FastMCP server with the two custom tools of the agent.

The graph starts it over stdio. The repository and the output folder come from
environment variables, so the model can never point a tool at another folder.
"""
from __future__ import annotations

import ast
import os
import re
import sys
from functools import lru_cache
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fastmcp import FastMCP  # noqa: E402

from src.agent.schemas import IssueReport  # noqa: E402

REPO = Path(os.environ["TRIAGE_REPO"]).resolve()
OUTPUT = Path(os.environ["TRIAGE_OUTPUT"]).resolve()
FOLLOW_CALLS = os.getenv("TRIAGE_FOLLOW_CALLS", "1") == "1"
SKIPPED_DIRS = {"tests", "test", "docs", "examples", "build", "dist", "venv", "node_modules"}

mcp = FastMCP("issue-triage-tools")


@lru_cache(maxsize=1)
def load_code() -> dict[str, tuple[list[str], list[ast.AST]]]:
    """path -> (lines, every function and class node) for the library's files."""
    code = {}
    for path in sorted(REPO.rglob("*.py")):
        relative = path.relative_to(REPO)
        if any(p in SKIPPED_DIRS or p.startswith(".") for p in relative.parts[:-1]):
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        kinds = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
        nodes = [n for n in ast.walk(tree) if isinstance(n, kinds)]
        code[relative.as_posix()] = (text.splitlines(), nodes)
    return code


def called_names(node: ast.AST) -> set[str]:
    names = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Call):
            if isinstance(child.func, ast.Name):
                names.add(child.func.id)
            elif isinstance(child.func, ast.Attribute):
                names.add(child.func.attr)
    return names


def exact_search(symbols: list[str]) -> dict[str, dict]:
    """Definitions with exactly this name, plus the helpers they call in other files."""
    code = load_code()
    found: dict[str, dict] = {}

    def add(path: str, line: int, score: int, why: str) -> None:
        entry = found.setdefault(path, {"file": path, "score": 0, "hits": []})
        if all(hit["line"] != line for hit in entry["hits"]):
            entry["score"] += score
            text = code[path][0][line - 1].strip()[:120]
            entry["hits"].append({"line": line, "text": text, "why": why})

    for symbol in symbols:
        for path, (_, nodes) in code.items():
            # Keep the last one of several @overload definitions.
            same = [n for n in nodes if n.name == symbol]
            if not same:
                continue
            node = same[-1]
            add(path, node.lineno, 10, f"defines {symbol}")
            if not FOLLOW_CALLS or isinstance(node, ast.ClassDef):
                continue
            for name in called_names(node):
                homes = [
                    (p, n.lineno)
                    for p, (_, ns) in code.items()
                    for n in ns
                    if n.name == name and p != path
                ]
                if len({p for p, _ in homes}) == 1:  # skip common method names
                    add(homes[-1][0], homes[-1][1], 2, f"called by {symbol}")
    return found


def broad_search(terms: list[str]) -> dict[str, dict]:
    """Case-insensitive search for parts of names, used for the retry."""
    words = {
        w
        for t in terms
        for w in re.split(r"[^a-z0-9]+", re.sub(r"([a-z])([A-Z])", r"\1_\2", t).lower())
        if len(w) > 2
    }
    code = load_code()
    found: dict[str, dict] = {}
    for path, (lines, nodes) in code.items():
        score, hits, in_path = 0.0, [], False
        for word in sorted(words):
            in_files = sum(word in "\n".join(ls).lower() for ls, _ in code.values())
            weight = len(code) / in_files if in_files else 0  # rare words count more
            if word in Path(path).stem.lower():
                score += 3 * weight
                in_path = True
            for node in nodes:
                if word in node.name.lower():
                    score += weight
                    text = lines[node.lineno - 1].strip()[:120]
                    hits.append({"line": node.lineno, "text": text, "why": f"name has '{word}'"})
            if any(word in line.lower() for line in lines):
                score += 0.5 * weight
        if hits or in_path:  # a word in a comment alone is too weak
            found[path] = {"file": path, "score": round(score, 1), "hits": hits[:4]}
    return found


@mcp.tool
def search_code_symbol(symbols: list[str], broad: bool = False) -> list[dict]:
    """Find the source files for function or class names.

    broad=False matches exact definitions. broad=True matches parts of names and is
    meant as a retry. Returns at most 6 files, best match first.
    """
    symbols = [s.strip() for s in symbols if s.strip()][:10]
    found = broad_search(symbols) if broad else exact_search(symbols)
    return sorted(found.values(), key=lambda f: (-f["score"], f["file"]))[:6]


@mcp.tool
def draft_issue_json(report: IssueReport) -> dict:
    """Validate the triage report, save it as JSON and return it."""
    if report.target_file is not None:
        target = (REPO / report.target_file).resolve()
        if not target.is_relative_to(REPO) or not target.is_file():
            raise ValueError(f"target_file does not exist: {report.target_file}")
    OUTPUT.mkdir(parents=True, exist_ok=True)
    name = re.sub(r"[^A-Za-z0-9_-]+", "-", report.issue_id)[:80] or "issue"
    path = OUTPUT / f"{name}.json"
    path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    return report.model_dump()


if __name__ == "__main__":
    mcp.run(transport="stdio", show_banner=False)
