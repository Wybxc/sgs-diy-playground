"""Static dependency and author-boundary checks for the effect architecture."""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "sgs"


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            modules.add(node.module)
    return modules


def _has_prefix(module: str, prefixes: tuple[str, ...]) -> bool:
    return any(module == prefix or module.startswith(prefix + ".") for prefix in prefixes)


def test_engine_and_effects_do_not_depend_on_rules_strategy_or_simulation() -> None:
    forbidden = ("sgs.rules", "sgs.strategy", "sgs.simulation", "sgs.trace")
    for path in sorted((SRC / "engine").glob("*.py")):
        assert not any(_has_prefix(module, forbidden) for module in _imports(path)), path

    for path in sorted((SRC / "effects").glob("*.py")):
        assert not any(
            module.startswith("sgs.") and not module.startswith("sgs.effects")
            for module in _imports(path)
        ), path


def test_strategy_and_domain_respect_outer_layer_boundaries() -> None:
    for path in sorted((SRC / "strategy").rglob("*.py")):
        assert not any(
            _has_prefix(module, ("sgs.engine", "sgs.rules", "sgs.simulation", "sgs.trace"))
            for module in _imports(path)
        ), path

    for path in sorted((SRC / "rules").rglob("*.py")):
        assert not any(
            _has_prefix(module, ("sgs.strategy", "sgs.simulation", "sgs.trace"))
            for module in _imports(path)
        ), path


def test_only_the_domain_interpreter_starts_the_rule_driver() -> None:
    driver_names = {"Driver", "run", "run_outcome", "run_rule_program"}
    for path in sorted((SRC / "rules").rglob("*.py")):
        if path == SRC / "rules" / "domain" / "interpreter.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module == "sgs.effects":
                assert not ({alias.name for alias in node.names} & driver_names), path
            if isinstance(node, ast.Call):
                target = node.func
                if isinstance(target, ast.Name):
                    assert target.id not in driver_names, (path, target.id)


def test_author_extensions_import_only_public_domain_sdk_and_contracts() -> None:
    allowed_rule = (
        "sgs.contracts",
        "sgs.rules.authoring",
        "sgs.rules.domain",
        "sgs.rules.sdk",
    )
    allowed_strategy = ("sgs.contracts", "sgs.strategy")
    forbidden_attributes = {"_engine", "_authority", "_effect_origin", "run_rule_program"}
    paths = [
        *sorted((ROOT / "generals").glob("*.py")),
        *sorted((ROOT / "experiments" / "original_designs").glob("*.py")),
    ]
    assert paths
    for path in paths:
        allowed = allowed_strategy if path.name.endswith("_strategy.py") else allowed_rule
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith("sgs."):
                        assert alias.name.startswith(allowed), (path, alias.name)
            elif isinstance(node, ast.ImportFrom) and node.module is not None:
                if node.level == 0 and node.module.startswith("sgs."):
                    assert node.module.startswith(allowed), (path, node.module)
            elif isinstance(node, ast.Attribute):
                assert node.attr not in forbidden_attributes, (path, node.attr)
