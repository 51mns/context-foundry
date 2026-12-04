#!/usr/bin/env python3
"""Copy the self-contained skill; preview by default, never overwrite."""

import argparse
import json
from pathlib import Path
import shutil
import sys
import tempfile

SOURCE = Path(__file__).resolve().parents[1] / "skills/context-foundry"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agent", choices=["codex", "claude", "hermes", "custom"], required=True)
    parser.add_argument("--skills-dir", type=Path, help="Override the skill directory (e.g. for an isolated test)")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    defaults = {"codex": ".agents/skills", "claude": ".claude/skills", "hermes": ".hermes/skills"}
    if args.agent == "custom" and args.skills_dir is None:
        parser.error("--agent custom requires an explicit --skills-dir")
    directory = args.skills_dir or (Path.home() / defaults[args.agent])
    directory = directory.expanduser().resolve()
    target = directory / "context-foundry"
    if target.exists() or target.is_symlink():
        print(json.dumps({"error": "A skill already exists at the destination; no files were changed."}), file=sys.stderr)
        return 2
    if args.apply:
        directory.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(prefix=".context-foundry-install-", dir=directory))
        try:
            shutil.copytree(SOURCE, staging / "context-foundry", ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"))
            # rename won't replace an existing non-empty skill folder.
            (staging / "context-foundry").rename(target)
        finally:
            shutil.rmtree(staging)
    print(json.dumps({"applied": args.apply, "agent": args.agent, "path": str(target),
                      "next": "Start a new conversation and invoke context-foundry explicitly to verify discovery. Native memory/instruction files were not modified."}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except OSError:
        print(json.dumps({"error": "Installation failed; check destination permissions and contents."}), file=sys.stderr)
        raise SystemExit(2)
