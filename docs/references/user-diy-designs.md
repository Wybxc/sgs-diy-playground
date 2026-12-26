# User-Authored DIY Design Snapshot

- Source: user-provided Notion page <https://app.notion.com/p/8c8e92e9a75c83ccaa3981e34207eb51?pvs=204>
- Snapshot stated by the user: read 2026-12-19 17:45 UTC.
- Recorded in this repository: 2026-12-20.
- Ownership: these are the user's own original DIY designs. They are kept here
  as the authoritative author text for implementation and later comparison;
  they are not third-party game content and are not a frozen historical ruleset.
- Implementation status is tracked separately below. Text in this snapshot is
  not modified to match the current engine. Any uncertain interpretation must
  be recorded as open rather than silently adjudicated.

## 刘备

群 4/4 桃园三结义

〖结义〗出牌阶段限一次，你可弃置一张牌，令至多两名其他角色各摸一张牌；直到下回合开始，你与这些角色互相计算距离为1。

〖誓同〗与你距离不超过1的角色造成伤害后，其可以令一名其他角色选择一项：1. 摸一张牌；2. 使用一张牌（无次数限制）。

## 张让

群 3/3 十常侍乱政

〖滔乱〗每种牌名限一次，若没有角色处于濒死状态，你可将一张手牌当任意基本牌或普通锦囊牌使用；然后若此牌未造成伤害，你失去1点体力。

〖附势〗你进入濒死状态时，其他角色可以交给你X张牌，视为对你使用一张【桃】（X为此技能本局游戏发动的次数）。

## 董卓

群 4/4 董卓霸京师

〖暴袭〗每回合限一次，一名角色成为黑色牌的目标后，你可以弃一张牌以对其造成1点伤害。若如此做，你加1点体力上限。

〖入京〗觉醒技，准备阶段，若你的体力上限为全场唯一最高，你将手牌摸至体力上限，然后失去〖暴袭〗，获得〖崩坏〗和〖僭极〗。

＊〖崩坏〗锁定技，结束阶段，你选择一项：1. 失去1点体力；2. 减1点体力上限。

＊〖僭极〗锁定技，体力上限不超过你的角色不可响应你使用的牌，你的体力值或体力上限变化后，摸一张牌。

## 曹操

群 3/3 孟德献刀

〖谋刺〗出牌阶段开始时，你可以获得一名角色装备区里的一张牌。你可以将装备牌当无距离和次数限制且不可被响应的【杀】使用。

〖献刀〗出牌阶段限一次，你可以令一名角色获得〖奸雄〗直到此回合结束，且其于本回合下一次受到伤害后回复等量的体力。

## 孙策

吴 4/5 孙策立业

〖锐武〗出牌阶段限两次，你可与一名角色拼点，胜者视为对对方使用一张【决斗】。

〖血戮〗当你造成伤害时，你可以失去1点体力，令此伤害+1，然后摸一张牌。

〖荫嗣〗锁定技，你拼点时，对方的点数减X。当你受到伤害后，你摸一张牌，然后选择一项：1. 减少1点体力上限；2. 弃置X张牌。（X为你已损失的体力值。）

## 郭嘉

魏 3/3 十胜十败论

〖胜论〗锁定技，你于出牌阶段每种牌名限使用一次；若你未受伤，你可以将两张花色相同的手牌当任意一张普通锦囊牌使用。

〖遗计〗 出牌阶段，你可以令一名未拥有〖胜论〗的角色获得〖胜论〗，然后你减1点体力上限。每轮限一次，一名角色的回合结束时，你可以令一名拥有〖胜论〗的角色执行一个额外回合。

## 司马懿

魏 3/3

〖洞迫〗出牌阶段限一次，你可以选择一名其他角色并观看其手牌，然后指定一个牌名，令其将该牌名的全部手牌置于武将牌旁，然后依次使用这些牌（无次数限制）；若无法使用，改为弃置之。

〖痹晦〗出牌阶段限一次，你可以重铸任意张牌，然后本回合其他角色计算与你的距离时+X（X为你重铸的牌数）。

## 曹髦

魏 3/3

〖讨逆〗出牌阶段限一次，你可以选择一名其他角色，令其选择一项：1. 交给你一张牌；2. 将一张手牌当【杀】对你使用，然后此阶段此技能视为未发动过。

〖殉志〗限定技，出牌阶段或你进入濒死状态时，你可以令本回合内：你可以将锦囊牌当无次数限制的【酒】使用；当你受到伤害时，你可以从弃牌堆获得一张【杀】或锦囊牌；此阶段结束后，你执行一个额外的出牌阶段。

〖应诏〗主公技，每名其他魏势力角色限一次，当其因〖讨逆〗交出牌后，你可以令其摸一张牌，然后其可以令此阶段〖讨逆〗视为未发动过。

## Implementation Status

The [fixed-count material contract](../authoring.md#固定数量的视为材料) applies to the current holder of 〖谋刺〗 and 〖胜论〗. It does not change hand size or the play-start equipment acquisition. [Combination tests](../../tests/test_original_stored_conversions.py) cover a recipient who still holds 〖胜论〗 after the donor leaves. The authored snapshot above is unchanged.

| Design | Public module | Implemented now | Not yet implemented / open points |
| --- | --- | --- | --- |
| 曹操 | `experiments/original_designs/cao_cao.py` | Implemented development snapshot (`snapshot-2026-12-19-complete.2`): 〖谋刺〗 provides both authored clauses—play-start optional acquisition of one public equipment-zone card from any living character, and independent conversion of eligible equipment cards from equipment, hand or authorized storage into Slash with typed no-range/no-use-limit permission and exact-use response prohibition bound to the allocated `CardUseId`. Equipment kind comes from declared deck metadata (`CardKind`) projected read-only through `BoundPlayer.card(...).kind` and public observation `VisibleCard.kind`, not from skill-local name lists. 〖献刀〗 is an optional once-per-play-phase active skill that grants the standard `standard.jianxiong` skill until the current turn ends through a real temporary skill grant, and separately applies a one-shot `AfterDamageRecovery` effect for that turn; the next actual damage recovers the equal amount after normal damage-after triggers and consumes only the recovery effect, while the skill grant and recovery effect keep independent revoke/expiry lifecycles. `tests/test_user_designs.py` and `tests/test_cao_cao_xian_dao.py` cover hand and equipment-zone conversion, target/response prohibition, standard+diy composition, reuse of standard 〖奸雄〗, grant/expiry/revocation independence, one-shot consumption, zero-damage non-consumption, decline/phase reset and a deterministic eight-seat development run; `tests/test_public_observation.py` and `tests/test_strategy_cognition.py` cover public card kind and the Cao Cao recommended cognition using visible hand equipment. | Semantic interpretations still requiring confirmation: targeting a character that already holds 〖奸雄〗 adds no duplicate temporary grant while still applying the independent recovery effect; lethal damage consumes the one-shot recovery without healing; recovery ordering follows normal `damage.after` triggers then rule-effect id. 〖献刀〗 requires a content bundle providing `standard.jianxiong` (for example the trusted `generals` reference package); without it the capability is unavailable rather than forging a definition. Earlier `partial.2`/`partial.3` Cao Cao reports/traces and cognition `@2` reports are historical content/strategy versions and are not directly replayable under `complete.1` and cognition `@3`. Development evidence only, not formal coverage. |
| 董卓 | `experiments/original_designs/dong_zhuo.py` | Implemented development snapshot (`snapshot-2026-12-19-complete.1`): loaded production initialization grants only initial 〖暴袭〗 and 〖入京〗 (compiled 〖崩坏〗/〖僭极〗 are registered as derived skills, not starting grants); 〖暴袭〗 is an optional once-per-turn trigger when any living character becomes the target of a committed black logical card, choosing one own hand/equipment card to discard, dealing 1 damage to that target, then increasing maximum health by 1; 〖入京〗 mandatory automatically committed once-per-game awakening at the owner's prepare phase while maximum health is uniquely highest among living roles, drawing to maximum health, revoking the held 〖暴袭〗 grant and gaining each of 〖崩坏〗/〖僭极〗 once; 〖崩坏〗 mandatory end-phase activation followed by the internal choice to lose one health or reduce maximum health by one, including maximum-health zero and unrescuable direct death; 〖僭极〗 response prohibition when `responder.max_health <= owner.max_health` for cards the owner uses, plus a mandatory one-card draw after the owner's current or maximum health actually changes, driven by the shared `health.changed` milestone. | The authored text does not separately state how an atomic maximum-health reduction that also clamps current health maps to “体力值或体力上限变化后”. The draft currently records one atomic `HealthChange` with both actual deltas and draws once; that interpretation needs confirmation before formal coverage. All other skill clauses are implemented; this table is development evidence, not rule admission. |
| 郭嘉 | `experiments/original_designs/guo_jia.py` | Implemented development snapshot (`snapshot-2026-12-19-complete.3`): loaded production initialization grants both initial 〖胜论〗 and 〖遗计〗; 〖胜论〗 is a locked static per-card-name play-phase cap (shared `per_name_use_limit` query over real committed `CardUse` history, so losing/regaining the grant does not erase uses) plus an uninjured conversion of two same-suit hand materials (including authorized storage) into any ordinary trick implemented in the production slice, including a converted 〖无懈可击〗 response in nullification windows; all ordinary-trick rules accept physical or converted multi-material sources through shared `use_card`/`CommitCard` revalidation. 〖遗计〗 optionally grants permanent 〖胜论〗 and reduces the owner's maximum health by one, then once per scheduler round offers an end-phase extra turn to a 〖胜论〗 holder. At maximum health 1 the reduction is still executable and reaches the shared unrescuable direct-death path after granting 〖胜论〗. `tests/test_guo_jia_sheng_lun.py` and `tests/test_guo_jia_design.py` cover same-name cap, phase reset, revoke/regrant history, wounds/suit restrictions, two-card tricks, response conversion, zero-maximum-health direct death and production seeding/replay. | "未受伤" is interpreted as current health equal to maximum health and "花色相同" as equal suit; converted multi-material tricks have no logical suit (known color only). "任意一张普通锦囊牌" currently means the twelve ordinary tricks implemented in this slice; unimplemented ordinary tricks are outside it. Interaction with unlimited-use modifiers (e.g. 〖咆哮〗/【诸葛连弩】) follows current shared key composition while the pending positive-modifier conflict interpretation remains open. The Guo Jia strategy package's public 〖遗计〗 cognition marks self-lethal 1-maximum-health use so cognition-aware policies avoid it; a plain structured policy without that cognition still cannot price it. Development evidence only, not formal rule coverage. |
| 刘备 | pending | Not yet implemented. | Temporary distance relation lifecycle; post-damage `誓同` choice and unrestricted-use sub-program. |
| 张让、孙策、司马懿、曹髦 | pending | Not yet implemented. | Deferred content after the priority examples. |

No entry in this table is a formal rule coverage claim, and no public draft
module is part of an admitted formal experiment.
