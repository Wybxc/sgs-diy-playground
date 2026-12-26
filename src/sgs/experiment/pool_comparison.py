"""Evidence of common initial positions for controlled eight-seat experiments."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass
from typing import Any

from sgs.contracts.trace import (
    ChanceRecord,
    EventRecord,
    StateRecord,
    TraceDocument,
    apply_operations,
)
from sgs.experiment.environment_archive import EnvironmentArchive
from sgs.experiment.rule_evidence import digest
from sgs.simulation.experiment_design import _bootstrap_mean_ci
from sgs.simulation.trace_integrity import identity_seats


@dataclass(frozen=True, slots=True)
class InitialDeal:
    """Initial roles, hands, deck and chance transcript, excluding general-specific attributes."""

    roles: tuple[str, ...]
    generals: tuple[str, ...]
    hands: tuple[tuple[int, ...], ...]
    deck_sha256: str
    chance_sha256: str
    setup_seq: int

    @property
    def signature(self) -> str:
        return digest([self.roles, self.hands, self.deck_sha256, self.chance_sha256])


def initial_deal(document: TraceDocument) -> InitialDeal:
    """Inspect a completed setup. Never generate or consult a new permutation."""
    roles, _, generals = identity_seats(document)
    if generals is None or len(set(generals)) != 8:
        raise ValueError("distinct general IDs required for a pool comparison")
    state = deepcopy(document.initial_state)
    chances = []
    for pos, record in enumerate(document.records, 1):
        if record.seq != pos:
            raise ValueError("gap before initial deal")
        if isinstance(record, StateRecord):
            apply_operations(state, record.operations)
        if isinstance(record, ChanceRecord):
            chances.append(
                [record.stream, record.purpose, record.lower, record.upper, record.result]
            )
        if isinstance(record, EventRecord) and record.timing == "identity.setup":
            players = state["players"]
            zones = state["zones"]
            seats = range(1, 9)
            hand_size = record.payload["initial_hand_size"]
            identities = tuple(roles[i] for i in seats)
            hands = tuple(tuple(zones[f"hand:{i}"]) for i in seats)
            deck = zones["deck:"]
            ids = [*deck, *(card for hand in hands for card in hand)]
            if (
                hand_size != 4
                or any(len(hand) != hand_size for hand in hands)
                or sorted(ids) != sorted(row["id"] for row in document.scenario["card_catalog"])
                or len(set(ids)) != len(ids)
                or record.payload["first_player"] != 1
                or not chances
                or any(
                    players[str(i)]["role"] != roles[i] or players[str(i)]["seat"] != i
                    for i in seats
                )
            ):
                raise ValueError("unverified initial roles, hands or deck")
            return InitialDeal(
                identities, tuple(generals), hands, digest(deck), digest(chances), record.seq
            )
    raise ValueError("missing identity setup")


def _common(lock: dict[str, Any], group: str, vary_focus: bool, vary_policies: bool) -> str:
    """Remove only declared treatment fields. Keep all rule and implementation pins."""
    manifest = deepcopy(lock["manifest"])
    selection = manifest["settings"]["selection"]
    if (
        manifest["design"] != "controlled-allocation"
        or selection["method"] != "sample"
        or not selection.get("focus")
        or group not in selection["groups"]
        or selection["groups"][group]["count"] != 1
    ):
        raise ValueError("a controlled focus and one designated draw seat are required")
    draw = selection["groups"][group]
    for key in ("members", "weights"):
        del draw[key]
    if vary_focus:
        del selection["focus"]
    if vary_policies:
        policy = manifest["settings"]["policy"]
        del policy["field"]
        policy.pop("focus", None)
    return digest(manifest)


def check_pool_design(
    archives: Sequence[EnvironmentArchive],
    *,
    group: str,
    vary_focus: bool = False,
    vary_policies: bool = False,
) -> None:
    """Compare arbitrary crossed cells with one independently sampled background seat.

    The study must still check allowed factor levels and completeness against
    its declared design. This verifies that other conditions are held fixed.
    """
    if len(archives) < 2:
        raise ValueError("need at least two cells")
    signatures = {_common(a.index["lock"], group, vary_focus, vary_policies) for a in archives}
    if len(signatures) != 1:
        raise ValueError("uncontrolled difference between locked environments")


@dataclass(frozen=True, slots=True)
class PoolPosition:
    seed: int
    focus: int
    probe: int
    roles: tuple[str, ...]
    lineup: tuple[str, ...]
    initial_deal_sha256: str


def check_pool_block(
    archives: Sequence[EnvironmentArchive],
    documents: Sequence[TraceDocument],
    *,
    group: str,
    position: int,
) -> tuple[PoolPosition, ...]:
    """Pair verified documents from one block after checking the design."""
    if position < 0 or not archives:
        raise ValueError("expected a planned block")
    fixed = set()
    tickets = {}
    checks: dict[tuple[int, str], str] = {}
    algorithms: dict[tuple[int, str], str] = {}
    output = []
    for archive, doc in zip(archives, documents, strict=True):
        allocation = archive.plan.selection.arrange(archive.plan.seeds[position], position)
        recorded = doc.scenario["environment"]
        if (
            doc.seed != allocation.seed
            or recorded["lock"]["digest"] != archive.index["lock"]["digest"]
            or digest(recorded["allocation"]) != digest(allocation.manifest())
        ):
            raise ValueError("document does not match the planned block")
        deal = initial_deal(doc)
        focus = allocation.focus_seat
        probes = [item for item in allocation.draws if item.group == group]
        if (
            not focus
            or len(probes) != 1
            or deal.generals != allocation.generals
            or (
                allocation.roles is not None
                and deal.roles != tuple(r.value for r in allocation.roles)
            )
        ):
            raise ValueError("unmatched allocations or recorded identity layer")
        probe = probes[0]
        if tickets.setdefault(probe.tickets, probe.ticket) != probe.ticket:
            raise ValueError("different probe ticket at equal total weight")
        background = tuple(item for item in allocation.draws if item.group != group)
        fixed.add((doc.seed, focus, probe.seat, background, deal.signature))
        plan = archive.plan.policy
        for seat in range(1, 9):
            option = plan.focus if seat == focus and plan.focus else plan.field
            if option.kind == "recommended":
                raise ValueError("roster-dependent factories require explicit matching")
            key = (seat, digest(option.manifest()))
            version = doc.policies[str(seat)]
            if (
                checks.setdefault(key, version) != version
                or algorithms.setdefault((seat, version), key[1]) != key[1]
            ):
                raise ValueError("unexpected seat policy change")
        output.append(
            PoolPosition(doc.seed, focus, probe.seat, deal.roles, deal.generals, deal.signature)
        )
    if len(fixed) != 1:
        raise ValueError("different initial deals or uncontrolled roster change")
    return tuple(output)


def binary_contrast(
    blocks: Mapping[int, Mapping[str, int | None]],
    signs: Mapping[str, int],
    *,
    bootstrap_seed: int,
    resamples: int = 10000,
) -> dict[str, Any]:
    """Paired binary endpoint or difference-in-differences, with missing-side bounds.

    Blocks are independent experimental seeds. All declared cells must be
    present. None denotes an observed censoring, failure or unavailable metric.
    Never impute a zero into the point estimate.
    """
    if (
        not signs
        or sum(signs.values()) != 0
        or any(type(v) is not int or abs(v) != 1 for v in signs.values())
        or type(resamples) is not int
        or resamples <= 0
    ):
        raise ValueError("expected balanced +1/-1 contrasts and positive resamples")
    differences = []
    lower = upper = 0
    excluded = []
    for seed, row in blocks.items():
        if type(seed) is not int or set(signs) - row.keys():
            raise ValueError("missing planned cell or invalid seed")
        complete = True
        delta = 0
        for key, coefficient in signs.items():
            value = row[key]
            if value is None:
                complete = False
                lower += min(coefficient, 0)
                upper += max(coefficient, 0)
            elif type(value) is not int or value not in (0, 1):
                raise ValueError("invalid binary outcome")
            else:
                delta += coefficient * value
        lower += delta
        upper += delta
        if complete:
            differences.append(delta)
        else:
            excluded.append(seed)
    planned = len(blocks)
    return {
        "signs": dict(signs),
        "planned_blocks": planned,
        "complete_blocks": len(differences),
        "excluded_seeds": excluded,
        "mean_difference": sum(differences) / len(differences) if differences else None,
        "paired_percentile_95": _bootstrap_mean_ci(
            differences, seed=bootstrap_seed, resamples=resamples
        ),
        "support": sorted(set(differences)),
        "sensitivity_bounds": [lower / planned, upper / planned] if planned else None,
        "bootstrap_seed": bootstrap_seed,
        "resamples": resamples,
    }
