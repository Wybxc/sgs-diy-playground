# 规则与策略作者指南

一个 DIY 扩展可以共同发布规则、推荐策略及公共策略认知。三者各自独立版本化、可替换；规则解释器不调用策略包。

## 定义规则

武将以 `General` 类定义元数据与命名的 `Skill`。触发技、主动技、视为牌和规则修正由作者 SDK 表达；结算逻辑通过普通 Python 与 `async def`，借助角色绑定的 `BoundPlayer` 请求类型化领域效果。

每个武将的稳定身份是 `GeneralDef.id`，显示名 `name` 只供展示。不同扩展（例如标准武将与用户原创同名武将）可以定义相同显示名，只要稳定 ID 不同；内部阵容、观察投影、策略推荐和实验记录均以稳定 ID 绑定。`ContentBundle.general_by_id(id)` 只按 ID 查找，`ContentBundle.general(ref)` 先按 ID 精确匹配，已有名称仅在只命中一名武将时兼容；同名多定义必须显式使用稳定 ID，名称查询会列出候选 ID 并失败。`DevelopmentConfig.generals` 与 CLI `--general` 均接受稳定 ID 或唯一显示名，生产轨迹会在 `scenario.generals` 记录显示名、在 `scenario.general_ids` 记录逐席稳定 ID，重放配置优先读取稳定 ID，旧轨迹缺少该字段时仍按唯一显示名兼容解析。

作者不手写技能使用日志：机会、提交/拒绝、进入、完成/失败/终止由框架自动写入 `InvocationRecord`，领域效果、决策和随机记录带同一 `invocation_id`。视为牌只在实际提交时记录，持续修正只在 `RuleEffectRecord` 应用/撤销时记录；只读资格查询不产生发动。

触发条款用 `activation=TriggerActivation.MANDATORY` 声明强制发动，可用 `limit=OncePerGame()` 声明每局限次；框架在 handler 执行前自动提交并计次，不询问是否发动，但 handler 内仍可进行合法选择。普通触发默认可选，作者以 `invoke` 询问接受或拒绝，拒绝不扣次。`SkillTag.LOCKED` 只分类规则内容，不把整个技能变成强制；觉醒技触发则须以 `TriggerActivation.MANDATORY` 和 `OncePerGame()` 编译。

进入触发 handler 的 `offer/started` 状态本身不授予正式游戏效果权限。普通可选触发只能在 `invoke` 或显式 `commit_skill` 实际提交后请求摸弃、伤害、授予/撤销、计数、规则修正、用牌、额外回合等会产生游戏语义的 Effect；拒绝、未决定或只观察后直接执行效果会被共享解释器以 `RuleViolation` 拒绝且不修改状态。准备期的只读查询、合法选择/询问、`invoke` 的确认与提交/拒绝本身仍被允许。需要先满足代价条件时，先用只读查询和选择确认合法方案，再提交、支付代价并执行效果；提交后实际执行失败保留提交与次数，不退款。未提交的外部技能调用也不能借响应协助或内部嵌套调用开启新的已提交子作用域；根级牌规则仍可正常开启协助调用。

需要响应阶段开始前窗口时，用 `@skill.trigger(PHASE_BEFORE_START.where(...))`；该公开窗口在对应阶段进入后、`PHASE_START` 之前触发，仅拥有者可在该窗口用 `await self.skip_current_phase(message=...)` 跳过本阶段（窗口外、非拥有者或根上下文均拒绝），跳过会发布 `phase.skipped` 且不生成该阶段 `phase.start`/`phase.end` 边界。共享回合循环还公开 `TURN_AFTER_START`（载荷 `slot` 1–9）、`DRAW_PHASE_START_SECOND`（摸牌阶段开始时❷）、`DRAW_PHASE_BODY`（实际摸牌前）、`TURN_BEFORE_END`（载荷 `slot` 1–7）以及既有 `TURN_END`；编号窗口只在有活跃授予声明该时机时发布，作者用 `.where(lambda owner, event: event.payload.get("slot") == ...)` 绑定具体编号，同窗新授予仍会在后续派发中重新收集。`RuleEffectUntil(TURN_BEFORE_END.timing, subject=...)` 的“本回合内”效果在槽位 7 前失效，且回合内早亡收束后仍会为存活角色运行结束前窗口。标准/標张辽〖突袭〗绑定摸牌阶段开始时❷，周瑜〖英姿〗与许褚〖裸衣〗绑定摸牌阶段主体；基线未标（標）的旧技能时机不同，不混用。需要按本回合具体阶段的历史判断时，可用只读 `self.used_or_played_in_phase(names, phase="play")` 查询正式记录的 `CardUse` 使用/打出历史；转换牌按有效逻辑牌名计数，结果不绑定某一技能授予实例。该查询可用于触发谓词，不请求选择或改变状态。标准/標吕蒙〖克己〗复用阶段开始前与跳过原语。

次数范围由声明决定：`OncePerTurn()` 按具体回合、`OncePerPhase()` 按进入的具体阶段、`OncePerGame()` 按整局计。拒绝发动不扣次，提交后失败不退款；同一回合内插入的新出牌阶段是新的阶段实例，可重置 `OncePerPhase()`，不会重置 `OncePerTurn()`。

`GeneralDef.skills` 是该武将的全部已编译／可引用技能，`GeneralDef.initial_skills` 才是开局实际授予的初始技能；`General.compile()` 默认令二者相同，扩展可显式排除觉醒后或他人授予才获得的衍生技能。`OncePerGame()` 的计数按具体技能授予实例保存，同一实例的多个发动入口共享整局额度，不同角色或新授予实例互相独立；出牌阶段主动技也有发动时机，适用同一计数身份。生产出牌入口在提交时复验当前角色和阶段，不能复用别人的回合或已失去授予的选项。详见[历史条款核对](references/bahamut-rules.md#出牌阶段主动技与限定额度)。

需要让其他角色选择隐藏手牌时，使用绑定的 `select_hidden_hand_card(source, prompt=...)`；它返回规则侧实体 `CardId`，策略只见不含牌面、花色或 ID 的隐藏选项。随后可用 `reveal_hand_card(card, from_player=source, ...)` 和 `obtain_hand_card(card, from_player=source, ...)` 分别展示、获得该牌；两者都经统一解释器复验牌仍在来源手牌、参与者可继续结算后再执行，前一个事件或终局不会被视为后一步已成功。

需要把已选己方手牌交给另一名存活角色时，使用 `await self.give_cards(recipient, cards, message=...)`；它在执行点复验来源手牌、不同接收者与存活状态，以一次原子移牌完成并记当前技能归因。作者的 `self.turn_number`／`self.phase_instance` 为只读的具体回合/阶段游标，可用于每阶段累计等非一次性计数。只读 `self.in_attack_range(target)`、`self.use_limit(name)` 与 `self.used_in_phase(names, phase="play")` 分别查询最终攻击范围、当前次数上限和本回合具体阶段已经正式使用（不含仅打出）的逻辑牌数。标准/標刘备〖仁德〗与〖激将〗已用这些原语实现。

需要由技能私有查看牌堆顶并安排去向时，在活动 handler 中调用 `await self.view_deck_top(count, message=...)`，它把当前牌堆顶的 `count` 张经共享摸牌供给规则移入处理区并返回 `CardId` 元组，牌面只对发动者可见；其他角色的生产观察投影不会包含这些私有处理区牌。此后可用 `await self.place_viewed_cards(top=..., bottom=..., message=...)` 按给定顺序放到牌堆顶/底，或用 `await self.give_viewed_cards(((card, recipient), ...), message=...)` 分配给存活角色。牌离开处理区即清除私有视野；其他发动、伪造牌或终局后复用都会在移动前拒绝，牌堆与弃牌堆合计不足时先进入共享平局终局而没有部分移牌。通过 `self.select(select_cards(...))` 可让拥有者只在自己可见的真实牌面中选顶牌或排列顺序；标准/標〖观星〗与〖遗计〗展示这些通用操作的组合。

判定牌默认在 `await self.judge(...)` 的公开 `judgment` 窗口后自动置入弃牌堆。若条款要求判定牌留在公开处理区继续决定归属（如黑色判定牌取得、红色判定牌弃置），可传 `discard_result=False`，再按实时位置通过 `obtain_card(..., from_zone=PublicSourceZone.PROCESSING)` 或 `discard_processing_card(...)` 经统一解释器处理；这些操作仍会复验牌是否尚在处理区，不能把构造时的存在当成执行权限。

若条款允许在判定结果确定前替换判定牌，可声明 `@skill.trigger(JUDGMENT_BEFORE_RESULT.where(...))`；处理器收到只读 `JudgmentProposal`，其中 `card/name/suit/rank` 是当前判定牌。确认发动并完成自己的合法性筛选后调用 `await self.replace_judgment_card(card, expected_card=event.card, message=...)`：该受信领域动作只在仍打开的窗口内有效，会把替换牌送入处理区、原判定牌送入弃牌堆并更新后续监听者和最终 `JUDGMENT_RESULT` 所见的牌面。它不替代技能自身的同名、颜色或手牌范围限制；标准/標司马懿〖鬼才〗是公开示例。

若条款是在受到伤害后取得“此伤害管道的牌对应实体牌”，可在 `DAMAGE_AFTER` 处理器中用只读 `self.damage_channel_cards(event)` 检查当前管道牌，并用 `await self.obtain_damage_channel_cards(event, message=...)` 请求取得全部尚在处理区或判定区的实体牌。受信动作只在当前活体 `damage.after` 事实与受伤害者匹配时有效，多材料转化会一次取齐全部材料，已被移走的牌不会被重复取得；共享用牌收尾随后只弃置仍在处理区的剩余材料。标准/標曹操〖奸雄〗与完整曹操定义是公开示例。

需要监听完整伤害事件时，可使用 `DAMAGE_SETTLEMENT_BEFORE`（`slot` 1–2）、`DAMAGE_SETTLEMENT_START`（1–3）、兼容编辑窗 `DAMAGE_BEFORE`、`DAMAGE_CAUSED`（1–2）、`DAMAGE_RECEIVED`（1–3）、`DAMAGE_CAUSED_AFTER`、`DAMAGE_AFTER`（受到伤害后）与 `DAMAGE_SETTLED`（伤害结算结束／连环触发时点）。前五类处理器收到 `DamageEditor`，可用 `event.proposal.stage`／`slot` 区分编号时点并修改或防止伤害；后三类收到只读 `Damage` 事实。编号时点只在存在活跃授予声明该时点时发布（旧轨迹不增加空事件）；同一编号时点先派发作者武将技能触发，再由规则档案执行对应装备效果（例如古锭刀在造成伤害时❶、麒麟弓/寒冰剑在❷、藤甲在受到伤害时❷、白银狮子在❸）。结算结束后的连环节点与伤害值上下界见[巴哈姆特规则核对](references/bahamut-rules.md)。

`ModifierSpec` 既可由静态 `@modifier` 在编译时冻结，也可在已提交技能中通过 `await self.apply_rule_effect(modifier, until=RuleEffectUntil(...))` 应用为有独立身份和撤销时机的临时规则效果。官方数值键不是通用 `set/add` 流：`distance` 支持 `ADD` 与 `SET`（“视为 X”覆盖加法），`attack_range` 支持 `ADD` 与 `UNLIMITED`，`hand_limit` 区分 `SET_BASE`（“为 X”）、`ADD` 与 `SET`（“视为 X”），`draw_count` 的 `SET 0` 覆盖加法；`strike_limit` 支持 `ADD`/`SET`/`UNLIMITED`，所有键均以 `PROHIBIT` 表示独立禁止。`PER_NAME_USE_LIMIT_KEY` 是单独的 owner-scoped 牌名限次键（`SET 1` 表示拥有者于自己具体出牌阶段每种逻辑牌名各最多正式 `USE` 一次）：`RuleQuery.per_name_use_limit` 返回组合后的额度，`RuleContext.card_use_limit_reached` 将其与实际 `CardUse` 历史比较，额度不因技能撤销/重新授予而重置，`PLAY` 不计入；`UseWaiver.USE_LIMIT` 的受信请求显式豁免仍会跳过该检查。静态规则作用于授予拥有者，临时效果作用于 `subject`；`RuleQuery` 在所有对应键上合并二者并保持只读，作者不应在技能内直接读写修正后的裸数值。

`RuleEffectUntil(PHASE_END.timing, subject=...)` 匹配该行动者实际进入的阶段的收束。正常阶段先派发结束窗口，再到期。行动者在阶段内提前离场时，先结清正在处理的窗口与嵌套事件，再终止本阶段效果，随后才进入回合结束前❶。此时不补发阶段结束触发。跳过的阶段没有开始，也不消耗这一期限。局面终止或诊断预算用尽时保留原始停止点，回放端不可添加清理事件。参见[生产路径边界测试](../tests/test_rule_effect_departure.py)。

需要让技能授予具有独立到期时机时，使用 `await target.grant_skill(skill_id, until=RuleEffectUntil(TURN_END.timing, subject=self.id))`：它创建一个真实 `SkillGrant` 实例（参与触发、视为牌、主动技与规则修正，并保留实例身份与来源标记清理），同时登记伴随的到期规则效果；匹配的语义里程碑只撤销该实例，不影响同名永久授予。`until.subject` 是里程碑事件主体（例如当前回合行动者）；不要把它与效果实际作用的 `target` 混为一谈。`AfterDamageRecovery(amount=None, one_shot=True, when=..., reason=...)` 是通用规则效果修饰器，可作为 `apply_rule_effect(..., until=...)` 的 `target` 效果独立于技能授予存在；在常规 `damage.after` 触发之后、`damage.settled` 之前，对匹配的实际伤害以等量（或固定值）回复，`one_shot=True` 时消费并撤销该效果；零伤害/防止伤害不触发也不消费，实际伤害发生时目标已死亡或满体力则消费而不回复。多份一次性回复同时匹配时，在第一份回复前一起消费，各自仍按这次伤害的数值结算。回复引发的新伤害不会再取得这些效果。非一次性效果若在先前回复中被撤销，后续不再执行。回复的来源技能由效果来源提取并记入 `healed` 事件。需要通过标准或其他扩展技能稳定 ID 检查依赖定义是否已装入当前内容集时，使用只读 `self.skill_available(skill_id)`；未提供定义时应隐藏依赖该定义的能力而不是伪造技能。

`@skill.recovery_rule(bonus=..., reason=...)` 接收只读 `RecoveryQuery`，按公开的使用者、受益者、牌名、势力和目的判断是否对一次回复量作加法修正；组合后的实际回复仍由统一恢复操作限制在当前体力上限内。

牌正式提交后、进入目标效果结算前，每个仍存活目标经过 `CARD_TARGET` 窗口；公开载荷含牌名、黑色标记、来源与具体 `CardUseId`。作者可用 `@skill.trigger(CARD_TARGET.where(...), limit=...)` 响应“成为目标后”，并在实时复验后通过 `self.select(select_cards(...))` 与 `self.discard_cards(...)` 选择并弃置自己手牌或装备区牌，再请求统一伤害等效果。多来源嵌套若使目标离开存活状态，后续机会与目标效果不再对其生效。若成为目标后形成的是一次性规则修正，可在已提交触发中用 `apply_rule_effect(..., correlation_use=..., until=RuleEffectUntil(CARD_USE_CLOSED_EVENT, card_use=...))` 绑定本次 `CardUseId`；效果独立于来源技能授予存续，并在该次用牌结算关闭时撤销，不泄漏到后续用牌（标准/標吕布〖无双③〗是公开示例）。

若条款要求在目标正式成为目标、尚未处理目标后效果时改写当前目标清单，可监听更早的 `CARD_TARGET_BECOMING` 窗口（载荷同样含 `target`、`card_use`、`target_entry` 等公开字段，且只在存在对应活跃触发时发布）。在处理器内用只读 `self.legal_retarget_candidates(card_use, within_attack_range=...)` 查看候选，再以受信 `await self.transfer_card_target(card_use, replacement, discard=..., within_attack_range=...)` 替换当前 becoming 条目；它一次完成可选弃牌与目标条目替换、按当前回合存活座序稳定重排当前目标清单，并发布 `card.target_transferred`。旧条目移除后新条目获得自己的 becoming 机会；提交时的 `CardUse.targets` 保留原目标历史，而后续效果使用更新后的清单，重复目标角色会保留为多个独立条目。该动作只在匹配的 becoming 窗口、当前条目和活动技能调用中有效，伪造、过期、重复、越权或已失效代价在移动前拒绝；不开放 `RuleContext` 或直接清单修改。标准/標大乔〖流离〗是公开示例。

需要实现死亡时、离场前或死亡后条款时，可监听 `DEATH_TIME`、`DEATH_BEFORE_LEAVE` 与 `DEATH_AFTER`（既有轨迹时序 `death` 即死亡后窗口）。前两个窗口在身份确认与即时终局检查之后、离场清理之前发出；只有当前死亡角色的自有授予可在该两个事件分发中与存活角色一起参与，嵌套事件、死亡后和之后普通事件均不继承。`DEATH_AFTER` 在离场弃牌/标记清理与非自杀凶手奖惩之后发出，死者不再获得机会；窗口内的合法效果仍需按键入行为与终局边界复验。需要处理濒死入口、进入后、仍濒死回应窗口或结算结束时，可监听 `DYING_ENTER`、`DYING_AFTER_ENTER`、`DYING_RESPONSE`、`DYING_SETTLED`（后三者在有活跃授予声明该时机时发布）；`DYING_RESPONSE` 载荷含 `target`、`health`、1 起算的 `window`、`anchor` 与首个回应席 `start`。在入口或回应窗口内把体力回复到正数会立即结束濒死，不再打开后续窗口或手牌求援；外层伤害要等濒死与死亡流程收束后才继续。原始规则依据见[巴哈姆特规则核对](references/bahamut-rules.md)的 `sn=118 N/J/L/O` 批次。

正式提交的逻辑牌在打开 `CardUse` 结算帧后、进入目标与效果结算前，发布一次类型化只读 `CARD_USE_OPENED`（`CardUseOpened`）；它记录实际使用者、牌名、`USE`/`PLAY` 操作、材料、目标、来源技能/实例及生成来源，覆盖普通、生成和嵌套无懈使用。作者据此筛选动作，例如〖集智〗只接受拥有者的 `USE` 与指定非延时锦囊牌名。距离类锦囊可使用 `RuleQuery.trick_distance_limit(player, name)` 读取当前拥有者的组合距离限制（`None` 表示本牌无距离限制）；对应 owner-scoped 数值键为 `TRICK_DISTANCE_LIMIT_KEY`，`SET 0` 表示取消限制，已在提案与提交复验共用，标准/標〖奇才〗是公开示例。

`@view_as` 保持同步只读提供者 `(self: BoundPlayer, use)`，运行时按实际授予自动附加来源技能和实例。普通出牌阶段的主动提案仍限于当前角色的出牌阶段；被其他牌或效果要求正式使用/打出时，消费方提供类型化 `ViewAsContext`，作者可从 `self.view_as_context` 只读取得其操作、目的、强制性与因果身份。没有上下文的一次性只读查询保留旧语义；提供者不能凭上下文直接提交牌，转换仍由共享 `CardRequest` / `UseCardRequest` / `CommitCard` 在实际提交点复验。

`BoundPlayer.card(card).kind` 暴露牌堆定义声明的印刷牌类别 `CardKind`（`BASIC`／`TRICK`／`EQUIPMENT`，未声明时为 `None`）；同一只读值也进入公开观察的 `VisibleCard.kind`，供策略按结构化类别判断，而不必按中文牌名硬编码。它表示实体牌的印刷类别，不替代逻辑牌名、花色或转换后的有效牌面。示例见 [曹操](../experiments/original_designs/cao_cao.py) 〖谋刺〗对定量材料与装备区装备牌的筛选。

若条款允许技能拥有者在本方需要某类响应牌时，令其他公开符合条件的角色选择是否提供该牌，可声明 `@skill.response_assist(names=..., operations=..., provider_operation=..., reason=...)` 并附同步纯谓词 `(self: BoundPlayer, helper: BoundPlayer, request: CardRequest) -> bool`。共享 `CardRequest` 路径按行动座序依次询问合格角色；helper 的实体牌或依法转化牌经受信提交进入处理区，材料与转化归因留在 helper，逻辑使用/打出归技能拥有者；`provider_operation` 可声明帮助者侧的操作（如帮助者“打出”【杀】，即使技能拥有者是在正式“使用”【杀】），省略时沿用请求操作。全部拒绝不伪造牌，拥有者仍可使用自己的剩余响应牌，响应协助请求本身也不会递归提供协助。响应同一时机按历史类别顺序先尝试响应协助技能，再尝试装备响应（如八卦阵），最后才到普通/转化牌；进入较低类别后不会重新开放较高类别，较高类别成功即短路后续，失败或拒绝则继续下一类别。`BoundPlayer.faction` 等公开元数据可用于纯筛选；作者不直接调用受信提交动作。标准/標曹操〖护驾〗与刘备〖激将〗是公开示例。

主动技 handler 也可复用同一协助声明：`committed = await self.request_assistance(CardRequest(...))` 只在当前技能授予已声明匹配的协助且请求属于技能拥有者时，按当前回合行动座序询问合格帮助者并返回受信提交的 `CommittedCard`（无人提供则返回 `None`）；随后用 `await self.complete_assisted_use(committed, targets=(target,), reason=...)` 经所选牌规则和统一提交边界完成拥有者自己的使用/打出。帮助者的材料与转化归因保留，拥有者的次数/次数限制与终局复验仍由所属牌规则执行；未获当前调用授权的请求、伪造牌或终局后请求在执行前拒绝。标准/標刘备〖激将〗是主动与响应共用的完整示例。

若条款要求技能令某名角色使用一张“无对应实体牌”的逻辑牌（例如由 A 对 B 使用无实体牌【决斗】），在已提交的技能 handler 中调用 `await self.request_generated_card_use(actor, card_name, targets=(...), reason=...)`。它经统一 `UseCardRequest`、解释器和已注册的牌规则验证并结算，记录真实使用者、目标与 `generated_by` 来源，不伪造实体提交、不消耗同名实体牌；只有已声明支持该类生成结算的牌规则才可接受，基础上下文不能自行伪造该权限。材料牌、颜色和目标的完整规则仍由相应牌条款负责。

若技能会改变“某角色能否成为某张逻辑牌的目标”，用 `@skill.target_rule(layer=..., priority=..., effect=TargetRuleOp.FORBID|PERMIT, reason=...)` 声明一个同步纯谓词 `(self: BoundPlayer, query: TargetQuery) -> bool`。`query` 只含公开角色快照（含公开手牌数）、逻辑牌名、操作、用途及可选 `card_use`/`card_effect`/技能来源；不得请求选择、随机或修改状态。同一 `SkillId` 的活跃授予、临时 `TargetRuleModifier` RuleEffect 与装备能力按 `(layer, priority, seat, instance, source)` 稳定排序，活跃禁止优先于许可。`BoundPlayer.can_target(card_name, target)` 可供作者做纯候选过滤，但所有生产牌用请求仍会在提交点重新运行同一查询并拒绝被禁止目标；完整距离、次数、材料与牌型规则继续由所选牌规则负责。

受信规则扩展可通过 `ExtensionPackage.from_generals(..., card_use_rules=..., card_recast_rules=...)` 注册可执行牌规则，由当前规则集解析出的 `RuleBook` 统一选择；牌名冲突或畸形规则在提交前拒绝。普通武将作者仍只使用公开领域 Effect API，不能从技能回调注入牌规则或取得规则上下文。`ExtensionPackage.from_generals` 也可导出规则内容。阅读以下真实示例：

- [曹操](../experiments/original_designs/cao_cao.py)：获得装备、单张装备牌转化、用牌实例绑定效果、临时技能授予与独立一次性伤害后回复（需同时加载提供标准〖奸雄〗的参考包）。
- [董卓](../experiments/original_designs/dong_zhuo.py)：觉醒、技能授予与撤销、体力上限与响应规则。
- [郭嘉](../experiments/original_designs/guo_jia.py)：双材料转化、永久技能授予与额外回合。

用户原始文本及当前实现范围见[设计快照](references/user-diy-designs.md)；部分实现不应当作完整设计。最小合成机制反例置于 [tests/fixtures/diy](../tests/fixtures/diy/)。

标记可以通过 `sgs.rules.authoring` 的 `mark` / `set_mark` / `add_mark` 在活动技能上下文内读写。`set_mark` 是绝对值覆盖并只保留当前授予为该值的来源；`add_mark` 以 `(发动角色, SkillId, 具体授予实例)` 记录独立增量，有效值为原值与所有增量之和。撤销一个授予只扣减该授予自己的贡献，其他同名授予与无来源的核心值保留；死亡清理同时清空死者持有的全部标记，并只移除其他角色身上由死者技能贡献的部分。多来源单元不伪造单一 `mark_sources` 来源，轨迹快照另记逐贡献身份与值。

设计背景见 [一名武将一个类](adr/0002-general-as-a-class.md)、[领域操作](adr/0003-domain-operations-and-typed-settlement.md)、[技能上下文](adr/0004-skill-context-invocation-and-authoring-direction.md)和[统一 Effect 解释器](adr/0007-unified-effect-interpreter-cutover.md)。

## 响应中插入其他效果

要声明响应限制，采用 `@skill.response_rule` 或有作用域的 `ResponseRuleModifier`。声明协助用 `@skill.response_assist`。生产入口在询问前检查受助者，提交时按各自的操作检查双方。协助别人打出和替别人使用可以有不同的操作类型。能力作者不需要访问同伴手牌或模拟支付。

[组合测试](../tests/test_response_interruption.py)把判定后新增的禁止、判定中非终局离场、即时终局、支付后被取走和护驾权限分别验证。设计带前置判定的响应时，先区分“已付出的事实”和“仍能执行的后续步骤”。示例中红色结果可成立，但受限者不能再生成闪。

## 使用时已经指定目标的请求

已知此次使用指向哪个角色时，像[激将](../generals/liu_bei.py)一样在 `CardRequest` 的 `USE` 请求传 `use_target=target.id`。先在消费该请求的规则里核对距离、正体力、时机等用牌限制。运行时用统一的目标规则检查询问和承诺资格。代付仍检查技能实例、提供者、费用及材料，不能用目标标识替代授权。

- `beneficiary` 是响应受益人，`use_target` 是接下来实际使用时指定的角色。协助者自己打出一张牌，可以为另一个角色对某个目标使用该牌。只有公开指定的座位进入 `CommitCardActionView.use_target`。该字段缺失时不要从受益人推断目标。
- 供牌后，同一承诺只能用于原指定目标。已检查的目标禁令不在付款后追溯应用。实际转移仍由后续授予和目标时机处理。分析时从 `card_committed.declared_target`、`card_use.opened` 和 `card.target_transferred` 追到最终 `card.target`，按用牌 ID 和目标条目区分嵌套与改靶。
- [生产反例](../tests/test_s0_declared_target_evidence.py)覆盖最后一张闪、杀或借刀导致的空城，流离转移，伪造、换靶和重复使用承诺。

## 嵌套结算后的授予检查

技能确认后的一次 `await` 可能触发其他规则。若下一步要保存属于本次授予的进度，先检查 `self.holds_current_grant`。同名技能被重新授予时，`self.has_skill(self.skill)` 仍为真，新实例有自己的进度。以[仁德](../generals/liu_bei.py)为例，交牌之后可以这样分开处理进度和已成立的收益。

```python
after = before + len(selected.cards)
if self.holds_current_grant:
    await self.set_counter("given", after)
if before < 2 <= after and self.alive and self.hp < self.max_hp:
    await self.recover(self, 1)
```

计数器属于当前持有者的实例，不能写给别人或覆盖已扣的框架限次。给其他角色的标记用 `set_mark` 或 `add_mark`，来源仍是本次授予。延后提交的写入会复查调用身份和来源实例。不要用授予检查包住所有后续结算。已经独立登记的效果由各自的期限控制。[生产反例](../tests/test_grant_write_lifetime.py)覆盖重获、跨调用和非法写入。

同一时机立即重授自己的技能可能反复获得机会。`OncePerTurn()` 只限制一份授予。请给设计明确的停止条件。在八人开发局用 `--max-effects` 限定诊断步数，[反复重授样例](../tests/test_production_effect_budget.py)按截断保存，不计胜负。直接驱动测试程序也需主动设置 `run_rule_program(..., max_steps=...)` 或使用有限探针。

## 主动技中的固定资源操作

若代价和后续收益都是声明时已知、作用于发动者本人的固定操作，可以使用 `Skill.active_sequence`。下例以合成技能演示，先摸一张，再失去两点体力，存活才能继续摸三张。动作顺序、菜单字段和执行由同一组步骤生成。

```python
from sgs.rules.authoring import General, OncePerPhase, Skill, draw, lose_health


class Torch(General):
    id = "example.torch"
    name = "执炬"
    faction = "test"
    max_health = 4
    risk = Skill("取火", id="example.torch.risk")
    light = risk.active_sequence(
        draw(1),
        lose_health(2),
        draw(3),
        key="light",
        when=lambda owner: owner.is_play_phase(),
        limit=OncePerPhase(),
    )
```

每项只接受正整数。入口 `key` 在版本内稳定，迁移原方法时保留方法名。每份授予分别计次，声明的次数在提交时扣除。每一步仍通过绑定角色的原有领域动作结算。失去体力后获救则继续，普通死亡不再执行下一步，即时终局中断父调用。没有自救牌也可以合法冒险。

`UseActiveActionView.steps` 按声明顺序给出每一步的 `kind` 和 `amount`，不提供抽到什么牌、他人可否救援或预测的结算结果。旧菜单和自定义异步方法没有该字段，读取后是空元组，表示无法从此处推导效果。不要把空元组解释为免费。涉及目标、材料、条件分支、依赖前一步结果或死亡后仍需执行的工作，请用原来的 `@skill.active` 和受控 async 方法。

见[授权与隐私测试](../tests/test_active_sequence.py)和[作者迁移对照](proposals/author-workflow.md#固定资源顺序的迁移)。

## 固定数量的视为材料

先辨认技能要用多少张实体牌。规定恰好一张或两张时，可以写 `@skill.view_as(material_count=1)` 或 `@view_as(ID, "显示名", material_count=2)`。字段必须是正整数。编译后的 `SkillDef.view_as_capability` 保留数量，提供者返回的材料数不符时，在生成候选时报告技能 ID、牌名、预期与实际数量。未迁移的 `@skill.view_as()` 保留原行为。

| 规则条件 | 读取入口 | 具体含义 |
| --- | --- | --- |
| 所有手牌、空手、费用 | `self.hand` | 只含实际手牌。不能因当前恰有两张就声明固定为二 |
| 固定数量的手牌材料 | `self.view_as_hand` | 实际手牌，加上本次使用或打出中可以代替手牌的材料 |
| 固定数量的自己的牌 | `self.view_as_cards` | 在上一行基础上包括装备。仍须遵守该技能规定的牌面和选择条件 |

后两个入口限当前提供者本人。运行时按本次请求和当前装备者给出候选，承诺时重新询问。装备转手、离场或失效都会改变结果。直接调用旧版 `virtual_cards(state, player, use)` 没有当前对局的授权，只能检查普通材料。规则作者无须识别仓廪，也不要将规则侧的私有集合传给策略。

下面的合成例子把一张方块装备和一张方块手牌材料合为火杀。若同一次提交支付容器与其中的牌，失去装备的后续步骤只弃余牌。完整定义和制约反例见[固定数量组合测试](../tests/test_fixed_view_as_materials.py)。

```python
@pair.view_as(material_count=2)
def convert(self: BoundPlayer, use: str) -> tuple[VirtualCard, ...]:
    return tuple(
        VirtualCard("火杀", (equipment, material), use)
        for equipment in self.equipment
        for material in self.view_as_hand
        if self.card(equipment).suit == self.card(material).suit == "diamond"
    )
```

装备本身提供的转化由受信提供者声明数量。策略只会收到依法可见的 `UseCardActionView` 或 `CommitCardActionView`。查看候选材料的 `zone` 与实体 ID 可以辨认使用、打出和从仓廪取用的实际路径。见[六项参考技能与请求者隐私](../tests/test_reference_stored_conversions.py)。

[原创技能的迁移记录](proposals/author-workflow.md#第一组迁移)保留旧候选的相对顺序。谋刺先枚举装备区再枚举 `self.view_as_hand`。胜论按花色分组后用 `itertools.combinations` 枚举二元组。转授后由接收者生成自己的材料，授予者没有代为读取的权限。

## 区分当前座位和回合内条件

- `actor.is_current_player()` 只看当前座位。判断“你的回合内”用 `actor.in_own_turn()`，判断“你的回合外”取反。在身份局中，回合开始后第 6 个时点起进入回合内，回合结束前第 7 个时点起离开。嵌套的技能询问和视为也要遵守这一时段。[华佗急救](../generals/hua_tuo.py)在两侧真实救援的[回归场景](../tests/test_s0_turn_scope_evidence.py)可直接用于验证作者规则。
- 策略观察把 `active_player` 和 `turn_scope_active` 分开。后者未知时，不要单靠座位猜测合法性，取运行时实际提供的候选。
- `await self.schedule_extra_turn(target)` 把目标的额外回合插到当前回合之后。同一回合先后授予甲、乙，接下来依次是乙、甲、原定下家。额外回合默认不提高轮数。`new_round=True` 是作者显式选择的实验变体。

## 武将翻面

在技能里读取 `target.turned_over`，用 `await target.turn_over()` 翻转一次。动作执行时重新检查角色仍在场，翻面后可触发 `GENERAL_TURNED_OVER`。若有嵌套翻转，事件的 `payload["turned_over"]` 记录当次结果，恢复执行后须重新读取角色的即时状态。朝向会保留到下一次翻面，赋予翻面能力的技能被移除不会撤销它。

策略从合法观察的 `PlayerView.turned_over` 读取公开朝向。该状态不会揭示手牌、身份或武将牌上暗置的牌。请勿用技能标记模拟翻面，`general/turned_over` 由规则管理。回合开始第 5 个时点检查背面状态，翻回后直接终止该回合，保留其他排队回合。此时不会触发 `TURN_END`，本回合持续效果仍清理。

[生产示例与边界测试](../tests/test_s0_turn_over_evidence.py)包括触发翻面、嵌套再次翻转和额外回合。观察器只依赖事件 ID、父 ID 和当次负载，嵌套调用可能先于外层结束。

## 武将牌上与牌旁

已有场景见[印吏生产测试](../tests/test_general_cards.py)。技能提交后，可将发动者当前的手牌放到绑定角色的武将牌上。指定 `beside=True` 改放在牌旁。调用对象指明持有者，放置来源从当前技能实例绑定。以下片段假定已经有一张合法选中的手牌 `card`，且本次发动已提交。

```python
await self.place_general_cards(card, label="印", face_down=True)
# 后续在另一个已提交技能内，读同一持有者的同名牌
seals = self.general_cards("印")
if seals:
    await self.take_general_cards(seals[0], label="印")
```

- `self.player(target).place_general_cards(card, label="约", beside=True)` 将发动者的手牌放在目标牌旁。默认正面。名称作为公开规则事实，不要把秘密内容拼进名称或提示。
- `take_general_cards` 令持有者收回手牌，`discard_general_cards` 移到弃牌堆。三种动作接受一张牌或非空元组，可先 `.available()`，执行时再核对。取回、弃置时传入技能要求的 `label` 和 `beside`。移出后名称与朝向立即消失。
- 同一持有者的技能可读取在指定位置的所有同名牌。丢失一个技能实例时仅清理由它放在自己武将牌上的牌。同名授予各自独立，牌旁保留。持有者离场时两处均清理。不得用标记模拟实体牌或用手牌数量推断置牌。
- 规则查询是受信入口，能读到扣牌，调用结束即关闭。策略只读 `PlayerView.on_general` 和 `beside_general` 中的 `GeneralCardView`。扣牌对持有者以外的观察者只有公开名称和朝向，`card` 为 `None`。判断是否可见请直接检查 `card`。分析师 trace 含所有实体 ID。

## 定义策略

策略扩展导出 `SGS_STRATEGY: StrategyPackage`：

- `recommended_policies`：按稳定武将 ID 提供可替换的推荐决策算法。
- `cognition`：供通用及推荐策略使用的认知贡献。技能级贡献绑定稳定 `SkillId`，可以随公开授予/失去生效或失效；武将级贡献使用 `CognitionContribution.for_general(...)` 绑定公开稳定武将 ID，表达跨技能联动。

所有采用认知的推荐策略和通用策略共享实验配置的完整公共认知环境；推荐算法不能在工厂中静默裁剪其他武将的认知。需要对照时，用 `StrategyBundle.without_cognition(...)` 显式消融贡献，而非改动规则或替换算法。

生产观察的 `PlayerView` 现在显式投影公开判定区（`judge`，同时保留实体牌面与受限延迟锦囊的逻辑 `logical_name`）、牌类别 `VisibleCard.kind`、连环状态 `chained` 和公开技能标记 `public_marks`（当前仅投影公共 `"skill"` 命名空间非零值）；私有手牌、非公开处理区牌、牌堆顺序、隐藏身份及其它内部标记不进入 `Observation`。同一公开局面下置换隐藏手牌内容、牌堆顺序或非主公隐藏身份，观察者看到的 `Observation` 应保持不变。

认知通过 `CognitionContext` 获得当前决策者合法观察和类型化查询，而不是规则运行时或隐藏状态。部分查询如下：

| 查询 | 示例用途 |
| --- | --- |
| `ActionValueQuery` | 主动技或自定义动作的估值 |
| `TargetResponseQuery` | 估计目标对提议用牌的响应风险，范围为 [0,1] |
| `PlayerAssessmentQuery` | 威胁或生存风险估计 |
| `BehaviorSignalQuery` | 基于公开事件提出带角色似然及来源的身份行为证据 |

通用策略可基于结构化动作与公开状态处理资源价值。例如 `PublicResourceModel` 会区分主动失去体力和减少体力上限的代价，而非为崩坏写特例。可配置权重、来源与认知贡献应体现于策略版本和实验 manifest。

源码示例：[曹操策略](../experiments/original_designs/cao_cao_strategy.py)、[董卓策略](../experiments/original_designs/dong_zhuo_strategy.py)、[郭嘉策略](../experiments/original_designs/guo_jia_strategy.py)。如何加载扩展、运行、消融与重放，见 [实验使用指南](experiments.md)。

### 让规则和策略包可以分别搬运

控制台命令不会自动让整个仓库成为 Python 导入路径。在独立策略模块中直接引用稳定的武将和技能 ID，将它们当作公开的接口。模块只依赖已安装的 SDK 和自身包内的相对导入。避免从作者仓库的另一个文件重新导入规则类，这会重新执行规则模块，并使一次成功的仓库内测试掩盖实际部署失败。不要把工作目录临时加入模块搜索路径。

[独立加载测试](../tests/test_strategy_portability.py)先分开解析各自的内容和策略包，检查绑定能在对应规则包中找到，再把三个策略文件单独复制到仓库外，运行八人开发局并重演。修改公开 ID 时同步检查技能认知、武将认知和推荐策略绑定。稳定 ID 一致仍须核对来源摘要和版本。

三个示例策略包更新为曹操 7、董卓 5、郭嘉 3。决策算法、认知贡献版本和规则均保持原值。以 `e29ce00` 为迁移前实现，沿用[代付示例](../experiments/results/replay_workflow/README.md)阵容和预算。通用信念策略使用开发种子 1227901–1227916，推荐策略使用其中前四个种子。共 20 个前后对照，36,207 条记录包含 2,922 次决定，初态、场景、记录、终态与结果逐对相同，新版全部用控制台入口重演一致。两组种子重叠，仅用于行为回归。旧策略包摘要仍按原版本验证。


### 主动技中的支付与收益

`PublicResourceModel` v5 的 `plan_active_resources` 只为行动者本人可见的固定步骤估值。它累加到首次付至零为止，之前计划摸的牌合计计一次摸牌分，扣除体力代价和低体力风险。默认值下，先失去一点再摸两张，在三点以上得 15 分，在两点得 −20 分，在一点得 −150 分。调换顺序时，已经安排在失去体力之前的摸牌仍计分。此处没有用手牌预言自救或判断他人一定会救，也不会删去低分的合法选项。

完整通用排序还要和其他动作比较，专属贡献也可能改变结果。用摘要里 `policy_telemetry.resource_scores` 的决定号及本次候选 `handle` 核对体力、预计摸牌、风险、各项分数和选择。没有步骤时沿用原估值，不宣称已理解收益。实际损益另从[轨迹复核](experiments.md#主动技的实际资源流)取得。按席关闭该开关可保留同一套规则和其他所有席位的策略，用于区分技能设计和风险偏好。

### 连续响应的进度

Trace v13 起，连续支付多张闪或决斗中同一方连续支付多张杀时，每项 `CommitCardActionView` 都有可选的 `response_progress`。读取 `required`、`completed` 和 `remaining` 即可知道本轮需要几张、已成功几张、连同当前机会还欠几张。对方开始响应或下一轮交换时重新计数。协助者看到的是受益人的进度，不表示需要由同一个人付完。

`other_routes` 提醒当前还声明了协助能力或防具提供过响应路径。只看公开声明，不能由此推断谁有手牌或能否连续成功。实体与视为选项可能重复使用同一材料，不能直接数选项。第一次支付后即使后续失败，牌也不会退回。部分支付仍是合法策略。字段缺失的旧记录不能推断一定只需一张。见[生产与隐私测试](../tests/test_response_progress.py)。

资源模型 v3 按当前候选的实体 ID 检查能否组成互不重叠的连续支付。只在本人替自己付、没有其他公开响应路径且能完成组合检查时介入。未知、免费、协助或不透明候选沿用原策略。存在组合时，只在能接续的首选中按原策略计分。没有组合时倾向弃权。已有专属 `ResponseLikelihoodQuery` 判断优先，可读 `response_progress` 识别支付一张就有收益的情形。组合检查不了后续摸牌、装备变动和动态技能等变化，不能保证后续一定合法或获益。规则仍逐次重新询问。以 `PublicResourceModel(plan_consecutive_responses=False)` 单独消融，详见[预定对照](../experiments/plans/consecutive_responses.md)。

### 合法的重复发动

结构化策略 v2 和认知策略 v9 会记住最近一次自己可结束出牌的菜单。在同一份观察、同一组结构化动作下，已经试过的主动技能暂不参加本次排序。技能、授予实例、入口和出牌者一起区分动作。后续选择代价或目标使用的临时句柄不同，不会把同一授权误当成新实例。公开事件、自己可见的手牌、其他角色手牌数、轮次或可选动作等发生变化后重新考虑。重复发动仍由规则提供，重放和其他策略可以选择。

例如[主公无人响应的两次菜单](../experiments/results/trace_cases/declared_targets/README.md#同种子复查)，摘要的 `policy_telemetry.skipped_retries` 保存本次 `decision_id`、当前 `handle` 和上次的 `attempted_at`，可按决定号核对两份完整规则菜单。评分对比只计参与本轮排序的选项。判断仅依赖动作与观察，没有估值贡献时标 `unchanged_play`，不增加认知覆盖。只有隐藏计数变化、改选另一个目标就能生效、或对方可能随机改主意时，这一保守启发式会错过机会。可替换策略，不要把该启发式加到规则前置条件。

### 给其他角色出牌

资源模型 v4 在 `BeliefStructuredPolicy` 收到可选的 `CommitCardActionView` 时，先区分自己防御和替另一角色打出防御牌。`operation=play`、`purpose=evade/slash_play`、`beneficiary` 指向另一角色才进入这个判断。第三人的手牌、实际身份和后续抽牌都不可见。多种杀同时可选时，认知查询的 `name` 可以为空，不根据菜单顺序或本地化文案猜测。

专属 `ResponseLikelihoodQuery` 有明确估计时仍按作者贡献判断。其余情况用身份信念中的同阵营概率减对立概率，绝对值超过现有救援阈值才据此接受或拒绝。内奸看到公开主公只剩一点体力且仍有第三人存活时有一次保主例外。该条件只是一条风险启发式，没考虑手牌边际价值、酒的额外伤害或后续救援。角色关系欠缺或不明确时回到原策略，检查 `fallback` 和 `response_gate`，不能把默认接受误标成了解技能。

`response_gate.mode=defensive_assistance` 的 `assistance` 字段记录受益人、关系值、阈值和依据。身份是全知分析端的分层标签。查[八人测试](../tests/test_defensive_assistance.py)可见如何交换其他人的隐藏身份和牌面并要求策略解释不变。用 `PublicResourceModel(plan_defensive_assistance=False)` 单独消融此判断，见[预先约定的对照](../experiments/plans/defensive_assistance.md)。

### 协助者也是攻击目标

资源模型 v6 在可选支付中读取 `ResponseLikelihoodQuery.use_target`。它表示已经公开的使用目标，与请求别人出牌的 `beneficiary` 分开。付款者为别人打出杀，且所有选项一致指向付款者本人，才会触发默认拒绝。相同请求涉及多种杀时 `name` 可以为空。缺少共同目标、强制支付、普通防御和其他人的目标不套用此偏好。

能够利用受击收益的原创技能可以在 `ResponseLikelihoodQuery` 中提供更具体的估值。作者贡献优先，策略解释会标明实际采用的来源。默认判断使用 `response_gate.mode=avoid_funding_self_attack`，`declared_use` 中分列使用者和目标。用 `PublicResourceModel(avoid_funding_self_attack=False)` 消融。拒绝不能阻止其他角色继续支付，见[实战证据](../experiments/results/declared_assistance/README.md)与[交换隐藏信息的生产测试](../tests/test_declared_assistance.py)。

## 边界与验证

规则定义合法性，策略仅决定合法选项的偏好。扩展在同一进程运行，不是不可信 Python 代码的安全沙箱。

新增机制应走统一生产解释器，并验证真实结算、非法选择、作用域、动态技能生命周期、隐藏信息边界及适用的轨迹重放。正式规则覆盖的要求见[规则符合性与准入](coverage-gate.md)。

### 数值修正与消耗

通过只读的 `owner.draw_count` 复验需要调整额定摸牌数的代价。请在提供机会之前完成检查。无限攻击范围或无次数限制使用 `ModifierOp.UNLIMITED`，查询实际能否打到目标用 `in_attack_range`。生产查询区分无限和有限值。对同一数值类别的多项覆盖，优先取较高的 `(layer, priority)`，最高层级的相同值可重复，不同值会报告 `ModifierConflict` 及来源。不要依赖分配 ID、模块顺序或座次来选值。不同类别如何合成由具体规则键决定，禁止优先，详见[条款核对](references/bahamut-rules.md#修正组合与零摸牌代价)。

对有距离限制的锦囊，`trick_distance_limit` 的无限类别表示取消距离限制。兼容旧包显式 `SET 0` 的写法，新包请用 `UNLIMITED`。有限上限经加减后变成零，仍要逐目标比较距离。单独的禁止选取依然生效。

如果只修改本次决斗的响应数量，用 `correlation_use` 关联这次用牌。若只改变杀的一个目标条目，在 `CARD_TARGET_SPECIFIED` 取已分配的 `card_effect`，用 `correlation_effect` 关联它。关联决定查询匹配，`until` 决定何时撤销。使用者或来源技能离场不自动撤销已施加的效果。见[无双](../generals/lv_bu.py)和[嵌套决斗](../tests/test_s0_wushuang_clause3_evidence.py)。

无条件改变响应要求的强制触发可以声明 `preview_modifier`。没有指定用牌的 `slash_evade_count` 或 `duel_slash_count` 查询可预览该要求。实际响应只采集本次已生效的贡献，触发 handler 仍要明确施加同一份修正。可选或限次触发不能提供这种预览。使用者在指定时机内获得、失去技能或有多个目标时，参见[指定目标回归](../tests/test_s0_specification_requirements.py)。技能产生无材料决斗时，只允许仍在结算的上层用牌已提交的材料留在处理区。

### 区分同一次用牌的多个目标

`CARD_TARGET_BECOMING` 允许转移目标。转移结束后，使用者的“指定目标后”用 `CARD_TARGET_SPECIFIED`，目标的“成为目标后”沿用 `CARD_TARGET`。例如[铁骑](../generals/ma_chao.py)按杀的目标条目独立判定。两条目可能指向同一人，记录 `card_use` 和角色不足以区分它们。对逐目标结算的杀，`card_effect` 在指定时已分配，影响单条目响应应绑定这个 ID。只有真正开始该条目结算后才能响应它。

### 牌面与作者事件

在共享用牌路径，`CARD_USE_DECLARED` 读取声明，`CARD_USE_OPENED` 读取经过声明后处理的有效牌面。例如武圣转化的普通杀可经朱雀羽扇成为火杀，支付材料、来源技能和使用历史仍按原声明保存。用牌与体力变化的类型化模式现在会将 `CardUseOpened` 和 `HealthChange` 真正传给执行函数。若旧扩展依赖意外传入的原始 `event.payload`，改读相应字段。字符串时机保持原有低层入口。可编辑伤害窗口仍向条件提供只读快照，向执行函数提供受控编辑器。见[生产路径示例](../tests/test_s0_specification_timing.py)。

### 观察扣减体力的前后

`deduction_window(DeductionTiming.AFTER)` 在实际扣减和 `HEALTH_CHANGED` 触发结束后、检查是否濒死之前。改为 `SETTLED` 可以看到救援或普通死亡之后的结果。即时终局会截断余下时机。两个时点的 `DeductionWindow.before`、`after`、`reduced` 均指本次直接扣减，`health` 和 `alive` 是进入该时点的情况。若需要结算至今的最新值，按绑定角色查询。

```python
from sgs.rules.authoring import (
    BoundPlayer,
    DeductionTiming,
    DeductionWindow,
    Skill,
    deduction_window,
)

# 在 General 类中声明以下技能与处理函数。
watch = Skill("观澜", id="sample.watch")


@watch.trigger(
    deduction_window(DeductionTiming.SETTLED).where(
        lambda owner, step: step.target == owner.id and step.cause == "loss" and step.alive
    )
)
async def observe(self: BoundPlayer, step: DeductionWindow) -> None:
    if step.after == 0 and step.health > 0:
        await self.commit_skill()
        await self.draw(1)
```

`BEFORE`、`APPLYING` 两个时点还没有直接扣减结果，相应字段为空。只有直接失去体力有外层 `LOSS_BEFORE`、`LOSS_AFTER`、`LOSS_SETTLED`。普通伤害的 `cause` 为 `damage`，与 `loss` 共用扣减路径。上限调整引发的截断不产生这两类扣减。时点按存活者已授予的声明发布，无监听者时的轨迹仍有实际体力差分。可见声明和完整例子见[生产测试](../tests/test_s0_health_deduction_evidence.py)。

### 回复和体力变化的直接来源

读回放时，先用 `invocation_id` 和父事件定位仍在结算的技能，再用事件的 `source_skill` 确认直接来源。刚烈引发濒死时，救援者的实体桃没有来源技能，转化桃可归到急救。两者均可沿 `health.changed` 和 `healed` 载荷中的 `source_use`、`source_effect` 回到逻辑牌与具体目标。装备离场回复带 `source_equipment`，独立的伤害后回复带 `source_rule_effect`，即使原授予已撤销也能找到应用和消耗记录。

`health.changed` 的行为者是体力变化者，`healed` 的行为者是已知的回复提供者。独立效果的原始授予人可以已离场，保留来源只用于归因。回复的前后值只描述这一次实际变动，随后由体力变化触发的独立扣血有自己的事件。两种事件不可相加计算总收益。早期记录可能缺少这些关联，或把外层技能写成回复来源，应按实现摘要区分，不能按当前版本回填。

参见[嵌套救援与体力反应测试](../tests/test_health_attribution.py)、[原创曹操献刀](../tests/test_cao_cao_xian_dao.py)与[装备离场](../tests/test_rule_equipment_loss_moves.py)。
