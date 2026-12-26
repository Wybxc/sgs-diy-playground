"""Export the offline trace viewer. No extensions, strategies or rules are loaded."""

from __future__ import annotations

import argparse
import base64
import gzip
import json
import re
import zlib
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent
DEMO = Path("experiments/results/trace_cases/multimaterial_nullification/after.trace.json.gz")
MODULES = ("trace.mjs", "scene.mjs", "table.mjs", "inspect.mjs", "app.mjs")


def _bundle() -> str:
    """Inline single-line, named imports from earlier modules for file:// playback."""
    seen = set()
    code = []
    for name in MODULES:
        for line in (HERE / name).read_text(encoding="utf-8").splitlines():
            if line.startswith("import "):
                match = re.fullmatch(r'import \{ [\w, ]+ \} from "\./(\w+\.mjs)";', line)
                if not match or match[1] not in seen:
                    raise ValueError(f"unsupported viewer dependency: {line}")
                continue
            code.append(line)
        seen.add(name)
    return "\n".join(code)


def _payload(path: Path, kind: str) -> tuple[dict[str, Any], str]:
    raw = path.read_bytes()
    if raw.startswith(b"\x1f\x8b"):
        raw = gzip.decompress(raw)
    doc = json.loads(raw.decode("utf-8"))
    if not isinstance(doc, dict):
        raise ValueError(f"{path}: expected a JSON object")
    if kind == "trace":
        if not isinstance(doc.get("records"), list) or not isinstance(
            doc.get("initial_state"), dict
        ):
            raise ValueError(f"{path}: expected a semantic trace")
        schema = doc.get("schema_version")
        if type(schema) is not int or not 12 <= schema <= 18:
            raise ValueError(f"{path}: unsupported trace schema {schema!r}")
    if kind == "index" and not isinstance(doc.get("runs"), list):
        raise ValueError(f"{path}: expected a run index")
    if kind == "report" and doc.get("schema") != "sgs.trace-report/1":
        raise ValueError(f"{path}: expected a trace report")
    return doc, base64.b64encode(gzip.compress(raw, compresslevel=6, mtime=0)).decode("ascii")


def export_html(
    trace: Path | None = None,
    *,
    index: Path | None = None,
    report: Path | None = None,
    seq: int | None = None,
) -> str:
    """Build one file with the original JSON bytes and the same reader as local drop."""
    if trace is None and (seq is not None or index or report):
        raise ValueError("a trace is required to include a position, index or report")
    if report and not index:
        raise ValueError("a report requires its matching --index")
    files = []
    for kind, path in (("trace", trace), ("index", index), ("report", report)):
        if path is not None:
            doc, data = _payload(path, kind)
            if (
                kind == "trace"
                and seq is not None
                and (type(seq) is not int or not 0 <= seq <= len(doc["records"]))
            ):
                raise ValueError("position outside trace")
            files.append({"type": kind, "data": data})
    # Only base64, a fixed type and an integer can reach the script tag. No path,
    # filename, label or other user-controlled text is interpolated as HTML.
    archive = json.dumps({"files": files, "start": seq}, separators=(",", ":"))
    template = (HERE / "table.html").read_text(encoding="utf-8")
    return (
        template.replace("/* STYLE */", (HERE / "table.css").read_text(encoding="utf-8"))
        .replace("<!-- SYMBOLS -->", (HERE / "symbols.svg").read_text(encoding="utf-8"))
        .replace('{"files":[]}', archive)
        .replace("// MODULES", _bundle())
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "trace", nargs="?", type=Path, help="JSON or JSON.GZ, omit for empty viewer"
    )
    parser.add_argument("--demo", action="store_true", help="open the archived DIY game at #565")
    parser.add_argument("--seq", type=int, help="initial record, 0 for the initial snapshot")
    parser.add_argument("--index", type=Path, help="matching study or development index")
    parser.add_argument("--report", type=Path, help="matching trace report with evidence links")
    parser.add_argument("-o", "--output", type=Path, required=True, help="offline .html file")
    args = parser.parse_args()
    if args.demo:
        if args.trace:
            parser.error("--demo cannot be combined with a trace path")
        args.trace = DEMO if DEMO.is_file() else HERE.parents[2] / DEMO
        if args.seq is None:
            args.seq = 565
    try:
        if args.output.suffix.lower() not in (".html", ".htm"):
            raise ValueError("use a .html or .htm output file")
        for path in (args.trace, args.index, args.report):
            if path and (
                args.output.resolve() == path.resolve()
                or (args.output.exists() and args.output.samefile(path))
            ):
                raise ValueError("cannot overwrite an input")
        page = export_html(args.trace, index=args.index, report=args.report, seq=args.seq)
        args.output.write_text(page, encoding="utf-8")
    except (EOFError, OSError, ValueError, zlib.error) as exc:
        parser.error(str(exc))
    print(f"{args.output.resolve().as_uri()}  ·  全知分析，包含隐藏信息，仅供离线使用")


if __name__ == "__main__":
    main()
