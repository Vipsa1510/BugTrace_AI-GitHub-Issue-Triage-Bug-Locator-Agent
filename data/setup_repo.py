"""Download the example repository (pallets/click) and one copy per test case.

Every copy is checked out at the commit BEFORE the bug was fixed, so the agent
cannot find the answer in the code or in the Git history.
"""
from __future__ import annotations

import json
import subprocess

from src.config import REPO_DIR, ROOT, WORKTREES_DIR

URL = "https://github.com/pallets/click.git"


def git(*args: str) -> None:
    subprocess.run(["git", *args], check=True)


def main() -> None:
    if not (REPO_DIR / ".git").exists():
        REPO_DIR.parent.mkdir(parents=True, exist_ok=True)
        git("clone", URL, str(REPO_DIR))
    WORKTREES_DIR.mkdir(parents=True, exist_ok=True)
    git("-C", str(REPO_DIR), "worktree", "prune")
    for case in json.loads((ROOT / "eval" / "dataset.json").read_text(encoding="utf-8")):
        target = WORKTREES_DIR / case["id"]
        if not target.exists():
            git("-C", str(REPO_DIR), "worktree", "add", "--detach", "--quiet", str(target), case["base_commit"])
        print("ready:", case["id"])


if __name__ == "__main__":
    main()
