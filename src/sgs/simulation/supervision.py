"""Wall-clock isolation for trusted development extensions.

A worker may stop yielding entirely. Only the parent publishes validated bytes.
No decision, winner or partial trace is manufactured when a job disappears.
This is a liveness boundary, not a sandbox for untrusted code.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import subprocess
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile
from typing import Any

from sgs.contracts.trace import TraceDocument
from sgs.trace.serde import document_from_json

RECORDING_FAILURE = 74
INDEX = "supervision.json"
SCHEMA = "sgs.supervised-development/1"
_FAILURES = {"timeout", "worker-error", "recording-error"}
_RESULTS = {
    "development-terminal",
    "capped",
    "rule-violation",
    "invalid-policy",
    "simulation-error",
}


def _lost(seed: int, game_id: str, status: str, reason: str) -> dict[str, Any]:
    return {
        "seed": seed,
        "game_id": game_id,
        "status": status,
        "error": reason,
        "outcome": None,
        "trace_path": None,
        "sha256": None,
        "decisions": None,
        "records": None,
        "policy_telemetry": None,
    }


def _verify(raw: bytes, row: dict[str, Any], seed: int, game_id: str) -> TraceDocument:
    if hashlib.sha256(raw).hexdigest() != row["sha256"]:
        raise ValueError(f"trace digest differs for seed {seed}")
    doc = document_from_json(raw.decode())
    if (
        doc.seed != seed
        or row["seed"] != seed
        or doc.game_id != game_id
        or row["game_id"] != game_id
        or doc.scenario.get("mode") != "development-not-admitted"
        or row["outcome"] != doc.outcome
        or doc.outcome is None
        or row["status"] not in _RESULTS
        or doc.outcome.get("status") != row["status"]
        or row["error"] != doc.outcome.get("error")
        or row["records"] != len(doc.records)
        or row["decisions"] != len(doc.decisions)
    ):
        raise ValueError(f"inconsistent trace or status for seed {seed}")
    return doc


def _attempt(
    options: list[str],
    seed: int,
    game_id: str,
    timeout: float,
    directory: Path,
    metadata: dict[str, Any],
) -> dict[str, Any]:
    with (
        TemporaryDirectory(prefix=".sgs-worker-", dir=directory.parent) as temp,
        TemporaryFile() as log,
    ):
        staging = Path(temp)
        summary = staging / "summary.json"
        args = [
            sys.executable,
            "-m",
            "sgs.simulation.development_cli",
            "run",
            *options,
            "--seed",
            str(seed),
            "--trace-dir",
            str(staging),
            "--summary",
            str(summary),
        ]
        try:
            child = subprocess.run(
                args,
                timeout=timeout,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=log,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return _lost(seed, game_id, "timeout", f"worker exceeded {timeout:g} seconds")
        except OSError as exc:
            return _lost(seed, game_id, "worker-error", str(exc))
        # Missing output after a crash/exit is distinct from a completed failure
        # trace such as a rule violation or a rejected policy response.
        if child.returncode not in (0, 1) or not summary.is_file():
            log.seek(0)
            detail = log.read(4096).decode("utf-8", errors="replace").strip()
            status = "recording-error" if child.returncode == RECORDING_FAILURE else "worker-error"
            return _lost(seed, game_id, status, f"exit {child.returncode}: {detail}")
        batch = json.loads(summary.read_bytes())
        (row,) = batch["runs"]
        (source,) = staging.glob("*.trace.json")
        raw = source.read_bytes()
        doc = _verify(raw, row, seed, game_id)
        expected = int(row["status"] not in {"development-terminal", "capped"})
        if child.returncode != expected or doc.scenario.get("provenance") != batch["provenance"]:
            raise ValueError("worker status or trace provenance disagrees with index")
        keys = ("provenance", "content", "strategy")
        current = {k: batch[k] for k in keys}
        if metadata and metadata != current:
            return _lost(seed, game_id, "worker-error", "content or policy changed across seeds")
        # Link into a fresh directory only after the child stopped. A partial
        # file after a deadline cannot be discovered by directory analysis.
        target = directory / f"{seed}.trace.json"
        os.link(source, target)
        metadata.update(current)
        return {**row, "trace_path": target.name}


def run_supervised(
    directory: Path, options: list[str], seeds: list[int], game_id: str, timeout: float
) -> dict[str, Any]:
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout must be finite and positive")
    if not seeds or len(set(seeds)) != len(seeds):
        raise ValueError("distinct development seeds required")
    directory.mkdir(parents=True, exist_ok=False)
    # A stopped parent must not leave an apparently complete dataset.
    index = directory / INDEX
    index.write_text(json.dumps({"schema": SCHEMA, "status": "running", "seeds": seeds}))
    metadata: dict[str, Any] = {}
    rows = []
    for seed in seeds:
        identity = f"{game_id}-{seed}"
        try:
            row = _attempt(options, seed, identity, timeout, directory, metadata)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
            row = _lost(seed, identity, "recording-error", str(exc))
        rows.append(row)
    result = {
        "schema": SCHEMA,
        "mode": "development-not-admitted",
        "config": {
            "seeds": seeds,
            "game_id": game_id,
            "timeout_seconds": timeout,
            "worker_options": options,
        },
        **metadata,
        "counts": dict(sorted(Counter(row["status"] for row in rows).items())),
        "runs": rows,
    }
    staging = directory / ".supervision.complete"
    with staging.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")
    staging.replace(index)
    return result


def read_supervised(directory: Path) -> tuple[list[TraceDocument], dict[str, Any]]:
    """Validate the intended seed set including runs that never produced a trace."""
    raw = (directory / INDEX).read_bytes()
    batch = json.loads(raw)
    if batch.get("status") == "running":
        raise ValueError("supervised batch has no final index")
    seeds = batch["config"]["seeds"]
    if (
        batch["schema"] != SCHEMA
        or batch["mode"] != "development-not-admitted"
        or not seeds
        or any(type(seed) is not int for seed in seeds)
        or len(set(seeds)) != len(seeds)
        or [r["seed"] for r in batch["runs"]] != seeds
        or Counter(r["status"] for r in batch["runs"]) != batch["counts"]
    ):
        raise ValueError("inconsistent supervised batch")
    docs = []
    absent = []
    expected = set()
    for row in batch["runs"]:
        seed = row["seed"]
        identity = f"{batch['config']['game_id']}-{seed}"
        if row["status"] in _FAILURES:
            if not row["error"] or row != _lost(seed, identity, row["status"], row["error"]):
                raise ValueError(f"unexpected result for missing seed {seed}")
            absent.append({k: row[k] for k in ("seed", "game_id", "status", "error")})
            continue
        path = directory / f"{seed}.trace.json"
        if row["trace_path"] != path.name or path.is_symlink():
            raise ValueError("invalid supervised trace path")
        doc = _verify(path.read_bytes(), row, seed, identity)
        if doc.scenario.get("provenance") != batch["provenance"]:
            raise ValueError("inconsistent implementation across workers")
        docs.append(doc)
        expected.add(path)
    if set(directory.rglob("*.trace.json")) != expected:
        raise ValueError("unindexed or missing supervised trace")
    return docs, {
        "index_sha256": hashlib.sha256(raw).hexdigest(),
        "planned": len(seeds),
        "recorded": len(docs),
        "counts": batch["counts"],
        "timeout_seconds": batch["config"]["timeout_seconds"],
        "unrecorded": absent,
    }
