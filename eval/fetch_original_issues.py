"""Optional: download the original issue texts from GitHub.

eval/dataset.json holds short rewritten reports. This script builds
eval/dataset_original.json with the same cases and the reporters' own words:

    python -m eval.fetch_original_issues
    python -m eval.run_eval --dataset eval/dataset_original.json
"""
from __future__ import annotations

import json
import urllib.request

from src.config import ROOT


def main() -> None:
    cases = json.loads((ROOT / "eval" / "dataset.json").read_text(encoding="utf-8"))
    for case in cases:
        url = case["source"]["issue"].replace("https://github.com/", "https://api.github.com/repos/")
        request = urllib.request.Request(url, headers={"User-Agent": "issue-triage-capstone"})
        with urllib.request.urlopen(request, timeout=30) as response:
            issue = json.load(response)
        case["title"], case["body"] = issue["title"], issue["body"] or ""
        print("downloaded", case["id"], "-", case["title"])
    path = ROOT / "eval" / "dataset_original.json"
    path.write_text(json.dumps(cases, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
