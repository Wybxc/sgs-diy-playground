"""Release scope and the old candidate path remain independently verifiable."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from experiments import verify_rule_evidence as runner
from sgs.experiment.admission import (
    FROZEN_CATALOG_FILENAME,
    FROZEN_LEDGER_FILENAME,
    REVIEWED_S0_SNAPSHOT,
    VERIFIED_LEDGER_SCHEMA,
    ExperimentNotAdmitted,
    evaluate_admission,
    evaluate_s0_workspace,
    load_candidate_catalog,
    load_frozen_catalog,
    load_ledger,
)
from sgs.experiment.obligation_audit import build_obligation_audit_report
from sgs.experiment.rule_evidence import (
    EVIDENCE_FILENAME,
    EvidenceError,
    checked_bindings,
    input_hashes,
    rule_hash,
)

ROOT = Path(__file__).resolve().parents[1]
S0 = ROOT / "rulesets/standard-military/s0"


def test_reviewed_catalog_fixes_every_source_scope_decision_and_binding() -> None:
    frozen = load_frozen_catalog(S0 / "manifest")
    candidate = load_candidate_catalog(S0 / "manifest")
    ledger = load_ledger(S0 / FROZEN_LEDGER_FILENAME)
    assert frozen.version == "bahamut-2018.3-16.identity8.s0.1"
    assert frozen.frozen_snapshot == REVIEWED_S0_SNAPSHOT
    assert frozen.requirements == candidate.requirements
    assert len(frozen.requirements) == 131 and not frozen.scope_gaps
    assert [g.id for g in candidate.scope_gaps] == ["scope:card:木牛流马"]
    assert frozen.review_digest == input_hashes(ROOT, S0)["audit"]
    assert frozen.rule_digest == rule_hash(ROOT)
    assert ledger.catalog_digest == frozen.digest
    assert (
        json.loads((S0 / FROZEN_LEDGER_FILENAME).read_bytes())["schema"] == VERIFIED_LEDGER_SCHEMA
    )
    ids = [r.id for r in frozen.requirements]
    assert [c.requirement_id for c in ledger.entries] == ids
    bindings = checked_bindings(json.loads((S0 / "obligation-audit.json").read_bytes()), set(ids))
    assert {c.requirement_id: (c.implementations, c.tests) for c in ledger.entries} == bindings
    # This is the structural check. CI separately runs the gate on the freshly checked test record.
    evaluate_admission(frozen, ledger).require()
    assert build_obligation_audit_report(S0)["formal_admission"]["frozen_obligations"] == 131


@pytest.mark.parametrize("change", ["decision", "version", "review", "rules"])
def test_regenerating_ledger_and_catalog_together_cannot_substitute_a_different_release(
    tmp_path: Path, change: str
) -> None:
    s0 = shutil.copytree(S0, tmp_path / "copy")
    catalog = s0 / "manifest" / FROZEN_CATALOG_FILENAME
    data = json.loads(catalog.read_bytes())
    if change == "decision":
        data["resolutions"]["scope:card:木牛流马"]["resolution"] = "unreviewed variant"
    else:
        field = {"version": "version", "review": "review_digest", "rules": "rule_digest"}[change]
        data[field] = "another"
    catalog.write_text(json.dumps(data))
    updated = load_frozen_catalog(catalog.parent)
    ledger = s0 / FROZEN_LEDGER_FILENAME
    claims = json.loads(ledger.read_bytes())
    claims["catalog_digest"] = updated.digest
    ledger.write_text(json.dumps(claims))
    evaluate_admission(updated, load_ledger(ledger)).require()
    gate = evaluate_s0_workspace(s0)
    assert "UNREVIEWED_SNAPSHOT" in {i.code for i in gate.issues}
    assert gate.covered == 0 and len(gate.missing) == 131
    with pytest.raises(ExperimentNotAdmitted):
        gate.require()
    assert build_obligation_audit_report(s0)["formal_admission"]["frozen_obligations"] == 0


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ("binding", "COVERAGE_BINDING_MISMATCH"),
        ("omission", "MISSING_COVERAGE"),
        ("review", "FROZEN_INPUTS_STALE"),
        ("case", "INVALID_RULE_EVIDENCE"),
    ],
)
def test_receipt_refresh_will_not_repair_an_invalid_release(
    tmp_path: Path, change: str, problem: str
) -> None:
    s0 = shutil.copytree(S0, tmp_path / "copy")
    path = s0 / FROZEN_LEDGER_FILENAME
    claims = json.loads(path.read_bytes())
    claims["verified_tests_digest"] = "superseded"
    if change == "binding":
        claims["entries"][0]["tests"] = claims["entries"][1]["tests"]
    elif change == "omission":
        claims["entries"].pop()
    elif change == "review":
        audit = s0 / "review-map.candidate.json"
        audit.write_bytes(audit.read_bytes() + b"\n")
    else:
        proof = s0 / EVIDENCE_FILENAME
        record = json.loads(proof.read_bytes())
        record["passed"].pop()
        proof.write_text(json.dumps(record))
    before = json.dumps(claims).encode()
    path.write_bytes(before)
    with pytest.raises(EvidenceError, match=problem):
        runner._refresh_ledger(s0)
    assert path.read_bytes() == before


def test_refresh_requires_a_successful_run(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []

    def fail(*, write: bool) -> None:
        calls.append(("test", write))
        raise EvidenceError("no replacement proof")

    monkeypatch.setattr(runner, "verify", fail)
    monkeypatch.setattr(runner, "_refresh_ledger", lambda s0: calls.append(("write", s0)))
    assert runner.main(["--refresh"]) == 1
    assert calls == [("test", True)]
