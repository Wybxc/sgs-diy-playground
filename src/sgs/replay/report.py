"""Offline links from a checked trace report to a subset of its saved games."""

from __future__ import annotations

import gzip
import json
from collections import defaultdict
from collections.abc import Iterator, Sequence
from hashlib import sha256
from html import escape
from pathlib import Path
from typing import Any

from sgs.contracts.trace import DecisionRecord, TraceDocument
from sgs.replay.cli import export_html
from sgs.simulation.trace_report import locate_decision, locate_record

_LABELS = {
    "skills": "技能",
    "opportunities": "机会",
    "offers": "候选",
    "started": "开始",
    "completed": "完成",
    "committed": "发动",
    "decisions": "决策",
    "events": "事件",
    "rule_effects": "规则效果",
    "decision_agency": "选择空间",
    "resources": "资源",
    "survival": "存活",
    "targeting_and_responses": "目标与响应",
    "extensions": "扩展指标",
    "anomalies": "异常",
    "termination": "终局与截断",
    "last_interaction": "末次交互",
}
_STYLE = """
*{box-sizing:border-box}body{margin:0;color:#193c3b;background:#f3f0e6;
font:16px/1.75 system-ui,sans-serif;overflow-wrap:anywhere}
header{background:#123e3c;color:#fff8e8;border-top:6px solid #b2754c;padding:28px 0}
h1,h2,h3{font-family:ui-serif,'Songti SC',serif;letter-spacing:.06em;margin:0}
h1{font-size:clamp(23px,4vw,37px)}header span{color:#e6ca93;font-weight:600}
header p{margin:6px 0}main,header div{width:min(1040px,92%);margin:auto}
main{padding:22px 0 60px}article{background:#fffdf6;border:1px solid #d5c9b0;
border-radius:9px;margin:22px 0;padding:clamp(12px,3vw,32px)}
small{font-size:13px;color:#536863}a{color:#135955;text-decoration-thickness:1px;
text-underline-offset:.22em}a:hover,a:focus-visible{background:#dcf0df;color:#0b2926}
summary{cursor:pointer;font-weight:600}details{padding:12px 0;border-top:1px solid #ded6c2}
p{margin:.7em 0}details div{display:grid;grid-template-columns:minmax(8em,34%) 1fr;
align-items:baseline;gap:12px;margin:8px 0}b{font-size:14px}nav a,details a{
display:inline-block;padding:1px 8px;border-radius:4px;background:#f1ebdb;margin:2px}
code{color:#774026;font-size:13px}h2 a{font-size:16px;margin-left:12px}
@media(max-width:580px){details div{display:block}b{display:block}}
"""


def _locators(
    value: Any, path: tuple[str, ...] = ()
) -> Iterator[tuple[tuple[str, ...], dict[str, Any]]]:
    if isinstance(value, list):
        for child in value:
            yield from _locators(child, path)
    elif isinstance(value, dict):
        if {"seq", "seed", "game_id"} <= value.keys():
            yield path, value
        else:
            for key, child in value.items():
                yield from _locators(child, (*path, key))


def _validate(doc: TraceDocument, link: dict[str, Any]) -> int:
    seq = link["seq"]
    if (
        type(link["seed"]) is not int
        or doc.seed != link["seed"]
        or type(seq) is not int
        or not 1 <= seq <= len(doc.records)
    ):
        raise ValueError("invalid evidence position")
    record = doc.records[seq - 1]
    location = (
        locate_decision(doc, record)
        if isinstance(record, DecisionRecord)
        else locate_record(doc, record)
    )
    for key, expected in location.to_dict().items():
        actual = link.get(key)
        if actual is not None and (type(actual) is not type(expected) or actual != expected):
            raise ValueError(f"report locator mismatch at #{seq} ({key})")
    return seq


def _game(
    doc: TraceDocument, row: dict[str, Any], filename: str, links: dict[tuple[str, ...], set[int]]
) -> str:
    href = f"{filename}#trace={row['sha256']}&amp;seq="
    skills = doc.scenario.get("skill_catalog", {})
    html = [
        f'<article id="g{doc.seed}"><h2>种子 {doc.seed}'
        f'<a href="{href}0">初态</a><a href="{href}{len(doc.records)}">末帧</a></h2>',
        f"<small>{escape(row['status'])} · {len(doc.records)} 条记录 · "
        f"{len(doc.decisions)} 次决定</small>",
    ]
    sections: dict[str, list[str]] = defaultdict(list)
    for path, positions in sorted(links.items()):
        category = path[0] if path else "记录"
        label = " / ".join(
            _LABELS.get(x, x) if x not in skills else f"{skills[x]} ({x})"
            for x in path[1:]
            if x not in {"locator", "evidence", "per_run", doc.game_id}
        )
        jumps = "".join(f'<a href="{href}{n}">#{n}</a>' for n in sorted(positions))
        sections[category].append(
            f"<div><b>{escape(label or '记录')}</b><span>{jumps}</span></div>"
        )
    for category, rows in sorted(sections.items(), key=lambda x: x[0] != "skills"):
        expanded = " open" if category in {"skills", "anomalies", "extensions"} else ""
        title = escape(_LABELS.get(category, category))
        html.append(f"<details{expanded}><summary>{title}</summary>{''.join(rows)}</details>")
    if not sections:
        html.append("<p>本局没有被报告抽取的定位。仍可从初态查看全部记录。</p>")
    return "".join(html) + "</article>"


def export_evidence(
    docs: Sequence[TraceDocument], seeds: set[int], index: Path, report: Path, output: Path
) -> None:
    """Link validated coordinates only. Never derive paths from input labels."""
    raw = index.read_bytes()
    summary = json.loads(raw)
    data = json.loads(report.read_bytes())
    if (
        data.get("schema") != "sgs.trace-report/1"
        or data["environment"]["index_sha256"] != sha256(raw).hexdigest()
        or data["environment"]["lock_digest"] != summary["lock"]["digest"]
        or data["dataset"]["seeds"] != [d.seed for d in docs]
        or data["dataset"]["game_ids"] != [d.game_id for d in docs]
        or not seeds.issubset({d.seed for d in docs})
    ):
        raise ValueError("report not bound to this batch")
    games = {d.game_id: d for d in docs}
    links: dict[str, dict[tuple[str, ...], set[int]]] = defaultdict(lambda: defaultdict(set))
    for category, link in _locators(data):
        doc = games.get(link["game_id"])
        if doc is None:
            raise ValueError("report locator points outside batch")
        links[doc.game_id][category].add(_validate(doc, link))

    parts = []
    nav = []
    for doc, row in zip(docs, summary["runs"], strict=True):
        if doc.seed not in seeds:
            continue
        name = f"{doc.seed}.trace.json.gz"
        path = index.parent / name
        if (
            row["game_id"] != doc.game_id
            or row["seed"] != doc.seed
            or row["trace_path"] != name
            or sha256(gzip.decompress(path.read_bytes())).hexdigest() != row["sha256"]
        ):
            raise ValueError("replay input no longer matches index")
        filename = f"game-{doc.seed}.html"
        with (output / filename).open("x", encoding="utf-8") as stream:
            stream.write(export_html(path, index=index, report=report))
        parts.append(_game(doc, row, filename, links[doc.game_id]))
        nav.append(f'<a href="#g{doc.seed}">{doc.seed}</a>')
    lock_digest = escape(data["environment"]["lock_digest"])
    page = f"""<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><title>观弈 · 从指标到牌桌</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<style>{_STYLE}</style><header><div><span>观弈　／　八席研究手记</span>
<h1>从指标到牌桌</h1>
<p>报告共 {len(docs)} 局，附 {len(parts)} 局回放。全知研究视角，包含隐藏信息。</p>
</div></header><main>
<nav>本页对局　{"".join(nav)}</nav>
<p>点击序号查看记录之后的牌桌。相同记录可以支持多个观察。报告只抽取部分定位，
不能从链接数推断发生频率。策略解释单独标注。此批开发局未经正式准入。</p>
<small>环境摘要　<code>{lock_digest}</code></small>
{"".join(parts)}</main></html>"""
    with (output / "evidence.html").open("x", encoding="utf-8") as stream:
        stream.write(page)
