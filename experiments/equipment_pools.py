"""Produce independent batches for the preregistered two-pool study."""

from __future__ import annotations

import argparse
import platform
import subprocess
import sys
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from hashlib import sha256
from itertools import product
from pathlib import Path
from typing import Any

from sgs.experiment.environment import PLAN_SCHEMA, Environment, EnvironmentPlan
from sgs.experiment.environment_archive import EnvironmentArchive, write_json
from sgs.experiment.packs import PackCatalog, read_table
from sgs.experiment.pool_comparison import check_pool_design
from sgs.experiment.rule_evidence import digest

PLAN_FILE = Path(__file__).resolve().parent / "plans/equipment_pools.toml"
PLAN = read_table(PLAN_FILE)
CATALOG = (PLAN_FILE.parent / PLAN["catalog"]).resolve()
DEFAULT = PLAN["default_weight"]
STUDY = "sgs.equipment-pool-study/1"
SELECTION = "sgs.equipment-pool-training/1"


def registration() -> str:
    return digest(
        {
            "plan": PLAN,
            "protocol": sha256(PLAN_FILE.with_suffix(".md").read_bytes()).hexdigest(),
        }
    )


def seeds(stage: str) -> tuple[int, ...]:
    ranges = {}
    seen = set()
    for key, (first, last) in PLAN["seeds"].items():
        group = tuple(range(first, last + 1))
        if not group or seen.intersection(group):
            raise ValueError("empty or overlapping development, training or evaluation seeds")
        ranges[key] = group
        seen.update(group)
    return ranges[stage]


@dataclass(frozen=True, slots=True, order=True)
class Cell:
    candidate: str
    pool: str
    field: str
    weight: int = DEFAULT

    @property
    def name(self) -> str:
        key = f"{self.candidate}-{self.pool}-{self.field}"
        return key if self.weight == DEFAULT else f"{key}-w{self.weight}"

    def settings(self, stage: str) -> dict[str, Any]:
        return {
            "schema": PLAN_SCHEMA,
            "name": "equipment-ecology",
            "version": "1",
            "seeds": list(seeds(stage)),
            "packs": PLAN["packs"],
            "budget": PLAN["budget"],
            "selection": {
                "method": "sample",
                "focus": PLAN["candidates"][self.candidate],
                "seat": "cycle",
                "roles": "rotating",
                "stream": PLAN["stream"],
                "groups": {
                    "background": {"count": 6, "members": PLAN["background"]},
                    "probe": {"count": 1, "members": PLAN["pools"][self.pool]},
                },
            },
            "policy": {
                "packages": PLAN["strategies"],
                "field": {"kind": self.field},
                "focus": {"kind": "belief", "identity_weight": self.weight},
            },
        }


def fixed_cells() -> tuple[Cell, ...]:
    return tuple(
        Cell(c, p, t)
        for c, p, t in product(PLAN["candidates"], PLAN["pools"], ("belief", "cognitive"))
    )


def training_cells() -> tuple[Cell, ...]:
    return tuple(
        Cell(c, p, "belief", w)
        for c, p, w in product(PLAN["candidates"], PLAN["pools"], PLAN["training_weights"])
    )


def choose_weights(
    outcomes: dict[str, list[int | None]],
) -> dict[str, Any]:
    """Use only common decisive training blocks, breaking ties in declared order."""
    if set(outcomes) != {v.name for v in training_cells()}:
        raise ValueError("incomplete or unexpected training grid")
    training = seeds("training")
    for values in outcomes.values():
        if len(values) != len(training) or any(
            x is not None and (type(x) is not int or x not in (0, 1)) for x in values
        ):
            raise ValueError("invalid training indicator or block count")
    result = {}
    for c, p in product(PLAN["candidates"], PLAN["pools"]):
        options = [Cell(c, p, "belief", w) for w in PLAN["training_weights"]]
        columns = [outcomes[cell.name] for cell in options]
        common = [i for i, row in enumerate(zip(*columns, strict=True)) if None not in row]
        scores = [sum(values[i] == 1 for i in common) for values in columns]
        choice = options[scores.index(max(scores))] if common else None
        result[f"{c}-{p}"] = {
            "common_seeds": [training[i] for i in common],
            "weights": list(PLAN["training_weights"]),
            "wins": scores,
            "selected": None if choice is None else choice.weight,
        }
    return result


def adapted(selection: dict[str, Any]) -> tuple[Cell, ...]:
    if (
        selection["schema"] != SELECTION
        or selection["registration"] != registration()
        or (selection["seeds"] != list(seeds("training")))
    ):
        raise ValueError("training evidence differs from preregistration")
    result = choose_weights(selection["outcomes"])
    if digest(result) != digest(selection["choices"]):
        raise ValueError("weights disagree with the training grid")
    selected = []
    for c, p in product(PLAN["candidates"], PLAN["pools"]):
        weight = result[f"{c}-{p}"]["selected"]
        if weight is not None:
            selected.append(Cell(c, p, "belief", weight))
    return tuple(selected)


def cells(stage: str, training: dict[str, Any] | None = None) -> tuple[Cell, ...]:
    if stage == "evaluation":
        if training is None:
            raise ValueError("freeze training selection before opening evaluation")
        return tuple(dict.fromkeys((*fixed_cells(), *adapted(training))))
    if training is not None:
        raise ValueError("training selection is used only for evaluation")
    if stage == "development":
        return fixed_cells()
    if stage == "training":
        return training_cells()
    raise ValueError("unknown study stage")


def across_stages(lock: dict[str, Any]) -> str:
    """Everything except predeclared changes and the disjoint seed ranges."""
    manifest = lock["manifest"]
    settings = manifest["settings"]
    return digest(
        {
            **manifest,
            "settings": {
                **settings,
                "seeds": None,
                "selection": {
                    **settings["selection"],
                    "focus": None,
                    "groups": {"background": settings["selection"]["groups"]["background"]},
                },
                "policy": {**settings["policy"], "field": None, "focus": None},
            },
        }
    )


def _worker(job: tuple[Path, Cell]) -> int:
    directory, item = job
    args = [
        sys.executable,
        "-m",
        "sgs.experiment.environment_cli",
        "run",
        str(CATALOG),
        str(directory / (item.name + ".lock.json")),
        "--output-dir",
        str(directory / item.name),
        "--verify-replay",
    ]
    result = subprocess.run(args, check=False)
    if result.returncode not in (0, 1):
        raise RuntimeError(f"{item.name} stopped with exit {result.returncode}")
    # A crash can also exit 1. Never accept it as a censored batch.
    output = EnvironmentArchive.open(directory / item.name)
    if output.index["lock"] != read_table(directory / (item.name + ".lock.json")):
        raise ValueError("worker wrote a different environment")
    return result.returncode


def produce(
    stage: str, directory: Path, workers: int, training: dict[str, Any] | None = None
) -> int:
    if workers < 1:
        raise ValueError("expected at least one worker")
    grid = cells(stage, training)
    catalog = PackCatalog.read(CATALOG)
    # Do not race Python module registration in multiple threads. Workers only
    # launch separate interpreters once every input lock has been resolved.
    locks = {c: Environment.resolve(catalog, c.settings(stage)).lock() for c in grid}
    signatures = {across_stages(lock) for lock in locks.values()}
    if len(signatures) != 1 or (training is not None and training["conditions"] not in signatures):
        raise ValueError("training and evaluation conditions differ")
    directory.mkdir(parents=True, exist_ok=False)
    if training is not None:
        write_json(directory / "training.json", training)
    for cell, lock in locks.items():
        write_json(directory / (cell.name + ".lock.json"), lock)
    write_json(
        directory / "design.json",
        {
            "schema": STUDY,
            "stage": stage,
            "registration": registration(),
            "machine_plan": PLAN,
            "seeds": list(seeds(stage)),
            "training_digest": None if training is None else digest(training),
            "python": platform.python_implementation() + " " + platform.python_version(),
            "cells": [
                {**asdict(c), "name": c.name, "environment": locks[c]["digest"]} for c in grid
            ],
        },
    )
    with ThreadPoolExecutor(max_workers=workers) as pool:
        outcomes = list(pool.map(_worker, ((directory, c) for c in grid)))
    return max(outcomes)


def open_cells(
    directory: Path,
    stage: str,
    grid: Iterable[Cell],
) -> dict[Cell, EnvironmentArchive]:
    archives = {}
    for cell in grid:
        archive = EnvironmentArchive.open(directory / cell.name)
        lock = archive.index["lock"]
        expected = EnvironmentPlan.parse(
            cell.settings(stage), tuple(lock["manifest"]["catalog"]["eligible"])
        )
        if (
            not archive.index["verify_replay"]
            or expected != archive.plan
            or lock != read_table(directory / (cell.name + ".lock.json"))
        ):
            raise ValueError(f"unexpected environment for {cell.name}")
        archives[cell] = archive
    check_pool_design(tuple(archives.values()), group="probe", vary_focus=True, vary_policies=True)
    return archives


def open_study(
    directory: Path,
) -> tuple[str, dict[Cell, EnvironmentArchive], dict[str, Any] | None]:
    design = read_table(directory / "design.json")
    stage = design["stage"]
    training = read_table(directory / "training.json") if stage == "evaluation" else None
    grid = cells(stage, training)
    archives = open_cells(directory, stage, grid)
    expected = [
        {**asdict(c), "name": c.name, "environment": a.index["lock"]["digest"]}
        for c, a in archives.items()
    ]
    if (
        design["schema"] != STUDY
        or design["registration"] != registration()
        or digest(design["machine_plan"]) != digest(PLAN)
        or design["seeds"] != list(seeds(stage))
        or digest(expected) != digest(design["cells"])
        or design["training_digest"] != (None if training is None else digest(training))
        or (
            training is not None
            and any(
                across_stages(a.index["lock"]) != training["conditions"] for a in archives.values()
            )
        )
    ):
        raise ValueError("study differs from declared design")
    return stage, archives, training


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=tuple(PLAN["seeds"]))
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--training", type=Path, help="frozen training selection for evaluation")
    args = parser.parse_args()
    try:
        return produce(
            args.stage,
            args.output_dir,
            args.workers,
            None if args.training is None else read_table(args.training),
        )
    except (OSError, RuntimeError, ValueError, KeyError) as err:
        parser.error(str(err))


if __name__ == "__main__":
    raise SystemExit(main())
