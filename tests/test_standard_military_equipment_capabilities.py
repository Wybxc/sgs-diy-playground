"""Tests for the unified production armor capability hooks."""

from __future__ import annotations

from dataclasses import replace

from sgs.contracts.ids import CardId, PlayerId
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain import (
    CapabilityCategory,
    CardOperation,
    CardRequest,
    DamageNature,
    DisableCapabilities,
    ResponsePurpose,
    RuleContext,
    is_red,
)
from sgs.rules.standard_military.capabilities import (
    EQUIPMENT_CAPABILITIES,
    BaguaResponseOffer,
    equipment_capabilities,
    equipment_response_offers,
    resolve_area_trick_invalidation,
    resolve_incoming_damage,
    resolve_slash_invalidation,
)
from tests.helpers import drive
from tests.test_standard_military_basic_rules import _runtime

P1 = PlayerId(1)


def _armor_runtime(name: str) -> tuple[GameRuntime, CardId]:
    runtime, _basic, _recorder, ids = _runtime({1: (name, "杀", "闪")}, seats=(1, 2))
    armor, slash, _evade = ids[1]
    runtime.state.move_cards((armor,), ZoneRef(ZoneKind.EQUIPMENT, P1))
    return runtime, slash


def test_every_production_armor_has_registered_capabilities_with_unique_names() -> None:
    assert set(EQUIPMENT_CAPABILITIES) == {"八卦阵", "仁王盾", "藤甲", "白银狮子", "木牛流马"}
    (storage,) = equipment_capabilities("木牛流马")
    assert storage.name == "木牛流马" and storage.category is CapabilityCategory.TREASURE
    for name in ("八卦阵", "仁王盾", "藤甲", "白银狮子"):
        capabilities = equipment_capabilities(name)
        assert capabilities and [capability.name for capability in capabilities] == [name]
        assert capabilities[0].category is CapabilityCategory.ARMOR
    assert equipment_capabilities("古锭刀") == ()


def test_slash_and_area_invalidation_dispatch_through_capabilities() -> None:
    runtime, slash_id = _armor_runtime("藤甲")
    context = RuleContext.wrap(runtime)
    state = runtime.state
    slash = state.cards[slash_id]
    assert resolve_slash_invalidation(context, P1, slash) == "藤甲"
    assert resolve_slash_invalidation(context, P1, slash, nature=DamageNature.FIRE) is None
    assert resolve_area_trick_invalidation(context, P1, "南蛮入侵") == "藤甲"
    assert resolve_area_trick_invalidation(context, P1, "万箭齐发") == "藤甲"
    assert resolve_area_trick_invalidation(context, P1, "铁索连环") is None

    runtime, _slash_id = _armor_runtime("仁王盾")
    context = RuleContext.wrap(runtime)
    state = runtime.state
    black_slash = next(
        card for card in state.cards.values() if card.name == "杀" and not is_red(card)
    )
    assert resolve_slash_invalidation(context, P1, black_slash) == "仁王盾"
    assert resolve_area_trick_invalidation(context, P1, "南蛮入侵") is None


def test_incoming_damage_modifiers_and_disabled_armor_dispatch_through_capabilities() -> None:
    runtime, _slash = _armor_runtime("藤甲")
    context = RuleContext.wrap(runtime)
    assert resolve_incoming_damage(context, P1, 1, nature=DamageNature.FIRE) == 2
    assert resolve_incoming_damage(context, P1, 1, nature=DamageNature.THUNDER) == 1
    disabled = drive(
        runtime,
        context.apply_rule_effect(
            source="test.capability/probe",
            subject=P1,
            modifier=DisableCapabilities(CapabilityCategory.ARMOR),
        ),
    )
    assert resolve_incoming_damage(context, P1, 1, nature=DamageNature.FIRE) == 1
    drive(runtime, context.revoke_rule_effect(disabled))
    assert resolve_incoming_damage(context, P1, 1, nature=DamageNature.FIRE) == 2

    runtime, _slash = _armor_runtime("白银狮子")
    context = RuleContext.wrap(runtime)
    assert resolve_incoming_damage(context, P1, 3, nature=DamageNature.NORMAL) == 1
    disabled = drive(
        runtime,
        context.apply_rule_effect(
            source="test.capability/probe",
            subject=P1,
            modifier=DisableCapabilities(CapabilityCategory.ARMOR),
        ),
    )
    assert resolve_incoming_damage(context, P1, 3, nature=DamageNature.FIRE) == 3
    drive(runtime, context.revoke_rule_effect(disabled))
    assert resolve_incoming_damage(context, P1, 3, nature=DamageNature.FIRE) == 1


def test_bagua_response_offer_is_contributed_by_hook_only_when_available() -> None:
    runtime, _slash = _armor_runtime("八卦阵")
    context = RuleContext.wrap(runtime)
    request = CardRequest(
        player=P1,
        names=frozenset(("闪",)),
        operation=CardOperation.PLAY,
        prompt="是否打出一张【闪】？",
        options_prompt="请选择要打出的【闪】",
        label_prefix="打出",
        reason="test.response",
        purpose=ResponsePurpose.EVADE,
    )

    offers = equipment_response_offers(context, request)

    assert len(offers) == 1 and isinstance(offers[0], BaguaResponseOffer)
    disabled = drive(
        runtime,
        context.apply_rule_effect(
            source="test.capability/probe",
            subject=P1,
            modifier=DisableCapabilities(CapabilityCategory.ARMOR),
        ),
    )
    assert equipment_response_offers(context, request) == ()
    drive(runtime, context.revoke_rule_effect(disabled))
    assert len(equipment_response_offers(context, request)) == 1
    other_purpose = replace(request, purpose=ResponsePurpose.OTHER)
    assert equipment_response_offers(context, other_purpose) == ()

    runtime2, _slash2 = _armor_runtime("仁王盾")
    assert equipment_response_offers(RuleContext.wrap(runtime2), request) == ()
