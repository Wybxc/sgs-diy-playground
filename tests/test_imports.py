from __future__ import annotations

import ast
from pathlib import Path

import pytest

import sgs

ROOT = Path(sgs.__file__).resolve().parent

# Allowed sgs packages per architectural layer. Standard-library and third-party
# imports are not restricted here; no third-party runtime dependencies are used.
ALLOWED: dict[str, set[str]] = {
    "effects": set(),
    "contracts": {"effects"},
    "engine": {"effects", "contracts"},
    "strategy": {"effects", "contracts", "strategy"},
    "trace": {"effects", "contracts", "trace"},
    "rules": {"effects", "contracts", "engine", "rules"},
    "extensions": {"effects", "contracts", "rules", "extensions"},
    "simulation": {
        "effects",
        "contracts",
        "engine",
        "rules",
        "strategy",
        "trace",
        "simulation",
        "extensions",
    },
}


def imported_sgs_packages(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        modules: list[str] = []
        if isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            modules.append(node.module)
        for module in modules:
            if module.startswith("sgs."):
                parts = module.split(".")
                found.add(parts[1])
    return found


@pytest.mark.parametrize("package", sorted(ALLOWED))
def test_layer_imports_only_point_downward(package: str) -> None:
    directory = ROOT.joinpath(*package.split("."))
    allowed = ALLOWED[package]
    for path in sorted(directory.rglob("*.py")):
        if package == "rules" and "fixture" in path.relative_to(directory).parts:
            # Fixture composition code may use only the rule layer and lower.
            allowed = {"effects", "contracts", "engine", "rules"}
        forbidden = imported_sgs_packages(path) - allowed
        assert not forbidden, (
            f"{path.relative_to(ROOT)} imports forbidden layers {sorted(forbidden)}"
        )


def test_engine_and_strategy_have_no_dependency_on_fixture_policy_or_trace_implementation() -> None:
    for package in ("engine", "strategy", "trace"):
        for path in (ROOT / package).rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            assert "sgs.rules.fixture" not in text, path
            assert "sgs.simulation" not in text, path
            assert "sgs.experiment" not in text, path


def test_experiment_layer_is_not_imported_by_engine_or_rules() -> None:
    for package in ("engine", "strategy", "trace", "rules"):
        for path in (ROOT / package).rglob("*.py"):
            assert "sgs.experiment" not in path.read_text(encoding="utf-8")
