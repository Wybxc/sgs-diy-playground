"""Sample AI packages refer to stable IDs without importing rule modules."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from sgs.rules.sdk.loader import ExtensionLoader
from sgs.strategy.content import StrategyLoader

ROOT = Path(__file__).resolve().parents[1]
AUTHORS = ROOT / "experiments/original_designs"
SOURCES = ("cao_cao", "dong_zhuo", "guo_jia")


@pytest.mark.parametrize("name", SOURCES)
def test_public_references_resolve_in_the_independent_rule_package(name: str) -> None:
    rules = ExtensionLoader().load_paths([AUTHORS / f"{name}.py"])
    ai = StrategyLoader().load_paths([AUTHORS / f"{name}_strategy.py"])
    (general,) = rules.generals
    assert ai.contributions
    for item in ai.contributions:
        if item.general_id is not None:
            assert rules.general_by_id(item.general_id) == general
        else:
            assert item.skill_id is not None
            assert rules.skill(item.skill).id == item.skill_id
    for policy in ai.recommendations:
        assert rules.general_by_id(policy.general_id) == general


def test_copied_strategies_load_outside_the_checkout_and_replay(tmp_path: Path) -> None:
    def cli(*args: str) -> dict[str, Any]:
        # The installed command does not implicitly make the checkout importable.
        result = subprocess.run(
            [sys.executable, "-P", "-m", "sgs.simulation.development_cli", *args, "--json"],
            env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
            cwd=tmp_path,
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)

    sources = ["--extension", str(ROOT / "generals"), "--strategy-policy", "belief"]
    for name in SOURCES:
        standalone = tmp_path / f"copied_{name}.py"
        shutil.copyfile(AUTHORS / f"{name}_strategy.py", standalone)
        sources += ["--extension", str(AUTHORS / f"{name}.py"), "--strategy", str(standalone)]
    roster = (
        "刘备",
        "诸葛亮",
        "关羽",
        "diy.user_design.guo_jia",
        "diy.user_design.cao_cao",
        "华佗",
        "diy.user_design.dong_zhuo",
        "大乔",
    )
    result = cli(
        "run",
        *sources,
        *(arg for name in roster for arg in ("--general", name)),
        "--seed",
        "1227905",
        "--max-phases",
        "4",
        "--trace-dir",
        str(tmp_path / "games"),
    )
    assert len(result["strategy"]["packages"]) == 3
    assert len(result["content"]["packages"]) == 4
    (run,) = result["runs"]
    assert run["status"] == "capped"
    assert run["decisions"] > 0
    replay = cli("replay", run["trace_path"], *sources)
    assert replay["replay"] == "consistent"
    assert replay["implementation_provenance"] == "verified"
