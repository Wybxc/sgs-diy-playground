"""General pools and controlled allocations are separate from game rules."""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from sgs.experiment.allocation import SelectionPlan
from sgs.experiment.environment import Environment, EnvironmentPlan
from sgs.experiment.packs import PackCatalog, read_table
from sgs.rules.identity import Role
from sgs.rules.sdk import ContentError
from sgs.simulation.draft_evidence import draft_evidence
from sgs.simulation.experiment_design import balanced_identity_blocks
from sgs.simulation.production import DevelopmentConfig, _run_identity_game
from sgs.simulation.trace_integrity import identity_seats, outcome_frames
from sgs.simulation.trace_report import analyze_traces
from sgs.trace.replay import ReplayMismatch
from sgs.trace.serde import document_from_json, document_to_json

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "experiments/environments"
CATALOG = PackCatalog.read(EXAMPLES / "catalog.toml")
FOCUS = "diy.user_design.cao_cao"
PEERS = [
    "standard.guan_yu",
    "standard.hua_tuo",
    "standard.huang_yue_ying",
    "standard.lv_bu",
    "standard.liu_bei",
    "standard.si_ma_yi",
    "standard.sun_quan",
    "standard.xu_chu",
]


def mixed(**kwargs: Any) -> Environment:
    return Environment.resolve(CATALOG, {**read_table(EXAMPLES / "mixed.toml"), **kwargs})


def test_shared_sources_keep_one_general_and_inactive_dependencies_out_of_the_pool() -> None:
    cao = CATALOG.resolve(["cao"])
    assert cao.eligible == (FOCUS,)
    assert len(cao.content.generals) == 26
    assert "standard.jianxiong" in {s.id for s in cao.content.skills}
    assert cao.strategy.packages == ()
    a = CATALOG.resolve(["cao", "defense", "equipment", "cao"], ["cao", "cao"])
    b = CATALOG.resolve(["equipment", "cao", "defense"], ["cao"])
    assert a.manifest() == b.manifest()
    assert len(a.content.packages) == 2 and len(a.strategy.packages) == 1
    assert len(a.eligible) == 6 and a.eligible.count("standard.da_qiao") == 1
    assert "diy.user_design.guo_jia" not in {g.id for g in a.content.generals}
    assert str(ROOT) not in json.dumps(a.manifest())
    with pytest.raises(ContentError, match="ambiguous"):
        a.content.general("曹操")
    with pytest.raises(ContentError, match="not provided"):
        CATALOG.resolve(["defense"], ["guo"])


def _catalog(path: Path, extra: str) -> PackCatalog:
    target = path / "pools.toml"
    target.write_text(
        f'''schema = "sgs.pack-catalog/1"
[extensions]
std = "{(ROOT / "generals").as_posix()}"
missing = "./this-should-never-be-imported.py"
[packs.a]
version = "1"
sources = ["std"]
{extra}
''',
        encoding="utf-8",
    )
    return PackCatalog.read(target)


def test_inactive_sources_are_not_imported_and_conflicts_precede_loading(tmp_path: Path) -> None:
    catalog = _catalog(
        tmp_path,
        """[packs.b]
version = "2"
sources = ["missing"]
conflicts = ["a"]
""",
    )
    assert len(catalog.resolve(["a"]).eligible) == 25
    with pytest.raises(ValueError, match="conflicts"):
        catalog.resolve(["b", "a"])
    with pytest.raises(ValueError, match="circular"):
        _catalog(
            tmp_path,
            """requires = ["b"]
[packs.b]
version = "2"
sources = ["missing"]
requires = ["a"]
""",
        ).resolve(["a"])
    with pytest.raises(ValueError, match="members outside"):
        _catalog(tmp_path, 'members = ["diy.user_design.cao_cao"]').resolve(["a"])
    with pytest.raises(ValueError, match="unknown sources"):
        _catalog(tmp_path, 'requires = ["undefined"]')


def test_duplicate_keys_and_unreviewed_settings_fail_closed(tmp_path: Path) -> None:
    bad = tmp_path / "unsafe.json"
    bad.write_text('{"seed":1,"seed":2}', encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate"):
        read_table(bad)
    with pytest.raises(ValueError, match="unknown fields"):
        mixed(admitted=True)
    with pytest.raises(ValueError, match="unavailable"):
        mixed(target={"deck": "another"})
    with pytest.raises(ValueError, match="duplicate seed"):
        mixed(seeds=[4, 4])
    with pytest.raises(ValueError, match="safe integer"):
        mixed(seeds=[False])
    with pytest.raises(ValueError, match="safe integer"):
        mixed(seeds=[2**53])
    with pytest.raises(ValueError, match="unknown cognition"):
        mixed(policy={"packages": ["cao"], "ablate": ["not-there"]})


def test_one_disjoint_group_changes_without_changing_seats_roles_or_other_draws() -> None:
    def select(choices: list[str]) -> SelectionPlan:
        return mixed(
            selection={
                "focus": FOCUS,
                "stream": 119,
                "roles": "rotating",
                "groups": {
                    "common": {"count": 6, "members": PEERS},
                    "probe": {"count": 1, "members": choices, "weights": {choices[0]: 3}},
                },
            }
        ).plan.selection

    a = select(["standard.zhen_ji", "standard.zhao_yun"])
    b = select(["standard.gan_ning", "standard.sun_shang_xiang"])
    seeds = range(1228561, 1228617)
    blocks = balanced_identity_blocks(seeds, tuple(PEERS))
    roles: Counter[Role] = Counter()
    tickets: Counter[int] = Counter()
    for i, seed in enumerate(seeds):
        x, y = a.arrange(seed, i), b.arrange(seed, i)
        assert x.roles == y.roles and x.role_map() == blocks[i].roles
        assert x.draws[:-1] == y.draws[:-1]
        assert x.draws[-1].ticket == y.draws[-1].ticket
        assert x.draws[-1].tickets == 4
        assert x.draws[-1].seat == y.draws[-1].seat
        assert x.focus_seat == y.focus_seat == blocks[i].focus_seat
        assert x.focus_seat and x.roles and x.generals and y.generals
        roles[x.roles[x.focus_seat - 1]] += 1
        tickets[x.draws[-1].ticket] += 1
        assert len(set(x.generals)) == 8
        assert sum(left != right for left, right in zip(x.generals, y.generals, strict=True)) == 1
        assert x.generals[x.focus_seat - 1] == FOCUS
    assert set(tickets) == set(range(4))
    assert roles == {"lord": 7, "rebel": 28, "renegade": 7, "loyalist": 14}


@pytest.mark.parametrize(
    ("selection", "message"),
    [
        ({"focus": "曹操"}, "outside selected"),
        ({"fixed": {"1": FOCUS}, "focus": FOCUS}, "duplicate"),
        ({"seat": 1}, "requires a focus"),
        ({"fixed": {"1": FOCUS}, "focus": PEERS[0], "seat": 1}, "occupied"),
        ({"roles": ["loyalist", "lord", "loyalist", *["rebel"] * 4, "renegade"]}, "seat 1"),
        ({"roles": ["lord"] * 8}, "role"),
        ({"weights": {PEERS[0]: False}}, "positive"),
        ({"weights": {PEERS[0]: 0}}, "positive"),
        ({"weights": {"unselected": 1}}, "weights outside"),
        ({"pool": [PEERS[0]] * 8}, "distinct candidates"),
        ({"method": "draft", "weights": {PEERS[0]: 3}}, "private draft"),
        ({"method": "draft", "pool": PEERS}, "lord general candidates"),
        (
            {"groups": {"a": {"count": 4, "members": PEERS}, "b": {"count": 4, "members": PEERS}}},
            "selectable",
        ),
        ({"groups": {"a": {"count": 7, "members": PEERS}}}, "fill exactly"),
    ],
)
def test_impossible_assignments_fail_before_play(selection: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        mixed(selection=selection)


@pytest.mark.parametrize("example", ["mixed", "private"])
def test_environment_locks_versions_and_reconstructs_games_through_production(example: str) -> None:
    env = Environment.resolve(CATALOG, read_table(EXAMPLES / f"{example}.toml"))
    lock = env.lock()
    copy = Environment.from_lock(CATALOG, json.loads(json.dumps(lock)))
    assert copy.fingerprint == env.fingerprint
    run, agents = env.play(1228501)
    assert run.status == "development-terminal"
    assert len({id(agent) for agent in agents.values()}) == 8
    doc = document_from_json(document_to_json(run.trace))
    assert doc.scenario["mode"] == "development-not-admitted"
    assert doc.scenario["environment"]["lock"] == lock
    assert doc.scenario["environment"]["allocation"] == env.allocation(doc.seed).manifest()
    assert copy.replay(doc) == doc
    assert list(outcome_frames(doc))[-1][0].seq == len(doc.records)
    roles, _, ids = identity_seats(doc)
    assert ids and len(set(ids)) == len(roles) == 8
    if example == "mixed":
        assert ids[4] == FOCUS
        assert "standard.guo_jia" in ids and "diy.user_design.guo_jia" in ids
        assert env.plan.design == "controlled-allocation"
    else:
        assert env.plan.design == "natural-private-draft"
        draft = draft_evidence(doc)
        assert draft["status"] == "observed"
        assert draft["general_ids"] == ids
        assert all("draft@1/uniform" in v for v in doc.policies.values())
    analysis = analyze_traces([doc])
    assert analysis["admitted"] is False
    assert analysis["dataset"]["declared_environments"] == [
        {"lock": lock, "document_count": 1, "game_ids": [doc.game_id]}
    ]
    with pytest.raises(ReplayMismatch, match="sgs-env"):
        DevelopmentConfig.from_document(doc)
    changed = doc.scenario["environment"]["allocation"]
    changed["index"] += 1
    with pytest.raises(ReplayMismatch, match="scenario"):
        copy.replay(doc)
    assert env.lock() == lock


def test_drifted_lock_or_implementation_cannot_replay_or_be_promoted() -> None:
    env = mixed()
    lock = env.lock()
    lock["manifest"]["settings"]["seeds"].append(12)
    with pytest.raises(ValueError, match="digest"):
        Environment.from_lock(CATALOG, lock)
    with pytest.raises(ValueError, match="outside locked"):
        env.play(12)
    altered = dict(CATALOG.packs)
    altered["cao"] = replace(altered["cao"], version="unexpected")
    with pytest.raises(ValueError, match="drift"):
        Environment.from_lock(replace(CATALOG, packs=altered), env.lock())
    with pytest.raises(ValueError, match="cannot override"):
        _run_identity_game(
            DevelopmentConfig(),
            None,
            content=env.content,
            replay=None,
            reference={},
            environment=env.lock(),
        )
    assert (
        EnvironmentPlan.parse(env.plan.manifest(), env.lock()["manifest"]["catalog"]["eligible"])
        == env.plan
    )


def test_focus_policy_swap_and_ablation_leave_allocation_and_opponents_fixed() -> None:
    a = mixed()
    policy = {"packages": ["cao", "guo", "dong"], "focus": {"kind": "belief", "identity_weight": 0}}
    b = mixed(policy=policy)
    assert a.fingerprint != b.fingerprint
    assert a.allocation(1228501) == b.allocation(1228501)
    first = a.play(1228501)[0].trace
    second = b.play(1228501)[0].trace
    assert first.initial_state == second.initial_state
    assert [k for k, v in first.policies.items() if second.policies[k] != v] == ["5"]
    with pytest.raises(ReplayMismatch, match="lock"):
        b.replay(first)
    c = mixed(policy={**policy, "ablate": [b.strategy.contributions[0].contribution_id]})
    assert c.fingerprint != b.fingerprint
    assert len(c.strategy.contributions) == len(b.strategy.contributions) - 1
    assert c.allocation(1228501) == b.allocation(1228501)


def test_fixed_anchors_and_explicit_roles_are_not_resampled() -> None:
    named = ["lord", "rebel", "loyalist", "rebel", "loyalist", "rebel", "renegade", "rebel"]
    selection = {"fixed": {"2": PEERS[0]}, "roles": named, "focus": FOCUS}
    env = mixed(selection=selection)
    for i in range(7):
        assignment = env.plan.selection.arrange(100 + i, i)
        assert assignment.roles and list(assignment.roles) == named
        assert assignment.generals and assignment.generals[1] == PEERS[0]
        assert assignment.focus_seat == [1, 3, 4, 5, 6, 7, 8][i]
    fixed = mixed(selection={"fixed": {str(n): g for n, g in enumerate(PEERS, 1)}})
    assert fixed.allocation(1228501).generals == tuple(PEERS)
    assert fixed.allocation(1228501).draws == ()


def test_draft_subsets_keep_skills_available_without_extra_candidates() -> None:
    ids = [g.id for g in CATALOG.resolve(["reference"]).content.generals]
    env = mixed(selection={"method": "draft", "pool": ids})
    assert {g.id for g in env.content.generals} == set(ids)
    assert any(skill.id == "diy.user_design.guo_jia.sheng_lun" for skill in env.content.skills)
    doc = env.play(1228501)[0].trace
    assert {g["id"] for g in doc.scenario["draft_pool"]} == set(ids)
    assert set(draft_evidence(doc)["general_ids"]).issubset(ids)
    assert env.replay(doc) == doc
