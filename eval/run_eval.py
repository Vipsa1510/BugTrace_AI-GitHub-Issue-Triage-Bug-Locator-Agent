"""Run the test cases and score them with fixed rules (no model as judge).

python -m eval.run_eval                    # the model from .env
python -m eval.run_eval --mode rules       # baseline without a model
python -m eval.run_eval --no-retry         # same, with the retry switched off
python -m eval.run_eval --no-follow-calls  # same, without following helper calls
python -m eval.run_eval --limit 3          # quick check
"""
from __future__ import annotations

import argparse
import asyncio
import json
import time
from datetime import datetime
from pathlib import Path

from pydantic import ValidationError

from src.agent.graph import run_triage
from src.agent.schemas import IssueReport
from src.config import (
    OLLAMA_MODEL,
    ROOT,
    WORKTREES_DIR,
    check_ollama,
    flush_langfuse,
    langfuse_enabled,
)

METRICS = ("valid_json", "target_file", "candidate_recall", "severity", "component")


def score(output: dict, expected: dict) -> dict[str, int]:
    report = output.get("report") or {}
    try:
        IssueReport.model_validate(report)
        valid = 1
    except ValidationError:
        valid = 0
    return {
        "valid_json": valid,
        "target_file": int(report.get("target_file") == expected["target_file"]),
        # Did the search find the right file at all, before the model chose one?
        "candidate_recall": int(expected["target_file"] in output.get("candidates", [])),
        "severity": int(report.get("severity") == expected["severity"]),
        "component": int(report.get("component") == expected["component"]),
    }


async def run_case(case: dict, args: argparse.Namespace, run_name: str) -> dict:
    started = time.perf_counter()
    try:
        state = await run_triage(
            case["title"],
            case["body"],
            WORKTREES_DIR / case["id"],
            issue_id=case["id"],
            mode=args.mode,
            enable_retry=not args.no_retry,
            follow_calls=not args.no_follow_calls,
            session_id=run_name,
            output_dir=ROOT / "outputs" / run_name,
        )
    except Exception as error:  # a failed case counts as wrong; the run goes on
        while isinstance(error, BaseExceptionGroup):  # show the real cause
            error = error.exceptions[0]
        return {"error": f"{type(error).__name__}: {error}", "seconds": time.perf_counter() - started}
    return {
        "report": state["report"],
        "candidates": [c["file"] for c in state.get("candidates", [])],
        "path": state["path"],
        "warnings": state.get("warnings", []),
        "seconds": round(time.perf_counter() - started, 1),
    }


async def run_local(cases: list[dict], args, run_name: str) -> list[dict]:
    rows = []
    for case in cases:
        output = await run_case(case, args, run_name)
        rows.append({"id": case["id"], "expected": case["expected"], "output": output})
        show(rows[-1])
    return rows


def run_in_langfuse(cases: list[dict], args, run_name: str) -> list[dict]:
    """Same cases, as a Langfuse Dataset run with the scores attached."""
    from langfuse import Evaluation, get_client

    client = get_client()
    name = f"issue-triage-{args.dataset.stem}"
    client.create_dataset(name=name, description="Bug reports for fixed pallets/click issues")
    for case in cases:
        client.create_dataset_item(
            dataset_name=name,
            id=f"{name}-{case['id']}",
            input={k: case[k] for k in ("id", "title", "body")},
            expected_output=case["expected"],
            metadata={"base_commit": case["base_commit"]},
        )
    wanted = {case["id"]: case for case in cases}
    dataset = client.get_dataset(name)
    dataset.items = [i for i in dataset.items if i.input["id"] in wanted]
    rows: dict[str, dict] = {}

    async def task(*, item, **_):
        case = wanted[item.input["id"]]
        output = await run_case(case, args, run_name)
        rows[case["id"]] = {"id": case["id"], "expected": case["expected"], "output": output}
        show(rows[case["id"]])
        return output

    def evaluate(*, output, expected_output, **_):
        return [Evaluation(name=k, value=v) for k, v in score(output, expected_output).items()]

    dataset.run_experiment(
        name="issue-triage", run_name=run_name, task=task, evaluators=[evaluate], max_concurrency=1
    )
    return [rows[case["id"]] for case in cases if case["id"] in rows]


def show(row: dict) -> None:
    row["scores"] = score(row["output"], row["expected"])
    mark = "PASS" if row["scores"]["target_file"] else "FAIL"
    report = row["output"].get("report") or {}
    got = report.get("target_file") or row["output"].get("error", "no file")
    print(f"{mark}  {row['id']:<11} got {got}  ({row['output']['seconds']:.1f}s)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--mode", choices=["llm", "rules"], default="llm")
    parser.add_argument("--no-retry", action="store_true")
    parser.add_argument("--no-follow-calls", action="store_true")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--dataset", type=Path, default=ROOT / "eval" / "dataset.json")
    args = parser.parse_args()

    if args.mode == "llm":
        check_ollama()
    cases = json.loads(args.dataset.read_text(encoding="utf-8"))[: args.limit]
    label = args.mode + ("-noretry" if args.no_retry else "") + ("-nofollow" if args.no_follow_calls else "")
    run_name = f"{label}-{datetime.now():%Y%m%d-%H%M%S}"
    if langfuse_enabled():
        rows = run_in_langfuse(cases, args, run_name)
    else:
        print("Langfuse keys are not set: running without traces.\n")
        rows = asyncio.run(run_local(cases, args, run_name))
    flush_langfuse()
    if len(rows) < len(cases):
        print(f"\nWARNING: only {len(rows)} of {len(cases)} cases ran.")
    if not rows:
        raise SystemExit("No case ran.")

    summary = {m: sum(r["scores"][m] for r in rows) / len(rows) for m in METRICS}
    results = ROOT / "eval" / "results"
    results.mkdir(exist_ok=True)
    data = {
        "run": run_name,
        "model": OLLAMA_MODEL if args.mode == "llm" else "rules",
        "dataset": args.dataset.name,
        "cases": len(rows),
        "errors": sum("error" in r["output"] for r in rows),
        "retries": sum("broad_search" in r["output"].get("path", []) for r in rows),
        "summary": summary,
        "rows": rows,
    }
    path = results / f"{run_name}.json"
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    print(f"\n{data['model']} on {len(rows)} cases, {data['retries']} with retry, {data['errors']} errors")
    for metric, value in summary.items():
        print(f"  {metric:<17} {value:6.1%}")
    print(f"\nSaved to {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
