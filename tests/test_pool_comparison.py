"""Held-fixed conditions, seed isolation and censored crossed estimates."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from itertools import product
from pathlib import Path
from typing import Any

import pytest

from experiments.equipment_pools import (
    CATALOG,
    PLAN,
    SELECTION,
    Cell,
    across_stages,
    adapted,
    cells,
    choose_weights,
    fixed_cells,
    open_study,
    produce,
    registration,
    seeds,
    training_cells,
)
from experiments.equipment_training import verify_grid
from sgs.contracts.trace import ChanceRecord
from sgs.experiment.environment import Environment
from sgs.experiment.environment_archive import EnvironmentArchive, run_batch
from sgs.experiment.packs import PackCatalog
from sgs.experiment.pool_comparison import (
    binary_contrast,
    check_pool_block,
    check_pool_design,
    initial_deal,
)


def _run(tmp: Path, cell: Cell) -> EnvironmentArchive:
    settings = cell.settings("development")
    settings["budget"] = {"phases": 4}
    settings["seeds"] = [1228601]
    catalog = PackCatalog.read(CATALOG)
    env = Environment.resolve(catalog, settings)
    path = tmp / cell.name
    run_batch(catalog, env.lock(), path, verify_replay=True)
    return EnvironmentArchive.open(path)


def test_actual_four_cell_roles_deals_rosters_and_policy_versions(tmp_path: Path) -> None:
    archives = tuple(_run(tmp_path, c) for c in fixed_cells() if c.field == "belief")
    docs = tuple(a.document(0) for a in archives)
    assert all((d.outcome or {})["status"] == "capped" for d in docs)
    check_pool_design(archives[:2], group="probe")
    with pytest.raises(ValueError, match="uncontrolled"):
        check_pool_design(archives, group="probe")
    check_pool_design(archives, group="probe", vary_focus=True)
    with pytest.raises(ValueError, match="designated"):
        check_pool_design(archives, group="background", vary_focus=True)
    rows = check_pool_block(archives, docs, group="probe", position=0)
    assert len({r.initial_deal_sha256 for r in rows}) == 1
    assert len({r.lineup[r.focus - 1] for r in rows}) == 2
    assert len({r.lineup[r.probe - 1] for r in rows}) == 2
    assert sum(len({r.lineup[i] for r in rows}) == 1 for i in range(8)) == 6
    assert len({a.index["lock"]["digest"] for a in archives}) == 4
    assert len({across_stages(a.index["lock"]) for a in archives}) == 1
    first = docs[0]
    with pytest.raises(ValueError, match="block"):
        check_pool_block(archives, docs[::-1], group="probe", position=0)
    changed = replace(first, policies={**first.policies, "6": "other"})
    with pytest.raises(ValueError, match="policy"):
        check_pool_block(archives, (changed, *docs[1:]), group="probe", position=0)
    changed = replace(first, scenario=deepcopy(first.scenario))
    changed.scenario["environment"]["allocation"]["draws"][0]["general"] = "other"
    with pytest.raises(ValueError, match="planned block"):
        check_pool_block(archives, (changed, *docs[1:]), group="probe", position=0)
    altered = deepcopy(archives[0].index)
    altered["lock"]["manifest"]["provenance"]["standard_rules_digest"] = "other"
    with pytest.raises(ValueError, match="uncontrolled"):
        check_pool_design([replace(archives[0], index=altered), archives[1]], group="probe")
    with pytest.raises(ValueError, match="missing identity setup"):
        initial_deal(replace(first, records=first.records[:10]))
    chance = next(r for r in first.records if isinstance(r, ChanceRecord) and r.lower < r.upper)
    record = replace(chance, result=chance.lower if chance.result != chance.lower else chance.upper)
    changed = replace(first, records=tuple(record if x is chance else x for x in first.records))
    with pytest.raises(ValueError, match="different initial deals"):
        check_pool_block(archives, (changed, *docs[1:]), group="probe", position=0)
    setup = initial_deal(first)
    assert len(set(card for hand in setup.hands for card in hand)) == 32
    other = replace(first, scenario=deepcopy(first.scenario))
    other.scenario["card_catalog"].pop()
    with pytest.raises(ValueError, match="deck"):
        initial_deal(other)


def test_separate_field_and_same_focus_must_be_declared(tmp_path: Path) -> None:
    a, b = (_run(tmp_path, c) for c in fixed_cells()[:2])
    with pytest.raises(ValueError, match="uncontrolled"):
        check_pool_design([a, b], group="probe")
    check_pool_design([a, b], group="probe", vary_policies=True)
    first, second = a.document(0), b.document(0)
    x, y = check_pool_block([a, b], [first, second], group="probe", position=0)
    assert x == y
    with pytest.raises(ValueError, match="policy"):
        check_pool_block(
            [a, b], [first, replace(second, policies=first.policies)], group="probe", position=0
        )
    assert [k for k, v in first.policies.items() if v == second.policies[k]] == ["1"]


def test_paired_difference_preserves_known_sides_and_handles_signed_interaction() -> None:
    signs = {"a": 1, "b": -1, "c": -1, "d": 1}
    blocks = {
        1: {"a": 1, "b": 0, "c": 0, "d": 1},
        2: {"a": 0, "b": 1, "c": 1, "d": 0},
        3: {"a": 1, "b": None, "c": None, "d": 1},
    }
    result = binary_contrast(blocks, signs, bootstrap_seed=12, resamples=200)
    assert result["mean_difference"] == 0 and result["complete_blocks"] == 2
    assert result["paired_percentile_95"] == [-2, 2]
    assert result["excluded_seeds"] == [3]
    assert result["sensitivity_bounds"] == [0, 2 / 3]
    assert binary_contrast(blocks, signs, bootstrap_seed=12, resamples=200) == result
    incomplete = binary_contrast({3: blocks[3]}, signs, bootstrap_seed=1)
    assert incomplete["sensitivity_bounds"] == [0, 2]
    assert incomplete["mean_difference"] is None and incomplete["paired_percentile_95"] is None
    with pytest.raises(ValueError, match="missing planned"):
        binary_contrast({1: {"a": None}}, signs, bootstrap_seed=1)
    with pytest.raises(ValueError, match="binary"):
        binary_contrast({1: {"a": True, "b": 0}}, {"a": 1, "b": -1}, bootstrap_seed=1)


def test_equal_budget_selection_uses_common_decisive_rows_and_preserves_ties() -> None:
    all_seeds = [set(seeds(stage)) for stage in PLAN["seeds"]]
    assert sum(map(len, all_seeds)) == len(set.union(*all_seeds))
    n = len(seeds("training"))
    outcomes: dict[str, list[int | None]] = {c.name: [0] * n for c in training_cells()}
    baseline, zero, high = training_cells()[:3]
    outcomes[baseline.name][:4] = [1, 1, 1, 0]
    outcomes[zero.name][:4] = [None, None, None, 1]
    outcomes[high.name][:4] = [0, 0, 0, 1]
    result = choose_weights(outcomes)
    row = result["original-evasion"]
    assert len(row["common_seeds"]) == n - 3 and row["wins"] == [0, 1, 1]
    assert row["selected"] == 0 and result["original-equipment"]["selected"] == 18
    training: dict[str, Any] = {
        "schema": SELECTION,
        "registration": registration(),
        "seeds": list(seeds("training")),
        "outcomes": outcomes,
        "choices": result,
    }
    assert len(adapted(training)) == 4
    assert len(cells("evaluation", training)) == 9  # reuse the three unchanged cells
    assert len(set(cells("evaluation", training))) == 9
    training["choices"]["original-evasion"]["selected"] = 36
    with pytest.raises(ValueError, match="training grid"):
        adapted(training)
    with pytest.raises(ValueError, match="freeze"):
        cells("evaluation")
    outcomes[high.name] = [None] * n
    assert choose_weights(outcomes)["original-evasion"]["selected"] is None
    outcomes.pop(high.name)
    with pytest.raises(ValueError, match="training grid"):
        choose_weights(outcomes)


def test_training_stage_never_consumes_evaluation_seeds() -> None:
    c = PackCatalog.read(CATALOG)
    for candidate, pool in product(PLAN["candidates"], PLAN["pools"]):
        cell = Cell(candidate, pool, "belief")
        a = Environment.resolve(c, cell.settings("training"))
        b = Environment.resolve(c, cell.settings("evaluation"))
        assert a.fingerprint != b.fingerprint and across_stages(a.lock()) == across_stages(b.lock())
        assert set(a.plan.seeds).isdisjoint(b.plan.seeds)


def test_grid_checks_every_seat_and_never_tunes_on_development(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Keep the real two-worker CLI path, with a shortened test-only schedule.
    monkeypatch.setitem(PLAN["seeds"], "development", [1228601, 1228601])
    monkeypatch.setitem(PLAN["budget"], "phases", 1)
    directory = tmp_path / "grid"
    assert produce("development", directory, 2) == 1
    result = verify_grid(directory)
    assert result["choices"] is None
    assert result["seeds"] == [1228601]
    assert len(result["outcomes"]) == 8
    assert all(wins == [None] for wins in result["outcomes"].values())
    assert len({e["runs"][0]["initial_deal_sha256"] for e in result["evidence"].values()}) == 1
    monkeypatch.setitem(PLAN["budget"], "phases", 2)
    with pytest.raises(ValueError, match="environment"):
        open_study(directory)
