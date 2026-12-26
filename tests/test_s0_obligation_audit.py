"""Checks for the machine-readable S0 obligation audit and evidence bindings."""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest

from sgs.experiment.admission import evaluate_s0_workspace, load_candidate_catalog
from sgs.experiment.obligation_audit import (
    AUDIT_REPORT_SCHEMA,
    ObligationAuditError,
    _resolve_production_symbol,
    build_obligation_audit_report,
    main,
)

ROOT = Path(__file__).resolve().parents[1]
S0 = ROOT / "rulesets" / "standard-military" / "s0"
READY_IDS = {
    "card-rule:木牛流马",
    "card-rule:乐不思蜀",
    "card-rule:兵粮寸断",
    "card-rule:闪电",
    "card-rule:无懈可击",
    "timing:delayed-trick-judgment",
    "timing:card-use-windows",
    "timing:nullification-and-invalidity",
    "skill:std-general-20:国色",
    "card-rule:赤兔",
    "card-rule:大宛",
    "card-rule:紫骍",
    "card-rule:的卢",
    "card-rule:绝影",
    "card-rule:爪黄飞电",
    "card-rule:骅骝",
    "card-rule:决斗",
    "card-rule:借刀杀人",
    "card-rule:火攻",
    "card-rule:桃园结义",
    "card-rule:无中生有",
    "card-rule:万箭齐发",
    "card-rule:南蛮入侵",
    "card-rule:铁索连环",
    "card-rule:五谷丰登",
    "card-rule:杀",
    "card-rule:火杀",
    "card-rule:雷杀",
    "card-rule:过河拆桥",
    "card-rule:顺手牵羊",
    "card-rule:方天画戟",
    "card-rule:雌雄双股剑",
    "card-rule:诸葛连弩",
    "card-rule:丈八蛇矛",
    "card-rule:八卦阵",
    "card-rule:仁王盾",
    "card-rule:藤甲",
    "card-rule:白银狮子",
    "card-rule:古锭刀",
    "card-rule:寒冰剑",
    "card-rule:贯石斧",
    "card-rule:青釭剑",
    "card-rule:青龙偃月刀",
    "card-rule:麒麟弓",
    "card-rule:朱雀羽扇",
    "card-rule:闪",
    "card-rule:桃",
    "card-rule:酒",
    "general:std-general-09",
    "general:std-general-10",
    "general:std-general-01",
    "general:std-general-08",
    "general:std-general-12",
    "general:std-general-13",
    "general:std-general-14",
    "general:std-general-02",
    "general:std-general-03",
    "general:std-general-04",
    "general:std-general-05",
    "general:std-general-06",
    "general:std-general-07",
    "general:std-general-11",
    "general:std-general-17",
    "general:std-general-15",
    "general:std-general-18",
    "general:std-general-19",
    "general:std-general-23",
    "general:std-general-24",
    "general:std-general-25",
    "general:std-general-16",
    "general:std-general-21",
    "general:std-general-22",
    "general:std-general-20",
    "mode:eight-player:initial-setup",
    "mode:eight-player:identity-visibility",
    "mode:eight-player:lord-health",
    "mode:eight-player:role-roster",
    "mode:eight-player:death-consequences",
    "mode:eight-player:terminal-victory",
    "skill:std-general-09:武圣",
    "skill:std-general-10:咆哮",
    "skill:std-general-12:龙胆",
    "skill:std-general-13:马术",
    "skill:std-general-13:铁骑",
    "skill:std-general-14:集智",
    "skill:std-general-14:奇才",
    "skill:std-general-02:反馈",
    "skill:std-general-02:鬼才",
    "skill:std-general-03:刚烈",
    "skill:std-general-04:突袭",
    "skill:std-general-05:裸衣",
    "skill:std-general-06:天妒",
    "skill:std-general-01:奸雄",
    "skill:std-general-01:护驾",
    "skill:std-general-08:仁德",
    "skill:std-general-08:激将",
    "skill:std-general-06:遗计",
    "skill:std-general-11:空城",
    "skill:std-general-11:观星",
    "skill:std-general-17:克己",
    "skill:std-general-20:流离",
    "skill:std-general-07:倾国",
    "skill:std-general-07:洛神",
    "skill:std-general-15:制衡",
    "skill:std-general-15:救援",
    "skill:std-general-18:苦肉",
    "skill:std-general-19:反间",
    "skill:std-general-19:英姿",
    "skill:std-general-23:急救",
    "skill:std-general-23:青囊",
    "skill:std-general-24:无双",
    "skill:std-general-25:闭月",
    "skill:std-general-25:离间",
    "skill:std-general-16:奇袭",
    "skill:std-general-21:谦逊",
    "skill:std-general-21:连营",
    "skill:std-general-22:结姻",
    "skill:std-general-22:枭姬",
    "timing:attribute-and-linked-chain",
    "timing:draw-and-deck-recycle",
    "timing:inserted-and-multi-target",
    "timing:damage-windows",
    "timing:death-and-terminal",
    "timing:dying-interruption",
    "timing:turn-phases",
    "timing:dynamic-skill-membership",
    "timing:trigger-order",
    "counter:grant-instance-scope",
    "counter:turn-phase-lifecycle",
    "modifier:composition-and-conflict",
    "modifier:official-keys-and-scope",
}


def _copy_s0(tmp_path: Path, *, candidate: bool = True) -> Path:
    target = tmp_path / "s0"
    ignore = shutil.ignore_patterns("*.frozen.json") if candidate else None
    shutil.copytree(S0, target, ignore=ignore)
    return target


def _read(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(payload, dict)
    return payload


def _write(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_candidate_expands_all_131_obligations_and_keeps_formal_gate_blocked(
    tmp_path: Path,
) -> None:
    candidate = _copy_s0(tmp_path)
    report = build_obligation_audit_report(candidate)
    catalog = load_candidate_catalog(S0 / "manifest")
    catalog_ids = {item.id for item in catalog.requirements}
    entries = report["obligations"]

    assert report["schema"] == AUDIT_REPORT_SCHEMA
    assert report["baseline"] == "bahamut-2018.3-16"
    assert len(catalog_ids) == 131
    assert len(entries) == 131
    assert {entry["obligation_id"] for entry in entries} == catalog_ids
    assert len({entry["obligation_id"] for entry in entries}) == 131
    assert sum(group["total"] for group in report["by_group"].values()) == 131
    assert set(report["summary"]["readiness"]) <= {
        "blocked_implementation",
        "blocked_source",
        "ready_for_freeze",
    }

    ready = {
        entry["obligation_id"] for entry in entries if entry["readiness"] == "ready_for_freeze"
    }
    assert ready == READY_IDS
    for entry in entries:
        if entry["obligation_id"] in READY_IDS:
            assert entry["baseline"]["status"] == "confirmed"
            assert entry["baseline"]["locator"]
            assert entry["baseline"]["conditions"]
            assert not entry["blockers"]
            assert entry["spec_complete"] is True
            assert entry["interpretation_status"] == "confirmed"
            assert entry["interpretation_refs"]
            assert all(
                report["interpretations"][reference]["status"] == "confirmed"
                for reference in entry["interpretation_refs"]
            )
            assert entry["production"]["status"] == "complete"
            assert entry["production"]["paths"]
            assert entry["production"]["remaining"] == []
            assert len(entry["evidence"]["full_duty_tests"]) >= 2
            assert entry["evidence"]["oracle"]
            binding = entry["evidence"]["binding"]
            assert binding["production_sources"] and binding["test_sources"]
        else:
            assert entry["readiness"] != "ready_for_freeze"
            assert entry["blockers"]

    formal = report["formal_admission"]
    gate = evaluate_s0_workspace(candidate)
    assert formal == {
        "status": "blocked",
        "ruleset_version": gate.ruleset_version,
        "required": 131,
        "covered": 0,
        "issue_codes": [
            "MISSING_COVERAGE",
            "RULESET_NOT_FROZEN",
            "UNRESOLVED_SCOPE_GAP",
        ],
        "scope_gap_ids": [
            "scope:card:木牛流马",
        ],
        "frozen_obligations": 0,
        "note": formal["note"],
    }
    assert gate.status == "blocked" and gate.required == 131 and gate.covered == 0
    assert _read(S0 / "coverage.candidate.json")["entries"] == []
    assert report["summary"]["ready_for_freeze_ids"] == sorted(READY_IDS)
    assert report["summary"]["total"] == 131
    assert report["summary"]["candidate_reviews_total"] == 98


def test_ready_evidence_binds_the_actual_source_file_digests() -> None:
    report = build_obligation_audit_report(S0)
    ready_entries = [
        entry for entry in report["obligations"] if entry["readiness"] == "ready_for_freeze"
    ]
    assert len(ready_entries) == len(READY_IDS)
    for entry in ready_entries:
        binding = entry["evidence"]["binding"]
        assert binding["production_sources"]
        assert binding["test_sources"]
        for relative, digest in binding["production_sources"].items():
            assert relative.startswith(("src/", "generals/"))
            assert digest == _sha256(ROOT / relative)
        for relative, digest in binding["test_sources"].items():
            assert relative.startswith("tests/test_")
            assert digest == _sha256(ROOT / relative)


def test_reference_general_evidence_binds_root_package_sources() -> None:
    report = build_obligation_audit_report(S0)
    by_id = {entry["obligation_id"]: entry for entry in report["obligations"]}
    for obligation_id, source in (
        ("general:std-general-09", "generals/guan_yu.py"),
        ("skill:std-general-09:武圣", "generals/guan_yu.py"),
        ("general:std-general-10", "generals/zhang_fei.py"),
        ("skill:std-general-10:咆哮", "generals/zhang_fei.py"),
        ("general:std-general-12", "generals/zhao_yun.py"),
        ("skill:std-general-12:龙胆", "generals/zhao_yun.py"),
        ("general:std-general-13", "generals/ma_chao.py"),
        ("skill:std-general-13:马术", "generals/ma_chao.py"),
        ("skill:std-general-13:铁骑", "generals/ma_chao.py"),
        ("general:std-general-14", "generals/huang_yue_ying.py"),
        ("skill:std-general-14:集智", "generals/huang_yue_ying.py"),
        ("skill:std-general-14:奇才", "generals/huang_yue_ying.py"),
        ("general:std-general-02", "generals/si_ma_yi.py"),
        ("skill:std-general-02:反馈", "generals/si_ma_yi.py"),
        ("skill:std-general-02:鬼才", "generals/si_ma_yi.py"),
        ("general:std-general-03", "generals/xia_hou_dun.py"),
        ("skill:std-general-03:刚烈", "generals/xia_hou_dun.py"),
        ("general:std-general-04", "generals/zhang_liao.py"),
        ("skill:std-general-04:突袭", "generals/zhang_liao.py"),
        ("general:std-general-06", "generals/guo_jia.py"),
        ("general:std-general-01", "generals/cao_cao.py"),
        ("skill:std-general-01:奸雄", "generals/cao_cao.py"),
        ("skill:std-general-01:护驾", "generals/cao_cao.py"),
        ("general:std-general-08", "generals/liu_bei.py"),
        ("skill:std-general-08:仁德", "generals/liu_bei.py"),
        ("skill:std-general-08:激将", "generals/liu_bei.py"),
        ("skill:std-general-06:天妒", "generals/guo_jia.py"),
        ("skill:std-general-06:遗计", "generals/guo_jia.py"),
        ("general:std-general-11", "generals/zhuge_liang.py"),
        ("skill:std-general-11:观星", "generals/zhuge_liang.py"),
        ("skill:std-general-11:空城", "generals/zhuge_liang.py"),
        ("general:std-general-18", "generals/huang_gai.py"),
        ("skill:std-general-18:苦肉", "generals/huang_gai.py"),
        ("skill:std-general-07:倾国", "generals/zhen_ji.py"),
        ("general:std-general-07", "generals/zhen_ji.py"),
        ("skill:std-general-07:洛神", "generals/zhen_ji.py"),
        ("skill:std-general-15:制衡", "generals/sun_quan.py"),
        ("general:std-general-15", "generals/sun_quan.py"),
        ("skill:std-general-15:救援", "generals/sun_quan.py"),
        ("general:std-general-19", "generals/zhou_yu.py"),
        ("skill:std-general-19:反间", "generals/zhou_yu.py"),
        ("skill:std-general-19:英姿", "generals/zhou_yu.py"),
        ("general:std-general-23", "generals/hua_tuo.py"),
        ("skill:std-general-23:急救", "generals/hua_tuo.py"),
        ("skill:std-general-23:青囊", "generals/hua_tuo.py"),
        ("general:std-general-24", "generals/lv_bu.py"),
        ("general:std-general-25", "generals/diao_chan.py"),
        ("skill:std-general-25:闭月", "generals/diao_chan.py"),
        ("general:std-general-16", "generals/gan_ning.py"),
        ("skill:std-general-16:奇袭", "generals/gan_ning.py"),
        ("general:std-general-21", "generals/lu_xun.py"),
        ("skill:std-general-21:谦逊", "generals/lu_xun.py"),
        ("skill:std-general-21:连营", "generals/lu_xun.py"),
        ("general:std-general-17", "generals/lv_meng.py"),
        ("skill:std-general-17:克己", "generals/lv_meng.py"),
        ("general:std-general-22", "generals/sun_shang_xiang.py"),
        ("skill:std-general-22:结姻", "generals/sun_shang_xiang.py"),
        ("skill:std-general-22:枭姬", "generals/sun_shang_xiang.py"),
        ("general:std-general-20", "generals/da_qiao.py"),
        ("skill:std-general-20:流离", "generals/da_qiao.py"),
    ):
        entry = by_id[obligation_id]
        assert entry["readiness"] == "ready_for_freeze"
        binding = entry["evidence"]["binding"]
        assert binding["production_sources"][source] == _sha256(ROOT / source)


def test_production_resolver_temporarily_exposes_repo_root_for_cli_imports(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sys.modules.pop("generals.guan_yu", None)
    sys.modules.pop("generals", None)
    monkeypatch.setattr(
        sys,
        "path",
        [entry for entry in sys.path if Path(entry or ".").resolve() != ROOT],
    )

    source = _resolve_production_symbol("generals.guan_yu:GuanYu")

    assert source == ROOT / "generals" / "guan_yu.py"
    assert str(ROOT) not in sys.path


def test_checked_in_reports_are_current_and_check_detects_tampering(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    s0 = _copy_s0(tmp_path, candidate=False)
    assert main(["--s0-dir", str(s0), "--write"]) == 0
    generated_json = (s0 / "obligation-audit.report.json").read_text(encoding="utf-8")
    generated_md = (s0 / "obligation-audit.md").read_text(encoding="utf-8")
    assert generated_json == (S0 / "obligation-audit.report.json").read_text(encoding="utf-8")
    assert generated_md == (S0 / "obligation-audit.md").read_text(encoding="utf-8")
    capsys.readouterr()
    assert main(["--s0-dir", str(s0), "--check"]) == 0
    assert "total=131" in capsys.readouterr().out

    payload = _read(s0 / "obligation-audit.report.json")
    payload["formal_admission"]["status"] = "forged"
    _write(s0 / "obligation-audit.report.json", payload)
    assert main(["--s0-dir", str(s0), "--check"]) == 1
    assert "report is stale" in capsys.readouterr().err

    assert main(["--s0-dir", str(s0), "--write"]) == 0
    (s0 / "obligation-audit.md").write_text("stale report\n", encoding="utf-8")
    assert main(["--s0-dir", str(s0), "--check"]) == 1
    assert "report is stale" in capsys.readouterr().err
    assert main(["--s0-dir", str(tmp_path / "missing")]) == 2
    assert "invalid obligation audit" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        (
            lambda policy: policy["obligations"]["mode:eight-player:role-roster"]["production"][
                "paths"
            ].append("sgs.rules.identity:not_a_real_audit_symbol"),
            "unknown production symbol",
        ),
        (
            lambda policy: policy["obligations"]["mode:eight-player:role-roster"][
                "full_duty_tests"
            ].append("tests/test_identity.py::not_a_real_test"),
            "unknown full-duty test",
        ),
        (
            lambda policy: policy["obligations"]["mode:eight-player:role-roster"][
                "full_duty_tests"
            ].append(
                "tests/test_identity.py::test_role_assignment_requires_exact_multiset_and_finds_unique_lord"
            ),
            "duplicate full-duty test",
        ),
        (
            lambda policy: policy["obligations"].__setitem__(
                "not:an:obligation",
                policy["obligations"]["mode:eight-player:role-roster"],
            ),
            "unknown obligation overrides",
        ),
        (
            lambda policy: policy["groups"][0]["dependencies"].append("identity-mode"),
            "unknown or self dependencies",
        ),
        (
            lambda policy: policy["groups"][5]["dependencies"].append("identity-mode"),
            "cycle",
        ),
    ],
)
def test_audit_rejects_broken_policy_bindings(
    tmp_path: Path,
    mutation: Any,
    message: str,
) -> None:
    s0 = _copy_s0(tmp_path)
    policy_path = s0 / "obligation-audit.json"
    policy = _read(policy_path)
    mutation(policy)
    _write(policy_path, policy)
    with pytest.raises(ObligationAuditError, match=message):
        build_obligation_audit_report(s0)


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        (
            lambda entry: entry.__setitem__("oracle", None),
            "full-duty tests require confirmed complete source",
        ),
        (
            lambda entry: entry["production"].__setitem__("status", "partial"),
            "full-duty tests require confirmed complete source",
        ),
        (
            lambda entry: entry["baseline"].__setitem__("status", "partial"),
            "full-duty tests require confirmed complete source",
        ),
        (
            lambda entry: entry["production"].__setitem__("remaining", ["unreviewed work"]),
            "complete production still lists remaining work",
        ),
    ],
)
def test_full_duty_claims_cannot_be_detached_from_complete_evidence(
    tmp_path: Path,
    mutation: Any,
    message: str,
) -> None:
    s0 = _copy_s0(tmp_path)
    policy_path = s0 / "obligation-audit.json"
    policy = _read(policy_path)
    mutation(policy["obligations"]["mode:eight-player:role-roster"])
    _write(policy_path, policy)
    with pytest.raises(ObligationAuditError, match=message):
        build_obligation_audit_report(s0)


def test_removing_full_duty_evidence_downgrades_readiness_without_changing_gate(
    tmp_path: Path,
) -> None:
    s0 = _copy_s0(tmp_path)
    policy_path = s0 / "obligation-audit.json"
    policy = _read(policy_path)
    entry = policy["obligations"]["mode:eight-player:role-roster"]
    entry["full_duty_tests"] = []
    entry["oracle"] = None
    _write(policy_path, policy)

    report = build_obligation_audit_report(s0)
    roster = next(
        item
        for item in report["obligations"]
        if item["obligation_id"] == "mode:eight-player:role-roster"
    )
    assert roster["readiness"] == "blocked_evidence"
    assert "evidence:no_full_duty_tests" in roster["blockers"]
    assert "evidence:no_independent_oracle" in roster["blockers"]
    assert set(report["summary"]["ready_for_freeze_ids"]) == READY_IDS - {
        "mode:eight-player:role-roster"
    }
    assert report["formal_admission"]["status"] == "blocked"
    assert report["formal_admission"]["covered"] == 0
    assert report["formal_admission"]["required"] == 131


def test_ready_requires_confirmed_source_interpretation_separate_from_implementation(
    tmp_path: Path,
) -> None:
    s0 = _copy_s0(tmp_path)
    policy_path = s0 / "obligation-audit.json"
    original = _read(policy_path)

    policy = json.loads(json.dumps(original))
    policy["obligations"]["general:std-general-09"]["interpretation_refs"] = []
    _write(policy_path, policy)
    report = build_obligation_audit_report(s0)
    entry = next(
        item for item in report["obligations"] if item["obligation_id"] == "general:std-general-09"
    )
    assert entry["production"]["status"] == "complete"
    assert entry["evidence"]["full_duty_tests"]
    assert entry["interpretation_status"] == "not_reviewed"
    assert entry["readiness"] == "blocked_spec"
    assert "interpretation:not_reviewed" in entry["blockers"]
    assert report["formal_admission"]["status"] == "blocked"

    policy = json.loads(json.dumps(original))
    policy["interpretations"]["interp.reference-metadata"]["status"] = "provisional"
    policy["interpretations"]["interp.reference-metadata"]["open_questions"] = [
        "A competing reading of general metadata remains under review."
    ]
    _write(policy_path, policy)
    report = build_obligation_audit_report(s0)
    affected = next(
        item for item in report["obligations"] if item["obligation_id"] == "general:std-general-09"
    )
    assert affected["readiness"] == "blocked_spec"
    assert "interpretation:interp.reference-metadata:provisional" in affected["blockers"]
    assert report["formal_admission"]["covered"] == 0


def test_confirmed_interpretation_cannot_retain_open_ambiguity(tmp_path: Path) -> None:
    s0 = _copy_s0(tmp_path)
    policy_path = s0 / "obligation-audit.json"
    policy = _read(policy_path)
    interpretation = policy["interpretations"]["interp.reference-metadata"]
    interpretation["open_questions"] = ["Unresolved alternative reading."]
    _write(policy_path, policy)
    with pytest.raises(ObligationAuditError, match="still has open/competing readings"):
        build_obligation_audit_report(s0)


def test_ready_requires_source_fidelity_cross_check_not_only_production_conformance(
    tmp_path: Path,
) -> None:
    s0 = _copy_s0(tmp_path)
    policy_path = s0 / "obligation-audit.json"
    original = _read(policy_path)

    policy = json.loads(json.dumps(original))
    interpretation = policy["interpretations"]["interp.reference-metadata"]
    interpretation["cross_checks"] = []
    interpretation["conformance_checks"] = [
        "A production trace and a test that passes against the current implementation."
    ]
    _write(policy_path, policy)
    with pytest.raises(ObligationAuditError, match="source-fidelity cross_check"):
        build_obligation_audit_report(s0)

    policy = json.loads(json.dumps(original))
    interpretation = policy["interpretations"]["interp.reference-metadata"]
    interpretation["cross_checks"][0]["kind"] = "logical_consequence"
    _write(policy_path, policy)
    with pytest.raises(ObligationAuditError, match="source-fidelity cross_check"):
        build_obligation_audit_report(s0)


def test_confirmed_interpretation_needs_distinguishing_case_and_resolved_cross_check(
    tmp_path: Path,
) -> None:
    s0 = _copy_s0(tmp_path)
    policy_path = s0 / "obligation-audit.json"
    original = _read(policy_path)

    policy = json.loads(json.dumps(original))
    policy["interpretations"]["interp.reference-metadata"]["distinguishing_cases"] = []
    _write(policy_path, policy)
    with pytest.raises(ObligationAuditError, match="needs distinguishing_cases"):
        build_obligation_audit_report(s0)

    policy = json.loads(json.dumps(original))
    policy["interpretations"]["interp.reference-metadata"]["cross_checks"][0]["result"] = (
        "contradicts"
    )
    _write(policy_path, policy)
    with pytest.raises(ObligationAuditError, match="contradicting cross_check"):
        build_obligation_audit_report(s0)


def test_interpretation_sources_must_be_versioned_and_independent_source_distinct(
    tmp_path: Path,
) -> None:
    s0 = _copy_s0(tmp_path)
    policy_path = s0 / "obligation-audit.json"
    original = _read(policy_path)

    policy = json.loads(json.dumps(original))
    del policy["sources"]
    _write(policy_path, policy)
    with pytest.raises(ObligationAuditError, match="non-empty sources object"):
        build_obligation_audit_report(s0)

    policy = json.loads(json.dumps(original))
    policy["sources"]["bahamut-2018.3-16"]["version"] = ""
    _write(policy_path, policy)
    with pytest.raises(ObligationAuditError, match="needs non-empty version"):
        build_obligation_audit_report(s0)

    policy = json.loads(json.dumps(original))
    policy["sources"]["gltjk-3.0-2014"]["role"] = "selected-historical-baseline"
    _write(policy_path, policy)
    with pytest.raises(ObligationAuditError, match="only source with role"):
        build_obligation_audit_report(s0)

    policy = json.loads(json.dumps(original))
    policy["interpretations"]["interp.reference-metadata"]["cross_checks"][0]["source"] = (
        "undeclared-source"
    )
    _write(policy_path, policy)
    with pytest.raises(ObligationAuditError, match="cross_check cites unknown source"):
        build_obligation_audit_report(s0)

    policy = json.loads(json.dumps(original))
    cross_check = policy["interpretations"]["interp.peach-garden-all-targets"]["cross_checks"][0]
    cross_check["kind"] = "independent_source"
    cross_check["source"] = "bahamut-2018.3-16"
    _write(policy_path, policy)
    with pytest.raises(ObligationAuditError, match="must name a non-baseline source"):
        build_obligation_audit_report(s0)


def test_report_separates_source_fidelity_from_conformance_without_changing_gate(
    tmp_path: Path,
) -> None:
    report = build_obligation_audit_report(_copy_s0(tmp_path))

    assert report["sources"]["bahamut-2018.3-16"]["role"] == "selected-historical-baseline"
    assert report["sources"]["gltjk-3.0-2014"]["version"] == "GLTJK 3.0 (2014-04-11)"
    assert report["sources"]["fallwaterhouse-2012-04-27"]["role"] == (
        "independent-historical-cross-check"
    )
    assert report["summary"]["interpretation_records"] == {"confirmed": 79}
    assert report["summary"]["interpretations_with_source_fidelity_anchor"] == 79
    assert report["summary"]["interpretations_with_independent_source_cross_check"] == 13
    assert report["summary"]["interpretation_cross_check_results"].get("contradicts", 0) == 0

    for interpretation_id, details in report["interpretations"].items():
        if details["status"] == "confirmed":
            assert details["source_fidelity_anchor_count"] >= 1, interpretation_id
            assert details["distinguishing_cases"], interpretation_id
        assert all(item["kind"] != "implementation_trace" for item in details["cross_checks"])

    treasure = report["interpretations"]["interp.wooden-ox-storage-permission"]
    assert treasure["status"] == "confirmed"
    assert treasure["source_fidelity_anchor_count"] == 3
    assert len(treasure["distinguishing_cases"]) == 3
    placements = report["interpretations"]["interp.named-general-placements"]
    assert placements["status"] == "confirmed" and len(placements["cross_checks"]) == 2
    assert len(placements["distinguishing_cases"]) >= 2
    lifetime = report["interpretations"]["interp.source-departure-unfinished-effect"]
    assert lifetime["status"] == "confirmed"
    assert lifetime["source_fidelity_anchor_count"] == 3
    assert len(lifetime["distinguishing_cases"]) == 2
    active = report["interpretations"]["interp.once-per-game-active-reacquisition"]
    assert active["status"] == "confirmed"
    assert {check["kind"] for check in active["cross_checks"]} == {
        "section_cross_reference",
        "worked_example",
    }
    assert active["source_fidelity_anchor_count"] == 2
    assert not active["open_questions"]
    assert active["conformance_checks"] and not active["competing_interpretations"]
    assert report["formal_admission"]["status"] == "blocked"
    assert report["formal_admission"]["required"] == 131
    assert report["formal_admission"]["covered"] == 0


def test_review_map_links_statuses_and_unmapped_framework_reviews_are_checked(
    tmp_path: Path,
) -> None:
    s0 = _copy_s0(tmp_path)
    policy_path = s0 / "obligation-audit.json"
    original_policy = _read(policy_path)

    policy = json.loads(json.dumps(original_policy))
    del policy["cross_cutting_reviews"]["review.selection-public-private"]
    _write(policy_path, policy)
    with pytest.raises(ObligationAuditError, match="unmapped cross-cutting review"):
        build_obligation_audit_report(s0)

    policy = json.loads(json.dumps(original_policy))
    policy["cross_cutting_reviews"] = {
        "review.turn-phases": {"linked_obligations": ["timing:turn-phases"]}
    }
    _write(policy_path, policy)
    with pytest.raises(ObligationAuditError, match="must not claim one obligation"):
        build_obligation_audit_report(s0)

    _write(policy_path, original_policy)
    review_map_path = s0 / "review-map.candidate.json"
    original_review_map = _read(review_map_path)
    review_map = json.loads(json.dumps(original_review_map))
    review_map["reviews"][0]["status"] = "invented_status"
    _write(review_map_path, review_map)
    with pytest.raises(ObligationAuditError, match="unknown status"):
        build_obligation_audit_report(s0)

    review_map = json.loads(json.dumps(original_review_map))
    review_map["reviews"][0]["evidence_tests"] = ["tests/test_identity.py::not_a_real_test"]
    _write(review_map_path, review_map)
    with pytest.raises(ObligationAuditError, match=r"test_identity.py::not_a_real_test"):
        build_obligation_audit_report(s0)
