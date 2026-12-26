"""Process deadlines cover the author import and never turn missing bytes into a loss."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sgs.simulation import supervision
from sgs.simulation.development_cli import main
from sgs.simulation.production import DevelopmentConfig, run_development_game


def _run(folder: Path, *extra: str, timeout: str = "30") -> list[str]:
    return [
        "run",
        "--trace-dir",
        str(folder),
        "--timeout-seconds",
        timeout,
        "--max-phases",
        "1",
        "--seed",
        "71",
        *extra,
    ]


def test_timed_out_import_does_not_publish_and_next_seed_is_still_played(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # This tests a real worker stuck before the effect interpreter can even start.
    extension = tmp_path / "sometimes_slow.py"
    extension.write_text(
        "from pathlib import Path\nimport time\n"
        "marker = Path(__file__).with_suffix('.marker')\n"
        "if not marker.exists():\n"
        "    marker.touch()\n    time.sleep(90)\n"
        "from generals import SGS_EXTENSION\n",
        encoding="utf-8",
    )
    folder = tmp_path / "study"
    code = main(
        _run(
            folder, "--extension", str(extension), "--draft", "--seed", "72", "--json", timeout="5"
        )
    )
    assert code == 1
    summary = json.loads(capsys.readouterr().out)
    assert summary["counts"] == {"timeout": 1, "capped": 1}
    assert not (folder / "71.trace.json").exists()
    docs, evidence = supervision.read_supervised(folder)
    assert [d.seed for d in docs] == [72]
    assert evidence["planned"] == 2 and evidence["recorded"] == 1
    lost = summary["runs"][0]
    assert all(lost[key] is None for key in ("trace_path", "sha256", "outcome", "records"))
    assert main(["analyze", str(folder), "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["supervision"] == evidence and report["dataset"]["document_count"] == 1
    assert report["win_rates"]["marginal_baseline"]["pooled_seat_terminal_samples"] == 0
    data = folder / "72.trace.json"
    data.write_bytes(data.read_bytes() + b" ")
    assert main(["analyze", str(folder)]) == 1
    assert "digest differs" in capsys.readouterr().err


def test_completed_worker_matches_production_exactly_and_rejects_unindexed_files(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "supervised"
    assert main(_run(folder)) == 0
    docs, status = supervision.read_supervised(folder)
    original = run_development_game(
        DevelopmentConfig(
            game_id="standard-military-development-71",
            seed=71,
            policy="structured",
            max_phases=1,
        )
    )
    assert docs == [original.trace] and status["counts"] == {"capped": 1}
    assert main(_run(folder)) == 1
    (folder / "extra.trace.json").write_text("{}")
    with pytest.raises(ValueError, match="unindexed"):
        supervision.read_supervised(folder)


def test_lost_recording_and_worker_exit_have_distinct_statuses(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    crashed = tmp_path / "crash.py"
    crashed.write_text("raise SystemExit(19)\n")
    directory = tmp_path / "crashed"
    assert main(_run(directory, "--extension", str(crashed))) == 1
    docs, batch = supervision.read_supervised(directory)
    assert not docs and batch["counts"] == {"worker-error": 1}

    def no_space(*_: object) -> None:
        raise OSError("test: no space on disk")

    directory = tmp_path / "failed-recording"
    monkeypatch.setattr(supervision.os, "link", no_space)
    assert main(_run(directory)) == 1
    docs, batch = supervision.read_supervised(directory)
    assert not docs and batch["counts"] == {"recording-error": 1}
    assert main(["analyze", str(directory)]) == 1
    assert not list(directory.glob("*.trace.json"))
    blocked = tmp_path / "not_a_directory"
    blocked.touch()
    assert (
        main(["run", "--max-phases", "1", "--trace-dir", str(blocked)])
        == supervision.RECORDING_FAILURE
    )


def test_deadline_and_interrupted_index_validation(tmp_path: Path) -> None:
    for val in ("0", "-1", "inf", "nan"):
        assert main(_run(tmp_path / "not-created", timeout=val)) == 1
    assert not (tmp_path / "not-created").exists()
    assert main(["run", "--timeout-seconds", "1"]) == 1
    assert main(_run(tmp_path / "dup", "--seed", "71")) == 1
    (tmp_path / supervision.INDEX).write_text('{"status": "running"}')
    with pytest.raises(ValueError, match="no final index"):
        supervision.read_supervised(tmp_path)
