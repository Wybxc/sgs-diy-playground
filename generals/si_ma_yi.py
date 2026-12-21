"""司马懿：反馈（受伤后获得来源一张牌）与鬼才（判定结果确定前同名牌替换）。"""

from __future__ import annotations

from sgs.contracts.ids import CardId, SkillId
from sgs.rules.domain import (
    DAMAGE_AFTER,
    JUDGMENT_BEFORE_RESULT,
    BoundPlayer,
    Damage,
    Exactly,
    JudgmentProposal,
    PublicSourceZone,
    describe,
    select,
)
from sgs.rules.sdk import General, Skill

FANKUI = SkillId("standard.fankui")
GUICAI = SkillId("standard.guicai")


def _feedback_source(owner: BoundPlayer, event: Damage) -> BoundPlayer | None:
    if not owner.alive or event.target != owner.id or event.source is None:
        return None
    if event.source == owner.id:
        return None
    source = owner.player(event.source)
    if not source.alive or not (source.hand or source.equipment or source.judge_zone):
        return None
    return source


def _guicai_cards(owner: BoundPlayer, event: JudgmentProposal) -> tuple[CardId, ...]:
    if not owner.alive:
        return ()
    return tuple(card for card in owner.hand if owner.card(card).name == event.name)


class SiMaYi(General):
    id = "standard.si_ma_yi"
    name = "司马懿"
    faction = "魏"
    gender = "male"
    max_health = 3

    fankui_skill = Skill("反馈", id=FANKUI)
    guicai_skill = Skill("鬼才", id=GUICAI)

    @fankui_skill.trigger(
        DAMAGE_AFTER.where(lambda self, event: _feedback_source(self, event) is not None)
    )
    async def fankui(self: BoundPlayer, event: Damage) -> None:
        source = _feedback_source(self, event)
        if source is None:
            return
        if not await self.invoke(
            "是否发动【反馈】获得伤害来源的一张牌？",
            accept_label="发动【反馈】",
            decline_label="不发动",
            key="activate",
        ):
            return
        if event.source is None or not self.alive:
            return
        source = self.player(event.source)
        if not source.alive:
            return
        candidates: list[tuple[str, CardId]] = []
        labels: dict[tuple[str, CardId], str] = {}
        for index, card in enumerate(source.hand, start=1):
            key = ("hand", card)
            candidates.append(key)
            labels[key] = f"第{index}张暗置手牌"
        for card in source.equipment:
            key = ("equipment", card)
            candidates.append(key)
            labels[key] = f"装备区：{describe(self.card(card))}"
        for card in source.judge_zone:
            key = ("judge", card)
            candidates.append(key)
            labels[key] = f"判定区：{describe(self.card(card))}"
        if not candidates:
            return
        chosen = await self.select(
            select(
                tuple(candidates),
                count=Exactly(1),
                prompt="反馈：选择获得伤害来源的一张牌",
                options_prompt="反馈：请选择要获得的牌",
                label=lambda item: labels[item],
                key="card",
            )
        )
        if chosen is None:
            return
        zone, card = chosen[0]
        if zone == "hand":
            await self.obtain_hand_card(
                card,
                from_player=source,
                message="反馈：获得伤害来源的一张手牌",
            )
        else:
            await self.obtain_card(
                card,
                from_player=source,
                from_zone=PublicSourceZone(zone),
                message=f"反馈：获得伤害来源的{zone}区牌",
            )

    @guicai_skill.trigger(
        JUDGMENT_BEFORE_RESULT.where(lambda self, event: bool(_guicai_cards(self, event)))
    )
    async def guicai(self: BoundPlayer, event: JudgmentProposal) -> None:
        candidates = _guicai_cards(self, event)
        if not candidates:
            return
        if not await self.invoke(
            "是否发动【鬼才】打出一张同名牌替换判定牌？",
            accept_label="发动【鬼才】",
            decline_label="不发动",
            key="activate",
        ):
            return
        candidates = _guicai_cards(self, event)
        if not candidates:
            return
        chosen = await self.select(
            select(
                candidates,
                count=Exactly(1),
                prompt=f"鬼才：选择与【{event.name}】同名的牌替换判定牌",
                options_prompt="鬼才：请选择要打出的牌",
                label=lambda card: describe(self.card(card)),
                key="replace",
            )
        )
        if chosen is None:
            return
        await self.replace_judgment_card(
            chosen[0],
            expected_card=event.card,
            message="鬼才：打出一张同名牌替换判定牌",
        )
