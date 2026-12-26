"""Exercise real positive admission only after the full-suite receipt exists."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from experiments.reference_draft import pair
from sgs.experiment.reference import read_reference

_METRIC = Path(__file__).with_name("metrics") / "first_play.py"
_SEED = "1228201"


def _cli(*args: Path | str, code: int = 0) -> str:
    result = subprocess.run(
        ["sgs-study", *args], capture_output=True, text=True, check=False, encoding="utf-8"
    )
    if result.returncode != code:
        raise RuntimeError(f"{args} exited {result.returncode}: {result.stdout} {result.stderr}")
    return result.stdout + result.stderr


def verify(directory: Path) -> None:
    study = directory / "run"
    path = study / f"{_SEED}.trace.json"
    _cli("run", "--seed", _SEED, "--draft-policy", "first", "--output-dir", study)
    index, (document,) = read_reference(study)
    assert document.outcome is not None and document.outcome["status"] == "reference-terminal"
    assert len(document.scenario["draft_pool"]) == 25
    assert index["reference"]["rules_admission"]["status"] == "admitted"
    assert index["runs"][0]["draft"]["first_options"] == 8
    assert index["runs"][0]["policy_telemetry"]["trace_decision_links"]["linked_decisions"] == len(
        document.decisions
    )
    _cli("replay", path)
    expected = path.read_bytes()
    report = directory / "report"
    _cli("analyze", study, "--output-dir", report, "--metric", _METRIC)
    assert path.read_bytes() == expected
    first = json.loads((report / "analysis.json").read_bytes())
    assert first["mode"] == "reference-archive" and first["admitted"] is False
    assert first["win_rates"]["marginal_baseline"]["pooled_seat_terminal_samples"] == 8
    assert len(first["win_rates"]["by_general"]) == 8
    assert first["decision_agency"]["total_decisions"] == len(document.decisions)
    assert all(
        first[key]
        for key in ("survival", "targeting_and_responses", "resources", "skills", "complexity")
    )
    result = first["extensions"]["first_play"]["per_run"][document.game_id]
    assert len(result["value"]) == 8 and result["evidence"]
    assert all(1 <= row["seq"] <= len(document.records) for row in result["evidence"])

    uniform = directory / "uniform"
    _cli("run", "--seed", _SEED, "--output-dir", uniform)
    index_b, (other_document,) = read_reference(uniform)
    result_pair = pair(document, other_document, index["runs"][0], index_b["runs"][0])
    assert result_pair["first_difference"] == 21
    assert result_pair["changed_menus"] == [2, 3, 4]
    assert result_pair["uniform"]["choices"][0]["selected_index"] == 3

    capped = directory / "capped"
    _cli("run", "--seed", _SEED, "--max-phases", "1", "--output-dir", capped, code=1)
    cap_report = directory / "censored"
    _cli("analyze", capped, "--output-dir", cap_report, "--metric", _METRIC)
    other = json.loads((cap_report / "analysis.json").read_bytes())
    assert other["dataset"]["status_counts"] == {"capped": 1}
    assert other["win_rates"]["marginal_baseline"]["pooled_seat_terminal_samples"] == 0
    assert other["extensions"]["first_play"]["summary"]["unavailable_runs"] == 1
    assert other["drafts"][0]["status"] == "observed"

    # Only mutate private copies in this temporary directory.
    assert _cli("run", "--seed", _SEED, "--output-dir", study, code=2)
    assert path.read_bytes() == expected
    edited = json.loads(expected)
    edited["scenario"]["reference"]["catalog_digest"] = "0" * 64
    path.write_text(json.dumps(edited), encoding="utf-8")
    rejected = directory / "rejected"
    assert "digest differs" in _cli("analyze", study, "--output-dir", rejected, code=2)
    assert not rejected.exists()
    assert "checked release" in _cli("replay", path, code=2)
    print(f"verified reference draft, {len(document.records)} records, cap and mismatch rejection")


if __name__ == "__main__":
    with TemporaryDirectory(prefix="sgs-study-") as name:
        verify(Path(name))
