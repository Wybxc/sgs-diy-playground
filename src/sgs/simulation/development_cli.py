"""CLI for bounded, non-admitted production-rule development simulations.

The command composes the existing production runner, extension loader, trace
serializer and replay verification. It produces development traces and status
counts only; capped or failed runs are never presented as formal experimental
results or ordinary victories.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import importlib.util
import json
import re
import sys
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from sgs.contracts.choice import ChoiceView, Selection
from sgs.contracts.ids import PlayerId
from sgs.contracts.trace import TraceDocument
from sgs.rules.sdk import ContentBundle, ContentError
from sgs.rules.sdk.loader import ExtensionLoader, ExtensionLoadError
from sgs.strategy.content import (
    StrategyBundle,
    StrategyContentError,
    StrategyLoader,
    StrategyLoadError,
    seat_policy_factory,
)
from sgs.strategy.policies import BeliefStructuredPolicy, CognitiveStructuredPolicy
from sgs.strategy.sdk.policy import Policy
from sgs.trace.replay import ReplayMismatch
from sgs.trace.serde import document_from_json, document_to_json

from .assistance_evidence import defensive_assistance_report, render_assistance
from .development_diagnostics import SkillMode
from .draft_evidence import draft_evidence
from .policy_experiment import summarize_policy_telemetry
from .production import (
    DEFAULT_MAX_EFFECTS,
    DevelopmentConfig,
    PolicyFactory,
    belief_policy_factory,
    run_development_batch,
    run_development_game,
    structured_policy_factory,
    uniform_policy_factory,
)
from .provenance import implementation_provenance
from .response_evidence import render_response_payments, response_payment_report
from .supervision import INDEX, RECORDING_FAILURE, read_supervised, run_supervised
from .trace_comparison import (
    compare_trace_groups,
    render_trace_comparison_markdown,
)
from .trace_report import (
    TraceMetric,
    analyze_traces,
    locate_decision,
    render_trace_report_markdown,
)

SUMMARY_SCHEMA = "sgs.development-batch/1"
DECISION_INSPECTION_SCHEMA = "sgs.decision-inspection/1"
_SUCCESS_STATUSES = frozenset({"development-terminal", "capped"})


def _safe_name(value: str) -> str:
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", value).strip("._")
    return name or "development-run"


def _load_content(paths: Sequence[Path]) -> ContentBundle | None:
    if not paths:
        return None
    loader = ExtensionLoader()
    return loader.load_paths(paths)


def _content_summary(content: ContentBundle | None) -> dict[str, Any]:
    if content is None:
        return {"version": None, "packages": []}
    return {
        "version": content.version,
        "packages": [
            {
                "name": pin.name,
                "version": pin.version,
                "digest": pin.digest,
            }
            for pin in content.packages
        ],
    }


def _strategy_policy_factory(
    strategies: Sequence[Path],
    *,
    content: ContentBundle | None,
    generals: tuple[str, ...] | None,
    fallback_policy: str,
    application: str,
    select_generals: bool = False,
) -> tuple[StrategyBundle | None, PolicyFactory | None]:
    if not strategies:
        if application != "recommended":
            msg = "--strategy-policy requires at least one --strategy package"
            raise ValueError(msg)
        return None, belief_policy_factory if fallback_policy == "belief" else None
    if select_generals and application == "recommended":
        raise ValueError(
            "recommended needs fixed seats, use --strategy-policy cognitive or belief with --draft"
        )
    bundle = StrategyLoader().load_paths(strategies)
    if application == "cognitive":
        return bundle, lambda _game_id, _player, _seed: CognitiveStructuredPolicy(bundle)
    if application == "belief":
        return bundle, lambda _game_id, _player, _seed: BeliefStructuredPolicy(bundle)
    general_ids: dict[PlayerId, str] = {}
    if content is not None and generals is not None:
        for seat, name in enumerate(generals, start=1):
            general_ids[PlayerId(seat)] = content.general(name).id
    fallback = {
        "uniform": uniform_policy_factory,
        "structured": structured_policy_factory,
        "belief": belief_policy_factory,
    }[fallback_policy]
    factory = seat_policy_factory(
        bundle,
        general_ids_by_seat=general_ids,
        fallback=fallback,
    )
    return bundle, factory


def _strategy_summary(
    bundle: StrategyBundle | None,
    sources: Sequence[Path],
    application: str,
) -> dict[str, Any] | None:
    if bundle is None:
        return None
    return {
        "application": application,
        **bundle.manifest(),
        "sources": [str(source) for source in sources],
    }


def _capturing_policy_factory(
    base: PolicyFactory,
    created: dict[PlayerId, Policy],
) -> PolicyFactory:
    def factory(game_id: str, player: PlayerId, seed: int) -> Policy:
        policy = base(game_id, player, seed)
        created[player] = policy
        return policy

    return factory


def _selection_payload(selection: Selection | None) -> dict[str, Any] | None:
    if selection is None:
        return None
    return {
        "kind": selection.kind,
        "handle": selection.handle,
        "items": [_selection_payload(item) for item in selection.items],
    }


def _option_payloads(view: ChoiceView) -> list[dict[str, Any]]:
    payloads: list[dict[str, Any]] = []
    for option in view.options:
        payloads.append(
            {
                "handle": option.handle,
                "label": option.label,
                "detail": option.detail,
                "action": None if option.action is None else option.action.to_dict(),
            }
        )
    for child in view.children:
        payloads.extend(_option_payloads(child))
    return payloads


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sgs-dev",
        description=(
            "Run or replay bounded production-rule development simulations. "
            "Outputs are not admitted formal experiments or strength evidence."
        ),
    )
    commands = parser.add_subparsers(dest="command", required=True)

    run = commands.add_parser("run", help="run one or more reproducible development seeds")
    run.add_argument("--seed", dest="seeds", type=int, action="append")
    run.add_argument(
        "--timeout-seconds",
        type=float,
        help="run each trusted seed in its own process with a wall-clock deadline. "
        "Requires a fresh --trace-dir and saves supervision.json there.",
    )
    run.add_argument("--game-id", default="standard-military-development")
    run.add_argument("--max-phases", type=int, default=200)
    run.add_argument("--max-actions", type=int, default=500)
    run.add_argument("--max-effects", type=int, default=DEFAULT_MAX_EFFECTS)
    run.add_argument("--policy", choices=("uniform", "structured", "belief"), default="structured")
    run.add_argument(
        "--draft",
        action="store_true",
        help="use the identity setup's private general draft from the loaded pool",
    )
    run.add_argument(
        "--general",
        dest="generals",
        action="append",
        help=(
            "assign one general by stable id or unique display name to each of the eight "
            "seats (repeat exactly eight times)"
        ),
    )
    run.add_argument(
        "--extension",
        dest="extensions",
        type=Path,
        action="append",
        default=[],
        help="trusted Python extension package/file to load before resolving content",
    )
    run.add_argument(
        "--strategy",
        dest="strategies",
        type=Path,
        action="append",
        default=[],
        help=(
            "trusted strategy package/file exporting SGS_STRATEGY; application is selected "
            "by --strategy-policy and unmatched seats fall back to --policy"
        ),
    )
    run.add_argument(
        "--strategy-policy",
        choices=("recommended", "cognitive", "belief"),
        default="recommended",
        help=(
            "apply loaded strategies through author recommendations, the generic cognitive "
            "structured policy, or the generic belief policy"
        ),
    )
    run.add_argument("--trace-dir", type=Path, help="write each complete trace JSON here")
    run.add_argument("--summary", type=Path, help="write the batch status summary JSON here")
    run.add_argument("--json", action="store_true", help="print the batch summary as JSON")

    replay = commands.add_parser("replay", help="re-execute one trace from its initial setup")
    replay.add_argument("trace", type=Path)
    replay.add_argument(
        "--extension",
        dest="extensions",
        type=Path,
        action="append",
        default=[],
        help="trusted extension used to resolve assigned generals",
    )
    replay.add_argument(
        "--strategy",
        dest="strategies",
        type=Path,
        action="append",
        default=[],
        help="trusted strategy package/file required to reproduce recommended policies",
    )
    replay.add_argument(
        "--strategy-policy",
        choices=("recommended", "cognitive", "belief"),
        default="recommended",
        help="strategy application mode used when the trace was created",
    )
    replay.add_argument("--json", action="store_true", help="print the replay result as JSON")

    analyze = commands.add_parser(
        "analyze",
        help="build a trace-first report from saved traces without re-simulating games",
    )
    analyze.add_argument("inputs", nargs="+", type=Path, help="trace JSON files or directories")
    analyze.add_argument(
        "--expected-skill",
        dest="expected_skills",
        action="append",
        default=[],
        metavar="SKILL=MODE",
        help="declare skill mode (active/trigger/other/unknown) for opportunity metrics",
    )
    analyze.add_argument(
        "--metric",
        dest="metrics",
        type=Path,
        action="append",
        default=[],
        help="trusted Python file/package exporting SGS_METRICS: Sequence[TraceMetric]",
    )
    analyze.add_argument(
        "--response-payments",
        action="store_true",
        help="include double-response windows, actual costs, direct damage and trace locators",
    )
    analyze.add_argument(
        "--defensive-assistance",
        action="store_true",
        help="link helper invitations to actual defensive payments and trace locators",
    )
    analyze.add_argument("--json-out", type=Path, help="write machine-readable report JSON here")
    analyze.add_argument("--markdown-out", type=Path, help="write human-readable report here")
    analyze.add_argument("--json", action="store_true", help="print the report as JSON")

    compare = commands.add_parser(
        "compare",
        help="compare two saved trace groups by seed without re-simulating games",
    )
    compare.add_argument("baseline", type=Path, help="baseline trace JSON file or directory")
    compare.add_argument("treatment", type=Path, help="treatment trace JSON file or directory")
    compare.add_argument(
        "--expected-skill",
        dest="expected_skills",
        action="append",
        default=[],
        metavar="SKILL=MODE",
        help="declare skill mode (active/trigger/other/unknown) for opportunity metrics",
    )
    compare.add_argument("--json-out", type=Path, help="write machine-readable report JSON here")
    compare.add_argument("--markdown-out", type=Path, help="write human-readable report here")
    compare.add_argument("--json", action="store_true", help="print the report as JSON")

    decision = commands.add_parser(
        "decision",
        help="inspect one saved trace decision by decision_id without re-simulating",
    )
    decision.add_argument("trace", type=Path)
    decision.add_argument("decision_id", type=int)
    decision.add_argument("--json", action="store_true", help="print the inspection as JSON")
    return parser


def _load_trace_metrics(paths: Sequence[Path]) -> tuple[TraceMetric, ...]:
    metrics: list[TraceMetric] = []
    for raw_path in paths:
        path = raw_path.resolve()
        if path.is_dir():
            location = path / "__init__.py"
            if not location.is_file():
                msg = f"trace metric package {path} has no __init__.py"
                raise ValueError(msg)
            search_locations: list[str] | None = [str(path)]
        elif path.is_file():
            location = path
            search_locations = None
        else:
            msg = f"trace metric source does not exist: {raw_path}"
            raise OSError(msg)
        digest = hashlib.sha256(location.read_bytes()).hexdigest()
        module_name = f"_sgs_trace_metrics_{digest[:24]}"
        module = sys.modules.get(module_name)
        if module is None:
            spec = importlib.util.spec_from_file_location(
                module_name,
                location,
                submodule_search_locations=search_locations,
            )
            if spec is None or spec.loader is None:
                msg = f"cannot create import spec for trace metric source {path}"
                raise ValueError(msg)
            module = importlib.util.module_from_spec(spec)
            sys.modules[module_name] = module
            try:
                spec.loader.exec_module(module)
            except Exception as error:
                sys.modules.pop(module_name, None)
                msg = f"importing trace metric source {path} failed: {error}"
                raise ValueError(msg) from error
        exported = getattr(module, "SGS_METRICS", None)
        if isinstance(exported, (str, bytes)) or not isinstance(exported, Sequence):
            msg = f"{path} must export SGS_METRICS as a sequence of TraceMetric values"
            raise ValueError(msg)
        for item in exported:
            if not isinstance(item, TraceMetric):
                msg = f"{path} SGS_METRICS contains a non-TraceMetric value"
                raise ValueError(msg)
            metrics.append(item)
    return tuple(metrics)


def _supervised_command(args: argparse.Namespace, seeds: list[int]) -> int:
    # Do not load an extension in the parent. Even its import can stop yielding.
    if args.trace_dir is None:
        raise ValueError("--timeout-seconds requires a fresh --trace-dir")
    if args.summary is not None and args.summary.exists():
        raise ValueError("supervised summary already exists")
    options = [
        f"--game-id={args.game_id}",
        f"--policy={args.policy}",
        f"--max-phases={args.max_phases}",
        f"--max-actions={args.max_actions}",
        f"--max-effects={args.max_effects}",
        f"--strategy-policy={args.strategy_policy}",
        *(f"--general={v}" for v in args.generals or ()),
        *(f"--extension={v}" for v in args.extensions),
        *(f"--strategy={v}" for v in args.strategies),
    ]
    if args.draft:
        options.append("--draft")
    result = run_supervised(args.trace_dir, options, seeds, args.game_id, args.timeout_seconds)
    index = args.trace_dir / INDEX
    if args.summary is not None and args.summary.resolve() != index.resolve():
        args.summary.parent.mkdir(parents=True, exist_ok=True)
        with args.summary.open("xb") as stream:
            stream.write(index.read_bytes())
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"开发对局逐局限时 {args.timeout_seconds:g} 秒，{result['counts']}，索引 {index}")
    return 0 if set(result["counts"]) <= _SUCCESS_STATUSES else 1


def _run_command(args: argparse.Namespace) -> int:
    seeds = [7] if args.seeds is None else args.seeds
    recording = False
    try:
        if len(seeds) != len(set(seeds)):
            msg = "development run seeds must be unique"
            raise ValueError(msg)
        if args.timeout_seconds is not None:
            return _supervised_command(args, seeds)
        content = _load_content(args.extensions)
        generals = None if args.generals is None else tuple(args.generals)
        strategy_bundle, policy_factory = _strategy_policy_factory(
            args.strategies,
            content=content,
            generals=generals,
            fallback_policy=args.policy,
            application=args.strategy_policy,
            select_generals=args.draft,
        )
        configs = tuple(
            DevelopmentConfig(
                seed=seed,
                game_id=f"{args.game_id}-{seed}",
                max_phases=args.max_phases,
                max_actions=args.max_actions,
                max_effects=args.max_effects,
                policy=args.policy,
                generals=generals,
                select_generals=args.draft,
            )
            for seed in seeds
        )
        if policy_factory is None:
            runs = run_development_batch(configs, None, content=content)
            telemetry_summaries: list[dict[str, Any] | None] = [None] * len(runs)
        else:
            captured_runs = []
            telemetry_summaries = []
            for config in configs:
                created: dict[PlayerId, Policy] = {}
                run = run_development_game(
                    config,
                    _capturing_policy_factory(policy_factory, created),
                    content=content,
                )
                captured_runs.append(run)
                telemetry_summaries.append(summarize_policy_telemetry(created, run.trace))
            runs = tuple(captured_runs)
        recording = True
        trace_paths: list[str | None] = []
        trace_hashes: dict[str, str] = {}
        if args.trace_dir is not None:
            args.trace_dir.mkdir(parents=True, exist_ok=True)
            for item in runs:
                path = args.trace_dir / f"{_safe_name(item.trace.game_id)}.trace.json"
                raw = document_to_json(item.trace, indent=2).encode()
                path.write_bytes(raw)
                trace_hashes[str(path)] = hashlib.sha256(raw).hexdigest()
                trace_paths.append(str(path))
        else:
            trace_paths = [None] * len(runs)
        drafts = (
            {item.trace.game_id: draft_evidence(item.trace) for item in runs} if args.draft else {}
        )
        run_summaries = [
            {
                "game_id": item.trace.game_id,
                "seed": item.trace.seed,
                "status": item.status,
                "error": item.error,
                "records": len(item.trace.records),
                "decisions": len(item.trace.decisions),
                "outcome": item.trace.outcome,
                "general_ids": (
                    drafts[item.trace.game_id]["general_ids"]
                    if args.draft
                    else item.trace.scenario.get("general_ids")
                ),
                **({"draft": drafts[item.trace.game_id]} if args.draft else {}),
                "trace_path": trace_path,
                "sha256": trace_hashes.get(trace_path) if trace_path is not None else None,
                "policy_telemetry": telemetry,
            }
            for item, trace_path, telemetry in zip(
                runs,
                trace_paths,
                telemetry_summaries,
                strict=True,
            )
        ]
        counts = Counter(item.status for item in runs)
        summary = {
            "schema": SUMMARY_SCHEMA,
            "mode": "development-not-admitted",
            "provenance": implementation_provenance(),
            "content": _content_summary(content),
            "config": {
                "policy": args.policy,
                "max_phases": args.max_phases,
                "max_actions": args.max_actions,
                "max_effects": args.max_effects,
                "generals": None if args.generals is None else list(args.generals),
                **({"select_generals": True} if args.draft else {}),
                "seeds": seeds,
            },
            "counts": dict(sorted(counts.items())),
            "strategy": _strategy_summary(
                strategy_bundle,
                args.strategies,
                args.strategy_policy,
            ),
            "runs": run_summaries,
        }
        if args.summary is not None:
            args.summary.parent.mkdir(parents=True, exist_ok=True)
            args.summary.write_text(
                json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
    except (
        ContentError,
        ExtensionLoadError,
        OSError,
        StrategyContentError,
        StrategyLoadError,
        TypeError,
        ValueError,
    ) as error:
        stage = "recording" if recording else "run"
        print(f"development {stage} failed: {error}", file=sys.stderr)
        return RECORDING_FAILURE if recording else 1

    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print("开发模拟（未准入；不构成正式规则覆盖或强度结论）")
        for item in run_summaries:
            outcome = item["outcome"] if isinstance(item["outcome"], dict) else {}
            stop = outcome.get("stop_reason")
            suffix = f" stop={stop}" if stop is not None else ""
            if item["error"] is not None:
                suffix += f" error={item['error']}"
            telemetry = item["policy_telemetry"]
            telemetry_suffix = ""
            if (
                isinstance(telemetry, dict)
                and telemetry["instances_with_telemetry"]
                and telemetry["total_decisions"] is not None
            ):
                links = telemetry["trace_decision_links"]
                fallback = telemetry["fallback_counts"]
                telemetry_suffix = (
                    f" telemetry={telemetry['covered_decisions']}/"
                    f"{telemetry['total_decisions']} "
                    f"links={links['linked_decisions']}/{telemetry['total_decisions']} "
                    f"fallback={fallback} "
                    f"unknown_action={telemetry['unknown_selected_decisions']}/"
                    f"{telemetry['total_decisions']}"
                )
            print(
                f"  {item['game_id']} seed={item['seed']}: {item['status']}{suffix} "
                f"records={item['records']} decisions={item['decisions']}{telemetry_suffix}"
            )
        if args.trace_dir is not None:
            print(f"轨迹目录：{args.trace_dir}")
        if args.summary is not None:
            print(f"汇总已写入：{args.summary}")
    return 0 if all(item.status in _SUCCESS_STATUSES for item in runs) else 1


def _replay_command(args: argparse.Namespace) -> int:
    try:
        document = _read_document(args.trace)
        config = DevelopmentConfig.from_document(document)
        content = _load_content(args.extensions)
        _strategy_bundle, policy_factory = _strategy_policy_factory(
            args.strategies,
            content=content,
            generals=config.generals,
            fallback_policy=config.policy,
            application=args.strategy_policy,
            select_generals=config.select_generals,
        )
        result = run_development_game(
            config,
            policy_factory,
            content=content,
            replay=document,
        )
    except (
        ContentError,
        ExtensionLoadError,
        KeyError,
        OSError,
        ReplayMismatch,
        StrategyContentError,
        StrategyLoadError,
        TypeError,
        ValueError,
    ) as error:
        print(f"重放失败：{error}", file=sys.stderr)
        return 1
    summary = {
        "mode": "development-not-admitted",
        "status": result.status,
        "records": len(result.trace.records),
        "decisions": len(result.trace.decisions),
        "replay": "consistent",
        "implementation_provenance": (
            "verified"
            if isinstance(document.scenario.get("provenance"), dict)
            else "legacy-unrecorded"
        ),
    }
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(
            f"重放一致：{args.trace}（{len(document.records)} 条记录，状态 {result.status}；"
            f"实现 provenance：{summary['implementation_provenance']}）"
        )
    return 0


def _read_document(path: Path) -> TraceDocument:
    if path.suffix == ".gz":
        try:
            with gzip.open(path, "rt", encoding="utf-8") as stream:
                return document_from_json(stream.read())
        except EOFError as error:
            raise ValueError(f"truncated gzip trace {path}") from error
    return document_from_json(path.read_text(encoding="utf-8"))


def _trace_paths(inputs: Sequence[Path]) -> list[Path]:
    paths: list[Path] = []
    seen: set[Path] = set()
    for item in inputs:
        if item.is_dir():
            candidates = sorted(item.rglob("*.trace.json"))
        elif item.is_file():
            candidates = [item]
        else:
            msg = f"trace input does not exist: {item}"
            raise OSError(msg)
        for candidate in candidates:
            resolved = candidate.resolve()
            if resolved not in seen:
                seen.add(resolved)
                paths.append(candidate)
    if not paths:
        msg = "no trace JSON files were found in the supplied inputs"
        raise ValueError(msg)
    return paths


def _parse_expected_skills(values: Sequence[str]) -> dict[str, SkillMode]:
    expected: dict[str, SkillMode] = {}
    for raw in values:
        if "=" not in raw:
            raise ValueError(f"expected skill must be SKILL=MODE, got {raw!r}")
        skill, mode = raw.split("=", 1)
        if not skill.strip() or mode not in {"active", "trigger", "other", "unknown"}:
            raise ValueError(f"invalid expected skill declaration {raw!r}")
        expected[skill.strip()] = mode
    return expected


def _analyze_command(args: argparse.Namespace) -> int:
    try:
        expected = _parse_expected_skills(args.expected_skills)
        supervision = None
        supervised = [path for path in args.inputs if (path / INDEX).is_file()]
        if supervised:
            if len(args.inputs) != 1:
                raise ValueError("analyze one supervised batch directory at a time")
            documents, supervision = read_supervised(supervised[0])
            if not documents:
                raise ValueError(f"no recorded games: {supervision['counts']}, see {INDEX}")
        else:
            paths = _trace_paths(args.inputs)
            documents = [_read_document(path) for path in paths]
        extra_metrics = _load_trace_metrics(args.metrics)
        report = analyze_traces(
            documents,
            expected_skills=expected or None,
            extra_metrics=extra_metrics,
        )
        markdown = render_trace_report_markdown(report)
        if supervision is not None:
            report["supervision"] = supervision
            note = (
                f"原计划 {supervision['planned']} 局，留存 {supervision['recorded']} 份轨迹。"
                f"完整状态分布 {supervision['counts']}。没有轨迹的任务不进入胜负与过程统计。"
            )
            markdown = f"> {note}\n\n" + markdown
            if not args.json:
                print(note)
        if args.response_payments:
            reports = [response_payment_report(document) for document in documents]
            report["response_payments"] = reports
            markdown += "\n" + render_response_payments(reports)
        if args.defensive_assistance:
            reports = [defensive_assistance_report(document) for document in documents]
            report["defensive_assistance"] = reports
            markdown += "\n" + render_assistance(reports)
        if args.json_out is not None:
            args.json_out.parent.mkdir(parents=True, exist_ok=True)
            args.json_out.write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        if args.markdown_out is not None:
            args.markdown_out.parent.mkdir(parents=True, exist_ok=True)
            args.markdown_out.write_text(markdown, encoding="utf-8")
    except (OSError, TypeError, ValueError, KeyError, IndexError, AttributeError) as error:
        print(f"trace analysis failed: {error}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        dataset = report["dataset"]
        print(
            f"轨迹分析完成（只读，不重新模拟；未准入）：{dataset['document_count']} 份轨迹，"
            f"状态 {dataset['status_counts']}"
        )
        if args.json_out is not None:
            print(f"机器可读报告：{args.json_out}")
        if args.markdown_out is not None:
            print(f"可读报告：{args.markdown_out}")
    return 0


def _compare_command(args: argparse.Namespace) -> int:
    try:
        expected = _parse_expected_skills(args.expected_skills)
        baseline_documents = [_read_document(path) for path in _trace_paths([args.baseline])]
        treatment_documents = [_read_document(path) for path in _trace_paths([args.treatment])]
        report = compare_trace_groups(
            baseline_documents,
            treatment_documents,
            expected_skills=expected or None,
        )
        markdown = render_trace_comparison_markdown(report)
        if args.json_out is not None:
            args.json_out.parent.mkdir(parents=True, exist_ok=True)
            args.json_out.write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        if args.markdown_out is not None:
            args.markdown_out.parent.mkdir(parents=True, exist_ok=True)
            args.markdown_out.write_text(markdown, encoding="utf-8")
    except (OSError, TypeError, ValueError) as error:
        print(f"trace comparison failed: {error}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        pairing = report["pairing"]
        print(
            "轨迹配对比较完成（只读，不重新模拟；未准入）："
            f"共同 seed {len(pairing['paired_seeds'])}，"
            f"兼容并成功配对 {len(pairing['successful_seeds'])}"
        )
        if args.json_out is not None:
            print(f"机器可读报告：{args.json_out}")
        if args.markdown_out is not None:
            print(f"可读报告：{args.markdown_out}")
    return 0


def _decision_command(args: argparse.Namespace) -> int:
    try:
        document = _read_document(args.trace)
        matches = [
            record for record in document.decisions if int(record.decision_id) == args.decision_id
        ]
        if not matches:
            msg = f"decision {args.decision_id} was not found in {args.trace}"
            raise ValueError(msg)
        if len(matches) > 1:
            msg = f"decision {args.decision_id} is not unique in {args.trace}"
            raise ValueError(msg)
        record = matches[0]
        options = _option_payloads(record.view)
        decision_payload = {
            "decision_id": int(record.decision_id),
            "seq": int(record.seq),
            "player": int(record.player),
            "context": record.context,
            "source_skill": None if record.source_skill is None else str(record.source_skill),
            "accepted": record.accepted,
            "rejection_reason": record.rejection_reason,
            "selected": _selection_payload(record.selected),
            "view": {
                "kind": record.view.kind,
                "prompt": record.view.prompt,
                "option_count": len(options),
                "minimum": record.view.minimum,
                "maximum": record.view.maximum,
                "opaque_constraints": record.view.opaque_constraints,
            },
            "options": options,
            "locator": locate_decision(document, record).to_dict(),
        }
        result = {
            "schema": DECISION_INSPECTION_SCHEMA,
            "mode": "development-not-admitted",
            "admitted": False,
            "game_id": document.game_id,
            "seed": document.seed,
            "rules_version": document.rules_version,
            "policy_version": document.policies.get(str(int(record.player))),
            "decision": decision_payload,
        }
    except (KeyError, OSError, TypeError, ValueError) as error:
        print(f"decision inspection failed: {error}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("决策检查（只读轨迹；未准入）")
        print(
            f"  game={result['game_id']} seed={result['seed']} "
            f"player={decision_payload['player']} "
            f"decision={decision_payload['decision_id']} seq={decision_payload['seq']}"
        )
        print(
            f"  上下文：{decision_payload['context']}；"
            f"来源技能：{decision_payload['source_skill'] or '无'}；"
            f"接受：{decision_payload['accepted']}；"
            f"拒绝原因：{decision_payload['rejection_reason'] or '无'}"
        )
        print(f"  实际选择：{decision_payload['selected']}")
        print(f"  可见选项（{len(options)}）：")
        for option in options:
            action = option["action"]
            action_text = "" if action is None else f" action={action['kind']}"
            print(f"    - {option['handle']}: {option['label']}{action_text}")
        locator = decision_payload["locator"]
        print(f"  定位：{locator}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "run":
        return _run_command(args)
    if args.command == "analyze":
        return _analyze_command(args)
    if args.command == "compare":
        return _compare_command(args)
    if args.command == "decision":
        return _decision_command(args)
    return _replay_command(args)


if __name__ == "__main__":
    raise SystemExit(main())
