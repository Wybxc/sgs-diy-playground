"""Unit tests for domain card-use and pending-effect identities."""

from __future__ import annotations

from typing import Any, cast

import pytest

from sgs.contracts.ids import CardEffectId, CardId, CardUseId, PlayerId, ResolutionId
from sgs.rules.domain import CardOperation, CardUse, CardUseLedger, LogicalCard

P1, P2 = PlayerId(1), PlayerId(2)


def _logical(name: str = "无中生有", materials: tuple[CardId, ...] = (CardId(1),)) -> LogicalCard:
    return LogicalCard(name=name, operation=CardOperation.USE, materials=materials)


def test_open_use_allocates_deterministic_ids_and_keeps_target_order() -> None:
    ledger = CardUseLedger()
    first = ledger.open_use(_logical(), P1, targets=(P1,))
    second = ledger.open_use(_logical("决斗", (CardId(2),)), P1, targets=(P2,))

    assert first == CardUse(CardUseId(1), _logical(), P1, (P1,))
    assert second.id == CardUseId(2)
    assert second.targets == (P2,)
    assert ledger.use(first.id) == first
    assert ledger.use(second.id) == second

    another = CardUseLedger()
    assert another.open_use(_logical(), P1, targets=(P1,)).id == CardUseId(1)


def test_open_effect_requires_exactly_one_target_kind_and_valid_use() -> None:
    ledger = CardUseLedger()
    use = ledger.open_use(_logical(), P1, targets=(P1,))
    effect = ledger.open_effect(use, target=P1)
    assert (effect.id, effect.use, effect.target, effect.order) == (
        CardEffectId(1),
        use.id,
        P1,
        0,
    )
    assert effect.target_effect is None

    with pytest.raises(ValueError, match="exactly one of player target or target effect"):
        ledger.open_effect(use)
    with pytest.raises(ValueError, match="exactly one of player target or target effect"):
        ledger.open_effect(use, target=P1, target_effect=effect.id)
    with pytest.raises(ValueError, match="invalid card-effect order"):
        ledger.open_effect(use, target=P1, order=-1)
    with pytest.raises(ValueError, match="invalid card-effect target"):
        ledger.open_effect(use, target=cast(Any, True))

    unregistered = CardUse(CardUseId(99), _logical(), P1, ())
    with pytest.raises(ValueError, match="not registered in this ledger"):
        ledger.open_effect(unregistered, target=P1)


def test_pending_lifecycle_closes_once_and_only_registered_effects() -> None:
    ledger = CardUseLedger()
    use = ledger.open_use(_logical(), P1, targets=(P1,))
    effect = ledger.open_effect(use, target=P1)

    assert ledger.is_pending(effect)
    assert ledger.effect(effect.id) == effect
    ledger.close_effect(effect)
    assert not ledger.is_pending(effect)
    with pytest.raises(ValueError, match="not pending in this ledger"):
        ledger.close_effect(effect)

    other = ledger.open_effect(use, target=P1, order=1)
    forged = type(other)(other.id, use.id, P2, 1)
    assert not ledger.is_pending(forged)
    with pytest.raises(ValueError, match="not pending in this ledger"):
        ledger.close_effect(forged)


def test_negation_effect_must_oppose_a_pending_effect() -> None:
    ledger = CardUseLedger()
    trick = ledger.open_use(_logical(), P1, targets=(P1,))
    trick_effect = ledger.open_effect(trick, target=P1)
    nullify = ledger.open_use(_logical("无懈可击", (CardId(3),)), P2)
    negation = ledger.open_effect(nullify, target_effect=trick_effect.id)

    assert negation.target is None and negation.target_effect == trick_effect.id
    assert ledger.is_pending(negation)

    ledger.close_effect(trick_effect)
    with pytest.raises(ValueError, match="not pending in this ledger"):
        ledger.open_effect(nullify, target_effect=trick_effect.id)
    with pytest.raises(ValueError, match="not pending in this ledger"):
        ledger.open_effect(nullify, target_effect=CardEffectId(99))


def test_invalid_use_inputs_and_unknown_lookups_are_rejected() -> None:
    ledger = CardUseLedger()
    with pytest.raises(TypeError, match="needs a LogicalCard"):
        ledger.open_use(cast(Any, "无中生有"), P1)
    with pytest.raises(ValueError, match="invalid card-use player"):
        ledger.open_use(_logical(), cast(Any, True))
    with pytest.raises(ValueError, match="tuple of player ids"):
        ledger.open_use(_logical(), P1, targets=cast(Any, [P1]))
    with pytest.raises(ValueError, match="unknown card use"):
        ledger.use(CardUseId(42))
    with pytest.raises(ValueError, match="unknown card effect"):
        ledger.effect(CardEffectId(42))


def test_use_and_effect_resolution_links_validate_and_round_trip() -> None:
    ledger = CardUseLedger()
    use = ledger.open_use(_logical(), P1, targets=(P1,), resolution=ResolutionId(3))
    effect = ledger.open_effect(use, target=P1, resolution=ResolutionId(4))
    assert (use.resolution, effect.resolution) == (ResolutionId(3), ResolutionId(4))

    default_use = ledger.open_use(_logical(), P1)
    default_effect = ledger.open_effect(default_use, target=P1)
    assert default_use.resolution is None and default_effect.resolution is None
    for bad in (cast(Any, True), cast(Any, 0), cast(Any, -1), cast(Any, "1")):
        with pytest.raises(ValueError, match="invalid card-use resolution"):
            ledger.open_use(_logical(), P1, resolution=bad)
        with pytest.raises(ValueError, match="invalid card-effect resolution"):
            ledger.open_effect(default_use, target=P1, resolution=bad)


def test_reserved_target_effect_ids_do_not_open_early_response_windows() -> None:
    ledger = CardUseLedger()
    use = ledger.open_use(_logical("杀"), P1, targets=(P2, P2))
    first = ledger.reserve_target_effect(use, 0)
    second = ledger.reserve_target_effect(use, 1)
    assert first != second and first == ledger.reserve_target_effect(use, 0)
    with pytest.raises(ValueError, match="current entry"):
        ledger.reserve_target_effect(use, -1)
    nested = ledger.open_use(_logical("无懈可击", (CardId(2),)), P2)
    with pytest.raises(ValueError, match="not pending"):
        ledger.open_effect(nested, target_effect=second)
    opened = ledger.open_effect(use, target=P2, order=0)
    assert opened.id == first
    interruption = ledger.open_effect(nested, target_effect=first)
    assert interruption.id not in {first, second}
    ledger.close_effect(interruption)
    ledger.close_effect(opened)
    later = ledger.open_effect(use, target=P2, order=1)
    assert later.id == second
    ledger.close_effect(later)
