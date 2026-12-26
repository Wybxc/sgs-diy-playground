"""Compare browser snapshots with the production patch reader. No simulation."""

from __future__ import annotations

import argparse
import gzip
import json
import random
import subprocess
from copy import deepcopy
from pathlib import Path
from typing import Any

from sgs.contracts.trace import StateRecord, apply_operations
from sgs.experiment.rule_evidence import digest
from sgs.trace.serde import document_from_json

HERE = Path(__file__).parent


def reference(path: Path) -> dict[str, Any]:
    raw = path.read_bytes()
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    doc = document_from_json(raw.decode())
    state = deepcopy(doc.initial_state)
    checkpoints = {0: digest(state)}
    for i, record in enumerate(doc.records, 1):
        if record.seq != i:
            raise ValueError(f"not a contiguous archive: {path} at {i}")
        if isinstance(record, StateRecord):
            apply_operations(state, record.operations)
            checkpoints[i] = digest(state)
    if doc.final_state != state:
        raise ValueError(f"inconsistent terminal snapshot in {path}")
    rng = random.Random(doc.seed)
    n = len(doc.records)
    seeks = [n, 0, min(1, n), n, max(0, n - 1), *(rng.randrange(n + 1) for _ in range(24))]
    return {"path": str(path.resolve()), "hashes": checkpoints, "seeks": seeks}


def archives(all_files: bool) -> list[Path]:
    paths = sorted((HERE / "results").rglob("*.trace.json.gz"))
    if all_files:
        return paths
    chosen = {}
    for path in paths:
        value = json.loads(gzip.decompress(path.read_bytes()))
        chosen.setdefault((value["schema_version"], value["outcome"]["status"]), path)
    return list(chosen.values())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", type=Path)
    parser.add_argument("--all", action="store_true", help="include every archived trace")
    args = parser.parse_args()
    files = args.files or archives(args.all)
    if not files:
        parser.error("no saved samples")
    payload = json.dumps([reference(path) for path in files])
    subprocess.run(["node", HERE / "verify_replay_states.mjs"], check=True, input=payload.encode())


if __name__ == "__main__":
    main()
