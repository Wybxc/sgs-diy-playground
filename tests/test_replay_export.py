"""Exercise the real export CLI without requiring a browser or running a game."""

from __future__ import annotations

import base64
import gzip
import json
import re
import sys
from pathlib import Path
from typing import Any

import pytest

from sgs.replay import cli

ROOT = Path(__file__).resolve().parents[1]
PAIRED = ROOT / "experiments/results/reference_draft/evaluation/uniform"


def _archive(html: str) -> dict[str, Any]:
    match = re.search(r'<script id="archive" type="application/json">([^<]+)</script>', html)
    assert match
    return json.loads(match[1])


def _raw(part: dict[str, str]) -> bytes:
    return gzip.decompress(base64.b64decode(part["data"], validate=True))


def test_demo_works_outside_checkout_and_opens_recorded_conversion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["sgs-replay", "--demo", "-o", "demo.html"])
    cli.main()
    page = (tmp_path / "demo.html").read_text(encoding="utf-8")
    saved = _archive(page)
    assert saved["start"] == 565
    (trace,) = saved["files"]
    raw = _raw(trace)
    assert raw == gzip.decompress((ROOT / cli.DEMO).read_bytes())
    event = json.loads(raw)["records"][564]
    assert event["payload"]["materials"] == [131, 106]
    assert event["actor"] == 3 and event["targets"] == [1]
    assert "connect-src 'none'" in page
    assert "<script src=" not in page and "\nimport " not in page
    assert "/* STYLE */" not in page and "// MODULES" not in page


def test_export_embeds_original_bytes_for_later_trace_index_and_report_checks() -> None:
    paths = [PAIRED / f"{name}.json.gz" for name in ("1228358.trace", "study", "analysis")]
    saved = _archive(cli.export_html(paths[0], index=paths[1], report=paths[2], seq=0))
    assert saved["start"] == 0
    assert [part["type"] for part in saved["files"]] == ["trace", "index", "report"]
    assert [_raw(part) for part in saved["files"]] == [
        gzip.decompress(path.read_bytes()) for path in paths
    ]


def test_trace_labels_and_paths_cannot_break_out_of_the_data_tag(tmp_path: Path) -> None:
    payload = "</script><script>throw Error('not executable')</script>"
    doc = json.loads(gzip.decompress((ROOT / cli.DEMO).read_bytes()))
    doc["initial_state"]["players"]["1"]["name"] = payload
    raw = b"  " + json.dumps(doc).encode() + b"\n"
    path = tmp_path / "untrusted-file-name.trace.json"
    path.write_bytes(raw)
    html = cli.export_html(path)
    assert path.name not in html and payload not in html
    assert _raw(_archive(html)["files"][0]) == raw
    assert path.read_bytes() == raw


@pytest.mark.parametrize("alias", ["same", "symlink", "hardlink"])
def test_cli_refuses_to_overwrite_an_input(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, alias: str
) -> None:
    path = tmp_path / "input.html"
    raw = (ROOT / cli.DEMO).read_bytes()
    path.write_bytes(raw)
    output = tmp_path / "output.html"
    if alias == "same":
        output = path
    elif alias == "symlink":
        output.symlink_to(path)
    else:
        output.hardlink_to(path)
    monkeypatch.setattr(sys, "argv", ["sgs-replay", str(path), "-o", str(output)])
    with pytest.raises(SystemExit, match="2"):
        cli.main()
    assert path.read_bytes() == raw


def test_empty_reader_does_not_load_a_default_archive() -> None:
    assert _archive(cli.export_html()) == {"files": [], "start": None}
    with pytest.raises(ValueError, match="trace is required"):
        cli.export_html(seq=1)
    with pytest.raises(ValueError, match="--index"):
        cli.export_html(ROOT / cli.DEMO, report=PAIRED / "analysis.json.gz")


@pytest.mark.parametrize("seq", [-1, 5121, True])
def test_export_rejects_invalid_initial_seeks(seq: int) -> None:
    with pytest.raises(ValueError, match="position"):
        cli.export_html(ROOT / cli.DEMO, seq=seq)


def test_unknown_version_and_unrelated_documents_fail_closed(tmp_path: Path) -> None:
    path = tmp_path / "future.json"
    path.write_text('{"schema_version":99,"initial_state":{},"records":[]}', encoding="utf-8")
    with pytest.raises(ValueError, match="schema"):
        cli.export_html(path)
    with pytest.raises(ValueError, match="semantic trace"):
        cli.export_html(PAIRED / "study.json.gz")
