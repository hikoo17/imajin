"""Disable one configured source and every rule that depends on it."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("config")
    parser.add_argument("source_id")
    args = parser.parse_args()

    path = Path(args.config)
    data = json.loads(path.read_text(encoding="utf-8"))
    sources = data.get("sources", [])
    rules = data.get("rules", [])
    data["sources"] = [source for source in sources if source.get("id") != args.source_id]
    data["rules"] = [
        rule for rule in rules if args.source_id not in rule.get("sources", [])
    ]
    temporary = path.with_suffix(f"{path.suffix}.tmp")
    temporary.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    original = path.stat()
    os.chmod(temporary, original.st_mode)
    if hasattr(os, "chown"):
        os.chown(temporary, original.st_uid, original.st_gid)
    os.replace(temporary, path)
    print(
        f"Disabled {args.source_id}; {len(data['sources'])} sources and "
        f"{len(data['rules'])} rules remain"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
