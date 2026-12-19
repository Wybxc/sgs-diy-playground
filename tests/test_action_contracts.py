"""Typed immutable action contracts and policy-safe card projection boundaries."""

from __future__ import annotations

import json
from typing import Any, cast

import pytest

from sgs.contracts.action import (
    ActionView,
    CardFaceView,
    CommitCardActionView,
    MaterialView,
    SelectCardActionView,
    UseActiveActionView,
    UseCardActionView,
)
from sgs.contracts.ids import CardId, PlayerId
from sgs.engine.state import Card, GameState, PlayerState, ZoneKind, ZoneRef
from sgs.rules.domain.cardoptions import (
    material_view,
    select_card_option,
    select_card_view,
    select_hidden_card_option,
)

P1, P2 = PlayerId(1), PlayerId(2)


def test_generic_action_view_deep_freezes_json_and_returns_fresh_copies() -> None:
    source = [{"key": [1, 2]}]
    view = ActionView(
        "custom_original_mechanism",
        (("items", source), ("mode", "test"), ("count", 2)),
    )
    source[0]["key"].append(3)

    assert view.get("items") == [{"key": [1, 2]}]
    fetched = view.get("items")
    assert isinstance(fetched, list)
    fetched[0]["key"].append(3)
    assert view.get("items") == [{"key": [1, 2]}]
    parameters = view.parameters
    parameters[0][1][0]["key"].append(4)
    assert view.get("items") == [{"key": [1, 2]}]
    assert hash(view) == hash(
        ActionView(
            "custom_original_mechanism",
            (("items", [{"key": [1, 2]}]), ("mode", "test"), ("count", 2)),
        )
    )
    with pytest.raises(AttributeError, match="immutable"):
        cast(Any, view).kind = "changed"
    for invalid in ({"set"}, float("inf"), float("nan"), b"bytes"):
        with pytest.raises(ValueError, match=r"JSON-compatible|finite"):
            ActionView("bad", (("value", invalid),))


def test_typed_action_views_roundtrip_without_wire_migration_and_validate_fields() -> None:
    material = MaterialView(7, "杀", "spade", 7, "hand")
    use = UseCardActionView(
        user=int(P1),
        name="杀",
        operation="use",
        materials=(material,),
        targets=(int(P2),),
        selections=(),
        source_skill=None,
        source_instance=None,
        waivers=(),
    )
    commit = CommitCardActionView(
        player=int(P1),
        name="桃",
        operation="use",
        material_count=1,
        materials=(MaterialView(8, "桃", "heart", 3, "hand"),),
        virtual=False,
        source_skill=None,
        source_instance=None,
        purpose="dying_rescue",
        beneficiary=int(P2),
    )
    minimal_commit = CommitCardActionView(
        player=int(P1),
        name="杀",
        operation="use",
        material_count=1,
        virtual=False,
        source_skill=None,
        source_instance=None,
    )
    select = SelectCardActionView(
        visibility="public",
        zone="equipment",
        intent="choose",
        card=CardFaceView("八卦阵", "spade", 2),
    )
    hidden = SelectCardActionView(
        visibility="hidden",
        zone="hand",
        intent="choose",
        card=None,
    )
    active = UseActiveActionView(
        player=int(P1),
        skill="test.original.skill",
        instance=2,
        offer_key="activate",
    )

    for view, expected in (
        (use, UseCardActionView),
        (commit, CommitCardActionView),
        (minimal_commit, CommitCardActionView),
        (select, SelectCardActionView),
        (hidden, SelectCardActionView),
        (active, UseActiveActionView),
    ):
        wire = json.loads(json.dumps(view.to_dict(), ensure_ascii=False))
        restored = ActionView.from_dict(wire)
        assert type(restored) is expected
        assert restored == view
        assert restored.to_dict() == wire
        assert view.typed() is view

    assert use.user == int(P1) and use.materials == (material,)
    assert commit.materials == (MaterialView(8, "桃", "heart", 3, "hand"),)
    assert commit.purpose == "dying_rescue" and commit.beneficiary == int(P2)
    assert minimal_commit.materials is None and minimal_commit.purpose is None
    assert select.card == CardFaceView("八卦阵", "spade", 2)
    assert hidden.card is None
    assert active.skill == "test.original.skill" and active.instance == 2
    assert use == ActionView("use_card", use.parameters)

    with pytest.raises(ValueError, match="materials length"):
        CommitCardActionView(
            player=int(P1),
            name="杀",
            operation="use",
            material_count=2,
            materials=(material,),
            virtual=False,
            source_skill=None,
            source_instance=None,
        )
    with pytest.raises(ValueError, match="cannot carry a card face"):
        SelectCardActionView(
            visibility="hidden",
            zone="hand",
            intent="choose",
            card=CardFaceView("桃", "heart", 3),
        )
    with pytest.raises(ValueError, match="typed schema"):
        ActionView.from_dict({"kind": "use_card", "parameters": {"user": 1}})
    with pytest.raises(ValueError, match="cannot carry a card face"):
        ActionView.from_dict(
            {
                "kind": "select_card",
                "parameters": {
                    "visibility": "hidden",
                    "zone": "hand",
                    "intent": "choose",
                    "card": {"name": "桃", "suit": "heart", "rank": 3},
                },
            }
        )


def test_commit_card_view_roundtrips_optional_response_context_fields() -> None:
    view = CommitCardActionView(
        player=int(P1),
        name="闪",
        operation="play",
        material_count=1,
        materials=(MaterialView(8, "闪", "diamond", 3, "hand"),),
        virtual=False,
        source_skill=None,
        source_instance=None,
        purpose="evade",
        beneficiary=int(P1),
        source_player=int(P2),
        response_to="杀",
    )

    wire = json.loads(json.dumps(view.to_dict(), ensure_ascii=False))
    restored = ActionView.from_dict(wire)

    assert isinstance(restored, CommitCardActionView)
    assert restored == view
    assert restored.source_player == int(P2)
    assert restored.response_to == "杀"
    assert restored.typed() is restored
    with pytest.raises(ValueError, match="extended commit-card fields require materials"):
        CommitCardActionView(
            player=int(P1),
            name="闪",
            operation="play",
            material_count=1,
            virtual=False,
            source_skill=None,
            source_instance=None,
            source_player=int(P2),
        )


def test_card_projection_boundaries_reject_borrowed_or_mislabeled_visibility() -> None:
    cards = (
        Card(CardId(1), "杀", "spade", 7),
        Card(CardId(2), "桃", "heart", 3),
        Card(CardId(3), "闪", "diamond", 2),
    )
    state = GameState(
        cards,
        (
            PlayerState(P1, "one", 1, 4, 4),
            PlayerState(P2, "two", 2, 4, 4),
        ),
    )
    state.place_new_cards((CardId(1), CardId(2), CardId(3)), ZoneRef(ZoneKind.DECK))
    state.move_cards((CardId(1),), ZoneRef(ZoneKind.HAND, P1))
    state.move_cards((CardId(2),), ZoneRef(ZoneKind.HAND, P2))

    own = material_view(state, CardId(1), observer=P1)
    assert own == MaterialView(1, "杀", "spade", 7, "hand")
    with pytest.raises(ValueError, match="belong to the observing player"):
        material_view(state, CardId(1), observer=P2)
    with pytest.raises(ValueError, match="belong to the observing player"):
        material_view(state, CardId(2), observer=P1)

    own_view = select_card_view(
        state,
        CardId(1),
        observer=P1,
        visibility="own",
        intent="discard",
    )
    assert isinstance(own_view, SelectCardActionView)
    assert own_view.visibility == "own" and own_view.card == CardFaceView("杀", "spade", 7)
    with pytest.raises(ValueError, match="own card visibility"):
        select_card_view(state, CardId(1), observer=P2, visibility="own")
    with pytest.raises(ValueError, match="public card visibility"):
        select_card_view(state, CardId(2), observer=P1, visibility="public")
    with pytest.raises(ValueError, match="public card visibility"):
        select_card_view(state, CardId(3), observer=P1, visibility="public")

    hidden_option = select_hidden_card_option(
        "目标的一张暗置手牌",
        CardId(2),
        state=state,
        card=CardId(2),
        observer=P1,
        intent="choose",
    )
    assert isinstance(hidden_option.action, SelectCardActionView)
    assert hidden_option.action.visibility == "hidden" and hidden_option.action.card is None
    hidden_wire = json.dumps(hidden_option.action.to_dict(), ensure_ascii=False)
    assert '"id"' not in hidden_wire and "桃" not in hidden_wire and "heart" not in hidden_wire
    with pytest.raises(ValueError, match="another player's hand card"):
        select_hidden_card_option(
            "目标的一张暗置手牌",
            CardId(2),
            state=state,
            card=CardId(2),
            observer=P2,
        )

    state.move_cards((CardId(2),), ZoneRef(ZoneKind.EQUIPMENT, P2))
    public_equipment = select_card_option(
        "装备区：桃",
        CardId(2),
        state=state,
        card=CardId(2),
        observer=P1,
        visibility="public",
        intent="choose",
    )
    assert isinstance(public_equipment.action, SelectCardActionView)
    assert public_equipment.action.zone == "equipment"
    assert public_equipment.action.card == CardFaceView("桃", "heart", 3)
