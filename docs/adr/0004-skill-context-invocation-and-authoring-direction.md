# ADR-0004：技能绑定上下文、发动归因与浅嵌入作者 DSL 方向

- 状态：方向接受；底层技能上下文、归因 Trace、惰性 Action / 公共行动语义、受限回复、全部六名内置武将的新绑定作者接口已实现。2026-12-17 的纵切片依次完成旧接口迁移（§10）、类型化伤害触发资格（§11）、已进入触发的显式提交/拒绝（§12）、触发 `OncePerTurn`（§13）、回合标记自动过期（§14）、`Skill` 对象统一能力快照（§15）、`SelectionSpec` 通用值/己方牌选择首段（§16）及规则侧元组关系约束（§17）。后续可组合 DSL 的建议边界与分阶段验收单列于[可语义组合 DSL 提案](../proposals/semantic-composability-dsl.md)；除本文明确记录的首段外，其依赖选择、公开结构化关系解释、Cost、Conversion v2、类型化 RuleQuery/Constraint、History/Account、Actions 组合与完整 Editor/Outcome 等仍是提案。较新真实武将的非官方探针及候选见[扩展性夹具清单](../proposals/newer-general-fixtures.md)。
- 日期：2026-12-17
- 关联：[ADR-0003](0003-domain-operations-and-typed-settlement.md)、[统一设计草案](../proposals/authoring-dsl-draft.md)、[架构说明](../architecture.md)

## 背景

两轮评审在肯定类武将和领域层方向后指出：领域门面仍可能膨胀成第二个运行时；伤害提案可变且生命周期不受约束；回调仍传 `player`/`instance`，技能手填 `source_skill` 和 `skill_used`；Trace 只有事件父链，无法区分触发机会、实际进入、嵌套调用及实际提交；策略理解行动也缺少共享描述。随后用户给出融合两版的浅嵌入 DSL 草案，明确希望先保存设计避免遗忘。

## 决定

### 1. 先修正局部副作用边界

- `DamageProposal` 是不可变值；唯一写权限是 `DamageEditor.set_amount/prevent`。before 监听结束进入核心结算即关闭编辑；事件分发 `finally` 兜底关闭，即使监听抛异常。保留的编辑器窗口结束后写入报 `RuleViolation`。
- after 视图是独立不可变 `Damage`。`DamageOutcome` 分开直接应用值 `hp_before/hp_after_application` 与后续濒死或 after 触发全部结束后的 `hp_after_resolution/alive_after_resolution`。后置回复不能归到原伤害的直接扣血上，更不等于收益。
- 这一层仍以引擎事件载荷为内部传输，不能冒充已经实现泛型事件/无字典传输。

### 2. `SkillContext` 绑定归因但不持有对局状态

编译后的 `@trigger` 方法改为 `(self, ctx: SkillContext, event: Damage)`；主动执行改为 `(self, ctx: SkillContext, offer)`。`SkillContext` 是 `RuleContext` 的受限派生，额外带只读 `owner/skill/instance/invocation`，仍操作同一 `GameRuntime`。`choose/discard_hand_cards/draw_with_recycle/judge/damage` 默认自动传播绑定技能；`record_use` 自动填拥有者、授予实例和技能。调用方不能在窗口内或发动结束后拿保留上下文继续决策、修改计数或发布技能事实，抛 `InvocationClosedError`；元数据仍可供审计。这是协作协议，不是不可信 Python 沙箱。

真实四将已迁移：刚烈不再手填来源技能，制衡不再传 `player/instance` 或手写使用事件。`ViewContext` 仍只读；主动 offers 仍只读检查且尚不共享 invocation。当前仍传 `PlayerId`，没有角色代理或绑定 `self`。

### 3. Invocation 是可恢复的显式运行时作用域

运行时分配稳定 `InvocationId`；触发时机的机会与其 started 共用同一 ID，进入处理器写 `started`，正常返回写 `completed`，异常写 `failed` 并保持失败 scope 关闭。主动执行直接 `started`（不伪造触发机会）。嵌套父 ID 固定为进入时的外层 scope，结束时恢复外层。状态操作、决策、随机、事件记录携带当前发动 ID；技能内部派发的嵌套事件归当前技能。若处理器抛错，事件仍以原预留序号写入 `EventRecord.status="failed"`，原异常继续传播；正常事件为 `completed`，完整与部分失败轨迹都保持连续序号。

**边界：** `started/completed` 只表示处理器进入/返回，不代表玩家已确认发动、消耗次数、产生有效效果或对拥有者有利。`opportunity` 仅表示进入处理器的资格机会；该历史切片的触发器没有 EventPattern 资格筛选（伤害窗口模式见 §11）、显式提交点或收益标签。分析必须用决策、领域结果及后续状态判断，不能把 completed 当发动/收益。

### 4. 作者体验采用浅嵌入 DSL 的长期方向

完整建议保存在 [统一设计草案](../proposals/authoring-dsl-draft.md)：原生 Python 控制流；`PlayerRef` 与受限 self；统一 Skill/Capability；EventPattern 资格；惰性可描述 Action 与 Effect 分工；领域 Selector；显式 confirm/choose/choose_one/choose_dependent；机会/提交/结果 lifecycle；隐式 Invocation；类型化 RuleQuery；文字所有权；Level 1–3 可穿透接口及分阶段以真实武将验证。该层次位于现有 SDK/domain 之上，不另造执行系统。

草案是**待验证方向**，不是冻结语法或已完成验收。Action 执行协议、提交点与主动技原子语义未定，必须结合 S0.5 正式时序与真实规则；不凭本 ADR 声称已实现。

### 5. Trace schema v4、结构化状态补丁与行动语义

在已提交的 schema v2 上加入 `InvocationRecord` 及归因字段升为 v3，随后在选项视图加入 `ActionView` 并升为 v4；旧版和畸形记录显式拒绝，不猜兼容。状态记录仍是保真元组路径的 `SetValue/InsertValue/DeleteValue`；普通 `None` 与删除分开，列表增长/缩短无需拆字符串路径。Trace 序列号为全局逻辑顺序：触发机会位于 start 前，started/completed 位于处理器实际期间；状态、决策、随机和事件可在记录类型中交叉读取。

### 6. 惰性 Action 与显式 choose_one 首段已实现

新增 `sgs.rules.authoring` 公开入口，仅导出当前真实可用项。`DealDamage`、`DiscardHandCards`、`DrawCards`（由 `draw_with_recycle` 返回）与 `Judge` 是冻结 dataclass Action：构造、值比较/哈希、显式 `available(ctx)` 不写状态；`describe` 输出策略安全的结构化参数，纯 `execute(ctx)` 重新校验并委托领域结算。`bind(ctx)` 返回独立 `BoundAction(action, context)`，不再是同一个 dataclass 的可选字段。纯 Action 可独立绑定多局；BoundAction 没有 `bind`，绑定的上下文与 Invocation 结束即拒绝可用性查询、描述归因操作或执行。自动来源技能由绑定上下文解析，不会在纯 Action 中固化后借换绑另用。`OptionView.action: ActionView | None` 使策略看到行动种类与公开参数，不暴露内部值或隐藏牌，随决策进入 v4 Trace。

`option` + `choose_one` 自动排除当前不可用的行动，再使用现有不透明 Choice 询问，取得内部 Action 后在执行前重新检查。显式 `auto_single=True` 允许调用方在仅一个行动可用时直接重新校验并执行，不产生多余决策；默认仍询问。刚烈第二段选项已通过 SkillContext 迁移：ActionView 自动带来源技能，弃牌/伤害可用性由 Action 判断，仅伤害可用时不询问，两选项时标签和决策结构保持兼容。可用不代表效果发生：测试覆盖合法伤害在 before 窗口被防止。当时有伤害、单手牌弃置、摸牌回收与判定四类 Action（现另有受限回复 `RecoverHealth` 及已选牌弃置）；其他摸牌路径仍可直接使用引擎或夹具兼容入口。随后补充普通是非原语 `confirm`：显式可读标签编译为 Options，SkillContext 自动归因，不附带发动提交。普通 `confirm` 仍不附带提交。尚未实现任意 coroutine factory、`choose_dependent`、通用 `when`、`invoke/commit_skill`、atomically committing active choice、完整 Selector/EventPattern 或把现有四名武将全部迁到新决策原语。

### 7. 作者纵切片首段：BoundAction、PlayerRef 与 BoundPlayer

按 2026-12-17 审阅调整优先级：不再先扩底层 Action 种类，而是先让真实武将作者少写内部机制。纯 `Action` 与 `BoundAction` 已分离，后者的上下文参与生命周期但不提供重绑入口；仅同一执行上下文可提交其已绑定选项，换绑或使用另一上下文的选项均被拒绝。关闭 Invocation 后，即使从保留的纯描述重新绑定到旧上下文，也无法绕过 `_ensure_open`。

新增冻结的 `PlayerRef`（稳定座位/角色身份）和 `BoundPlayer`（角色身份 + 当前 `SkillContext` 权限）。`SkillContext.player(id)` 或已有 `BoundPlayer.player(id)` 只在该次发动内取得代理；可读 `id/name/hp/max_hp/alive/hand`（规则作者的可信读视图，不是策略投影），可组合 `damage/draw/discard_hand/draw/judge/confirm/choose_one`。关闭后读与行动都抛 `InvocationClosedError`。General 的类元数据仍然只是内容定义，不因角色身份而使用继承代理；真正执行时新签名作者方法的 self 是运行时 `BoundPlayer`，即使技能被非原武将角色获得也读取实际角色。旧方法仍可接收显式 `SkillContext`，迁移期兼容，不声称所有入口都已收口。

刚烈整段方法已改为 `(self: BoundPlayer, event: Damage)`，作者不再接收或转发 `SkillContext`。是否发动使用显式 `self.confirm(..., accept_label="发动【刚烈】", decline_label="不发动", key="activate")`，判定通过惰性的 `self.judge()`，第二段用 `source.choose_one(... source.discard_hand(...) self.damage(...))`。`discard_hand` 分开玩家 `prompt`、可选记录 `message`、局部 `key` 与可选嵌套提示；默认局部 key 组成 `standard.ganglie/discard`，`choose_one` 默认 `standard.ganglie/choose_one`，确认 key 组成 `standard.ganglie/activate`，内部来源技能仍自动归因。普通 confirm 的两个可读选项替代了旧 Optional 单选项，不改变接受/拒绝两种语义，也不构成发动提交。未实现 `invoke/commit_skill`、统一提交后次数扣除、任意观察者 ActionView 投影、Selector 或 EventPattern；制衡的主动执行现已用 `(self: BoundPlayer, offer)`：通过代理读取出牌阶段/次数/手牌、设置 grant 计数、调用 `discard_hand/draw/record_use`，显示文字与局部 key 仍分开；这不等同于用户提出的主动技重构，因为可选参数仍在发动之后询问，offer 枚举仍使用过渡 `RuleContext`，次数仍在询问前计入。关羽、张飞尚未迁到绑定 self。该切片只改善作者 API 与权限，不增加任何正式规则覆盖。

### 8. 主动技提交前参数与 Trace v5（2026-12-17）

`active_execute(..., parameters=SelectOwnCards(...), limit=OncePerTurn())` 是首个提交前参数纵切片。`SelectOwnCards` 声明玩家提示、非空 `CardZone` 子集（手牌/装备区）、最小/最大张数、可选显式取消 `optional`、独立的局部决策 key 与选项提示；`SelectedCards` 保存实际接受的实体牌及其选择时所在区。参数不符或声明字段非法在构造/编译时拒绝，不在执行中悄悄钳制最小值。此契约是夹具执行模型，不宣称所有历史主动技交互时序已冻结。

执行顺序由框架保证：先确认 offer 声明的次数未耗尽；在**尚无 Invocation** 时向当前角色询问一次，决策仍可用既有不透明句柄与 `ActionView` 安全边界，不接受不在当前可用牌中的值。必选非法选择由引擎按原规则拒绝且不提交、不扣次；可选选择显式 `none` 写 `declined`，不进入处理器。成功选择后按序写次数状态、`committed`、`started`，同一 InvocationId 执行绑定 `self` 的方法 `(self: BoundPlayer, selected: SelectedCards)`，返回/异常分别写 `completed`/`failed`。已提交后失败不回滚次数；`completed` 仍只说明处理器返回，不表示效果有利。`OncePerTurn` 在本纵切片只指夹具回合循环会重置的 `used_this_turn` 计数，框架也据它自动过滤过期 offer；不是通用次数规则引擎。

`DiscardSelectedCards` / `BoundPlayer.discard_selected(selected, message=...)` 是提交后支付成本的窄领域 Action：只接受 `SelectedCards`，再次核对每张牌仍属于该角色手牌或装备区，原子移入弃牌堆，不二次询问；公开 `ActionView` 不含实体牌 ID。制衡已迁到此路径：`SelectOwnCards(zones={HAND, EQUIPMENT}, minimum=1, key="discard")` 在提交前选定手牌及装备区牌；提交并扣次数后，handler 不再读取阶段/次数或自设计数，仅调用 `discard_selected`、`draw(len(selected.cards))`、`record_use`。其可用性 offer 仍是只读 `RuleContext` 方法，所以不声称全部主动入口已声明化；黄盖仍用旧 `(self, offer)` 路径，没有 `committed` 记录。普通 `confirm` 仍只是是非询问；`invoke/commit_skill`、其他时机/次数类型、完整结构化 ActionView 观察者投影、Selector、EventPattern 与 RuleQuery 未实现。

Trace 升为 schema v5：`InvocationStatus` 增 `committed`、`declined`，旧版本和未知状态显式拒绝，不推断兼容。`GameRuntime` 新增显式提交/拒绝记录原语；旧触发和旧主动路径行为不变。`tests/test_active_commit.py` 覆盖手牌+装备区实际弃置及 Trace 次序、声明次数/自动过滤 offer、非法参数不扣次不提交、可选选空拒绝且可再次尝试、提交后失败保留提交与次数；既有整局重放与结构化往返测试在 v5 下校验。

### 9. 受限回复领域操作与作者 Action（2026-12-17）

为后续正式回复效果补可组合的运行时原语，新增 `sgs.rules.domain.recovery.RecoveryOutcome` 与 `recover_health(ctx, target, amount, reason=..., actor=..., source_skill=...)`。它只处理存活目标、正整数请求与未满体力，实际回复量为 `min(amount, max_health - health)`，通过引擎原子 `change_health` 写入，并派发 `healed` 事件；事件载荷记录 target/before/after/requested/recovered。非法目标、死亡或满体力、非正/布尔/非整数量以 `RuleViolation` 拒绝且不写状态。这是通用运行时能力，不自行决定濒死窗口、卡牌合法性、属性/技能加成或正式历史版本时序。

`RecoverHealth` 是不可变惰性 `Action[RecoveryOutcome]`，可显式 `available/describe/execute(ctx)`，公开 `ActionView(kind="recover_health", target, amount, source_skill)` 不含隐藏信息。`RuleContext.recover_health` / `SkillContext.recover_health` 及 `BoundPlayer.recover(target, amount, message=...)` 返回绑定 Action；归属由绑定 SkillContext 自动解析，动作纯值本身不固化来源。关闭 Invocation 后工厂与已绑定执行均拒绝。夹具 `use_mend` 的正常回复分支已改走 `recover_health`，仅在 `before < max_health` 时调用；满体力直接 use_mend 的退化 no-op 保留旧事件，不冒充通用 Action 合法。普通 `confirm`、濒死救援顺序、桃的完整目标与使用流程仍未因此冻结；这也不是正式卡牌覆盖。

### 10. 六将统一到新作者接口并移除旧接口（2026-12-17）

本届以用户“把旧的武将技能都迁移到新的写法，移除旧接口”为验收范围，是一次破坏性迁移。§2/§3/§6–§8 中“仍传 `PlayerId`”“旧方法兼容”“黄盖仍用旧入口、没有 `committed`”“旧主动 offers 仍用过渡 `RuleContext`”“关羽、张飞尚未迁移”等句子只描述各自历史切片，均由本节现状取代。

- **公开边界：**`sgs.rules.authoring` 与 `sgs.rules.sdk` 不再导出 `active_offers`、`active_execute`、`ActiveOffer`、`ViewContext`；`authoring` 也不再导出 `RuleContext`/`SkillContext`。低层上下文与本轮重命名的内部主动请求记录 `ActiveRequest`（`RuleBook.active_requests`）仅留给运行时/夹具/低层测试，不是作者 API。`sgs/rules/domain/view.py` 及 `ViewContext` 删除，新增 `domain.ReadOnlySkillContext`：它只包装现有 `GameState` 的 grant 读查询，不继承 `RuleContext`，grant 失效后读取拒绝，也没有决策或行动方法。
- **`BoundPlayer` 权限分层：**真实触发 handler 与已提交主动 handler 的 `self` 仍绑定 `SkillContext`，可读实际拥有者并组合行动，关闭 Invocation 后全部失效。`BoundPlayer` 也接受只读 `ReadOnlySkillContext`：可读实际拥有者的 `name/instance/skill/hp/max_hp/alive/hand/equipment/counter/card/player`，但行动方法经 `_action_context()` 明确拒绝，抛 `InvocationClosedError("a read-only skill binding cannot decide or change game state")`。只读代理不会借 `confirm/draw/...` 或 `RuleContext.skill()` 获得真实权限。
- **四类声明：**`@trigger` 只接受 async `(self: BoundPlayer, event)` 两个参数；运行时创建本次 Invocation 的 `SkillContext` 与 `BoundPlayer`，不接收显式 ctx handler。`@view_as` 只接受同步 `(self: BoundPlayer, use)` 两个参数，返回 `VirtualCard(name=..., materials=..., use=...)`，运行时用只读绑定读取实体牌并统一覆写 `source_skill/source_instance`，不信任作者填写的归因。`@modifier` 只接受同步零参数声明，编译时调用一次并冻结结果，无 `owner=cls()` 或绑定方法外壳。`@active` 定义一个 async handler：未声明 `parameters` 时只接受 `(self: BoundPlayer)`，声明后只接受 `(self: BoundPlayer, selected: SelectedCards)`；注解、同步/异步、参数个数与重复主动能力在编译时拒绝。
- **统一主动声明：**`@active(skill, name, *, offer, when, parameters=None, limit=None)` 是唯一主动作者入口。`offer` 为非空可读标签，`when` 是接收只读 `BoundPlayer` 的同步可调用谓词；框架可用性还检查存活拥有者、有效 grant、`OncePerTurn` 未耗尽以及可选手牌/装备区牌数量。进入 handler 前始终显式提交；声明参数时先在无 Invocation 权限下以 `SelectOwnCards` 询问并验证，接受后写计次状态→`committed`→`started`；可选参数显式选空只写 `declined`，不执行 handler 也不计次。无参数主动技被选中即声明发动，写 `committed`→`started`。提交后失败保留提交和次数；`started/completed` 仍不证明收益。
- **内置六将：**关羽「武圣」改用只读 `BoundPlayer` 遍历手牌并通过 `self.card` 读实体牌，返回带 materials/use 的 `VirtualCard` 提案，职责仍是出牌阶段红色非杀手牌视为杀使用、响应时打出，不含装备区。张飞「咆哮」、周瑜「英姿」为无参静态修正。孙权「制衡」为带 `SelectOwnCards`、`OncePerTurn`、只读 `when` 的 `@active`，保留提交前手牌/装备区选择、`discard_selected`、摸等量、记录使用。夏侯惇「刚烈」已是绑定触发，保留显式普通 confirm/判定/择优的夹具语义。黄盖「苦肉」改为无参 `@active`，先提交再失去1点体力、若存活摸两张；其获得显式 `committed`/框架可用性检查是实际行为变化，仍是非官方夹具。低层 `RuleContext` 工厂的恢复归因修正为保留纯 Action 的 `source_skill=None`，直至绑定或执行时解析有效来源。
- **回归与边界：**`tests/test_general_classes.py` 增加公开门面与已删模块的移除守卫；`tests/test_active_commit.py` 覆盖统一主动声明、只读谓词、提交与失败、黄盖显式提交；`tests/test_domain.py` 覆盖只读绑定能读但行动与决策被拒。恢复操作现状见 §9。迁移不增加正式规则覆盖，不实现通用 `invoke/commit_skill`、通用 Selector/EventPattern/RuleQuery、动态技能或正式濒死时序，亦不表示 MVP 完成。

### 11. 类型化触发模式在机会前筛选（2026-12-17）

为让“每当你受到伤害后”等角色关系影响资格与机会统计，而不只是进入处理器后 `return`，新增 `sgs.rules.domain.patterns.EventPattern[T]`，并通过 `sgs.rules.authoring` 公开。当前目录仅 `DAMAGE_BEFORE: EventPattern[DamageProposal]` 与 `DAMAGE_AFTER: EventPattern[Damage]`；它们不是完整事件分类。`pattern.where(predicate)` 同步接收实际技能拥有者的只读 `BoundPlayer` 与类型化事件，返回新 `EventPattern`，多次 `.where` 收窄以 AND 组合并短路，基础目录值不被修改。伤害之外 timing 仍使用原始字符串/枚举，所有发生均匹配；没有通用自定义 decoder 或稳定可序列化谓词。

- **引擎位置：**`@trigger` 第三参接受 timing 或 `EventPattern`，编译为 `TriggerSpec.pattern`。`RuleBook.collect` 在打开窗口、写 `opportunity` 之前逐实际 grant 调 `pattern.matches(state, owner=实际拥有者, skill=实际技能, instance=实际实例, event)`。返回真才进入排序与机会分配；假不产生机会、`started`、处理器调用或决策。谓词是可信的同步规则代码，由运行时在窗口打开时调用，不是声明式索引查询。资格以窗口打开时状态与事件为准；同窗口更早处理器之后的状态变化不重新筛选，处理函数仍可防守自己的不变量。
- **读权限与事件不可变：**`matches` 用当前 grant 构造 `ReadOnlySkillContext` 和 `BoundPlayer`，谓词只能读取当前实际角色状态，不能 `draw/confirm/record_use` 或写计数；grant 已撤销时不匹配，保留的只读代理随后也拒绝读取。`DAMAGE_AFTER` 的 decoder 是 `Damage.from_event`；`DAMAGE_BEFORE` 只给初始 `DamageProposal.from_payload` 快照，不给可写 `DamageEditor`，所以资格不会改数值/防止。处理函数仍由现有 `typed_window` 拿到开放的 `DamageEditor`（before）或 `Damage`（after）。谓词抛错不被吞成 `False`：`GameRuntime.dispatch` 保序写 `failed` 事件并重抛原异常；此前已落盘伤害不因 after 资格失败回滚，也不写虚假机会。
- **真实武将：**刚烈声明 `DAMAGE_AFTER.where(lambda self,event: self.alive and event.target == self.id and event.source is not None and event.amount > 0)`。资格排除别的角色受伤、无来源/零伤害、已死亡拥有者；保留原 handler 的存活复查以应对同窗口先行动者击杀。此前刚烈的嵌套伤害会把拥有者自己产生的伤害也记成一次虚假 opportunity/started/completed 再由 handler 返回，现在只保留实际目标的那一次调用；普通 `confirm` 仍不代表提交，也不新增 `committed`。这只修正夹具资格与 Trace 事实，不冻结正式时机或收益。
- **验证与剩余：**`tests/test_trigger_patterns.py` 覆盖三个 narrowing 条件均不写机会、成功时 typed after 事实与生命周期、before 只读 proposal 对比 handler editor、谓词异常走失败派发、只读/撤销 grant 与参数校验；`tests/test_skill_context.py` 与 `tests/test_skills.py` 更新真实整局/刚烈机会断言。仅伤害窗口；其他 EventPattern 目录、泛化自定义模式、通用触发 `invoke/commit_skill`、次数规则、Selector、RuleQuery 与正式事件合同仍未实现。

### 12. 已进入触发 handler 的显式提交与拒绝（2026-12-17）

§11 让机会只给合格触发，但刚烈仍在 handler 内以普通 `self.confirm` 询问，接受后直接继续效果，Trace 的 `opportunity→started→completed` 无法说明是否真的发动。§7/§10/§11 中“没有通用 invoke/commit_skill、普通 confirm 不提交”的描述是此前现状，由本节取代；普通 `confirm` 本身仍不提交。

- **引擎原语：**`GameRuntime.record_invocation_decision(invocation_id, *, skill, owner, instance, status)` 只为已经 `started` 且仍在调用栈中的自身 Invocation 追加 `committed` 或 `declined`。运行时为每个 Invocation 保存原 parent/event 元数据及最终决定。验证绑定身份与调用栈项一致、当前 grant 仍安装且该 id 尚未记录决定；重复决定、不匹配、已撤销 grant、未知状态被拒绝。引擎直接抛 `ValueError`，domain `SkillContext` 包装成 `RuleViolation`。主动技预提交路径在 `committed_invocation` 中先登记决定，主动 handler 若再调 `commit_skill()` 被拒绝，不会重复提交。
- **作者 API：**`SkillContext.commit_skill()`/`decline_skill()` 是低层同步绑定原语；`BoundPlayer.commit_skill()` 仅对真实 Invocation 暴露显式正提交。`await BoundPlayer.invoke(prompt, *, accept_label="是", decline_label="否", key=None) -> bool` 先确认当前决定仍可记录，再走带自动归因的普通是非选择，并据答案在**同一 Invocation**上写 `committed` 或 `declined`。已 decided/已提交主动技在询问前就拒绝，不产生额外决策。普通 `confirm` 仍只有是非选择，不写决定；`invoke` 返回 `False` 不会自动中止 handler，作者仍须像普通确认一样及早返回，运行时不能阻止错误作者在拒绝后继续写效果。`invoke` 不需要新 Trace schema，继续 v5 的既有状态字面量。
- **次序与失败：**触发接受为 `opportunity → started → (带 invocation_id 的激活决策) → committed → 后续行动 → completed`；拒绝则 `... → declined → completed`，没有后续技能效果。`completed` 仍只表示已进入的 handler 返回，所以拒绝后返回也保留事实上的 `completed`；分析不能把它当发动或收益。普通是非询问和未显式决定的触发不写 `committed`/`declined`。提交后抛错保留决定并写 `failed`，不退款、不回滚已落盘效果；重复提交自身抛 `RuleViolation`，若未捕获则同一失败路径。提交不自动收取 `OncePerTurn` 或任何次数，正式触发次数仍有待实现；`invoke` 默认局部 reason 为 `{skill}/invoke`，显式 `key="activate"` 为 `{skill}/activate`，不引入第二套归因。
- **真实武将：**夏侯惇刚烈将 `await self.confirm(...)` 改为 `await self.invoke(...)`，保留原提示、标签、key、目标资格、可选返回与后续惰性判定/择优。接受后现在有显式 `committed`，拒绝后有 `declined` 和激活决策归因，均不再仅是 `started/completed`。这是夹具生命周期修正，不声称正式历史发动时点、次数或收益已冻结。
- **验证与剩余：**`tests/test_trigger_commit.py` 覆盖同步 `commit_skill()` 无 confirm 的显式提交、普通 confirm 不提交、重复提交/invoke 预检拒绝且提交后失败保留、主动 handler 不可二次提交、handler 内被撤销 grant 不可提交及关闭上下文拒绝；`tests/test_domain.py` 覆盖只读绑定不可 commit/invoke；`tests/test_skills.py`、`tests/test_skill_context.py` 校验刚烈接受/拒绝真实 Trace 次序和归因。尚无声明式触发次数消耗/每回合重置策略、确认前参数（仍先进入 handler）、收益标签、任意 coroutine factory 或完整正式技能时序。

### 13. 触发的声明式 `OncePerTurn` 计数（2026-12-17）

§12 的交待是显式提交不自动扣次数。为让已经存在的机会过滤、提交记录与 Counters 形成一条框架约束，新增 `@trigger(..., limit=OncePerTurn())` 首个触发次数声明；§12 与路线图中“声明式触发次数尚无”的描述由本节取代。它仍不是完整三国杀次数规则引擎。

- **编译与资格：**`trigger` 只接受 `OncePerTurn` 实例或 `None` 作为 `limit`，其他值在装饰时抛 `ContentError`。编译把声明写入 `TriggerSpec.counter = ONCE_PER_TURN_COUNTER`（`used_this_turn`），触发闭包把同一计数传给 `SkillContext.usage_counter`。`RuleBook.collect` 在写 `opportunity` 前检查该实际 grant 的计数，非零直接跳过，不进入资格谓词/处理器/决策。使用同一 counter 名使同一技能上的受限触发与受限主动技共享每回合额度；主动 `OncePerTurn` 已在进入前检查/扣次，触发现在复用该键及夹具 `reset_turn_state`，无需新状态字段或 Trace schema。
- **只在明确接受时扣：**`GameRuntime._decidable_invocation` 验证 active 栈、绑定、grant、未 decided 及声明计数未耗尽；`invoke` 在询问前也做此预检，所以已耗尽时不会多一次决策。`record_invocation_decision(..., status="committed", counter=...)` 由 `_consume_invocation_counter` 先写 `used_this_turn=1` 的 StateRecord（明确归因于该 Invocation，即使嵌套栈顶变化），然后写 `committed`；正常次序为 `opportunity → started → 归因决策 → 计数状态 → committed → 效果 → completed`。拒绝传 `counter=None`，只写 `declined`，不扣次也不抑制下一次机会；普通 `confirm`、只观察后返回、或受限触发未显式 accepted 的 handler 都不会扣，因而不阻止下一次机会。这个“无决定不扣”是刻意语义：声明计数不能替作者猜是否发动，作者必须用 `invoke`/`commit_skill` 表达接受。
- **失败与重置：**提交后 handler/效果失败保留计数并写 `failed`，后续本回合机会被抑制；下层异常解开后对局仍可继续结算其他事件。重置仍只由夹具回合循环在首位玩家回合开始调用 `reset_turn_state`，把每个 grant 的 `used_this_turn` 清 0；正式模式的自有重置时点、每阶段/每轮/每局次数、按牌/目标计次、额外回合与重复获得技能策略均未冻结。没有新增真实武将迁移：现有黄盖仍以无限次夹具主动、刚烈仍无次数声明，二者为明确夹具语义，不能把示例声明当成官方技能文本。
- **验证与剩余：**`tests/test_trigger_limits.py` 覆盖受限直接 `commit_skill` 扣次后抑制机会及夹具重置重新可用、`invoke` 拒绝不扣且第二次可再询问、接受后决策→归因计数→committed 次序、提交后失败保留且不重入、未显式决定不扣、非法声明拒绝与编译冻结；既有主动/刚烈全量回归保持不变。仍未实现任意次数类型、每阶段/轮/局作用域、通用计数查询/重置协议、提交前触发参数、正式技能时序或收益判断。

### 14. `OncePerTurn` 的回合标记与引擎自动过期（2026-12-17）

§13 将首个回合计数接入后，重置仍由夹具环对即将行动者逐个 `set_counter(...,0)`。这会让“在他人回合消耗的触发”无法在下一个回合可靠重置，并且把回合边界语义留在夹具而非引擎。本节取代 §13 中“仅夹具重置/仍是夹具策略”的现状；声明、提交扣次和不扣条件不变。

- **持久状态：**`GameState.usage_scopes` 为框架消费的计数保存 `(owner, instance, counter) -> (scope, marker)`，当前只用 scope `"turn"`、marker 为计数时的 `state.turn_number`。它进入 `GameState.snapshot()["usage_scopes"]`，排序稳定且随 StateRecord 结构化 diff 一起记录/重放；不新增 Trace schema 版本或记录种类。普通玩家自定义 counters 无该标记，不受自动过期波及。
- **消费路径统一：**主动技进入前扣次（`committed_invocation`，历史无 Invocation 归因的 state record）与触发显式提交扣次（`record_invocation_decision`，归因同一 Invocation）都经 `_consume_usage_counter`。它拒绝对已非零计数重复扣，原子地把计数值置1、写入当前 scope/marker，并把两者变化记入一个 `set counter used_this_turn` StateRecord。手工 `set_counter(...,0)` 在同一个 mutation 中清除标记；非零的手工计数不伪装成框架作用域计数。
- **回合边界：**`GameRuntime.set_phase_context(turn_number, player, phase)` 检测 turn id 与旧值不同，先把新回合身份写入状态，再调用 `_expire_turn_usages`：找出所有 marker 不等于新 turn id 的 `"turn"` 标记，逐项以普通归因空的 `set_counter(...,0)` 清除计数和标记。它遍历所有玩家/技能授予，故 P2 在 P1 回合用过的触发到下一回合（不论谁行动）都会过期；同一 turn id 内切到弃牌等其他阶段不会清用户声明的回合额度。因 marker 是唯一 turn id，额外回合只有调用方给它新的 turn id 才形成新回合；当前仍是调用者提供 turn id 的夹具调度契约，不宣称正式“回合/阶段/轮”定义或官方次数文本已冻结。
- **夹具与兼容：**真实夹具回合循环照旧把调度器唯一 `turn_id` 传给 `set_phase_context`，因此自动过期在该循环中实际生效；随后 `reset_turn_state(job.player)` 仍负责【杀】次数并显式归零该角色声明计数，此时已为空操作但保留为直接测试/工具调用的显式重置入口。
- **验证与剩余：**`tests/test_trigger_limits.py` 新增两个引擎路径测试：P2 在自己回合消耗的受限触发，在下一 P1 回合仅经 `set_phase_context` 即过期，无需调用夹具 reset；同一框架对受限主动技也自动重置。原手动 reset、拒绝不扣、提交失败保留等测试继续通过。仍只有 `OncePerTurn` 一种范围；每阶段/每轮/每局、多次数、费用条件、正式重置规则未完成；彼时 SkillDef 也尚未 Capability 化，随后由 §15 实现。

### 15. `Skill` 对象统一元数据与正交能力快照（2026-12-17）

此前同一 `skill_id` 的多个装饰方法只能在编译时按种类归并成固定 `SkillDef(triggers, modifiers, view_as, active)`，技能没有独立作者对象，也没有描述/标签槽。根据用户以四个 DIY 技能提出的可语义组合建议，先落地其 P0 的命名与结构首段；完整建议与未实现部分另见[可语义组合 DSL 提案](../proposals/semantic-composability-dsl.md)，不能把本段当作整套提案落地。

- **作者对象：**`sgs.rules.sdk` 与 `sgs.rules.authoring` 导出 `Skill(name, *, id=None, description="", tags=())`；`name` 非空字符串，`description` 为字符串，`tags` 只接受 `SkillTag` 可迭代值，`id` 可为稳定字符串或 `SkillId`。`SkillTag` 是 `StrEnum`，本段有 `LOCKED/LORD/AWAKENING/LIMITED` 四值，仅冻结为内容分类元数据；没有新增任何因标签而自动选择、强制发动、提交或扣次的运行时分支。尤其 `LOCKED` 不等于自动 `committed`，也不是整技能 `compulsory=True`。
- **挂接方式：**在一个 `General` 类体内把 `Skill` 对象绑定为类属性，再用其 `@skill.trigger(...)`、`@skill.view_as()`、`@skill.modifier()` 或 `@skill.active(...)` 装饰普通方法。它们复用既有声明的编译校验，但暂由对象保存、编译时打上稳定技能 ID；参数仍是现有四类能力各自已实现的参数，没有由此新增约束、费用、转化 v2 等。`Standalone @trigger/@view_as/@modifier/@active` 全部保留为单能力简写；同一声明 ID 的简写可以与一个 `Skill` 对象合并，元数据取 `Skill`，显示名冲突抛 `ContentError`。
- **ID 与所有权：**未显式给 `id` 时编译派生 `SkillId(f"{general.id}.{类属性名}")`，因此改绑定属性名是身份变化；需要稳定身份、重命名或未来共享时显式给 `id`。一个声明只能属于一个 `(General, 属性名)`；把同一 `Skill` 复用到另一类或别名会在编译时拒绝；一个技能 ID 不能由两个 `Skill` 对象分别声明；类的 `__set_name__` 完成后不再允许追加装饰方法。装饰器拒绝非普通函数与重复能力标记。`Skill` 自身是仅供类体声明的构建器，不是带对局状态的对象。
- **不可变快照：**唯一编译表示为 `SkillDef(id, display_name, description, tags, capabilities)`，`name` 为显示名规范属性；`capabilities` 是冻结有序元组，元素为 `TriggerSpec`、`ModifierSpec`、`ViewAsCapability(provider)` 或 `ActiveSpec`（`SkillCapability` 可导入）。同一 `Skill` 对象的各挂接方法按声明顺序展开到类属性在类体出现的位置；同技能不再强行按“全部触发→全部修正→视为→主动”重排。零参 `modifier` 仍在编译时求值一次，其返回的一个/多个静态 `ModifierSpec` 作为各项贡献进入元组。原有 `.triggers/.modifiers/.view_as/.active/.display_name` 保留为从同一元组派生的兼容只读视图，消费方无需平行真值；不是两套分别维护的执行规则。
- **六将迁移：**关羽「武圣」、张飞「咆哮」、孙权「制衡」、夏侯惇「刚烈」、黄盖「苦肉」、周瑜「英姿」都改为类体内命名 `Skill` + 对应绑定装饰器，显式 `standard.*` ID 不变。为保留原方法名与主动 key，声明属性用 `*_skill`；这只是内置写法，不是新命名要求。没有给夹具技能擅加正式标签或描述文本；它们的行为、显式提交、次数及非官方夹具边界不变，修改类源码会改变内容摘要故夹具 digest 更新。
- **验证与未完成：**新增 `tests/test_skill_object.py` 六项覆盖：多能力元数据/顺序/冻结、显式 ID 与视图、与旧简写合并、非法作者声明、跨类/别名复用及冲突拒绝、带 `LOCKED` 的同一技能在伤害前后双时点按能力运行且只有显式接受扣共享额度，普通观察与拒绝不提交。既有低层 `SkillDef` 测试构造迁移到 `capabilities=`；CPython 3.13.14 与 PyPy 3.12.15 全量 222 项通过。本段只建立可扩展的命名容器与数据模型；`SkillTag` 的正式分类含义、独立 InvocationPolicy/UsageLimit/DecisionOptionality、SelectionSpec、Cost、Conversion/UseRequest、RuleQuery/Constraint/Permission/Exemption、History/Account、Action 组合、动态技能授予与完整 Editor/Outcome 均未实现，正式规则覆盖仍为 0/130。

### 16. `SelectionSpec` 统一选择空间的首段（2026-12-17）

§15 的统一 `Skill` 容器之后，按可语义组合提案 P0-2 先实现规则侧选择描述与现有策略/决策管道之间的通用入口。它不是完整选择框架：本段仅支持通用可信值或卡片的数量区间、元素过滤与可选取消；元组关系、依赖选择、完整牌区集合和统一支付尚未实现。项外语义严格保留未知，不把简单元素过滤冒充 `SameBy` 或依赖选择。

- **声明模型：**新增 `sgs.rules.domain.selection`，经 `sgs.rules.authoring`/`domain` 导出 `Cardinality(minimum=1, maximum=None)`、`Exactly`、`Between`、`AtLeast`、`AtMost`、`SelectionSpec[T]`、`select`、`select_cards`。数量校验是非负整数（拒绝 bool）、最大值不小于最小值；`SelectionSpec` 为冻结 slot 值，`where(predicate)` 返回带追加谓词的新值，原声明不变。提示、`options_prompt`、局部 `key`、可选标签/详情函数与 `optional` 均在构造时检查。
- **来源快照与只读解析：**`select(source, ...)` 对已求值 iterable（包括一次性生成器）立刻冻结为元组，避免资格预检与真正询问两次耗尽；`source` 也可为 `Callable[[BoundPlayer], Iterable[T]]`，每次在当前 `(state, actor, skill, instance)` 的 `ReadOnlySkillContext` 包装上重新求值。绑定失效、只读来源尝试行动、标签非法、候选重复、返回非 iterable/字符串均明确报错。通用值默认 `str(value)`，作者可提供 `label/detail`；这要求作者为公开文字负责，未提供通用领域翻译器。`select_cards` 是卡片便利入口，经只读 `BoundPlayer.card` 与 `describe` 输出真实牌面文字，绝不把物理 `CardId` 交给策略或写入 ChoiceView。
- **先过滤再发布视图：**`_prepare` 在规则侧按 `where` 顺序求元素谓词，仅传出仍符合条件的 `ChoiceOption`（公开 label/detail 与私有值）。过滤后候选数不足声明下界或为零即返回不可用，不询问策略、不记录决定。`optional=True` 通过既有 `Optional` 包装“显式取消”与“已选择但零张”的区别；required 答案总是有序 `tuple[T, ...]`（即使 `Exactly(1)` 也是单元素元组）。策略仍仅返回 handles/结构化 `Selection`，由既有 `Subset/Optional.decode` 完整校验数量、重复、位置与未知句柄；无新 ChoiceView 种类、公开协议或 Trace schema 变更，继续 v5。
- **进入后入口：**`BoundPlayer.select(spec)` 只可由完整 `SkillContext` 调用，经同一 `resolve_selection` 与 `SkillContext.choose` 询问自己，一次返回元组或可选 `None`。决定归因当前技能/实例/Invocation；它只选择规则值，不在返回时自动移动牌或提交。只读 `BoundPlayer` 尝试选择被原权限边界拒绝；关闭上下文/撤销 grant 后不能拿保留声明重新决定。选择本身不会提交或消耗次数，是否发动及提交后何时支付仍由所在能力规则表达。
- **主动提交前参数：**`Skill.active(parameters=...)` 与 `@active(..., parameters=...)` 现在接受 `SelectOwnCards` 或 `SelectionSpec`。对 `SelectionSpec`：offer 枚举/执行前均用只读绑定检查过滤后的最小候选数；执行时先经领域 `resolve_selection` 在无 Invocation 权限阶段提问，显式取消照既有参数路径只写 `declined` 不进入 handler 也不扣 `OncePerTurn`；接受到元组后沿原路径检查/扣计数→`committed`→`started`，handler 收到解出的 tuple。编译要求该 handler 第二参注解为 `tuple[...]`，旧 `SelectOwnCards` 要求 `SelectedCards` 不变，错误声明在 `ContentError` 拒绝。旧 `SelectOwnCards/_select_active_parameters` 路径未删除也未改成第二套引擎。
- **失败与归因：**候选不足发生在进入后的 `self.select` 时是 `RuleViolation`，不写策略决定；若在已提交主动 handler 中抛错则沿用 `failed` 并保留提交/计次。策略非法答案（如 `Exactly(2)` 只选一项）由现有引擎写 rejected DecisionRecord 并抛 `DecisionRejectedError`，handler 失败不伪装收益。可选参数取消时决策先被接受记录，随后写 `declined`；成功后同一决策清楚标为提交前 `invocation_id=None`，提交后的 `self.select` 决策带当前 Invocation；嵌套由另一角色决定仍沿其绑定归因，不强制所有 `select` 都在提交后。
- **验证：**新增 `tests/test_selection_spec.py` 六项：数值/冻结/工厂校验；进入 handler 后己方红牌过滤与通用奇数过滤的顺序决定、不透明句柄、无状态改动和归因；主动提交前懒只读来源、真实牌面标签、取消不扣次与接受后扣次/进入；不足候选不产生 offer 或决定及进入后失败；非法策略答案拒绝；注释与参数声明错误。`tests/test_newer_generals.py` 新增五项真实较新武将探针：一将成名2012 荀攸原版「智愚」单技能非官方子集，验证命名 Skill 元数据、typed trigger、显式提交、摸牌后动态颜色判断，以及来源自己作嵌套弃牌决定与无来源分支；未实现奇策、统一展示事件或界荀攸修订，见[扩展性夹具清单](../proposals/newer-general-fixtures.md)。CPython 3.13.14 / PyPy 3.12.15 全量 233 项均通过；Ruff 与 ty 通过。
- **剩余：**`SameBy` 等元组关系尚不能表达（现有 `where` 只过滤单元素）；没有 `self.hand.red`、`self.others.alive` 等只读领域集合/跨角色 helpers；依赖参数、非笛卡尔策略视图、真实动作与选择一体确认的 Cost、Attribute 型隐藏资格解释、零候选/AtMost(0) 最终规则均未实现。较新武将的后续真实样例需要这些语义或更多规则服务，不能将本段当作完整 DSL。

### 17. `where_group` / `SameBy` 规则侧元组关系约束（2026-12-17）

§16 的 `.where` 只过滤单个候选，不能表达“所选两张同花色”等组合关系。本节在其后增加最小可组合关系切片：约束完整已选元组，由现有引擎解码时拒绝非法组合；不宣称已实现公开结构化关系视图或依赖选择。

- **作者 API：**`SelectionSpec.where_group(predicate)` 接受 `Callable[[tuple[T, ...]], bool]`，返回追加关系谓词的不可变副本，多个关系按声明顺序 AND；`SameBy(key)` 返回这样的元组谓词，要求所有已选值的 `key(value)` 两两相等，空元组和单元素元组真；key 是可信规则函数，异常传播不伪装不匹配。`SameBy`、`where_group` 经 `sgs.rules.domain`/`authoring` 可见；非可调用关系/键在构造时 `ValueError`。例如唯一候选值可为 `(实体ID, 花色)`，`SameBy(lambda candidate: candidate[1])` 选择相同花色而保留不同实体身份；重复候选值仍拒绝，不能用两个相同标量替代两张牌。
- **引擎执行位置：**`_choice_for` 先把原 `Subset` 包进既有 `Filtered`，其 predicate 对解码后的完整 tuple 检查全部关系；`Choice.resolve_choose` 捕获 `InvalidSelectionError`，记录 accepted=False 的 `DecisionRecord` 及固定拒绝理由 “the selected combination does not satisfy a declared relation”，抛 `DecisionRejectedError`。因此 Trace 不会把非法组合记成已接受或产生伪造选中值；进入 handler 失败保留既有 committed/limit 事实，提交前非法答案不扣次/不进入 handler。关系并未引入第二选择/策略协议。
- **与元素过滤的差别：**`.where` 在视图生成前移除不可能单选的候选；关系可能允许每个个体但禁止某组合，本段不进行组合剪枝、枚举或在公开视图附加结构化约束字段。`Filtered.build_view` 仍展示全部候选、数量界限与原不透明句柄；知道关系的策略（如手工脚本或未来关系求解）应只提交合法组合，忽视关系采样可能得到可记录拒绝。这属于 P1 富可用性/公开解释仍待补全的限制，不将静默修复或重复询问当答案。
- **验证：**`tests/test_selection_spec.py` 增加四项——纯函数 `SameBy` 与不可变 AND；进入 handler 后同余两项合法接受、Trace 接受且无状态改动；异类组合由引擎拒绝、无选中结果且 active 失败；提交前懒只读候选 `(ID,花色)` 先以异花色拒绝不扣次、同花色接受后只剩 tuple 值、正常 committed/started/completed 并扣一次回合额度。全量 CPython/PyPy 237 项通过，Trace schema 仍 v5（没有新增记录形状）。
- **剩余：**没有元组关系剪枝/满足性可用性、策略可见关系 key 分组或解释、任意关系公开元数据、非笛卡尔依赖选择、跨牌张真实花色 key 的 `CardRef` 集合，也没有 Cost/Conversion v2。关系函数是可信代码，不是安全沙箱。

### 18. 目标牌堆上的基本牌用牌与响应结算原型（2026-12-18）

用户询问正式对局结算进展后，停止扩充 `SelectionSpec`，转向可执行结算。新增纯模拟装配模块 `sgs.simulation.standard_military_basic_use`（不放入 `sgs.rules`，因为需要组合策略 oracle 与轨迹；导入边界测试保持规则层单向依赖）。`BasicUsePrototype` 在 161 张 `build_target_deck()` 真实牌面上，以空 `RuleBook(ContentBundle(...))`、普通引擎状态/原子移牌、策略决策、领域伤害/回复与既有随机源组装，不使用夹具武将或夹具牌效果；`rules_version="standard_military.basic-use.prototype.v0"` 明确不是冻结基线版本，Trace schema 仍为 v5。

首个可执行闭环：普通实体【杀】在己方已开启出牌阶段提交（阶段 token 每玩家一次使用记账、基础存活座位环距离≤1、另一活着的非致命目标），写入已用标记并把手牌实体杀移入公开处理区；目标持有实体闪时经标准决策投影选择不透明 handles，可实际弃置所选闪并取消，或保留闪并让杀造成 1 点普通伤害后进弃牌堆。返回 `BasicUseResult` 携带状态、实际实体牌与领域 `DamageOutcome`/`RecoveryOutcome`/摸到的 IDs，响应与伤害均进入既有记录。策略提交后返回非法选择由引擎拒绝、不扣血不弃闪，已提交标记与处理区牌不回滚且原型封闭后续动作；无闪不发空询问。另实现出牌阶段存活且受伤自己的实体【桃】回复 1 点（不涉及濒死求桃）及严格限定的【无中生有】按真实牌堆顺序摸两张（不回收弃牌堆，任何存活角色手牌可能有实体无懈可击即整体拒绝）。

明确 fail closed：火杀/雷杀不冒充普通杀；装备区/判定区有牌或有技能、目标体力≤1、仅部分牌或非法归属等均不写状态地拒绝。没有实现其他牌、属性/连环、酒、装备/距离修正、无懈链、正式濒死与死亡、身份胜负、完整回合循环、洗牌/重放适配。基础距离、攻击范围 1、阶段 token、失败不回滚、桃次数等待交叉复核，不能称作 S0 冻结语义或官方完成。新增 `tests/test_standard_military_basic_use.py` 12 项行为/边界/隐私测试；不修改正式 manifest、台账或准入，正式覆盖仍 **0/130**、S2 正式完成仍未开始（状态仅记录非正式原型）、S2–S4 未完成，不是 MVP。详见[原型范围、假设与后续](proposals/basic-use-settlement-prototype.md)。

### 19. 类型化濒死结果、可注入档案与原型致命伤害（2026-12-18）

§18 之后，结算继续前移到原先被原型拒绝的致命伤害。领域层新增 `DyingOutcome(target, source, entered_at_health, rescues, died, health_after)`、`DyingRescue(rescuer, card, recovery)` 与由规则档案实现的 `DyingResolver`；`DamageOutcome` 末尾增加默认 `None` 的 `dying` 字段，致命伤害时携带结果并区分直接扣血后的非正体力与求桃后的最终体力/存活。`RuleContext.resolve_dying` 委托默认非官方夹具档案或显式注入档案，并检查返回类型、身份、起始/最终体力及生死标志与真实状态一致；`SkillContext` 继承父上下文的档案。既有夹具 `resolve_dying` 改用同一结果类型（记录实际 `DyingRescue`），`use_mend` 返回真实 `RecoveryOutcome` 或退化满体力时的 `None`，`BoundPlayer.lose_health` 走上下文档案；默认夹具事件序列、计数、回放保持不变。没有把夹具顺序提升为正式时序，也没有实现奖励/胜负/死亡技能。

模拟原型注入自己的 `resolve_basic_dying`（`sgs.simulation.standard_military_basic_use`），保留独立 `standard_military.basic-use.prototype.v0`：本节记录当时首个求桃切片；其响应顺序「从目标开始」已被 §20 的主稿对齐候选取代（类型化结果/注入边界仍有效）。当时的致命普通杀进入 `dying.enter`，从目标开始按座位升序询问其他存活角色（来源也可救），每名角色每轮只获一次机会，仅以手中的真实桃通过既有不透明 Options 选择，不产生空询问；接受则桃进弃牌堆、经领域 `recover_health` 回复 1 点并记 `DyingRescue`。一轮有实际承诺且仍未脱离时继续下一轮，整轮无人出桃才调用共享低层 `die`（死亡、仅弃死者手牌、发布 `death`），其他角色未打出的桃保留。此顺序、资格、每轮机制、简化死亡后果均为明确非官方假设，未实现酒/技能救援/正式结算切断。新增 `tests/test_dying_outcomes.py` 8 项：本人桃救回与类型化结果、来源拒绝第三座救回、全员拒绝死亡与手牌处理、负体力多轮真回复、入口拒绝、夹具默认仍产出类型化结果、绑定 `SkillContext` 继承注入档案、矛盾档案结果被拒。全套 257 项 CPython/PyPy 通过；正式覆盖仍 **0/130**、S0/S2–S4 未完成、不是 MVP。详见[原型范围、假设与后续](proposals/basic-use-settlement-prototype.md)。

### 20. 核对 `sn=118` 并将原型求桃窗口改为来源对齐候选（2026-12-18）

针对评审指出§19原型顺序仅为任意假设，重新只读取得选定历史稿 `sn=118` 主文并在仓库仅记录蒸馏依据（不收录正文）。它把濒死分成进入时/后及连续「处于濒死状态时」窗口，第一窗口从当前回合角色起逆时针，实际回应后仍未脱离的新窗口从该回应者起至当前回合角色上家；死亡条款列确认身份前/死亡时/离场前/死亡后。据此替换 `resolve_basic_dying` 的顺序假设：升序座位解释逆时针，以 `state.current_player` 锚定第一窗口，无当前角色即拒绝；每名存活且持实体桃者一轮一次选择，回正即止；实际出桃后仍非正就从同一出桃者重启窗口（可立即再出桃，无桃则推进），无新承诺绕完一圈才死亡。保留独立原型版本与 `DyingOutcome`，未改夹具默认。新增两项边界测试，`tests/test_dying_outcomes.py` 9项，全套259项CPython/PyPy通过。

这是 S0.5 问题9/10的**证据增补**而非正式冻结：尚未实现技能回应、酒法②、完整死亡窗口/身份奖惩/即时终局，目标历史稿其他时序与修正器仍未审定；正式覆盖仍0/130、准入blocked、不是MVP。详见[定点来源记录](../../docs/references/bahamut-rules.md)、[S0.5候选清单](../../../rulesets/standard-military/s0/settlement.md)与[原型说明](../proposals/basic-use-settlement-prototype.md)。

### 21. 两法【酒】的主稿对齐原型与消费边界（2026-12-18）

定点回读 `sn=121` 后，模拟原型增加真实目标牌的 `use_wine`：法①仅非濒死自己在已开启出牌阶段一次/回合，实体酒进弃牌并置回合标记；同回合下一张提交的普通杀伤害请求+1基数（2而非1），在杀提交时消费，即使随后被闪抵消也不留到下一回合；新回合旧标记失效并重置法①次数。仅该原型窄语义，牌直接入弃牌/窗口等仍未冻结。`resolve_basic_dying` 增加实体酒法②：只有濒死目标本人可选择，其他存活角色仍只能以真实桃救援；酒与桃都只回复1并记 `DyingRescue`。酒强化杀的2点伤害可把1体力目标降到-1，测试验证本人先酒后桃跨两个从本人重开的窗口救回；他人持酒不询问且无效果。`BasicUseResult` 增 `wine_armed` 状态，模块版本串保留 `v0` 仍显式非正式；未修改夹具或正式声明。新增 `tests/test_standard_military_wine.py` 5项，全套264项CPython/PyPy通过，Ruff/ty通过。证据增补见[来源记录](../../docs/references/bahamut-rules.md)，仍无正式覆盖、S0/S2–S4未完、不是MVP。

### 22. 实体【无懈可击】嵌套响应候选与原型 v1（2026-12-18）

定点只读 `sn=112`（同一时机多角色从当前回合角色起逆时针；作者注记部分线上实现对无懈询问另有简化）、`sn=117`（对当前目标生效前可回应；回应牌使用流程结束后该时机结束，按是否被抵消进入被抵消后或生效时）与 `sn=122`（普/国无懈区分；普通无懈在锦囊对目标生效前使用，目标是此牌，效果是抵消此牌）后，把原先对任何无懈可用性 fail closed 的无中生有升级为可执行候选。文本只留在仓库外临时提取，仓库仅记蒸馏；这不是新版官方口径，也未冻结 S0.5。

- **实现：** `BasicUsePrototype.use_insight` 先把实体锦囊移入 `processing`，`_resolve_nullification` 从 `state.current_player` 起按升序存活座位遍历全部存活角色（含使用者）。只对实际手牌中实体无懈发 `Optional(Options(...))`，归因仍为无决策附属技能的原型 `reason="standard_military.prototype/nullify"`；选项公开自己真实的 suit/rank、不透明 handles，其他角色手牌仍 `None`、仅数量。首个实际承诺的无懈从手牌进 `processing`，立即以该实体为目标递归开新窗口，重新从当前回合角色起询问所有存活者当前手牌（外层拒绝者仍持牌，故可在嵌套层回应；已用牌不再出现，同人多张剩余牌仍出现）。每层第一个承诺结束本层并进入内层，不续问外层其余角色；所有拒绝则本层未被抵消。一个无懈仅在内层未有效反制它时生效；最内层总是有效，向外交替，奇数张承诺抵消原锦囊、偶数张恢复。一张无懈在自身嵌套结束后回弃牌堆，故实际用出的牌按最内层至最外层离开处理区，原锦囊最后。
- **结果：** 新增冻结值类型 `NullificationUse(user, card, target_card, effective)`，按承诺先后（外到内）放在 `BasicUseResult.nullifications`，默认空元组；`effective` 是嵌套完成后的生效标志。最外层有效时原锦囊返回新增 `status="nullified"`、`drawn=()`、无 `cards_drawn`；否则走真实 `runtime.draw_cards` 顶两张，返回 `status="drawn"`、实际 IDs 及全部已承诺无懈（包括最终被反制的）。原锦囊命中取消时在弃置内层/外层无懈后进弃牌；命中时先真实摸牌再由处理区进弃牌。其余牌保留，实际承诺及原锦囊各只进一次弃牌。原型规则版本从 `v0` 升为 `standard_military.basic-use.prototype.v1` 以显式标记语义变化；Trace schema 仍 v5，未加领域事件、未改夹具/正式规则或准入。
- **失败与限制：** 伪造的选牌答案由现有引擎记 accepted=False 决策并抛 `DecisionRejectedError`，不耗用/移走其牌，不摸牌。若更早的无懈已接受并提交而后续嵌套拒答，不回滚：已用无懈与原锦囊留在处理区，后续原型动作以处理区非空封闭。无回收；牌堆不足即使最终被取消也在提交前拒绝。无主动 `use_nullify`，仅普通无中生有单目标窗口；未实现其他锦囊/多目标、延时判定、技能/装备替代、国无懈、正式多角色时序与完整断点恢复。`sn=112` 的线上差异特别说明此顺序只是来源对齐候选，不能冒充唯一官方线上行为。
- **验证：** 新增 `tests/test_standard_military_nullification.py` 12 项，覆盖实体取消与观察隐私/不透明选择、两层反制恢复与弃牌 LIFO、三层交替与先拒绝后嵌套回应、本人无懈自己的牌、多张仅耗所选且剩余牌在嵌套层重问、全员拒绝保留并摸两张、当前回合角色起回绕、外层/嵌套伪造分别关闭、取消后酒与杀仍可继续且蓄伤/次数未被消费、拒绝与承诺区分、错误实体/阶段零副作用；既有原型测试更新为真实处理区提交→摸牌→原锦囊最后弃置的事件顺序，原先无懈可用即拒绝的测试改为仅验证短牌堆。新增12项，全套 **276 项** CPython 3.13.14 / PyPy 3.12.15 通过，Ruff/ty 通过。此前 §19/§20记载当时原型测试数8/9，`test_dying_outcomes.py` 现为10项；正式覆盖仍 **0/130**、准入 blocked、S0/S2–S4 未完成、不是 MVP。详见[原型说明](../proposals/basic-use-settlement-prototype.md)。

### 23. 目标牌堆【决斗】候选：轮替打出、伤害来源与酒/次数边界（2026-12-18）

按 `sn=122` 目标版【决斗】正文（出牌阶段对另一名角色；目标开始轮流打出杀直到一方未打出；未打出者受另一方造成1点普通伤害）及其随文注记（决斗中打出的杀逐次顺序结算而非嵌套、进入弃牌堆后才轮到对方再次决定）继续扩展模拟原型，只实现单目标有限子集，不改正式状态。

- **牌面与提交：** 新增 `use_duel(user, card, target)`，要求自己的已开启出牌阶段、手中真实牌面【决斗】、目标是另一名存活角色；不设基础距离限制，四座中 P1→P3 距离二可直接使用。错误阶段/归属、火杀/雷杀/闪/桃等非决斗实体、自己、未知或死亡目标均在移牌前拒绝。合法时实体决斗入 `processing`，复用 `_resolve_nullification` 的候选单目标嵌套链；最外层有效无懈取消整场，无杀询问/伤害事件，决斗在无懈之后入弃牌，返回 `status="nullified"`、`damage=None`、`duel_slashes=()` 与完整 `nullifications`。
- **回应与伤害：** 未被取消则目标先获询问，然后使用者，交替直至有人未实际打出。每次只列回应者自己手牌中实际普通杀/火杀/雷杀实体（`sn=121` 三种牌面同属牌名杀；在此只作为打出，不产生属性伤害），用同一 `Optional(Options(...))` 不透明决策；相同公开花色点数标签的两张实体仍由不同 handles/实体区分，选中实际卡从手牌直接入弃牌。无候选不发空决策；取消保留所有手牌。实际打出记 `DuelSlash(player, card)`，按顺序进入新增 `BasicUseResult.duel_slashes`。首名未打出者受到对方造成的1点普通伤害，调用 `context.damage(other, responder, 1, NORMAL, card=duel)`；因此初始目标未打出时来源为使用者，而目标先打出、使用者未打出/拒绝时受伤的是使用者、来源为目标。返回值 `user` 仍是使用者、`targets` 仍是原目标，`damage` 却可能属于使用者；真实 `damage.before/after` 事件 actor/targets 与 payload 给出可检来源。伤害含致命原型濒死后，无论死活均把决斗从处理区入弃牌。
- **使用/打出分离：** 决斗中实际打出的杀不写 `slash_used_phase_*`、不读/清酒法①待蓄伤，决斗伤害固定1普通且不获酒加成。测试先 `use_wine` 再决斗：双方中各打出一张杀、目标无杀而受伤仅1，剩余普通杀仍可在同阶段 `use_slash` 并请求2点（酒蓄伤与阶段杀次数均未被决斗消耗）。这体现 prototype 对 `sn=121`「下一张使用的杀」的窄解释，不声称完整属性/技能时序。
- **失败与限制：** 决斗已提交而杀回应伪造/过期时由引擎记 rejected 决策并抛 `DecisionRejectedError`，该杀留在手、无伤害/切换、不回滚处理区；后续原型动作因处理区非空封闭。没实现技能替代/追加杀、无懈杀、火雷属性伤害/铁索、装备或其他模式决斗、正式时序。`PROTOTYPE_RULES_VERSION` 升为 `standard_military.basic-use.prototype.v2`；无新增 Trace schema 字段或领域事件，夹具/正式规则/准入门禁不动。
- **验证：** 新增 `tests/test_standard_military_duel.py` 8 项：目标无杀受伤与来源事件；三实体面轮替至使用者无杀且受伤者为使用者、顺序弃牌；使用者拒绝保留真实杀且稍后可主动用；无懈取消无杀询问/伤害；伪造杀回应关闭；酒/杀次数边界；四座距离二及非法请求零变更；致命伤害类型化濒死、死亡弃手牌与决斗最终弃置。全套 **284 项** CPython 3.13.14 / PyPy 3.12.15 通过，Ruff/ty 通过；正式覆盖仍 **0/130**、准入 blocked、S0/S2–S4 未完成、不是 MVP。详见[原型说明](../proposals/basic-use-settlement-prototype.md)。

### 24. 三种实体【杀】面的主动用牌与类型化火/雷基础伤害（2026-12-18）

按已蒸馏的 `sn=121`（普/火/雷三面同属牌名杀，分别关联普通/火焰/雷电伤害）把主动 `use_slash` 从仅普通实体扩大到目标牌堆真实的普通杀、火杀、雷杀。三者共享原有每已开启出牌阶段每玩家一次的使用记账、基础距离≤1、活着的另一目标、实体闪响应/取消、非法提交后不回滚与注入原型濒死边界；错误物理牌、错误阶段/归属/范围等仍零变更拒绝。`_require_play_card` 接受精确牌名或杀面集合仅为该窄接口服务，其他牌仍精确检查，没有新建通用卡牌 DSL。

- **类型化基础伤害：** 未取消时用实体面的映射选择既有领域 `DamageNature.NORMAL`/`FIRE`/`THUNDER` 传入 `context.damage`；请求量仍为基础1或已蓄酒+1成为2，实际量、防止、扣血前后与存活等沿用 `DamageOutcome`。记录的真实 `damage.before`/`damage.after` 的 nature/amount/health_after/alive 可检；致命火杀的 `DamageOutcome` 保留 nature=FIRE 与注入 `DyingOutcome`，死亡后仍弃杀，没有由性质自动虚构第二次伤害、其他目标或连环事件。防具/技能减伤、铁索横置与传导、属性附加效果、额外目标均未实现，因此这只是所有物理杀面的基础用牌/伤害子集，不是完整火杀雷杀规则。
- **酒与决斗分界：** 酒法①强化同回合下一张实际使用并提交的任一实体杀面：火杀/雷杀被强化后仍为火/雷性质、请求2；被实体闪抵消仍消费。决斗中打出的三面仅为顺序响应，不改固定普通1点伤害、不耗杀次数/酒，保持 §23 的打出/使用分离。新增 `SLASH_FACES` 导出集合与 `FIRE_SLASH`/`THUNDER_SLASH` 常量。
- **验证与边界：** 新增 `tests/test_standard_military_elemental_slash.py` 7 个参数化用例：火/雷各1点对应类型及事件事实、不附带属性链效果；火/雷各被酒强化为2仍保留性质并消费；火/雷各被真实闪取消无伤害；致命火杀类型化濒死/死亡且无额外伤害事件。原基本杀错误实体用例改用非杀牌，普通杀原行为/既有夹具不变。`PROTOTYPE_RULES_VERSION` 升为 `standard_military.basic-use.prototype.v3`；Trace schema v5、领域伤害实现无改动，正式 manifest/台账/门禁未动。全套 **291 项** CPython 3.13.14 与 PyPy 3.12.15 通过，Ruff/ty 通过。正式覆盖仍 **0/130**、S0/S2–S4 未完成、不是 MVP。详见[原型说明](../proposals/basic-use-settlement-prototype.md)。

### 25. 目标牌堆【过河拆桥】【顺手牵羊】暗置手牌候选与空手失败边界（2026-12-18）

按 `sn=122` 目标版正文继续扩展真实目标牌堆原型：过河拆桥为出牌阶段对区域里有牌的另一角色、由使用者弃置其区域一张牌；顺手牵羊限距离1且有牌的另一角色、由使用者获得其中一张。主稿没有规定随机面选算法，原型明确以使用者对目标暗置手牌的实际不透明选择作候选，不声称正式冻结。

- **接口与资格：** 新增常量 `DISMANTLE`/`SNATCH` 与 `use_dismantle`/`use_snatch`，要求自己的已开启出牌阶段、真实实体锦囊、另一存活且有至少一张手牌的目标。过河拆桥不设基础距离；顺手牵羊要求 `alive_distance == 1`，四座另一侧距离二提交前拒绝，相邻合法。装备/判定区因整桌不支持仍拒绝，所以“区域”只含手牌；空手、自己、未知/死亡、错误归属/阶段/实体牌均在提交前无变更拒绝。
- **无懈与选择：** 两张锦囊先入 `processing`，复用 `_resolve_nullification`。被有效无懈则整场取消、没有暗置选择或目标牌移动。未取消时新增 `_choose_hidden_target_hand_card` 由**使用者**作强制 `Options` 选择：目标当前实际手牌逐一作为私有值，每项公开标签均为「目标的一张暗置手牌」、无 detail/action，策略只看到自己完整手牌及对方的 `None`/数量；不可见花色/点数/ID/顺序由不同 per-decision handles 选择。引擎解码后再次确认实体仍在目标手牌。该交互是原型建模，不冒充主稿随机算法、面选心理学或正式可用性规则。
- **效果与结果：** 过河拆桥把所选实体牌移入公开弃牌（actor=使用者），其余牌保留，返回 `status="discarded"`、`target_hand_card` 实际 ID；顺手牵羊把所选实体牌追加到使用者手牌，返回 `status="gained"` 与 ID，原目标的观察仍不能看到它。两张原锦囊最后自处理区归弃牌；`BasicUseResult` 增默认 `None` 的 `target_hand_card` 与三种状态，皆非正式 Outcome 合同。未新增领域事件或改变移动原语。
- **失败后空手：** 若目标以最后一张手牌打出无懈、该无懈被他人有效反制，原锦囊未被取消但目标手牌已空。结算不再询问也不猜取，返回 `status="no_card"`、`target_hand_card=None`，保留实际承诺链，原锦囊正常入弃牌；目标仍有别的牌时则只从剩余牌中选一张。过河/顺手参数化测试各覆盖此边界。
- **拒答与边界：** 提交前错误零变更。提交后暗置选择返回伪造 handle 由引擎标 accepted=False 并抛 `DecisionRejectedError`，目标牌均保留、不伪弃/伪得，已提交原锦囊留处理区且随后动作封闭。无回复多目标/其它锦囊、装备/判定区、技能或正式时序；不设非杀锦囊次数上限，不影响杀次数/酒。`PROTOTYPE_RULES_VERSION` 升为 `prototype.v4`；夹具/正式 manifest/台账/门禁不变。
- **验证：** 新增 `tests/test_standard_military_hand_tricks.py` 10 个用例（含参数化）：暗置标签/句柄/观察不泄牌且仅弃或获得所选实体；距离规则及同阶段后续合法顺手牵羊；阶段/归属/实体/自己/未知/死亡/空手等无副作用拒绝；两锦囊分别被无懈取消；两锦囊目标耗尽最后手牌后 `no_card`；被反制恢复的过河拆桥继续使用剩余暗牌并保留链；伪造选择拒绝且不回滚。全套 **301 项** CPython 3.13.14 / PyPy 3.12.15 通过，Ruff/ty 通过；正式覆盖仍 **0/130**、S0/S2–S4 未完成、不是 MVP。详见[原型说明](../proposals/basic-use-settlement-prototype.md)。

### 26. 可选八人候选身份层：私有/公开观察、真实奖惩移动与终局封闭（2026-12-18）

正式评审仍缺完整身份模式，但可以让已有纯候选契约进入真实引擎链路，验证接口是否足够。此增量只在模拟原型 `BasicUsePrototype(..., roles=...)` 内启用，没有改夹具的死亡/胜利语义或正式准入。身份数值与义务的来源仍是 [S0.3 候选](../../rulesets/standard-military/s0/identity.md) 的公开摘要整理，不属于已冻结的 `bahamut-2018.3-16` 正文语义，不增加正式覆盖。

- **构造与隔离：** `roles` 显式映射触发八人身份层，要求 `players==8`、精确候选角色多重集、键恰为座位1..8、主公在首座1且 `deal==4`，全部在构造/发牌前经 `validate_role_assignment` 等校验；非法值抛既有 `IdentityContractError`。主公 `health=max_health=lord_max_health(4)=5`，其他4；`roles` 仍由调用者给出，不新增随机角色分配、选将、自动首动或通用规则簿。无 `roles` 原型保持原人数、`deal` 测试旋钮与全部行为。
- **观察合同：** 公共 `PlayerView` 追加默认 `None` 的 `own_role`，仅观察者自己视图有值；`revealed_role` 在原型身份桌经纯 `revealed_roles` 投影：主公开局公共，其他存活隐藏，确认死亡公开。新增 `BasicUsePrototype.observe(observer)` 只供检查/策略统一裁剪入口，未知座位 `ValueError`。已有夹具构造、其他 `PlayerView` 调用与新字段默认值向后兼容；测试覆盖八观察者的私有/公开字段及援救决策中实际见到的身份，不把完整 `roles` 塞进观察。
- **死亡钩子与奖惩：** `resolve_basic_dying` 加可选受信任 `on_death(target, source)`，只在共享 `die` 完成真实死亡清理后调用一次；获救、无身份桌不调用，低层 `die` 本身仍不做身份义务。原型桌钩子调用纯 `death_consequences` 后经引擎执行：有来源杀反贼使该来源 `runtime.draw_cards(...,3)` 真实摸当前顶三张；主公杀忠臣把其手牌、装备区按契约顺序一并移弃牌（原型整桌装备不支持而为空，不声称装备区非空已实测）；其余无身份奖惩。新增冻结值 `IdentityDeathSettlement(consequences, drawn=(), discarded=())`，历史 `identity_deaths` 记录每次真实确认死亡的派生义务与实际牌 ID。死亡的公开由状态+同一投影自然产生，不改夹具 `build_observation`。
- **终局与失败语义：** 奖惩移动完成后在当前存活集合调用纯 `victory`，结果存于 `table.victory`（或继续为 `None`）。确认时已是死亡钩子，不再有策略询问；已提交的杀/决斗仍完成其引擎事件与自身入弃牌后返回，后续新动作无此豁免。`enter_play` 与全部公开用牌统一先拒绝已终局/已中断桌，抛 `UseRejected` 且不改状态、阶段 token 或记录。无回收，若反贼奖励需3张而牌堆不足，`DeckExhaustedError` 发生在真实死亡之后：桌标为结算中断并封闭，不伪造 `IdentityDeathSettlement`、胜负或补足奖励；这是“不回滚且 fail closed”，不宣称正式牌堆耗尽裁定。原型选择“奖惩移动后发布胜利、当前用牌收尾”为可测试候选，正式死亡技能先于奖惩、终局是否先于部分奖惩及嵌套死亡仍归 S0.5，不由此冻结。
- **边界与验证：** 新增 `tests/test_standard_military_identity_prototype.py` 13 项：构造边界/无身份兼容；体力与角色观察无泄漏；三种来源杀反贼真实摸三及类型化记录；主公杀忠臣强制弃牌+亡者公开、非主公无奖惩；获救不发奖励/公开/终局且决策内私有身份正确；主公死于他人存活、仅存内奸、主公杀最后威胁、主公死而反贼全灭四种终局真值及封闭；奖励短牌堆后死亡已发生、桌关闭且不再改变状态。多死场景仅直接布置存活标志以隔离终局函数接入，不冒充完整自然对局/重放。`PROTOTYPE_RULES_VERSION` 升为 `standard_military.basic-use.prototype.v5`；Trace schema 仍 v5、无新事件/字段，夹具、正式 manifest/台账/门禁不变。全套 **314 项** CPython 3.13.14 与 PyPy 3.12.15 通过，Ruff/ty 通过；正式覆盖仍 **0/130**、准入 blocked，S0 未冻结、S2–S4 未完，不是 MVP。详见[原型说明](../proposals/basic-use-settlement-prototype.md)。

### 27. 原型脚本的 Trace v5 运行/重放与轨迹补丁别名修复（2026-12-18）

上一节的原型能运行选择与身份终局，却只有内存记录、没有从开局重放；同时编写真实状态差分重建测试暴露了公共轨迹工具会修改已记录操作载荷的缺陷。本次优先补引擎可复现性基础设施，不改用牌规则：`PROTOTYPE_RULES_VERSION` 仍为 `standard_military.basic-use.prototype.v5`，`SCHEMA_VERSION` 仍为 5，没有正式覆盖或准入变化。

- **运行适配器：** 新 `sgs.simulation.standard_military_basic_run`（经 `sgs.simulation` 导出）定义冻结 `PrototypeAction`（八个现有公开动作的显式命令，构造校验 `enter_play`/仅牌/牌加目标参数形状，拒绝未知键或布尔冒充整数）与 `PrototypeConfig`（种子、game_id、人数、发牌数、可选完整真实牌序、可选角色阵容及动作元组）。`run_prototype_game(config, policies)` 正常构造原型与 `PolicyDecisionOracle`，逐条 await 真实公开动作并收集 `BasicUseResult`；产生 Trace v5 `TraceDocument`，`policies` 取各座位策略版本、`scenario` 固定输入与动作、`outcome` 保存类型化结果/`victory`/`identity_deaths` 的规范 JSON 值。显式脚本是场景输入，不是由通用策略产生的自然行动；规则合法性、决策与状态变化仍由原引擎/原型执行。`BasicUsePrototype` 构造器允许可信组合代码以 `decision_oracle`/可选 `chance_oracle` 替代公开策略，不改变原策略入口、默认 game_id 或规则。
- **从开局重放：** `replay_prototype(document)` 检查 schema 与规则版本，要求 `scenario.prototype == "standard_military.basic_use.prototype"`，严格解析座位/身份/牌表/命令后重新构造；先比较初始快照，再在 `Playback`/`PlaybackChanceOracle` 下重新运行真实规则与同一动作脚本，不复制 continuation。与夹具一样核验请求身份/原因/来源技能/视图及消费完全部回答；再把完整有序记录、牌区不变量、终态和原型 outcome 与日志比较。日志内伪造句柄由引擎拒绝，转报 `ReplayMismatch`；若日志中某种有效但不同的选择使后续已记录命令不再合法，`UseRejected` 也转报为重放偏离。此适配器只接受调用者脚本提供的确定性步骤，不是自动对局循环、正式模式执行器或中途检查点。
- **引擎缺陷修复：** 以 `diff_snapshots` 对真实原型初始/终态生成补丁并应用到深拷贝初始快照时，重建本身正确，但 `apply_operations` 的 `InsertValue`/`SetValue` 原先把 `operation.value` 容器直接放进重建快照；后续对重建列表/字典的原地写入会别名修改 `TraceDocument.records` 中此前操作载荷，同一日志随后重放失败。这是公共轨迹合同 bug，不是原型规则问题。现在 `src/sgs/contracts/trace.py` 对这两类写入的载荷先 `deepcopy`，重建出的快照自行拥有所有可变值，既得到与原终态相等的结果也保持记录不变；无需改 schema/格式。原夹具测试未触发该形状，新原型状态差分和历史补丁直接回归覆盖。
- **验证与边界：** 新增 `tests/test_standard_military_prototype_run.py` 8 项：两座真实牌序脚本中酒强化杀命中、受伤角色下阶段回复、新阶段第二杀被真实闪取消，校验 typed/JSON结果、记录序号、状态差分重建终态、JSON往返及原样重放；全新策略实例确定性；有效但不同的选择导致后续命令失效仍报告 `ReplayMismatch`；伪造句柄非法重放；初态/终态/outcome篡改；错误schema/规则版本/场景标签/截断脚本；真实八人身份脚本 P2 用两张酒各强化一张杀后 P8 最后一杀确认主公死亡，序列化并重放比较规范 `victory` 与 `identity_deaths`；命令/场景/oracle边界。`tests/test_trace_patches.py` 增1项断言插入/替换容器不与日志或调用者原值别名。全套 **323 项** CPython 3.13.14 / PyPy 3.12.15 通过，Ruff/ty通过；正式覆盖仍 **0/130**、准入 blocked、S0/S2–S4未完成、不是MVP。详见[原型说明](../proposals/basic-use-settlement-prototype.md)。

### 28. 候选装备几何、真实被动坐骑装备与死亡装备清理（2026-12-18）

§27 已让原型从开局重放，但桌面仍无法真正装备目标牌堆的坐骑，距离固定为基础环距离，死亡也假设装备区为空。本次把三张**已规范整理、仍待交叉复核的静态候选表**变成规则层纯查询，再把其中范围最窄的被动坐骑接入真实原型；`PROTOTYPE_RULES_VERSION` 升为 `standard_military.basic-use.prototype.v6`，Trace schema 仍为 v5，没有新增 Trace 字段、没有冻结 S0.5，也没有正式覆盖或准入变化。

- **候选几何留在规则层。** 新增 `sgs.rules.standard_military.geometry`：只读校验并加载 `rulesets/standard-military/s0/manifest` 下的 `equipment-profiles.target.json`、`mount-effects.target.json`、`weapon-effects.target.json`（基线及 `normalized-pending-cross-review` 状态、档位方向/增量与正打印范围）；不修改这些候选表，不把它们称为冻结规范。`equipped_mounts` 读取实际装备区实体牌，至多一张进攻与一张防御；`candidate_distance` 仅以存活座位的最短环距离为基数，来源拥有的进攻坐骑仅减其出向、目标拥有的防御坐骑仅加其来向，`raw = base + deltas` 后取 `max(1, raw)`，`DistanceBreakdown` 保存来源与数值。未知/死亡角色、重复存活座位、未知装备或同栏重复等抛 `EquipmentGeometryError`，不回退到基础距离。`candidate_attack_range` 只提供打印武器的纯查询（无武器为 1）；防具/宝物不产生几何效果，合法非坐骑不影响坐骑读取。它是候选规则计算，不注册装备技能、修正器、触发时机或玩家动作。
- **只装备真实被动坐骑。** `BasicUsePrototype.use_equip(user, card)` 仅在自己的已开启出牌阶段、实际手牌中的真实坐骑牌可放入对应空栏（七种真实牌名：进攻【赤兔】【大宛】【紫骍】，防御【的卢】【绝影】【爪黄飞电】【骅骝】），经既有 `move_cards` 直接进 `equipment` 并归因使用者，返回 `equipped`。两栏可各装一张；同栏替换、非坐骑牌、他人牌、错阶段或坏桌均在移牌前拒绝且无状态变化。它不消耗阶段次数、不建用牌声明/使用计数、不进处理区、不发起响应或无懈、不含技能。公开动作的桌面盾仍拒绝其他武器/防具/宝物牌，纯打印范围查询没有被接入合法性，所有原型攻击范围仍固定为 1。
- **让候选距离影响真实结算。** 【杀】的目标合法性改查 `candidate_distance(...).distance <= 1`，【顺手牵羊】改查最终距离 `== 1`；【决斗】/【过河拆桥】仍无距离限制，其余牌流程不读取坐骑。于是四座中来源装备进攻坐骑可以杀到或顺到原基础距离 2 的目标，目标装备防御坐骑会阻止相邻来源的来向杀/顺但不妨碍目标自己的出向动作；相邻来源装进攻坐骑时 `1−1=0` 触底为 1，来源进攻与目标防御可同时计入。武器、防具/宝物效果、替换、主动弃置/夺取装备、技能与其他修正仍未实现。
- **共享死亡清理真实覆盖装备区。** `sgs.rules.domain.dying.die` 标记死亡后把死者手牌与实际装备区牌按该顺序收集，经一次真实批量 `move_cards` 进弃牌，再发 `death`。原型致命杀因此实际弃置已装备坐骑；可选身份的 `_settle_identity_death` 沿用既有手牌/装备统一收集，主公杀忠臣的惩罚测试现在真实包含非空装备区坐骑，反贼奖励仍经真实摸牌并结算候选终局。这只是低层共享清理增量，不表示判定区、标记、失去装备/死亡技能、正式时点与完整死亡后果已实现；夹具默认行为因装备为空保持兼容。
- **运行/重放适配 v6。** `PrototypeAction` 接受 `use_equip`（仅 `card`），`_perform` 调用真实原型方法；`PrototypeConfig`、Trace v5、outcome 与重放实现不另造规则。真实装备移动进入日志及终态 `equipment` 区，原样重放和 JSON 往返保留 `equipped` 结果；v6 之前模式不追溯改称 v6。
- **验证与边界。** 新增 `tests/test_standard_military_geometry.py` 22 项（七种坐骑参数化、有向与触底/攻防项、双栏、死者跳座、静态防具/宝物隔离、十一张武器打印范围参数化及非法状态）与 `tests/test_standard_military_mounts.py` 9 项（真实牌装备/拒绝、杀与顺手牵羊实际命中/阻止、死者清理、主公身份非空装备惩罚、脚本轨迹 v6/重放、残余非坐骑封闭）。全套 **354 项**在 CPython 3.13.14 与 PyPy 3.12.15 上通过，Ruff format/check 与 ty 通过。该增量是目标牌堆原型的候选装备几何与最小可执行子集，不增加正式覆盖台账条目；正式 MVP 仍未完成，S0/S0.5 未冻结、正式覆盖仍 **0/130**、`sgs-gate` 仍 blocked。

### 29. 两种自包含候选武器：打印范围、连弩次数与古锭刀无手牌增量（2026-12-18）

§28 将武器打印范围保留为纯查询，理由是其余武器效果未实现时不能把牌当作只加范围的空效果。本次沿同一失败关闭原则扩展装备可执行子集：只接纳**整个规范化效果都能由当前原型解释**的【诸葛连弩】与【古锭刀】。`PROTOTYPE_RULES_VERSION` 升为 `standard_military.basic-use.prototype.v7`，Trace schema 仍为 v5、无新字段，`weapon-effects.target.json` 等三张表继续保持 `normalized-pending-cross-review`，不冻结 S0.5、不计正式覆盖或准入。

- **数据与纯契约。** `sgs.rules.standard_military.geometry` 加载时额外核对【诸葛连弩】的 `locked: true`、拥有者 `remove_slash_use_limit` 与【古锭刀】的 `locked: true`、无手牌执行【杀】造成伤害时 `damage_delta: 1` 的规范化结构；结构意外则拒绝。新增不可变 `EquippedWeapon(name, attack_range, ignores_slash_limit, empty_hand_slash_bonus)`、`candidate_weapon_names()`、`is_supported_candidate_weapon` 与 `equipped_weapon(state, player)`：无武器为 `None`，有支持的武器返回范围与标志，已有其他真实武器即使纯 `candidate_attack_range` 能读出范围也在执行查询明确报错；未知/重复仍拒绝。十一张武器的打印范围查询、七种坐骑的候选几何规则不变。
- **空槽装备。** `use_equip` 接受七种候选坐骑或上述两种真实武器之一，仍只在自己的已进入出牌阶段、牌确在手中时允许，经一次真实 `move_cards` 入 `equipment`，不消耗阶段次数、不发响应/无懈、不写次数或酒标记。进攻坐骑、防御坐骑、武器各一张可共存；同武器槽已有牌时拒绝替换（另一张支持武器也不行）。其余九种武器/防具/宝物尝试装备或在任何角色装备区出现都使公开动作以 `UseRejected` 失败关闭；死亡清理仍按整个装备区收回。
- **范围接入。** `use_slash` 以 `candidate_distance(...).distance <= attack_range` 判断目标：无武器/【诸葛连弩】1、【古锭刀】2。于是古锭刀可命中四座中无坐骑的原距离二目标；目标防御坐骑令对角有向距离 3，仍超出范围；来源进攻坐骑与目标防御项同时存在得 2 时可命中。`use_snatch` 仍只按候选距离等于 1，不读取武器打印范围；【酒】【桃】【无中生有】【顺手牵羊】及【过河拆桥】等原流程不新增武器规则。
- **诸葛连弩候选。** 阶段计数 mark 仍对拥有者每张提交的真实【杀】递增；无弩时非零第二张依旧在提交前拒绝且无变更，有弩时该拒绝取消，拥有者可在同一已开启阶段连续使用多张实体【杀】（各仍须手牌、目标、范围与闪响应成立），先用一张再于本阶段装备弩也立即允许继续使用。它不影响其他角色的阶段或限制，不更改【决斗】里打出的杀，不重置酒、其他牌次数；对拥有者只实现这一限制的移除，不含其他潜在装备交互。
- **古锭刀候选。** 仅在拥有者用实体普通/火/雷【杀】未取消、实际请求领域伤害之前检查目标当前手牌；为空则基础1＋酒（若有）之外再＋1，因此普通面可请求2（性质仍普通）、带酒为3，火/雷面仍保留本来性质。目标持非【闪】牌、或持【闪】但拒绝打出都仍保有手牌，不增量；打出【闪】已整张取消，不结算伤害。实体【杀】作为伤害牌并正常归弃牌。该增量绑定拥有者执行【杀】的伤害，不增强【决斗】（即使目标无手牌且伤害来自古锭刀拥有者），不成为通用修正器，不处理失去装备/防具互动或正式伤害时点。酒与武器候选增量直接相加是未冻结的原型假设。
- **运行/重放与验证。** `PrototypeAction("use_equip")` 无需新命令名即接纳真实支持武器，Trace v7 记录装备移动与递增的杀阶段计数，脚本回放两次真实杀与原局一致。新增 `tests/test_standard_military_weapons.py` 12 项（参数化按用例计）：纯支持子集/打印范围、装备真实弩、拥有者连用三杀与跨角色隔离、同阶段后用后装弩、古锭刀三杀面范围2与无手牌请求2、有手牌/拒绝闪仅1、酒叠加3、决斗不增伤、防御/进攻坐骑与范围交互及一阶段一次限制、真实 Trace v7 JSON 往返重放。原先用真实【诸葛连弩】作“不支持装备”的回归改用仍不支持的【麒麟弓】，并同步候选范围与装备错误消息。全套 **366 项**在 CPython 3.13.14 与 PyPy 3.12.15 上通过，Ruff format/check 与 ty 通过。其余九种武器、防具/宝物、替换与正式时序仍未实现；这是非正式原型增量，正式覆盖仍 **0/130**、`sgs-gate` blocked，MVP 未完成。

### 30. 候选防具首段：仁王盾/藤甲的目标无效与藤甲来向火焰增量（2026-12-18）

§29 后目标牌堆原型已能结算武器与坐骑，但所有防具仍被整体拒绝；`armor-effects.target.json` 中八卦阵需要判定/虚拟闪、白银狮子含失去装备前后回复和回复时序，不能以空效果接入。本次只接纳规范条目中为锁定、且只涉及当前原型已有事件的【仁王盾】与【藤甲】。`PROTOTYPE_RULES_VERSION` 升为 `standard_military.basic-use.prototype.v8`，Trace schema 仍为 v5、无新字段，三张装备表和四防具表的状态仍未冻结，不计正式覆盖或准入。

- **独立候选规则模块。** 新 `sgs.rules.standard_military.armor`：校验 `armor-effects.target.json` 的基线、schema、`normalized-pending-cross-review` 状态、两锁定条目的 `kind: armor`/`skill_kind: locked`、精确触发与效果。`EquippedArmor(name, invalidates_black_slash, invalidates_normal_slash, fire_damage_bonus)` 为不可变结果；`candidate_armor_names()` 仅含两真实牌名，`equipped_armor(state, player)` 要求存活玩家并检查实际装备区的实体牌，返回 `None` 或支持甲档案；未知/重复防具/死亡未知角色/不支持的已识别八卦阵或白银狮子抛 `ArmorEffectError`，不能默默当无甲。`armor_invalidates_slash` 是只读纯规则：仁王盾检查真实牌 `is_red` 为假（黑桃/梅花）的任意实体【杀】面；藤甲仅检查实体普通【杀】。几何模块只新增公开 `printed_equipment_kind` 供类别核对，不改距离/范围语义或候选表。
- **真实空槽装备。** `use_equip` 的允许名加入两防具，经实际 `move_cards` 从手牌到空 `armor` 槽，归因使用者；不耗次数、不进处理区、不询问无懈、不写酒/杀标记。防具与武器/双坐骑分别共存，同槽第二张（即使另一支持甲或同名另一实体）拒绝替换。八卦阵/白银狮子仍不能经此动作装备，且任一不支持装备残留在桌面或重复支持甲被直接注入时公开动作以 `UseRejected` 封闭。
- **提交后、询问【闪】前的目标无效。** `use_slash` 先完成既有合法性/范围/次数与酒提交记账、把【杀】移入 `processing`，随后才读取合法目标自己的候选甲：装备【仁王盾】且实体【杀】为黑则无效；装备【藤甲】且实体为普通【杀】则无效（红黑均如此，火/雷面不被此分支拦）。无效时直接把实体【杀】移入弃牌并返回新 `status="invalidated"`、`damage=None`、`response_card=None`、`targets=(目标,)`；目标即使持【闪】也不被询问且牌保留，无伤害/濒死/武器增量。次数与已消耗酒不回滚；有【诸葛连弩】者仍能在同阶段继续出下一张，无弩者仍受一次限制。红普通/红火面对仁王盾不无效；仁王盾只保护其拥有者作为目标，不保护他人；所有纯函数与真实结算测试均不作通用无效状态/防止窗口的泛化。
- **仅来向火焰伤害 +1。** 未被无效且未打出【闪】后，原伤害计算保留基础1＋酒＋古锭刀无手牌条件增量；若目标自己的甲为候选【藤甲】且性质是火焰，再直接 +1，性质不变。故酒+古锭刀+藤甲请求4并走现有原型濒死/死亡/装备收回；仅甲为2、酒+甲或古锭刀+甲为3，雷电保持1。穿戴者自己的火杀攻击别人不加伤，【决斗】中打出的杀仍只是响应、其普通1点伤害不被任何候选防具无效或修改。规范中藤甲对南蛮入侵/万箭齐发等分支当前无法由原型产生对应主动牌，故未执行；不声称群体锦囊或正式修正器已实现。加伤直接相加/确切时点只是候选假设。
- **重放与验证。** `PrototypeAction` 无新命令名；`use_equip` 接纳两真实防具，Trace v8 将真实装备移动、`invalidated` 状态、空伤害/响应及保留手牌完整写入并由 `replay_prototype` 原样重建。新增 `tests/test_standard_military_armor.py` 19 项（参数化按用例计）：候选档案/纯颜色牌面、非法状态、真实两甲装备/替换/不支持封闭；仁王黑普通及黑雷无效且不询问闪、红普通/红火照常、只保本人；藤甲红普通无效、无效仍耗酒且弩可下一击、火/雷元素请求2/1、酒/甲/古锭刀参数组合3/3/4含致命弃甲；穿戴者出向与决斗不增伤；Trace v8 JSON 往返重放。既有坐骑回归原用【仁王盾】作为不支持防具的负例改用仍不支持的【八卦阵】，武器用例的当前版本断言升 v8。全套 **385 项**在 CPython 3.13.14 与 PyPy 3.12.15 上通过，Ruff format/check 与 ty 通过。其余防具/武器/宝物、替换、正式装备与死亡时序仍未实现；这是非正式候选增量，正式覆盖仍 **0/130**、`sgs-gate` blocked，MVP 未完成。

### 31. 候选防具扩展：八卦阵可选判定、真实领域判定观察与虚拟回避（2026-12-18）

§30 后原型有共享领域 `RuleContext.judge` 与公共 `judgment` 事实，但防具只接了两条锁定无效/增量。本次进一步对规范化历史条目【八卦阵】的 `optional_trigger` 做窄候选执行，为原型首次加入“玩家可选确认 → 真实翻判定牌 → 公共事件 → 红黑分支改变后续响应”的纵向流程；它是非正式原型语义迭代，不冻结可选触发窗口，不将甲效果登记成通用技能，也不改变正式覆盖 0/130。

- **为什么由模拟层编排、规则层只做纯判断。** 共享领域 `perform_judgment` 已负责校验/供应判定牌、移入处理区、派发公共 `judgment` 事件并弃置；`RuleContext.confirm` 已有普通二选一决策，无需修改引擎或通用触发系统。`sgs.rules.standard_military.armor` 只校验模板并保持纯查询，`BasicUsePrototype.use_slash` 编排存在条件、目标拥有、确认与响应的控制流；引擎仍不知道具体牌或规则。
- **第三张候选档案。** `_catalog` 精确核对【八卦阵】`kind=armor`、`skill_kind=optional_trigger`、触发 `when_owner_needs_to_use_or_play_dodge` 及可选判定/红判虚拟闪两项效果；`EquippedArmor` 加必填布尔 `optional_judgment_evade`（八卦阵真，仁王盾/藤甲假），`candidate_armor_names` 精确含三张。新增纯 `armor_judgment_evades(armor, card)` 只对八卦阵且真实牌 `is_red` 为真；`armor_invalidates_slash` 对八卦阵三种杀面恒假。`use_equip` 允许真实八卦阵进空甲槽；仍拒绝替换、剩余真实白银狮子和支持表外装备。
- **何时问、怎样判定。** 只有目标自己装备已支持八卦阵、实体杀未被锁定甲无效且需要【闪】时，才在实体手牌响应之前通过 `RuleContext.confirm` 问目标，标签「发动八卦阵」「不发动」、reason `standard_military.prototype/bagua`。若牌堆与弃牌堆皆空则不提供无法执行的选项；处理区中已提交的杀不是判定牌来源。拒绝不调用 `judge`、不产生判定事件、不改牌堆/弃牌堆。接受才 `await RuleContext.judge(target, reason="八卦阵")`，观察到真实顶牌进入处理区、公共 `judgment` 事件（含真实牌 ID/名/花色/点数与 heart 标志）再入弃牌堆。共享判定在牌堆空而弃牌堆有牌时沿用其夹具回收重洗，不宣称正式洗牌或时机窗口。普通 `confirm` 不提交技能、不写 `InvocationRecord` 或技能 reason，不能误称正式可选触发生命周期。
- **红判虚拟闪而非空响应。** 红桃/方块红判返回 `status="evaded"`、`damage=None`、`response_card=None` 和新增原型观察 `BaguaJudgment(owner, armor_card, judgment_card, name, suit, rank, red=True, produced_evade=True)`。不要求手牌有实体闪，持有也保留；判定牌先弃、实体杀再弃，八卦阵仍留在装备区。没有伪造实体响应 CardId：`response_card` 仍仅指实际从手牌打出的牌，虚拟响应用类型化判定事实区分。实体杀提交已耗的本阶段次数与酒不返还，因此带酒红判仍清 pending 标记但不造成伤害。
- **黑判落回真实手牌路径。** 黑桃/梅花时 `red=False`、`produced_evade=False`，判定牌真实弃置但不抵消；随后仍发本来的一次实体闪询问（无实体闪则不发空决策）。打出实体闪可得到 `status="evaded"` 且 `response_card` 有值、`bagua_judgment.produced_evade=False`；拒绝或没有则照旧请求伤害，仍有古锭刀空手/酒等既有普通伤害加值。判定牌不在手牌中，判定不改变手牌，接受黑判的空手目标配酒与古锭刀可请求3点普通伤害，非致命保留甲。`bagua_judgment=None` 表示未实际执行判定，不区分拒绝、未装备或未轮到（决策日志另有拒绝记录）。
- **一次性与边界。** 每条未失效实体杀至多一次确认/一次判定，红判直接结束响应、黑判只落回原一次实体闪路径；同步 one-shot 在判定期间没有重入甲触发的入口。此非正式候选不包含通用触发栈、技能提交/取消、虚拟牌实体对象、其他需闪来源/技能、南蛮/万箭、主动甲技、替换/失去甲、白银狮子或正式装备/伤害修正器时序；【决斗】要求打出杀，不触发八卦阵。
- **兼容与验证。** `PROTOTYPE_RULES_VERSION` 升 `standard_military.basic-use.prototype.v9`（v8 保留为历史候选版本），Trace schema 仍 v5、通用封套不增字段；原型专属 outcome 现在每个 `BasicUseResult` 都含 `bagua_judgment`，旧动作/未判定为 JSON `null`，新红/黑判为完整对象，重放逐项校验。新增 `tests/test_standard_military_bagua.py` 14 项（红桃/方块配三种杀面虚拟闪并留手、黑桃/梅花空手实际受伤、拒绝不发判定并仍可拒实体闪、黑判后实际出实体闪并保留另一张、仅目标甲生效、决斗不触发、酒/古锭刀黑判伤害3、红判仍耗酒、牌堆空但弃牌堆有牌经共享回收成功判定、两堆皆空不提供确认、v9 脚本轨迹/事件/outcome JSON 往返重放与篡改 `produced_evade` 被拒）。防具原测试更新为三档案/装备/失败关闭并保留18项（旧“不支持八卦阵”参数例收敛），坐骑/武器回归同步剩余不支持真实牌白银狮子及 v9 版本。全套 **398 项**在 CPython 3.13.14 与 PyPy 3.12.15 通过，Ruff format/check 与 ty 通过；`sgs-gate` 仍 blocked、正式覆盖 0/130，MVP 未完成。

### 32. 共享领域内核：物理牌与转换牌的统一提交（2026-12-18）

§18–31 的原型把用牌、实体响应、虚拟响应和技能转换分别写在 `sgs.simulation`。这些路径无法成为正式卡牌规则的共同地基：同一张实体牌可能被印刷使用、由技能转换后使用或打出，材料也可能来自装备区，而“把牌交出去”必须与具体牌的结算解耦。本次新增生产路径 `sgs.rules.domain.cardplay`，并从 `sgs.rules.domain`、`sgs.rules.authoring` 导出；它不是又一个标准军事原型，也没有把任何候选牌或技能提升为正式覆盖。

- **值对象与两个不同操作。** `CardOperation.USE`／`PLAY` 分别表达正式术语“使用”与“打出”，不从牌名或阶段推断。`LogicalCard(name, operation, materials, source_skill=None, source_instance=None)` 记录有效牌名、操作、有序实体材料及转换归因；`virtual` 只表示是否存在来源技能。`CommittedCard(logical, moves, event_id)` 是一次成功提交的类型化观察。现有作者 provider 的历史字符串只在边界显式桥接：`USE` 请求 `"play"` 提案，`PLAY` 请求 `"respond"` 提案；不会把 `"play"` 自动当作正式“打出”，也不把任何返回提案直接视为合法。
- **实体路径严格普通。** `CommitCard(player, name, materials, operation=USE, source_skill=None, source_instance=None, reason=...)` 构造时检查稳定 ID、名称形状、非空唯一材料元组、转换归因成对性、实例及 reason，畸形意图抛 `ValueError`。活动合法性要求角色存在且存活、材料恰为一张已存在的实体牌、牌面名与声明名完全相等，并且实际位于该角色手牌。多张材料、错名、他人手牌、未知牌、死亡角色以及直接把装备区实体牌当印刷牌提交都抛 `RuleViolation`；没有“单材料就取第一张”的宽松回退。
- **转换路径重验授予、所有权与精确提案。** 转换意图必须给出成对的 `source_skill`／`source_instance`；执行时实际持有该实例且技能 ID 相等。每张材料须已知并位于该角色自己的手牌或装备区；同一材料重复在结构上就拒绝。动态 `provider` 必须存在且可调用，按正式操作取得当前提案，并在名称、有序材料元组、provider 参数、来源技能、来源实例五项全部匹配至少一项后才接受。伪造归因、转用他人或未知实例、错名/错操作、过期材料、未被当前 provider 提供的牌（例如印刷【杀】不满足武圣条件或装备牌不在武圣提案内）都不可用。没有缓存旧提案，也没有新增任何具体转换技能语义。
- **RuleBook 的所有权边界随领域合同对齐。** `RuleBook.virtual_cards` 现在把拥有者的手牌与装备区并集作为可提议材料范围，使“装备牌加手牌一起作为转换牌材料”的多材料提案能通过规则簿；仍拒绝其他角色或其他区域的牌并抛 `RuleDefinitionError`。它只放宽通用所有权校验，不凭空产生提案：provider 仍决定某张牌、当前阶段及操作是否可转换，因此夹具中的六名武将并未获得新技能效果。`RuleContext.commit_card` 是显式低层入口，不会因调用者是技能上下文而自动填写归因；`BoundPlayer.commit_card` 只在已进入的活动 Invocation 内可用，自动填入本技能的授予归因与默认理由，重新校验同一授权路径。它是显式作者动作，不是 `record_use` 的隐式后果，也不豁免外层使用次数。
- **提交是单次批量移牌与两条事实，不是完整用牌。** 可用性检查、`ActionView` 与构造均不写状态；执行在首次移动前重新校验。成功时仅调用一次引擎 `move_cards`，把全部材料按声明顺序追加至公共处理区 `processing`，再派发 `card_committed` 事实。因此轨迹先有引擎自身的 `cards_moved`，再有带同一归因的 `card_committed`；事件载荷记录玩家、有效牌名、操作、材料 ID、是否虚拟及来源实例（实体事实的来源牌为材料，转换事实不伪造实体来源牌）。`CommittedCard.moves` 是这次批量移动的真实前后区域/索引；公开 `ActionView("commit_card", ...)` 只给出声明、材料数量和归因，不列出可能来自隐藏手牌的材料 ID；完整内部轨迹仍可用于审计与重放。`available()` 失败或移动前 `RuleViolation` 不产生状态/记录；批量移牌本身原子，但监听者在 `cards_moved` 中可继续改变局面，移动后的监听器异常也不被此操作伪装成回滚，返回值只描述提交本身。
- **刻意不包含的语义。** 本操作不选择目标、不询问响应、不建立结算栈、不处理无懈、不造成伤害、不执行牌面效果、不自动弃置处理区、不写 `card_used` 或技能次数、不检查阶段/距离/次数，也不把处理区当作正式暂存区合同。它只回答“这个角色此刻能否把哪些物理材料作为哪张逻辑牌提交，以及提交留下了什么事实”。正式牌名目录、牌面定义、使用请求与合法目标/费用、完整结算、最终去向和 winner/turn 规则仍须由正式规则包实现并经冻结证据验证。
- **验证与现状。** 新增 `tests/test_card_commit.py` 35 项（参数化按用例计），覆盖实体提交惰性与单批移动、16 种构造非法值、7 种实体/角色拒绝、真实关羽 provider 的武圣 `USE`/`PLAY` 精确归因与阶段变化、7 种伪造转换拒绝、装备区加手牌多材料跨区提交、规则簿越区拒绝及真实 `BoundPlayer` 主动技显式提交。全套 **433 项**在 CPython 3.13.14 与 PyPy 3.12.15 上通过，Ruff format/check、ty 通过。该增量属于核心引擎/领域生产代码，不计入 130 条正式规则义务；S0 仍未冻结，原型仍是 v9，正式覆盖 **0/130**、`sgs-gate` blocked，MVP 未完成。

### 33. 正式规则层出牌阶段基本牌生产实现首段（2026-12-18，已被 §34 扩展；仍未准入）

§32 解决了逻辑牌如何提交，但实际结算仍只在 `sgs.simulation.BasicUsePrototype`。本次新增 `sgs.rules.standard_military.basic`：它是规则层的生产代码，只依赖引擎、领域操作与公开契约，不导入模拟原型、夹具规则簿、策略实现或记录器；输入是 `build_target_deck()` 的真实 161 张目标牌面。它仍是封闭的窄实现，不是完整标准军事规则包，不能用于正式实验或强度报告。

- **实现边界。** `BasicCardRules` 持有真实 `GameRuntime` 与 `RuleContext`，不维护影子局面。`use_slash` 只接受当前角色自己在已进入的出牌阶段从手牌使用实体普杀/火杀/雷杀，目标须为另一名存活且体力为正的角色、基础存活座次环距离为 1。三种牌面共用每回合一张的计数；牌面决定领域普通/火/雷电伤害性质，基数 1。目标只可用手牌中的真实实体【闪】经可选询问响应；选择打出时它作为独立的 `CardOperation.PLAY` 逻辑牌提交，之后响应的【闪】先弃、实体【杀】再弃，无伤害。拒绝或无【闪】则通过共享领域伤害操作请求非致命伤害，实体【杀】结算后弃置。未以黑红色、装备、技能、属性连环或改判修正这一基本切片。
- **【酒】与【桃】。** `use_wine` 实现法①：出牌阶段每回合一次，实体【酒】提交并结算弃置后，为此后本回合下一张已提交的【杀】增加 1 点基础伤害；即使该【杀】被【闪】抵消也消耗，跨回合未用则失效。`use_peach` 只实现出牌阶段对存活且已受伤的自己回复 1；满体力、死亡、非本人出牌阶段或错误实体牌均在提交前拒绝。这里不实现濒死求桃、他人桃、酒法②、替换/重铸或任何其他牌。
- **真实提交与记账。** 每张有效牌（含响应的【闪】）都用 §32 `RuleContext.commit_card` 从手牌进入公共处理区并留下 `cards_moved`、`card_committed`；牌在自身效果结算后由规则的明确收尾移入弃牌堆。选择仍由正常策略接口从公开观察与不透明选项作答；生产规则不依赖某套演示策略。使用次数保存在引擎标记中，由玩家、回合号与规则键隔离；在提交前进行合法性校验，拒绝时不移动牌、不扣次数、不消耗待发【酒】、不产生记录。提交后若响应者拒绝决策或异常，先前已提交的使用保留，遗留处理区牌使此封闭切片后续调用直接失败而非悄悄恢复或重复使用。
- **不冒充完整牌的诚实拒绝。** 规则簿当前无对应正式牌面/技能定义，因此本切片明确拒绝：任何已授予技能、装备区/判定区/移除区有牌、入口处理区非空（未完成结算）、致死伤害请求、转换牌、其他基本牌或多目标响应。致命【杀】在提交前拒绝，因为正式濒死/死亡窗口尚未实现；不借用夹具默认救援冒充正式结果。这些限制说明它实现了可运行的基础出牌路径，却尚未覆盖任何完整牌的全部交互义务。
- **验证与门禁。** 新增 `tests/test_standard_military_basic_rules.py` 18 项（参数化按用例计）：三实体杀面类型化伤害与轨迹提交载荷、实际实体【闪】独立打出并保留其余手牌、拒绝响应的实体保留与受伤、实际阵亡者从距离环移除及无可询问对象、三面共限与下一回合重置、酒蓄伤/叠加/被闪消耗/未用过期、受伤与满血桃、各阶段/归属/目标/致死拒绝零写入、装备/技能/遗留处理区封闭。测试自建空规则簿的生产运行时，调用路径不进入模拟原型。全套 **451 项**在 CPython 3.13.14 与 PyPy 3.12.15 通过，Ruff format/check、ty 通过。S0 仍未冻结、正式覆盖仍 **0/130**、`sgs-gate` blocked，MVP 未完成。


### 34. 生产濒死救援与确认死亡首段（2026-12-18，尚未准入）

§33 的规则层切片曾把致死伤害在提交前拒绝，因而连基本【杀】的致命结果和【桃】法②/【酒】法②都不可执行。本次新增 `sgs.rules.standard_military.dying.resolve_basic_dying` 并注入 `BasicCardRules` 的真实 `RuleContext(dying=...)`；它不导入模拟层 `resolve_basic_dying`，而是独立使用生产领域操作实现狭窄的濒死链。

- **入口与顺序。** 类型化伤害把目标体力降至非正后，由领域 `RuleContext.resolve_dying` 调用该生产档案。它要求目标仍存活、体力非正且存在存活的当前回合角色作为响应锚点。首个窗口从当前回合角色起按存活角色座位升序循环；仍有人的窗口完整走完而无人实际使用救援牌才确认死亡。生产档案派发 `dying.enter` 与领域伤害自身的类型化窗口；发生救援时记录实际牌与领域 `RecoveryOutcome`。
- **真实响应牌与重启规则。** 每名活着的回应者若手牌中有实体【桃】，可经公开不透明选项选择一张或明确拒绝；只有濒死者本人还可用实体【酒】法②，不会把酒提供给其他回应者。不是当前出牌阶段、没有受伤的本人等限制不错误套用于救援响应；包括伤害来源在内的存活角色均可救敌。被选牌先经共享 `CommitCard` 作为普通逻辑牌使用进入处理区，随后通过领域 `recover_health` 实际恢复1点（体力为0或负数时也可），最后才从处理区结算至弃牌。若仍非正，新窗口从刚实际用牌的回应者重新开始，因此同一人可连续用自己的下一张合法牌；若恢复为正，立即结束并保留其余手牌。
- **拒绝、死亡与清理。** 明确拒绝或没有合法牌不会消耗牌或伪造使用；窗口耗尽仍非正时调用共享低层 `die` 标记死亡、把死者手牌（含未使用的救援牌）作为一批弃置并发 `death`；该档案不处理身份奖惩、胜负或死亡技能。原【杀】仍处于处理区，伤害流程返回后由其原使用流程结算至弃牌，因此轨迹保留真实先后。`DamageOutcome` 分开受伤直接结果与最终结果：例如1体力目标吃酒杀后 `hp_after_application=-1`，两次桃救回后 `hp_after_resolution=1` 且 `dying.rescues` 有两项；拒绝时最终为0且 `alive_after_resolution=False`。
- **仍然封闭且不计覆盖。** 只实现实体【桃】广谱救援、濒死者实体【酒】自救、领域伤害后的确认死亡；不含技能救援或改判、其他急救牌、身份死亡后果/终局、正式优先级或主动【桃】法①/【酒】法①的其余边界修正（仍仅 §33 的范围）。技能/装备等未实现桌面仍整体拒绝，正式濒死/死亡义务并没有因该生产切片完成冻结。新增4项规则测试覆盖濒死者酒自救的真实消耗/归因与恢复、酒杀降至−1后由其他角色连续两张桃救回、伤害来源用桃救目标、双方拒绝后目标资源随死亡弃置且攻击者未用桃保留。全套 **455项** CPython 3.13.14、PyPy 3.12.15通过，Ruff/ty通过；正式覆盖仍 **0/130**、S0未冻结、MVP未完成。

### 35. 生产规则层锦囊【无中生有】与嵌套【无懈可击】抵消链首段（2026-12-18，尚未准入）

§33–34 让规则层只执行基本牌和狭濒死；【无懈可击】与锦囊结算仍只存在于模拟原型。本次新增 `sgs.rules.standard_military.tricks`，把首条锦囊及其生效前抵消链放进规则层生产模块，仍不导入模拟原型或夹具规则簿，不改变 S0 与门禁。

- **共享封闭守卫。** 抽出 `sgs.rules.standard_military.play.ClosedPlayRules`，把 §33 切片中的桌面检查、出牌阶段实体牌检查与按命名空间写原因的弃牌收尾集中为共享基类；`BasicCardRules` 与 `TrickCardRules` 各自保留 `BasicRuleViolation`／`TrickRuleViolation`，共用真实 `RuleContext`（含生产 `resolve_basic_dying` 注入）、`_require_supported_table`、`_require_play_card` 与 `_discard`。拒绝条件不变：未进入当前玩家、任何玩家有技能授予、处理区非空、任一玩家装备/判定/移除区有牌；既有基本牌拒绝信息与测试保持通过。
- **【无中生有】。** `TrickCardRules.use_insight(user, card)` 只接受存活使用者在本人已进入出牌阶段从手牌使用的实体【无中生有】，且提交前牌堆已有至少两张牌（即使随后会被无懈也拒绝；短牌堆不回收弃牌堆）。合法请求先经 `RuleContext.commit_card` 以 `CardOperation.USE` 进入公共处理区，返回 `TrickUseOutcome`：`DRAWN` 携带真实摸到的顶两张 ID，`NULLIFIED` 不摸牌；两种结果都在自身流程结束后把实体【无中生有】移入弃牌堆，公开目标按牌面视为使用者本人（`targets=(user,)`）。
- **嵌套无懈窗口。** `_resolve_nullification(target_card)` 要求目标仍在处理区且存在存活当前回合角色。每层从当前回合角色起按存活座位升序（候选逆时针）遍历所有存活角色（含使用者），只把该角色自己手牌里牌面为【无懈可击】的实体牌作为一次 `Optional(Options(...))` 的不透明候选，标签 `使用{describe(牌)}`；没有者不发空询问，明确拒绝不移动牌。首个被合法解码的实际承诺经 `commit_card` 作为又以 `target_card` 为目标的普通使用进入处理区，并立即递归打开针对它的新窗口（新窗口仍从当前回合角色开始，外层不续问）；递归返回后该无懈按是否被内层有效抵消得出 `effective`，再从处理区进入弃牌堆。无承诺绕完一圈则该层目标未被抵消。返回 `(canceled, uses)`：`canceled` 表示本层承诺的无懈是否最终对目标生效，`uses` 按承诺先后（外到内）列出 `NullificationUse(user, card, target_card, effective)`；结算与弃牌严格最内层先。
- **结果与失败。** 最外层有效无懈取消【无中生有】：不摸牌、不产生 `cards_drawn`，无懈先弃、原锦囊后弃；否则经 `RuleContext.draw_with_recycle` 真实摸顶两张（提交前已保证牌堆足够，故不触发回收），每张已提交牌恰进弃牌堆一次、处理区清空。策略给出伪造句柄时由引擎记 rejected 决策并抛 `DecisionRejectedError`；已提交的牌不回滚并留在处理区，使该封闭切片后续输入以“处理区非空”拒绝。没有显式中断/回滚协议。
- **仍然封闭且不计覆盖。** 其他锦囊（决斗、过河拆桥、顺手牵羊等）、多目标逐目标无懈、技能无懈/改判、国战无懈与其他版本、延时锦囊/判定、装备、短牌堆洗牌回收、正式优先级/响应顺序冻结均不实现；生产规则层仍只有基本牌、狭濒死与这一条锦囊路径。
- **验证与门禁。** 新增 `tests/test_standard_military_tricks.py` 24 项：无懈未持有者时真实顶两张与提交事实；单无懈取消、不动牌堆、隐私观察与不透明标签、接受/拒绝决策；持牌者按座位序拒绝；当前回合角色锚定与绕环；两层链恢复摸牌且内层先弃；三层链交替生效与后进先出弃牌；使用者无懈自己的锦囊；多张无懈只显示本人手牌且嵌套窗口重新提供剩余牌；外层拒绝者在嵌套窗口改变主意；被取消后同一运行时按酒→无中生有→杀的跨切片顺序且不消耗酒/杀次数；外层和嵌套伪造答案后的失败封闭；短牌堆、错误阶段/玩家/牌面/牌 ID/死者与未实现桌面特性在提交前拒绝；弃牌堆/牌堆中的无懈不触发决策。全套 **479 项**在 CPython 3.12.9（仓库 `.venv`）通过，本环境未安装 PyPy 未复跑；Ruff format/check、ty 通过。正式覆盖仍 **0/130**、S0 未冻结、`sgs-gate` blocked、MVP 未完成。

### 36. 生产规则层【决斗】轮替打出【杀】首段（2026-12-18，尚未准入）

§35 只让生产规则层执行【无中生有】与无懈链。本次在 `sgs.rules.standard_military.tricks` 增加 `TrickCardRules.use_duel`，把首条具目标锦囊及其轮替响应放进生产模块，继续不导入模拟原型或夹具规则簿。

- **提交与无懈。** 只接受存活使用者在本人已进入出牌阶段从手牌使用的实体【决斗】，目标是另一名存活且体力为正的角色，无距离限制；不合法请求在提交前零写入拒绝。合法请求经 `commit_card` 以 `CardOperation.USE` 进入处理区并复用 §35 的 `_resolve_nullification`：最外层有效无懈整场取消，不询问任何【杀】、不造成伤害，无懈先弃、原锦囊后弃，返回 `NULLIFIED` 与 `targets=(target,)`。
- **轮替打出【杀】。** 未被取消时目标先答、双方交替：当前回应者只被提供自己手牌中的实体普通【杀】／【火杀】／【雷杀】（三者同属杀面）作为 `Optional(Options(...))` 不透明候选，标签 `打出{describe(牌)}`；没有候选不发空决策，明确拒绝保留全部手牌。实际打出的实体【杀】先经 `commit_card(..., operation=CardOperation.PLAY)` 作为独立“打出”进入处理区，再立即从处理区移入弃牌堆，之后才询问另一名参与者（其他存活角色不被询问）。
- **失败伤害与流程收尾。** 第一个未打出（无候选或拒绝）的参与者保留其全部手牌，作为回应者受到另一方造成的恰好1点普通伤害，牌为仍在处理区的实体【决斗】；`DamageOutcome` 不另带来源，调用者从 `damage.before`／`damage.after` 的类型化事件读取真实 `source`／`target`。目标先未打出时来源为使用者；目标打出后使用者未打出时来源为目标、受伤者为使用者；`TrickUseOutcome` 仍以原使用者为 `user`、原目标为 `targets`，`duel_slashes` 按实际打出顺序列出 `DuelSlash(player, card)`。伤害结算经 `ClosedPlayRules.context` 注入的生产 `resolve_basic_dying` 处理致命与救援（同 §34）；伤害流程返回后无论是否致死都把实体【决斗】从处理区移入弃牌堆。
- **打出不是使用。** 决斗中实际打出的【杀】不写生产基本牌切片的每回合次数，不读取或消耗【酒】法①的待发蓄伤；【决斗】伤害固定请求1点普通性质，不因打出的火杀/雷杀面改变，也不被已蓄【酒】加成。测试覆盖同一运行时按【酒】→【决斗】→【杀】的顺序正常结算。
- **失败封闭与不计覆盖。** 策略伪造【杀】响应由引擎记 rejected 决策并抛 `DecisionRejectedError`，已提交的【决斗】留在处理区不回滚，使后续请求以“处理区非空”拒绝。仍不含其他锦囊、装备、判定、技能、属性伤害/连环、多目标、不同【决斗】版本、正式时序或正式覆盖。
- **验证与门禁。** `tests/test_standard_military_tricks.py` 新增与【决斗】相关的 21 项：目标无杀即受1点普通伤害且无空决策、来源事件事实与实体弃置；目标出杀后使用者无杀受伤、来源为目标且打出的杀是独立 `PLAY` 提交；双方轮替至目标再次失败；普通/火/雷三面都可打出且伤害仍普通；目标只看到自己手牌的三面杀与不透明选项、拒绝保留全部牌；无懈取消整场决斗不问杀不造伤；两层无懈链恢复决斗与后进先出弃牌；决斗打出杀不耗每回合次数或【酒】、决斗伤害不被【酒】加成；伪造【杀】响应后的失败封闭；致死伤害进入生产濒死救援后仍弃置【决斗】；8种非法阶段/玩家/目标/牌面/牌 ID 拒绝零写入；无基础距离限制。全套 **500 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff format/check、ty 通过；正式覆盖仍 **0/130**、S0 未冻结、`sgs-gate` blocked、MVP 未完成。

### 37. 领域牌使用与效果身份：CardUse／CardEffect（2026-12-18，尚未准入）

§32–36 让生产规则层可以提交逻辑牌、结算无中生有/决斗并让无懈可击以实体牌 ID 为目标。这留下两个问题：无懈可击抵消的应是待结算的牌效果，而不是某张实体牌（多张材料或虚拟牌没有单一实体 ID，多目标锦囊还按目标分别生效）；每次使用也没有独立于提交事件的稳定身份。本次进入统一结算模型方向的首段，只新增领域身份与生命周期，不新增牌面。

- **值类型。** `sgs.contracts.ids` 新增 `CardUseId`／`CardEffectId`。新模块 `sgs.rules.domain.carduse` 定义不可变 `CardUse(id, logical, user, targets)` 与 `CardEffect(id, use, target, order, target_effect)`：普通效果按 `target` 玩家与使用内序号 `order` 标识；抵消效果（如无懈可击）无玩家目标，以 `target_effect` 指向被抵消的待结算效果；`target` 与 `target_effect` 恰有其一。`CardUse.targets` 按结算顺序记录玩家目标，无玩家目标时为空；到 Resolution 为止暂不带父级因果链。
- **运行时台账。** `CardUseLedger` 经 `RuleContext.card_uses` 按运行时懒挂载（`card_use_ledger`），确定性分配递增 ID，记录使用与效果并维护 pending 集合；`open_use`、`open_effect`、`close_effect`、`is_pending`、`use`、`effect` 校验未注册使用/目标、重复关闭、非 pending 抵消目标与非法输入。它只是领域簿记，不复制牌区/体力，也不移动牌或伪造事件；关闭效果后不能再被无懈可击指向。
- **生产锦囊切片迁移。** `TrickCardRules` 在每次成功 `commit_card` 后打开 `CardUse` 与 `CardEffect`：无中生有对使用者本人一个效果；决斗对目标一个效果；无懈可击使用无玩家目标，其抵消效果以 `target_effect` 指向被反对的待结算效果，并立即递归打开针对该抵消效果的新窗口。`_resolve_nullification(target_effect: CardEffect)` 先验证效果仍 pending，再按名称显示提示（从台账中该效果的 `CardUse.logical.name` 读取）。窗口结束后关闭对应效果；策略拒答/伪造异常时不关闭（结算未完成、处理区有牌，切片继续封闭）。
- **结果可观察。** `TrickUseOutcome` 新增 `use: CardUse` 与 `effects: tuple[CardEffect, ...]`；`NullificationUse` 改为 `(user, card, effect: CardEffect, effective)`，被抵消目标通过 `effect.target_effect` 读取；外层锦囊目标效果 ID 与嵌套无懈效果链可从结果直接核验。既有 45 项锦囊测试更新为效果身份断言，新增 2 项顺序使用/同构确定性测试与 `tests/test_card_use.py` 5 项台账单测。
- **边界与方向。** 本次只落地身份与 pending 生命周期；尚未实现 `CardRequest` 响应候选统一、`Resolution` 作用域与因果父链、`RuleQuery`、作用域化规则状态、结算栈/回滚或 `card_committed` 载荷变更，也不改变 S0 冻结与覆盖门禁。全套 **507 项** CPython 3.12.9 通过（本环境无 PyPy 未复跑），Ruff/ty 通过；正式覆盖仍 **0/130**、`sgs-gate` blocked、MVP 未完成。

### 38. 统一响应请求 CardRequest（2026-12-18，尚未准入）

§35–37 的四个响应窗口各自实现了“查手牌→生成 Optional→校验→提交”，玩法相似但代码分散，且以后武圣、龙胆、八卦阵等转化或尝试型响应还要逐处修改。本次把物理手牌的响应请求抽成领域操作，未新增牌面。

- **请求值。** `sgs.rules.domain.cardrequest.CardRequest(player, names, operation, prompt, options_prompt, label_prefix, reason, commit_reason=None)` 不可变并校验：玩家 ID 为非布尔整数、`names` 为非空名称 frozenset、`operation` 为 `CardOperation`、提示/选项提示/标签前缀/原因非空、`commit_reason` 为 None 或非空字符串；`commit_reason` 省略时沿用 `reason`。
- **执行。** `request_card(ctx, request)` 与 `RuleContext.request_card(request)` 只在请求玩家当前手牌中查找印刷牌名属于 `names` 的实体牌：没有候选时不询问直接返回 `None`；有候选时构造 `Optional(prompt, Options(options_prompt, ...))`，标签 `{label_prefix}{describe(牌)}`，以 `reason` 请求既有选择；拒绝返回 `None`；选中后重新校验仍为同一可候选实体并仍在该玩家手中，再经 `commit_card` 用所求 `operation` 与 `commit_reason` 提交，返回真实 `CommittedCard`。伪造/过期答案由引擎拒绝或抛 `RuleViolation`，不移动牌；已接受响应不因后续失败回滚。
- **四处响应迁移。** 生产基本牌切片目标的实体【闪】、生产濒死救援的实体【桃】／濒死者【酒】法②、生产锦囊无懈可击窗口的实体【无懈可击】、决斗中双方实际打出的【杀】／【火杀】／【雷杀】都改用同一 `CardRequest`；决策原因、选项提示/标签、`USE`／`PLAY` 操作与提交原因均保留，濒死救援的提交原因统一为 `standard_military.basic/dying-rescue`（此前带具体牌名）。行为与既有 507 项测试一致。
- **范围与下一步。** 本切片只处理请求者自己手牌里的物理牌；转化牌（武圣、龙胆）、虚拟牌、八卦阵式需要先判定的尝试型候选与技能提供的响应生成器仍是 `CardRequest` 之外待扩展的 provider 语义。未实现提交边界（Prepare/Commit/Resolve）、`RuleQuery`、`Resolution` 或作用域化规则状态。
- **验证与门禁。** 新增 `tests/test_card_request.py` 8 项：构造校验、无候选不询问、拒绝保留牌、接受提交与原因、默认提交原因、只提供本人匹配物理牌与公开标签/隐私、伪造拒绝、生产响应迁移后的决策/提交原因。全套 **515 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/ty 通过；正式覆盖仍 **0/130**、S0 未冻结、`sgs-gate` blocked、MVP 未完成。

### 39. 提交点钩子：规则记账先于触发窗口（2026-12-18，尚未准入）

架构复审指出：`basic.py` 在 `await commit_card(...)` 返回之后才写 `slash_used`／`wine_pending`／`wine_used`，而共享提交内核在返回前已经派发 `cards_moved` 与 `card_committed` 并运行触发链，因此触发窗口能观察到尚未扣除次数、尚未消耗【酒】的中间状态。本次只修正这一提交边界，不新增牌面。

- **引擎拆分。** `GameRuntime.move_cards` 拆为 `apply_card_move(cards, to, reason=..., placement=...)`（仅执行原子移牌并记录状态差，不派发事件）与 `dispatch_card_move(moves, to, reason=..., actor=..., source_skill=...)`（按原载荷与目标派发 `cards_moved`）；`move_cards` 组合两者，外部行为与既有轨迹不变。
- **领域提交点。** `CommitCard` 新增可选字段 `on_commit: Callable[[], None] | None`（`compare=False`、`repr=False`，构造时校验可调用或 `None`，不进入 `ActionView` 与序列化）；`RuleContext.commit_card` 透传该参数。执行顺序固定为：校验材料归属与提案 → `apply_card_move` 将材料移入处理区 → 同步调用 `on_commit` → `dispatch_card_move` 派发 `cards_moved` → 派发 `card_committed`。构造/可用性/执行前校验失败时不移动、不调用钩子、不产生记录。钩子只用于规则内部同步记账，不得挂起或抛出。
- **基本牌切片迁移。** `BasicCardRules.use_slash` 的 `slash_used` 加一与已用【酒】的 `wine_pending` 清零、`use_wine` 的 `wine_used` 加一与 `wine_pending` 置为下一回合标记都移入 `on_commit` 闭包；成功提交后不再于 `await` 之后补写。`use_peach` 无提交点记账。
- **边界。** 本次落地的是一次提交的写入与派发分离，不是完整三阶段 `Prepare/Commit/Resolve` 对象、结算栈或失败回滚；`Resolution` 作用域、`CardRequest` provider 扩展、`RuleQuery`、作用域化规则状态仍未实现，`card_committed` 载荷与 S0 门禁不变。
- **验证与门禁。** `tests/test_card_commit.py` 新增 1 项验证钩子看到材料已移动且尚无任何事件记录、失败提交跳过钩子、相等与描述忽略钩子，并在构造校验表加入非可调用钩子；`tests/test_standard_military_basic_rules.py` 新增 `MarkProbe` 触发源与 2 项验证：使用【酒】的 `cards_moved`/`card_committed` 窗口已见 `wine_used=1` 与 `wine_pending=次回合`，使用【杀】的所有触发窗口都已见 `slash_used=1` 且 `wine_pending=0`。全套 **519 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。

### 40. 生产规则层【南蛮入侵】多目标逐目标无懈与响应（2026-12-18，尚未准入）

此前生产锦囊切片只有单目标或无玩家目标效果，尚不能验证“一次使用、多个目标各有效果与各自无懈窗口”的结算路径。本次在同一封闭生产桌面加入实体【南蛮入侵】，复用 `CardRequest`、`CardUse`／`CardEffect` 与提交点，不新增领域 API 或牌面外能力。

- **目标与提交。** `TrickCardRules.use_savage(user, card)` 先走共享封闭守卫与出牌阶段实体牌检查；目标为所有其他存活角色，按存活座次从使用者之后的下一个存活座位起环绕排列（跳过死者），没有其他存活角色时在提交前拒绝。实体【南蛮入侵】经共享内核 `CommitCard` 进入处理区，打开一个 `CardUse`（`targets` 按结算顺序）并为每名目标按 `order=0..n-1` 依次打开独立待结算 `CardEffect`；不使用任何“整张锦囊全局取消”的语义。
- **逐目标无懈。** 每名目标的待结算效果在自身结算前打开一次与既有实现相同的嵌套【无懈可击】窗口（从当前回合角色起按存活座次升序询问）；有效无懈只取消该目标的效果，记入 `outcome.nullifications` 且其抵消效果 `target_effect` 指向该目标的 `CardEffect.id`。被取消的目标不询问【杀】、不受伤，其余目标继续各自窗口与结算；链式无懈的内层先行弃置与有效/失效规则不变。
- **未取消目标的响应与伤害。** 目标经统一 `CardRequest` 只查看自己手牌中牌名属于【杀】／【火杀】／【雷杀】的实体牌（无候选不询问，拒绝保留手牌）；实际打出时以 `CardOperation.PLAY` 提交入处理区并立即弃置，不写每回合【杀】次数、不消耗或触发【酒】。未打出或拒绝的目标保留手牌，由使用者经 `RuleContext.damage` 造成 1 点普通伤害（`card` 为【南蛮入侵】实体牌，致命时进入注入的生产濒死档案）。某个目标死亡不阻止后续目标结算；全部目标完成后【南蛮入侵】自身才弃置。
- **结果类型。** 新增不可变 `SavageTargetOutcome(target, effect, canceled, slash=None, damage=None)` 与 `SavageUseOutcome(status, user, targets, committed, use, effects, results, nullifications)`；`TrickUseStatus` 增加 `RESOLVED`。伪造【杀】回答仍由引擎记拒绝并抛错，已提交牌不回滚并留在处理区使切片封闭。
- **边界。** 仍只支持空规则簿、无技能、无装备/判定/移除区牌的封闭桌面与物理手牌响应；未实现【万箭齐发】等其余多目标锦囊、按目标逐次的正式时序合同、技能无懈/转化响应、`RuleQuery`、`Resolution` 作用域或作用域化规则状态，不改变 S0 未冻结与覆盖门禁。
- **验证与门禁。** `tests/test_standard_military_tricks.py` 新增 18 项：三名目标依次受伤与弃置、跳过死者并环绕目标顺序、三种实体【杀】面作为 `PLAY` 打出与私有候选标签、拒绝保留【杀】而另一目标打出、单目标无懈只取消该目标、两名目标各自独立无懈窗口、嵌套无懈恢复目标而后续目标继续、Savage 伤害与打出【杀】不占【杀】次数且不消耗/受益【酒】、致命伤害进入生产濒死并继续剩余目标、伪造回答拒绝后保持封闭、六类非法请求提交前零写入。全套 **537 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。

### 41. CardRequest 转化候选：规则来源 view-as 提案（2026-12-18，尚未准入）

§38 的 `CardRequest` 只筛选请求玩家手牌中的实体牌，武圣、龙胆等把其他牌当作所需牌名的响应仍无法进入统一响应窗口。本次把已存在的技能授予与 `RuleBook.virtual_cards` 提案接入候选生成与提交，不新增牌面或技能效果。

- **候选顺序与来源。** `request_card` 先按手牌顺序收集牌面名属于 `request.names` 的实体手牌（`source_skill=None`），再在规则来源提供可调用 `virtual_cards` 时按 `CardOperation` 映射（`USE`→`play`、`PLAY`→`respond`）调用 `virtual_cards(state, player, use)`，只保留牌名属于 `request.names` 的提案并按 `(name, materials, source_skill, source_instance)` 去重。没有规则来源或没有授予时只有实体候选；完全没有候选时不打开决策直接返回 `None`。
- **公开标签。** 实体候选标签保持 `{label_prefix}{describe(card)}`；转化候选标签为 `{label_prefix}{describe(material)}+…（视为{name}）`，多材料按提案顺序以 `+` 连接。选项句柄依旧不透明，内部载荷为不可变 `_Offer(name, materials, source_skill, source_instance)`，公开观察只包含请求玩家自己的牌与标签。
- **Fail-closed 校验。** 对规则来源返回的转化提案，`request_card` 重新核对操作一致、牌名非空、材料为非空且不重复的已知牌并在请求玩家手牌/装备区内、授予归因含非空 `source_skill` 与非负整数 `source_instance`；畸形提案抛 `RuleViolation` 且不移动牌。标准 `RuleBook.virtual_cards` 已先行校验，此层保证自定义触发来源也不会泄露外区材料或产生无效选项。
- **选中与提交重验。** 策略答案必须对应本次提供的某个候选，否则抛 `RuleViolation`；选中后统一经 `RuleContext.commit_card` 提交：实体沿用牌面名、单材料和 `USE`/`PLAY` 操作，转化则传入 `_Offer` 的全部材料、精确 `source_skill`／`source_instance` 与同一操作。`CommitCard` 在提交点重验授予仍存在、材料仍在己方手牌/装备区且 provider 当前仍精确提供该提案，因此提案生成后授予被移除等变化会在移动前拒绝；策略答案已记录但提交失败不写事件、不回滚也不移动。提交原因默认取 `request.reason` 或显式 `commit_reason`。
- **边界。** 本次只支持由实体材料转化的 view-as 响应提案；无实体材料的纯虚拟牌、需要先判定的尝试型响应（如八卦阵判定后虚拟【闪】）、provider 在响应窗口中追加后续选择或技能主动发起响应仍不在模型内。生产基本牌与锦囊切片继续整体拒绝带技能授予的桌面，故其现有物理响应行为不变；不改变 S0 未冻结与覆盖门禁。
- **验证与门禁。** `tests/test_card_request.py` 新增 4 项：真实关羽武圣在【杀】的 `PLAY` 请求中与实体【杀】并列提供红牌转化选项并以武圣授予归因提交、`USE`/`PLAY` 操作选择对应 `play`/`respond` 提案且出牌阶段条件生效、测试 provider 用装备+手牌两张材料转化【桃】并按材料顺序原子提交、候选生成后撤销授予在提交时被拒且零写入。全套 **541 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。

### 42. 生产规则层【桃园结义】含使用者的多目标回复（2026-12-18，尚未准入）

§40 的【南蛮入侵】只覆盖“所有其他角色”的伤害型多目标效果；本次加入实体【桃园结义】，验证包含使用者本人的多目标回复、满血目标的空结算与逐目标无懈。

- **目标与提交。** `TrickCardRules.use_peach_garden(user, card)` 走共享封闭守卫与出牌阶段实体牌检查；目标为提交时所有存活角色，按存活座次从使用者本人起环绕排列（含使用者、跳过死者）。即使所有目标均已满血也允许使用，不要求有受伤目标。实体【桃园结义】经共享 `CommitCard` 进入处理区，打开一个 `CardUse`（`targets` 按结算顺序）并按 `order=0..n-1` 依次为每名目标打开独立 `CardEffect`；持牌数或目标合法性不满足时提交前零写入拒绝。
- **逐目标无懈与回复。** 每个目标效果在结算前打开一次与既有实现相同的嵌套【无懈可击】窗口（从当前回合角色起按存活座次升序），有效无懈只取消该目标的回复并记入 `outcome.nullifications`（`target_effect` 指向该目标的 `CardEffect.id`）；其余目标继续各自窗口。未取消的受伤目标经 `RuleContext.recover_health(target, 1, actor=user, reason="standard_military.tricks/Peach-Garden recovery")` 回复 1 点体力并产生 `RecoveryOutcome` 与 `healed` 事件；未取消的满血目标合法且不调用回复领域操作、不产生 `healed` 事件，结果中 `recovery=None`。全部目标结算完成后【桃园结义】自身才弃置。
- **结果类型。** 新增不可变 `PeachGardenTargetOutcome(target, effect, canceled, recovery=None)` 与 `PeachGardenUseOutcome(status, user, targets, committed, use, effects, results, nullifications)`，`status` 使用既有 `TrickUseStatus.RESOLVED`。
- **边界。** 仍只支持空规则簿、无技能、无装备/判定/移除区牌的封闭桌面与物理手牌；未实现其他回复/多目标锦囊（如【五谷丰登】）、延迟锦囊、技能回复强化、`RuleQuery`、`Resolution` 作用域或作用域化规则状态，不改变 S0 未冻结与覆盖门禁。
- **验证与门禁。** `tests/test_standard_military_tricks.py` 新增 9 项：用户与两名其他目标按序回复并跳过满血目标、从使用者起环绕且跳过死者、全员满血仍合法无回复、单目标无懈只取消该目标回复、五类非法请求提交前零写入。全套 **550 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。

### 43. 基本牌生产切片接入 CardUse／CardEffect 身份（2026-12-18，尚未准入）

§37 只为生产锦囊切片接入了 `CardUse`／`CardEffect`，基本牌切片的【酒】【杀】【桃】仍没有使用/效果身份。本次补齐同一封闭切片内三类基本牌的牌使用身份，不新增结算规则。

- **身份创建与关闭。** `BasicCardRules.use_wine`、`use_slash`、`use_peach` 在共享 `CommitCard` 成功后经 `RuleContext.card_uses` 打开 `CardUse`：【酒】与【桃】以使用者为唯一目标，【杀】以目标角色为唯一目标；随后打开一个 `CardEffect(use, target=目标, order=0)`。效果在对应流程完成时关闭：【酒】立即关闭后弃牌；【桃】在 `recover_health` 返回后关闭并弃牌；【杀】在目标的实体【闪】响应与领域伤害（含致命濒死）返回后关闭，被【闪】抵消的路径同样关闭效果并先弃置【闪】再弃置【杀】。
- **结果可观察。** `BasicUseOutcome` 新增必填字段 `use: CardUse` 与 `effects: tuple[CardEffect, ...]`（位于既有默认字段之前，所有构造方均为本模块关键字传参）；`use.logical == committed.logical`，`use.targets` 与 `effect.target` 反映该牌的公开目标。被【闪】抵消时 `response` 仍是独立的 `CardOperation.PLAY` `CommittedCard`，本次不为物理“打出”建立 `CardUse` 或 `Resolution` 作用域。
- **失败与边界。** 非法请求仍在提交前零写入拒绝；若【闪】或伤害流程抛出（如伪造策略答案），已提交牌与已打开效果不回滚，由处理区非空使切片封闭，行为与既有锦囊切片一致。本次不改变伤害、闪避、实际效果或回合次数；未实现 `Resolution` 因果作用域、`RuleQuery`、作用域化规则状态或为【闪】等 PLAY 承诺建立使用身份。
- **验证与门禁。** `tests/test_standard_military_basic_rules.py` 新增 2 项：依次使用【酒】【杀】【桃】验证分配 `(CardUseId 1..3, CardEffectId 1..3)`、目标/顺序/逻辑牌一致、效果全部关闭且台账可查；被【闪】抵消的【杀】仍关闭效果身份并返回独立 `PLAY` 响应。全套 **552 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。

### 44. 结算作用域 Resolution：活动帧与因果父链（2026-12-18，尚未准入）

§37 的 `CardUse`／`CardEffect` 只有身份与 pending 生命周期，无法回答“当前正在结算哪个效果”、嵌套无懈等内层使用属于哪个外层结算，也没有可用于死循环检测的嵌套栈。本次引入领域级 `Resolution` 帧台账，并让生产基本牌与锦囊切片的牌使用、效果结算显式开帧，不新增牌面或改变事件。

- **值类型与台账。** `sgs.contracts.ids` 新增 `ResolutionId`。新模块 `sgs.rules.domain.resolution` 定义不可变 `Resolution(id, kind, parent)` 与按运行时懒挂载的 `ResolutionLedger`（`resolution_ledger(runtime)`、`RuleContext.resolutions`）。`open(kind)` 校验非空且无首尾空白的字符串，确定性递增分配 ID，父帧取当前活动栈顶（无则 `None`）；`close(resolution)` 只接受当前栈顶，乱序关闭抛 `ValueError`；`frame(kind)` 为上下文管理器，正常或异常退出时都按栈顶关闭当前帧并恢复父帧。`current`／`stack` 暴露活动帧，`get(id)` 可查已完成帧，`is_active(id)`、`ancestors(id)`（根到直接父帧）与 `lineage(id)`（根到自身含）沿 `parent` 回溯；它不复制牌区/体力、不移动牌也不写事件。
- **身份引用。** `CardUse` 与 `CardEffect` 末尾新增可选 `resolution: ResolutionId | None = None`；`CardUseLedger.open_use`／`open_effect` 新增可选关键字 `resolution`，校验为正的非布尔整数，默认 `None` 保持既有独立台账调用不变。`CardUseLedger` 与 `ResolutionLedger` 互不依赖，帧与牌的对应由规则代码显式传入并在结果中可读。
- **生产规则开帧。** `BasicCardRules` 的【酒】【杀】【桃】与 `TrickCardRules` 的无中生有、决斗、南蛮入侵、桃园结义都在提交后以 `card_use` 帧包住整个使用流程（含最终弃置），并为每个目标或单目标效果嵌套 `card_effect` 帧；`CardUse.resolution` 指向所属 `card_use` 帧，`CardEffect.resolution` 指向所属 `card_effect` 帧。【无懈可击】在 `_resolve_nullification` 中于外层 `card_effect` 帧内再打开自己的嵌套 `card_use` 与 `card_effect` 帧，因此链式无懈的 `lineage` 从外到内依次为：外层牌使用帧 → 外层效果帧 → 外层无懈使用帧 → 外层抵消效果帧 → 内层无懈使用帧 → 内层抵消效果帧。结束时活动栈为空，已完成帧仍可按 ID 与祖先链查询。
- **异常与失败。** 伪造策略答案等异常沿 `with` 栈回弹，活动栈恢复为空（或父帧），已提交牌、已打开效果与已写台账不回滚，仍由处理区非空使切片封闭；本设施只记录结算范围，不提供事务回滚、死循环硬限制或自动取消。
- **边界。** 目前只有牌使用/效果结算开帧；伤害、濒死、回复、摸牌等非牌领域操作以及物理 `PLAY` 承诺（【闪】、决斗/南蛮打出的【杀】）尚未建立 `CardUse`/`Resolution` 帧，帧 ID 也未进入事件或轨迹归因。未实现 `RuleQuery`、作用域化规则状态、完整 Prepare/Commit/Resolve 阶段对象或回滚；不改变 S0 未冻结与覆盖门禁。
- **验证与门禁。** 新增 `tests/test_resolution.py` 6 项：嵌套开帧的确定性 ID/父链/祖先与 lineage 查询、上下文管理正常与异常退出回弹、非法 kind/乱序关闭/未知 ID 拒绝、两层无懈嵌套的完整因果 `lineage` 与完成帧可查、基本牌【杀】的帧引用与空栈、伪造【决斗】响应异常退栈而效果仍 pending。`tests/test_card_use.py` 新增 1 项验证 `resolution` 默认值、往返与非法值拒绝。全套 **559 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。

### 45. 多目标响应锦囊共享结算与【万箭齐发】（2026-12-18，尚未准入）

§40 的【南蛮入侵】已具备“逐目标效果—逐目标无懈—实体响应牌或受伤—致命继续—最后弃置”流程；【万箭齐发】语义几乎相同，仅响应牌从【杀】面改为【闪】。本次把它抽成共享私有结算助手并加入实体【万箭齐发】，避免继续复制多目标流程。

- **共享助手。** `TrickCardRules._resolve_area_response_trick` 接受提交名/原因、目标顺序、响应牌名集合、提示/原因/弃牌摘要与最终弃置摘要：提交实体锦囊后打开 `card_use` 帧与 `CardUse`，逐目标打开 `card_effect` 帧与共享待结算 `CardEffect`，运行嵌套【无懈可击】窗口；有效无懈只关闭并取消该目标。未取消目标经 `CardRequest` 以 `CardOperation.PLAY` 请求响应牌（只提供目标手牌中匹配牌名的实体牌，无候选不询问、拒绝保留手牌），实际打出则立即弃置，否则由使用者经伤害领域造成 1 点普通伤害（致命时走生产濒死）；全部目标结束后弃置锦囊。返回 `CardUse`、效果列表、私有逐目标结果与全部无懈。每次响应/伤害/弃置仍受 `Resolution` 帧包住，异常时退帧不回滚已提交牌。
- **【南蛮入侵】保持语义。** `use_savage` 改用共享助手，响应集合仍为【杀】/【火杀】/【雷杀】，提示、提交原因、弃牌摘要与结果类型 `SavageTargetOutcome`/`SavageUseOutcome` 保持不变；所有既有南蛮测试无需改断言即通过。
- **【万箭齐发】。** `use_archery(user, card)` 走同一封闭守卫与出牌阶段实体牌检查；目标为从使用者下一名存活角色起环绕排列的所有其他存活角色（跳过死者，无其他存活角色时提交前拒绝）。每名目标先过自身无懈窗口；未取消目标经 `CardRequest` 只提供自己手牌中的实体【闪】，实际打出则作为独立 `PLAY` 承诺进入处理区并立即弃置，不占【杀】次数、不受【酒】影响；否则受使用者 1 点普通伤害。伤害致命并进入生产濒死后其余目标仍继续，全部完成后【万箭齐发】才弃置。新增不可变 `ArcheryTargetOutcome(target, effect, canceled, evade=None, damage=None)` 与 `ArcheryUseOutcome(status, user, targets, committed, use, effects, results, nullifications)`。
- **边界。** 仍只支持空规则簿、无技能、无装备/判定/移除区牌的封闭桌面与实体手牌响应；未实现【五谷丰登】等其他多目标锦囊、技能无懈/转化响应（转化响应由领域 `CardRequest` 支持但本切片仍拒绝技能）、`RuleQuery`、作用域化规则状态或非牌效果帧，不改变 S0 未冻结与覆盖门禁。
- **验证与门禁。** `tests/test_standard_military_tricks.py` 新增 13 项：三名目标依次受伤、目标打出/拒绝【闪】与私有候选标签、跳过死者并环绕目标、单目标无懈只取消该目标、致命伤害后继续结算、伪造【闪】回答拒绝并保持封闭且决议帧退栈、伤害与【闪】不占【杀】次数/不受【酒】影响、六类非法请求提交前零写入。全套 **572 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。

### 46. RuleQuery 首段：共享存活座次与基础距离/范围查询（2026-12-18，尚未准入）

生产基本牌的 `seat_distance` 与生产锦囊的 `_living_from` 各自排序存活角色并计算环形位置；随着【南蛮入侵】【桃园结义】【万箭齐发】加入，这套几何查询被三处重复。本次抽出统一只读 `RuleQuery` 首段，不引入新规则语义。

- **查询对象。** 新模块 `sgs.rules.domain.rulequery` 定义 `BASE_ATTACK_RANGE = 1` 与不可变 `RuleQuery(state)`，从 `sgs.rules.domain` 导出；`RuleContext.queries` 返回绑定当前实时 `GameState` 的只读视图，不做缓存也不复制状态。方法：`living_order(start=None)` 按稳定座次升序返回存活角色，给定 `start` 时从该存活角色起环绕，非存活或未知角色抛 `RuleViolation`；`distance(source, target)` 返回存活座次的环形基础距离，拒绝自己、死者或未知角色（错误文案与旧实现一致）；`attack_range(player)` 校验存活玩家并返回本切片基础攻击范围 1；`in_attack_range(source, target)` 比较距离与攻击范围。
- **生产切片迁移。** `BasicCardRules.use_slash` 改为查询 `self.context.queries.in_attack_range(user, target)` 判断基础距离 1；`basic.seat_distance(state, source, target)` 保留公开函数，内部委托 `RuleQuery(state).distance` 并把 `RuleViolation` 转为 `BasicRuleViolation` 维持既有拒绝类型与文案。`TrickCardRules._living_from` 改为查询 `living_order(start=start)` 并把异常转为 `TrickRuleViolation`；【南蛮入侵】【万箭齐发】【桃园结义】的目标顺序行为不变。
- **边界。** 只实现基础存活座次与无修正几何；未建模装备/武器范围、坐骑或技能的距离/范围/次数修正、使用次数、正式目标合法性、响应可用性或类型化 `RuleQuery`/Constraint/Permission/Exemption 组合。查询不写状态、不发事件；不改变 S0 未冻结与覆盖门禁。
- **验证与门禁。** 新增 `tests/test_rulequery.py` 4 项：存活座次升序与起始环绕并跳过死者、环形距离对称与非法角色拒绝、基础攻击范围 1 与范围内判断、`RuleContext.queries` 实时视图与 `basic.seat_distance` 兼容包装类型。全套 **576 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。

### 47. 生产规则层【过河拆桥】与【顺手牵羊】：暗置手牌选择（2026-12-18，尚未准入）

生产锦囊切片此前只覆盖全公开的目标效果；【过河拆桥】【顺手牵羊】需要在封闭手牌区选出目标的一张实际手牌，同时不能向选择者暴露牌面。本次加入两者的手牌区生产实现并抽出共享私有流程。

- **目标校验。** `use_dismantle(user, card, target)` 与 `use_snatch(user, card, target)` 先走共享封闭守卫与出牌阶段实体牌检查；目标必须是另一名存活且体力为正、提交时至少持有一张手牌的角色（`Dismantle`／`Snatch target ...`）。【过河拆桥】无距离限制；【顺手牵羊】经 `RuleContext.queries.distance(user, target) == 1` 要求基础存活环形距离为 1（不使用装备/坐骑或技能修正）。非法请求提交前零写入拒绝。
- **共享结算流程。** `_use_hand_trick` 将实体锦囊经共享 `CommitCard` 移入处理区，在 `card_use` 帧打开 `CardUse` 与 `card_effect` 帧内的单个 `CardEffect`，先运行嵌套【无懈可击】窗口。最外层有效无懈取消整张锦囊：关闭效果、不打开选牌、不移动目标手牌，状态 `NULLIFIED`，锦囊弃置。否则调用 `_choose_hidden_target_hand_card`：若目标仍持有手牌，则向使用者（不是目标）提供 `Options`，每个候选标签均为相同的“目标的一张暗置手牌”，只有引擎管理的每决策不透明句柄映射到真实 `CardId`；无手牌时不打开决策。伪造或失效句柄由引擎拒绝并抛错，已提交锦囊留在处理区使切片封闭。
- **移动与结果。** 【过河拆桥】把选中的实际手牌经引擎移到弃牌堆（状态 `DISCARDED`，`chosen` 为该牌）；【顺手牵羊】把该牌原子移动到使用者手牌（状态 `GAINED`）。若目标在无懈交换中打出了最后一张手牌，候选为空，不打开选牌且状态为 `NO_CARD`（`chosen=None`），锦囊照常弃置。每张牌流程结束后关闭效果与帧；结果类型为不可变 `HandTrickUseOutcome(status, user, targets, committed, use, effects, nullifications=(), chosen=None)`，`TrickUseStatus` 新增 `DISCARDED`／`GAINED`／`NO_CARD`。
- **边界。** 只支持目标手牌区这一区域子集：未实现选择装备区/判定区牌、自己或死亡目标、转化锦囊、技能无懈、其他区域锦囊或正式目标合法性修正；公开观察仍只暴露目标手牌数量，不泄露具体牌面。不改变 S0 未冻结与覆盖门禁。
- **验证与门禁。** `tests/test_standard_military_tricks.py` 新增 26 项：不公开牌面的同标签选牌与弃置、顺手牵羊收入手牌、基础距离一轮环绕与拒绝、单层无懈取消不选牌、嵌套无懈恢复效果后弃置、无效无懈耗尽目标手牌时 `NO_CARD`、伪造暗置选择拒绝并保持封闭、两类锦囊共 19 个非法请求提交前零写入。全套 **602 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。

### 48. 伤害、濒死与回复接入 Resolution 帧（2026-12-18，尚未准入）

§44 只让牌使用/效果结算开 `Resolution` 帧；致命伤害进入濒死救援时，回复与濒死流程落在外层 `card_effect` 帧直接之下，无法通过父链区分“伤害造成”“濒死结算”和“回复”。本次给三个领域操作补帧，不改变结算结果或事件。

- **领域操作开帧。** `sgs.rules.domain.damage.deal_damage` 以 `ctx.resolutions.frame("damage")` 包住最终伤害窗口派发（`DamageTiming.BEFORE`，含 `during=resolve`）与结果构造；`RuleContext.resolve_dying` 把注入濒死档案的调用及后续校验包在 `dying` 帧内；`sgs.rules.domain.recovery.recover_health` 从扣血/上限校验后的状态变更、事件派发到结果返回包在 `recovery` 帧内。帧仅在正常或异常退出时关闭，既有事件与轨迹载荷不变。
- **因果链。** 基本牌【杀】命中后，效果帧内的伤害窗口打开 `damage` 子帧；伤害致命触发濒死时在伤害帧内打开 `dying` 子帧，每次实际回复（含濒死救援【桃】与出牌阶段【桃】）再打开嵌套 `recovery` 子帧。因此致命【杀】的 `lineage` 从外到内为：`card_use → card_effect → damage → dying → recovery`；出牌阶段【桃】为 `card_use → card_effect → recovery`。伤害未致死的【杀】帧链止于 `damage`，栈在结束后清空。
- **边界。** 仍只有牌使用/效果与伤害、濒死、回复开帧；摸牌（`draw_cards`）、弃牌、移牌等其他领域操作、物理 `PLAY` 承诺（【闪】、决斗/南蛮打出的【杀】）、帧 ID 进入事件/轨迹归因、作用域化规则状态与完整 Prepare/Commit/Resolve 阶段对象均未实现，也不提供回滚或嵌套硬上限。
- **验证与门禁。** `tests/test_resolution.py` 扩为 8 项：既有致命【杀】断言新增 `damage` 帧引用与 `lineage`；新增普通【杀】致死后濒死救援【桃】的 `damage → dying → recovery` 完整嵌套链断言，以及出牌阶段【桃】在 `card_effect` 下嵌套 `recovery` 帧的断言。全套 **604 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。

### 49. 物理 PLAY 承诺与濒死救援接入 CardUse／Resolution 身份（2026-12-18，尚未准入）

§44–§48 已为使用牌、效果、伤害、濒死与回复建立帧，但响应中实际“打出”的牌与濒死救援牌仍只以物理牌与提交事实存在；致命【杀】的因果链在 `dying` 之后直接出现 `recovery`，无法说明是哪张救援牌产生该回复。本次给这些物理承诺补上 `CardUse` 身份与嵌套帧，不改变结算或事件。

- **物理打出（PLAY）。** 基本牌【杀】被【闪】抵消时，在【杀】的 `card_effect` 帧内为目标打出的【闪】打开嵌套 `card_use` 帧、无目标 `CardUse`（`targets=()`，与响应【无懈可击】一致）并在该帧内弃置；身份记入新增 `BasicUseOutcome.response_use`。【决斗】双方打出的每个【杀】、【南蛮入侵】／【万箭齐发】目标打出的【杀】／【闪】同样在所属效果帧内打开 `card_use` 帧与无目标 `CardUse`，分别记入 `DuelSlash.use`（现为必填字段）与 `SavageTargetOutcome.response_use`／`ArcheryTargetOutcome.response_use`。这些 `PLAY` 承诺不开 `CardEffect`：它们没有待结算的玩家目标效果，也不可被无懈可击指向；其帧父级为外层效果帧，`lineage` 形如 `card_use(外层) → card_effect(外层) → card_use(打出)`。
- **濒死救援（USE）。** 生产 `resolve_basic_dying` 中每次实际提交的【桃】或濒死被救援者自身【酒】现在在 `dying` 帧内打开 `card_use` 帧与目标为濒死者的 `CardUse`，再打开该 `card_effect` 帧并运行领域回复，最后在 `card_use` 帧内弃置；`DyingRescue` 新增可选 `use`／`effect` 字段（默认 `None`，保留夹具与旧调用），生产路径记录两者。致命【杀】被【桃】救回的完整 `lineage` 变为 `card_use → card_effect → damage → dying → card_use → card_effect → recovery`。
- **边界。** `CardUse` 与 `Resolution` 仍不被复制进事件/轨迹载荷；夹具 `resolve_dying` 与模拟原型不自动获得这些身份；技能/装备转化响应、作用域化规则状态、完整 Prepare/Commit/Resolve 阶段对象与回滚、帧深硬上限仍未实现。`DuelSlash` 新增必填 `use` 字段使旧的两字段构造不再成立，已同步更新生产【决斗】测试为断言 `(player, card)` 字段并由身份测试检查 `use`。
- **验证与门禁。** `tests/test_resolution.py` 扩为 12 项并全部通过：既有致命【杀】断言改为完整七帧链并校验 `DyingRescue.use/effect`；新增【闪】响应【杀】、【决斗】打出【杀】、【南蛮入侵】与【万箭齐发】响应打出在所属效果帧内打开 `card_use` 帧与无目标 `CardUse` 的四项断言；`tests/test_standard_military_tricks.py` 中【决斗】断言同步为字段比较。全套 **608 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。

### 50. 生产规则层【五谷丰登】：公开亮牌与逐目标获得（2026-12-18，尚未准入）

生产锦囊切片此前只处理摸牌、伤害、回复与暗置手牌选择；【五谷丰登】需要一个不同的机制：把牌堆顶若干牌公开亮出，再让每名存活角色从公共池中依次取一张。

- **目标与提交前检查。** `TrickCardRules.use_harvest(user, card)` 走共享封闭守卫与出牌阶段实体牌检查；目标为 `_living_from(user)` 即从使用者本人起按存活座次环绕排列的所有存活角色（含使用者、跳过死者）。提交前要求牌堆已有至少等于目标数的牌，否则以 `TrickRuleViolation` 拒绝且零写入（本切片不回收弃牌堆）。
- **公开亮牌。** 实体【五谷丰登】经共享 `CommitCard` 进入处理区后，打开 `card_use` 帧与 `CardUse`，把牌堆顶 X 张牌经引擎 `move_cards` 移入公共处理区（顺序保持原牌堆顺序），`HarvestUseOutcome.revealed` 记录这批实体牌。亮牌发生在逐目标效果之前，因此所有目标与观察者都能在公共区域看到牌面。
- **逐目标结算。** 每名目标按顺序打开嵌套 `card_effect` 帧与待结算 `CardEffect`，各自运行嵌套【无懈可击】窗口；有效无懈只取消该目标本轮的获得（`canceled=True`、`chosen=None`），不把牌放回牌堆。未取消目标若仍有亮出牌未被取走，则必须通过 `RuleContext.choose` 的 `Options` 从剩余亮出牌中选择一张（标签为公开的 `describe` 牌面，值为真实 `CardId`，验证所选仍在剩余与处理区），再经引擎移入其手牌；随后关闭该目标效果。若前面目标的取消使公共池仍有剩余，则继续保持原顺序供后续目标选择。
- **收尾与结果。** 所有目标结束后，未获得的亮出牌按原顺序经引擎移入弃牌堆，随后【五谷丰登】自身弃置（与其他锦囊一致，锦囊最后离开处理区）。新增不可变 `HarvestTargetOutcome(target, effect, canceled, chosen=None)` 与 `HarvestUseOutcome(status, user, targets, committed, use, effects, revealed, results, nullifications=())`，`TrickUseStatus` 新增 `HARVESTED`。伪造选择句柄由引擎拒绝并抛错，帧退栈但已提交锦囊与亮出牌留在处理区，使切片封闭。
- **边界。** 只实现封闭桌面上的实体【五谷丰登】：不含短牌堆回收、技能无懈/转化、其他区域的牌、武将技能、装备/判定/移除区牌或其他锦囊；亮出牌暂借公共处理区表达，不引入正式“亮出区”或展示事件。S0 未冻结与覆盖门禁不变。
- **验证与门禁。** `tests/test_standard_military_tricks.py` 新增 10 项：三名存活角色按序取走三张亮出牌并校验公开标签、手牌/牌堆/处理区/弃牌堆与 `CardUse`/`card_effect` 帧；一名目标被无懈取消后剩余亮牌弃置与弃牌顺序；跳过死者只亮出等同存活人数的牌；伪造选择拒绝并封闭桌面；六类非法请求提交前零写入（含短牌堆）。全套 **618 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。

### 51. 领域公开亮牌操作与生产规则层【火攻】（2026-12-18，尚未准入）

【火攻】需要一个此前领域层没有的信息动作：展示目标手牌中的一张牌但不移动它，并且让后续选择读取公开的牌面与花色。本次新增公开亮牌领域原语并实现【火攻】的封闭生产切片。

- **公开亮牌领域操作。** 新模块 `sgs.rules.domain.reveal` 提供 `reveal_hand_card(ctx, player, card, *, reason, source_skill=None)` 并经 `RuleContext.reveal_hand_card`、`sgs.rules.domain` 导出。它校验非空 `reason`、已知玩家/牌以及牌确在该玩家手牌中，不改变牌区，仅派发公共 `card_revealed` 事件：`actor`/`targets` 为该玩家，`source_card` 为该牌，payload 含 `player`、`card`、`name`、`suit`、`rank`、`reason`，并返回该物理 `Card`。它不引入正式亮出区或信息流合同。
- **目标与去重窗口。** `TrickCardRules.use_fire_attack(user, card, target)` 走共享封闭守卫与出牌阶段实体牌检查；目标须为任一存活且体力为正的玩家（可为使用者本人）且在提交时至少有一张手牌。实体【火攻】经共享提交与 `CardUse`/`CardEffect` 帧后先运行嵌套【无懈可击】窗口；有效最外层无懈整场取消（`NULLIFIED`），不展示也不询问弃牌。
- **展示与同花色费用。** 未取消时若目标手牌已空（例如无懈交换中打出了最后的手牌），不展示、不询问且结果 `NO_CARD`。否则目标经 `Options` 以公开 `describe` 标签必选一张手牌，校验后调用 `reveal_hand_card` 公开亮出（牌仍在手牌）。随后使用者若持有与展示牌同花色的手牌，则经可选 `Optional(Options(...))` 决定拒绝或弃置其中一张：拒绝或没有同花色牌时状态 `REVEALED`、不造成伤害；实际弃置时先移入弃牌堆，再经领域对目标造成 1 点火焰伤害（来源为使用者，致命进入生产濒死），状态 `DAMAGED`。目标为使用者本人且弃置的是被展示牌时同样合法。伪造选择由引擎拒绝并退帧，已提交牌不回滚。
- **结果与边界。** 新增不可变 `FireAttackUseOutcome(status, user, targets, committed, use, effects, nullifications=(), revealed=None, discarded=None, damage=None)` 与 `TrickUseStatus.REVEALED`；【火攻】自身在效果（含濒死）结束后弃置。仍只支持封闭桌面、实体手牌与无技能/装备/判定/移除区牌；不含转化、其他展示类效果、亮出区或短牌堆回收。S0 未冻结与覆盖门禁不变。
- **验证与门禁。** `tests/test_standard_military_tricks.py` 新增 15 项：展示并弃置同花色造成火焰伤害并校验公开标签/事件/帧链、拒绝弃置无伤害、无同花色跳过询问、以自己为目标、无懈取消不展示、无懈交换耗尽手牌返回 `NO_CARD`、伪造展示选择拒绝并封闭桌面，以及八类非法请求提交前零写入；`tests/test_domain.py` 新增 1 项直接验证亮牌领域事件的负载与非法玩家/牌/原因拒绝。全套 **634 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。

### 52. 生产规则层【八卦阵】可选判定响应（2026-12-18，尚未准入）

候选装甲表与模拟原型已有【八卦阵】的窄判定流程；生产切片此前仍把任何装备区牌视为封闭桌面外。本次在不引入通用装备运行时、技能或正式触发窗口的前提下，让生产【杀】与【万箭齐发】的实体【闪】请求接入【八卦阵】的可选真实判定。

- **封闭守卫与装备识别。** `sgs.rules.standard_military.armor` 新增不可变 `BaguaJudgment(owner, armor_card, judgment_card, red, produced_evade)` 与 `equipped_bagua_card(state, player)`（经 `__all__` 导出；非【八卦阵】/重复/未知装备仍 fail-closed）。共享 `ClosedPlayRules._require_supported_table` 现允许每个角色装备区至多一张实物名称为【八卦阵】的牌，其余装备、判定区牌与移除区牌仍按原错误信息拒绝；测试中两张【八卦阵】也会提交前拒绝。
- **共享 Evade 请求。** `sgs.rules.standard_military.play` 新增 `EvadeResponse(committed, bagua, evaded)` 与 `ClosedPlayRules._request_evade`（`BAGUA_REASON = "standard_military.armor/bagua"`）：仅当目标已装备【八卦阵】且牌堆非空时，先以 `RuleContext.confirm` 询问“是否发动【八卦阵】进行判定？若判定结果为红色，视为打出一张【闪】。”（接受/拒绝标签为“发动八卦阵”/“不发动”，普通确认不产生技能 invocation 或次数）。接受则调用 `RuleContext.judge(player, reason="八卦阵")`；领域 `perform_judgment` 现在把整次判定包在嵌套 `judgment` Resolution 帧内，仍保持真实揭示、公共 `judgment` 事件与弃置。红桃/方块判定立即返回 `produced_evade=True` 的虚拟【闪】，不打开也不消耗实体【闪】请求；黑桃/梅花记录 `produced_evade=False` 后继续原有 `CardRequest` 实体/转化【闪】请求。拒绝或不发动不翻牌不写判定帧，直接进入实体请求。牌堆为空时不提供确认，避免接入短牌堆回收。
- **接入两个生产入口。** `BasicCardRules.use_slash` 与 `TrickCardRules.use_archery`（共享 `_resolve_area_response_trick(armor_evade=True)`）改用 `_request_evade`；【南蛮入侵】打出的【杀】与【决斗】不得用【八卦阵】仍走原请求。`BasicUseOutcome` 与 `ArcheryTargetOutcome`（及共享 `_AreaTargetResult`）新增末尾可空 `bagua` 字段：红判时无 `response`/`response_use`/`evade` 且无伤害，黑判后若实际打出实体【闪】则身份与 `bagua` 并存，若未打出而受伤则伤害结果也携带黑判记录。`_request_evade` 不创建 `CardUse`（判定并非牌使用），判定结果以 `BaguaJudgment` 与领域 `judgment` 事件呈现。
- **边界。** 仍只支持目标装备区预置一张【八卦阵】；未实现装备牌使用/替换、将装备移入装备区的生产动作、仁王盾/藤甲/武器等其他装备效果、【八卦阵】在【南蛮入侵】以外的其他窗口、判定区延时牌、牌堆为空时的回收、技能或正式触发时点。S0 未冻结与覆盖门禁不变。
- **验证与门禁。** 新增 `tests/test_standard_military_armor_rules.py` 8 项：红判虚拟【闪】保留手牌与装备并校验判定事件/`judgment` 帧；黑判后实体【闪】及其 `CardUse`；黑判后无【闪】受伤仍记录 `bagua`；拒绝发动不翻牌不留判定帧；牌堆为空不询问且不回收弃牌堆；【万箭齐发】红判与黑判后实体【闪】；两张【八卦阵】提交前关闭。全套 **642 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。

### 53. 生产规则层【八卦阵】装备使用切片（2026-12-18，尚未准入）

§52 允许封闭桌面预先装备单张【八卦阵】并驱动其可选判定，但尚无生产动作把【八卦阵】实际从手牌放进装备区；先前原型做过，生产切片仍没有。本次加入最小生产装备使用动作，使【八卦阵】响应可由公开提交步骤自然建立。

- **动作与前置检查。** 新模块 `sgs.rules.standard_military.equipment` 定义 `EquipmentRuleViolation`、`EquipUseStatus.EQUIPPED`、`EquipUseOutcome(status, user, committed, use, effects, equipped)` 与 `EquipmentCardRules(ClosedPlayRules)`（`namespace = "standard_military.equipment"`，`BAGUA = "八卦阵"`）。`use_equip(user, card)` 走共享封闭守卫与 `_require_play_card`，只接受已进入出牌阶段的存活使用者手牌中的物理【八卦阵】；若使用者装备区已有牌则以 `EquipmentRuleViolation("this slice does not implement equipment replacement")` 提交前拒绝。由于共享守卫只允许至多一张【八卦阵】在装备区，测试可构造“已有一张、手中再一张”的替换拒绝条件。
- **提交、身份与移动。** 合法时先经共享 `CommitCard` 把实体【八卦阵】作为 `USE` 提交入处理区（默认 `USE`），再打开 `card_use` 帧与目标为使用者本人的 `CardUse`，在嵌套 `card_effect` 帧中经引擎 `move_cards` 把牌从处理区移入其装备区并搜索关闭效果；只在 `card_use` 帧内返回 `EquipUseOutcome`。结算后处理区与弃牌堆保持为空、手牌减少该牌、装备区持有该实体牌，`equipped_bagua_card` 能据此返回它。动作不创建技能 invocation 或次数标记，也不进入弃牌堆。
- **边界。** 只实现单张【八卦阵】装入空槽；未实现装备替换/弃置旧牌、其他装备牌面、装备区牌失去时点、武器/坐骑效果、仁王盾/藤甲、判定区或正式装备规则。装备后的【八卦阵】由 §52 的共享 Evade 请求在生产【杀】与【万箭齐发】中读取。S0 未冻结与覆盖门禁不变。
- **验证与门禁。** 新增 `tests/test_standard_military_equipment.py` 8 项：合法装备提交/移动/事件顺序、`CardUse`/`card_effect` 帧与 `equipped_bagua_card` 识别；七类非法请求（错误阶段、非当前玩家、非本人手牌、错误牌面、未知牌、装备区已占、死亡使用者）提交前零写入且无记录。全套 **650 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。

### 54. 生产规则层武器【古锭刀】与【诸葛连弩】（2026-12-18，尚未准入）

§52–§53 已让生产切片接受预置单张【八卦阵】并由封闭装备动作装入空槽；武器候选几何此前只存在于模拟原型。本次把两张效果自包含的真实武器接入同一生产装备切片与【杀】结算。

- **装备槽守卫与使用。** `ClosedPlayRules` 的 `PRODUCTION_EQUIPMENT_KINDS` 现映射受支持护甲【八卦阵】与受支持武器【古锭刀】／【诸葛连弩】到 `armor`/`weapon` 槽；每个角色每个槽至多一张，其他牌名或同槽重复在提交前以原封闭错误拒绝。`EquipmentCardRules.use_equip` 接受这三种实体牌，按槽位检查空槽（同槽已有牌仍以 `"this slice does not implement equipment replacement"` 拒绝，异槽可并存），经共享 `CommitCard`／`CardUse`／`card_use`/`card_effect` 帧移入装备区。
- **【杀】读取装备武器。** `BasicCardRules.use_slash` 经 `sgs.rules.standard_military.geometry.equipped_weapon` 读取实际装备武器（守卫已保证只可能是两张受支持武器之一）：
  - 【古锭刀】攻击范围 2，实际需要结算伤害时若目标当前无手牌则追加 1 点伤害；与【酒】基数加成叠加（无手牌目标 + 酒共 3）。攻击范围不足时按范围数拒绝（范围为 1 时保留原“base attack range one”文案）。`BasicUseOutcome` 新增 `weapon_bonus` 报告实际追加点数（未造成伤害或目标有手牌时为 0）。
  - 【诸葛连弩】跳过每回合【杀】次数上限检查，攻击范围仍为 1；`slash_used` 记账仍照常递增。
  目标距离仍由 `RuleContext.queries.distance` 实时计算，仅与武器打印范围比较；不接入坐骑、技能或其他修正。武器效果不参与【决斗】、【南蛮入侵】或【万箭齐发】等非【杀】伤害。
- **边界。** 只实现这两张武器的上述窄效果与三件受支持装备的空槽装入；未实现武器/护甲替换、其余九种武器、坐骑、其他防具（仁王盾/藤甲）或宝物、装备失去时点、技能或正式触发窗口；判定为空的牌堆仍不回收。S0 未冻结与覆盖门禁不变。
- **验证与门禁。** 新增 `tests/test_standard_military_weapon_rules.py` 8 项：古锭刀范围 2 与无手牌 +1、目标有手牌不加成、与酒叠加为 3、距离 3 仍拒绝、无武器距离 2 拒绝、诸葛连弩连续三张【杀】、诸葛连弩范围仍 1、装备两把武器提交前关闭；`tests/test_standard_military_equipment.py` 扩为 12 项（两张武器合法装入各 1 项、护甲与武器可并存、已占武器槽替换拒绝）。全套 **662 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。

### 55. 生产规则层坐骑定向距离修正（2026-12-18，尚未准入）

§54 已把受支持武器接入生产装备区；七张候选坐骑的定向距离修正在模拟原型已验证，但生产【杀】与【顺手牵羊】仍使用无修正基础距离。本次把坐骑槽与候选定向距离接入同一生产切片。

- **槽位与装备使用。** `ClosedPlayRules.PRODUCTION_EQUIPMENT_KINDS` 从候选坐骑表 (`candidate_mount_names` / `printed_mount_kind`) 派生七个受支持坐骑名到 `offensive_mount`/`defensive_mount` 槽；守卫允许每名角色各至多一张进攻与防御坐骑，并可同时与护甲【八卦阵】、受支持武器并存，同槽重复或其他牌名仍提交前拒绝。`EquipmentCardRules.use_equip` 按槽检验空位（装备替换仍以 `"this slice does not implement equipment replacement"` 拒绝），经共享提交／`CardUse`／帧把坐骑移入装备区，reason 使用槽位名。
- **定向距离接入。** `BasicCardRules.use_slash` 的射程比较与 `TrickCardRules.use_snatch` 的距离 1 要求改用 `sgs.rules.standard_military.geometry.candidate_distance(state, source, target).distance`：以存活座次环最短距为基数，仅来源拥有的进攻坐骑使有向距离 −1、目标拥有的防御坐骑使有向距离 +1，求和后最低为 1；反向的坐骑不生效，【过河拆桥】仍无距离限制。`use_snatch` 拒绝文案相应改为 `"Snatch target must be at distance one in this slice"`（两个既有测试同步为 `"distance one"`），【杀】射程仍与装备武器打印范围比较（无武器为 1）。
- **边界。** 只把候选坐骑的静态定向距离用于生产【杀】射程与【顺手牵羊】目标检查；未接入武器距离/技能修正、坐骑失去时点、装备替换、马匹其他效果或正式装备时序；`RuleQuery.distance` 仍提供无修正基础存活座次距离，生产定向距离经候选几何函数计算。敌对方向、死亡角色跳过等沿用既有存活座次定义。S0 未冻结与覆盖门禁不变。
- **验证与门禁。** 新增 `tests/test_standard_military_mount_rules.py` 8 项：护甲/武器/进攻坐骑/防御坐骑四槽可共存装入、已占进攻坐骑槽替换拒绝、两张进攻坐骑提交前关闭、进攻坐骑令距离 2 的【杀】与【顺手牵羊】进入范围、防御坐骑与进攻坐骑叠加后距离 2 仍拒绝（补上进攻坐骑后【顺手牵羊】可成功）、三种受支持装备名共享槽位校验；`tests/test_standard_military_tricks.py` 仅同步两处拒绝文案。全套 **670 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。

### 56. 生产规则层【借刀杀人】（2026-12-18，尚未准入）

武器槽（§54）与共享 Evade 请求（§52）已具备后，剩余标准锦囊中首个需要“由另一名角色使用【杀】”的交互可以落地。本次新增【借刀杀人】生产切片，不引入新事件或通用技能。

- **参数与提交前校验。** `TrickCardRules.use_borrow_sword(user, card, target, victim)` 走共享封闭守卫与出牌阶段实体牌检查。目标 `target` (A) 须为另一名存活且体力为正的角色且已装备受支持武器（经 `geometry.equipped_weapon` 与新增 `equipped_weapon_card`）；受害者 `victim` (B) 须为另一名存活且体力为正的角色，不等于 A（可为使用者本人），且 A 到 B 的坐骑定向距离 (`candidate_distance`) 不超过 A 的武器打印攻击范围。全部合法性在提交实体【借刀杀人】前完成，非法请求零写入。
- **无懈与目标回应。** 提交后打开 `card_use` 帧与 `CardUse`，在 `card_effect` 帧打开效果并运行嵌套【无懈可击】窗口；有效最外层无懈取消整张锦囊（`NULLIFIED`），不询问 A、不移动武器。未取消时经 `CardRequest` 以 `USE` 向 A 提供其手中实体【杀】/【火杀】/【雷杀】（标签前缀“使用”，原因 `borrow_sword_slash`）。A 拒绝或没有可用【杀】时不打开无意义询问，直接把 A 装备区的武器牌经引擎移入使用者手牌（`weapon` 记录该实体牌）。
- **强制【杀】结算。** A 实际选择一张【杀】后，`CardRequest` 已将其作为独立 `USE` 提交入处理区；`_resolve_forced_slash` 在锦囊效果帧内为该【杀】打开自己的 `card_use`/`card_effect` 帧与 `CardUse`（使用者 A、目标 B），向 B 运行共享 `_request_evade`（因此 B 的物理【闪】与已装备【八卦阵】可选判定都生效；实体【闪】另有自己的 `card_use` 帧与 `CardUse`）。被抵消时 `evaded=True`；否则经领域由 A 对 B 造成伤害，属性来自实体【杀】牌面（新增 `basic.slash_nature`），数值 1 加 A 装备【古锭刀】对当前无手牌 B 的 +1，不检查也不消耗 A 的【酒】或每回合【杀】次数。该【杀】在自身效果结束后弃置，随后锦囊弃置。新增不可变 `ForcedSlash(attacker, victim, committed, use, effect, evaded, evade=None, response_use=None, bagua=None, damage=None)` 与 `BorrowSwordUseOutcome(status, user, targets, victim, committed, use, effects, nullifications=(), slash=None, weapon=None)`；状态仅 `RESOLVED` 或 `NULLIFIED`。
- **边界。** 只支持封闭桌面、A 已装备受支持武器的两张武器之一、实体【杀】与受害者 B 的受支持装备（【八卦阵】／坐骑）；未实现 A 的转化【杀】、技能、其他武器效果、A 装备其他武器、B 选择多名受害者、正式使用次数/时机或死亡后武器失去时序；若 A 使用【杀】造成致命伤害进入生产濒死仍按既有领域流程结算。S0 未冻结与覆盖门禁不变。
- **验证与门禁。** 新增 `tests/test_standard_military_borrow_sword.py` 19 项：A 使用【杀】被 B 实体【闪】抵消并校验独立 `CardUse`/`card_use` 帧链；A 拒绝或没有【杀】时武器移入使用者手牌（无法提供候选时不打开决策）；A 使用火杀且 B 无手牌时叠加【古锭刀】+1 造成 2 点火焰伤害；无懈取消不询问不移动；B 装备【八卦阵】发动红判虚拟【闪】；以及 13 类非法目标/受害者/阶段/手牌/范围请求提交前零写入。全套 **689 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。

### 57. 生产规则层【铁索连环】与连环属性伤害传导（2026-12-18，尚未准入）

剩余标准锦囊中【铁索连环】需要跨结算保存的连环状态以及属性伤害的后续传导。本次沿用已引入的引擎 marks 作为规则侧持久状态，并把生产伤害统一经过一个可叠加后续结果的共享助手。

- **领域结果扩展。** `DamageOutcome` 末尾新增默认空元组 `follow_up: tuple[DamageOutcome, ...] = ()`：领域 `deal_damage` 自身从不填写它，规则档案在主要伤害完成后产生的后续伤害（本次为连环传导）附在这里；默认值保持既有构造与相等断言不变。
- **连环状态与共享伤害助手。** `sgs.rules.standard_military.play` 定义 `CHAIN_NAMESPACE = "standard_military.chain"`、`CHAIN_KEY = "chained"` 与 `is_chained(state, player)`（仅存活角色的 mark 值为 1 时为真）。`ClosedPlayRules` 增加 `_set_chained`、`_clear_chains` 与 `_deal_production_damage`：后者在主要伤害前记录目标是否连环；若主要结果为未被阻止、正值火焰或雷电伤害，则按目标之后存活座次环绕顺序收录全部其他存活连环角色，直接用领域 `context.damage` 对其依次造成与 `primary.dealt` 等量同属性伤害（不再触发二次传导），然后清除所有角色的连环 mark，并通过 `dataclasses.replace` 把后续结果放入 `follow_up` 返回。所有生产伤害入口（基本【杀】、区域锦囊、【决斗】、【火攻】、【借刀杀人】强制【杀】）均改用该助手；无连环时行为不变。
- **【铁索连环】切片。** `TrickCardRules.use_iron_chain(user, card, targets)` 走共享封闭守卫与出牌阶段实体牌检查；目标须为按给定顺序传入的 1 或 2 名互异存活且体力为正的角色（可含使用者、非布尔），非法组合在提交前零写入拒绝。提交后打开 `card_use` 帧与 `CardUse`，逐目标打开 `card_effect` 帧并运行嵌套【无懈可击】窗口；有效无懈只取消该目标的连环选择并保持其原状态（`canceled=True`，前后相同）。未取消目标经 `Options` 必选“横置（进入连环状态）”/“重置（解除连环状态）”，结果经 `_set_chained` 写入引擎 marks；`IronChainTargetOutcome(target, effect, canceled, chained_before, chained_after)` 与 `IronChainUseOutcome(status, user, targets, committed, use, effects, results, nullifications=())` 记录过程；实体牌全部目标结完后弃置。伪造选择句柄仍由引擎拒绝并退帧，不回滚已提交牌。
- **边界。** 只实现出牌阶段使用法的 1–2 名目标与上述传导/清除时机；未实现【铁索连环】重铸、无懈窗口外的连环失去时点、死亡时自动清除连环标记（`is_chained` 对死者返回假且传导后清除所有 mark）、技能/装备修正、连环伤害来源改写或其他属性之外规则。后续伤害可能各自进入濒死并结算，但传导顺序固定为先完成主要伤害与濒死、再按座次依次结算后续伤害。S0 未冻结与覆盖门禁不变。
- **验证与门禁。** 新增 `tests/test_standard_military_iron_chain.py` 16 项：一次【铁索连环】对两目标分别选择横置/重置并校验 `CardUse`/效果帧与 marks，再第二次对同一目标解除；单目标被无懈取消不询问不改变状态；火焰杀与雷电杀对连环目标造成 1 点伤害时向另一名连环角色传导等量同属性伤害并清除所有连环标记；普通杀不传导也不清除；致命火焰伤害仍完成传导并清除连环；10 类非法目标/阶段/手牌请求提交前零写入。全套 **705 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。

### 58. 生产规则层【仁王盾】与【藤甲】（2026-12-18，尚未准入）

候选防具模块已提供三张防具的静态画像，但生产切片此前只接受【八卦阵】。本次把【仁王盾】与【藤甲】的窄效果接入同一护甲槽、生产【杀】结算与共享生产伤害助手。

- **槽位与使用。** `PRODUCTION_EQUIPMENT_KINDS` 将【仁王盾】与【藤甲】加入 `armor` 槽（与【八卦阵】同槽互斥、仍每角色至多一张护甲），`EquipmentCardRules.use_equip` 自动接受并按防具名写入提交/移动原因，同槽替换仍提交前拒绝；`equipped_bagua_card` 对其他防具返回 `None`，不提供八卦阵判定。
- **【杀】无效。** `play` 新增 `armor_invalidates_slash_card(state, target, card)`，复用 `equipped_armor` 与 `armor_invalidates_slash` 返回令实体【杀】无效的防具名。`BasicCardRules.use_slash` 在提交后、效果帧内且任何 Evade/八卦阵询问之前检查：【仁王盾】令黑色实体【杀】无效，【藤甲】令普通实体【杀】无效；命中时关闭效果、返回 `BasicUseStatus.INVALIDATED` 与 `BasicUseOutcome.invalidated_by`（响应、伤害、武器加成为空），【杀】照常弃置且已计次/消耗【酒】。`借刀杀人` 强制【杀】经同一助手检查并在 `ForcedSlash.invalidated_by` 记录，此时不询问 Evade 也不造成伤害。
- **【藤甲】火焰增量。** `play` 新增 `armor_fire_bonus(state, target, nature)`（仅火焰返回 `equipped_armor.fire_damage_bonus`）。共享 `ClosedPlayRules._deal_production_damage` 在主要火焰伤害与连环后续火焰伤害上分别叠加目标自身藤甲 +1（连环后续以 `primary.dealt` 为数值再加自身加成），因此【火杀】、【火攻】、【借刀杀人】火焰【杀】与铁索传导都可被藤甲放大，结果仍只记在各自 `DamageOutcome` 与 `follow_up`。
- **边界。** 只实现两张防具针对实体【杀】的无效条款与【藤甲】持有者受到火焰伤害 +1；未实现【藤甲】对普通【南蛮入侵】／【万箭齐发】的无效条款（区域锦囊响应助手只读取八卦阵）、【白银狮子】、武器【青釭剑】无视防具、装备替换/失去时点、技能或正式触发窗口；【八卦阵】既有行为保持不变。S0 未冻结与覆盖门禁不变。
- **验证与门禁。** 新增 `tests/test_standard_military_armor_effects_rules.py` 7 项：仁王盾无效黑色实体【杀】且不打开决策、允许红色【杀】正常伤害、藤甲无效普通【杀】但不无效火杀且使火焰伤害 1→2、装备切片接受两张新防具（各 1 项）、已占护甲槽替换藤甲拒绝、借刀杀人强制【杀】被受害者仁王盾无效。全套 **712 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。

### 59. 生产规则层【藤甲】区域锦囊无效（2026-12-18，尚未准入）

候选防具表对【藤甲】的锁定条款同时列出普通【杀】、【南蛮入侵】与【万箭齐发】；§58 只接入了实体【杀】。本次在相同候选查询与生产区域锦囊助手上补齐两张普通区域锦囊的无效条款。

- **候选查询。** `EquippedArmor` 新增 `invalidates_area_tricks`（仅【藤甲】在解析其候选表条目时置真，其余防具为假），并新增纯函数 `armor_invalidates_area_trick(armor, name)`，只对具备该条款且牌名为【南蛮入侵】或【万箭齐发】返回真。`play` 新增 `armor_invalidates_area_trick_card(state, target, name)` 组合 `equipped_armor` 与该纯查询，返回令目标区域锦囊效果无效的防具名。
- **生产结算。** `TrickCardRules._resolve_area_response_trick` 在每名目标的效果帧内先结算嵌套无懈窗口；未取消时先检查目标藤甲，命中则关闭效果并记录 `invalidated_by="藤甲"`，不打开【杀】／【闪】的 `CardRequest`、不询问【八卦阵】、不造成伤害也不写 `response_use`/`bagua`/`damage`；该区域锦囊照常弃置，其他目标依次照常结算。有效无懈仍先取消该目标效果（`canceled=True`，`invalidated_by=None`）；【仁王盾】不具备该条款，仍会正常打开响应询问。结果字段加入 `SavageTargetOutcome.invalidated_by` 与 `ArcheryTargetOutcome.invalidated_by`（默认 `None`）。
- **边界。** 只补齐【藤甲】对【南蛮入侵】【万箭齐发】的无效条款；未实现【白银狮子】、武器【青釭剑】无视防具、装备替换/失去时点、技能或正式触发/伤害窗口；既有【八卦阵】对【万箭齐发】的响应与【仁王盾】对【杀】的无效行为保持不变。S0 未冻结与覆盖门禁不变。
- **验证与门禁。** 新增 5 项测试：藤甲无效【南蛮入侵】且不打开响应决策、藤甲无效【万箭齐发】且不询问【闪】/【八卦阵】、仁王盾不无效两种区域锦囊（参数化 2 项）、无懈先于藤甲无效取消目标；并更新候选防具纯查询测试覆盖 `armor_invalidates_area_trick`。全套 **717 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。

### 60. 生产规则层装备槽替换（2026-12-18，尚未准入）

生产装备切片此前只接受空槽装入，同槽已有装备时在提交前拒绝。本次把同槽替换接入同一 `use_equip` 切片，使受支持的护甲、武器、进攻坐骑与防御坐骑牌都能在出牌阶段正常替换。

- **提交与移动顺序。** `EquipmentCardRules.use_equip` 继续经共享封闭守卫、`_require_play_card` 与 `CommitCard` 将新牌从手牌提交进入处理区，并打开 `CardUse` 与嵌套 `card_use`/`card_effect` 帧。若使用者同槽已有受支持装备，效果帧内先把该旧实体牌移入弃牌堆（原因 `standard_military.equipment/replaced-<slot>`），再把新牌从处理区移入装备槽（原因保持 `standard_military.equipment/<Name> equipped`）；空槽装入时只有新牌移动。效果帧结束后 `EquipUseOutcome.replaced` 报告被替换的旧牌，空槽装入为 `None`；其余槽位（例如替换武器时的护甲或坐骑）不受影响。
- **边界。** 只处理受支持装备牌在同槽上的替换与旧牌弃置；未实现【白银狮子】等失去装备触发、装备替换时的其他时点、装备区未支持牌面、技能或正式装备时序。封闭守卫仍拒绝同一槽位预置多张受支持装备或未知装备牌，不改变既有牌面效果。S0 未冻结与覆盖门禁不变。
- **验证与门禁。** 更新 `tests/test_standard_military_equipment.py`（移除已占槽非法用例、验证武器替换弃旧与四步事件序列、验证替换保留护甲等其他槽位）、`tests/test_standard_military_armor_effects_rules.py`（八卦阵替换为藤甲后旧牌入弃牌且不再提供八卦阵）与 `tests/test_standard_military_mount_rules.py`（进攻坐骑槽替换）；新增断言空槽装入 `replaced is None`。全套 **717 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。

### 61. 生产规则层武器【青釭剑】（2026-12-18，尚未准入）

候选武器表把【青釭剑】记为范围 2 的锁定技：拥有者以【杀】指定目标后无视其防具（表内并记有待审计的标记/时点标签）。本次把这一窄效果接入生产武器查询、生产【杀】与【借刀杀人】强制【杀】。

- **候选查询与装备。** `geometry` 解析【青釭剑】候选条目（校验锁定、触发与 `target_armor_skills_invalid_until` 列表），`EquippedWeapon` 新增 `ignores_target_armor` 字段（【青釭剑】为真，其余两把已支持武器为假），`candidate_weapon_names` 现包含三把武器；`PRODUCTION_EQUIPMENT_KINDS`、`EquipmentCardRules.use_equip` 原因映射与装备切片接受【青釭剑】装入/替换武器槽。
- **【杀】结算。** `BasicCardRules.use_slash` 与 `TrickCardRules._resolve_forced_slash` 在拥有者装备【青釭剑】时：
  1. 跳过目标防具的【杀】无效检查（黑色【杀】对【仁王盾】、普通【杀】对【藤甲】均正常进入响应）；
  2. 向共享 `_request_evade` 传 `allow_bagua=False`，不询问目标【八卦阵】、不产生判定；
  3. 对共享 `ClosedPlayRules._deal_production_damage` 传 `ignore_target_armor=True`，主要伤害不叠加目标【藤甲】火焰 +1；连环传导至其他角色的后续伤害仍按各后续目标自身防具调用 `armor_fire_bonus`（其他连环【藤甲】仍 +1）。
  目标仍可正常打出实体【闪】；【青釭剑】保持打印射程 2，不改变【杀】次数上限、【古锭刀】手牌加成或【酒】规则。
- **边界。** 只实现【青釭剑】对拥有者【杀】所指定目标的防具无视；未实现表内“铮”标记对象、其他武器效果、其他装备/技能修正或正式触发时点；【八卦阵】与防具效果在非【青釭剑】场合保持不变。S0 未冻结与覆盖门禁不变。
- **验证与门禁。** 新增 `tests/test_standard_military_qinggang_rules.py` 8 项（参数化计 2 项）：无视【仁王盾】黑色【杀】无效、无视【藤甲】普通【杀】无效与火焰 +1、不询问【八卦阵】、射程 2、【借刀杀人】强制【杀】无视受害者【仁王盾】与【八卦阵】、连环后续其他【藤甲】仍 +1；并更新候选几何纯查询测试与装备切片参数化。全套 **726 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。

### 62. 生产规则层【铁索连环】重铸（2026-12-18，尚未准入）

【铁索连环】的候选锦囊规格包含出牌阶段使用与重铸两种处理；§57 只接入了使用法。本次新增独立的 `TrickCardRules.recast_iron_chain(user, card) -> RecastOutcome`，不改变既有 `use_iron_chain`。

- **动作与顺序。** 走共享封闭守卫与 `_require_play_card` 后，要求牌堆当前至少有一张牌（否则在移动前以 `TrickRuleViolation` 拒绝，即使弃牌堆非空也不重洗），然后把手中实体【铁索连环】直接移入弃牌堆（原因 `standard_military.tricks/recast-Iron-Chain`），再经 `RuleContext.draw_with_recycle(user, 1, ...)` 摸牌堆顶一张入其手牌。重铸不是使用或打出：不调用 `CommitCard`、不创建 `CardUse`/`CardEffect`、不打开任何 `Resolution` 帧、不开启嵌套【无懈可击】窗口、不询问决策，也不修改【杀】/【酒】次数标记；`RecastOutcome(user, card, drawn)` 记录使用者、被置入弃牌堆的实体牌与摸到的顶牌元组。同一出牌阶段可对多张手中【铁索连环】重复重铸。
- **边界。** 只实现出牌阶段手中实体【铁索连环】的重铸与单张摸牌；未实现其他牌重铸、弃牌堆重洗牌堆、濒死/技能/装备修正或正式重铸时点（重铸不视为使用，故不触发任何使用相关效果）。S0 未冻结与覆盖门禁不变。
- **验证与门禁。** 在 `tests/test_standard_military_iron_chain.py` 新增 8 项：重铸弃置并摸顶且无 `CardUse`/承诺事件/决策/帧、连续重铸两张且不询问持有【无懈可击】者、5 类非法重铸提交前无变化（阶段/玩家/手牌/牌面/未知牌各 1 项）、牌堆为空但弃牌堆非空仍拒绝。全套 **734 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。

### 63. 生产规则层过河拆桥／顺手牵羊扩展至装备区（2026-12-18，尚未准入）

§25 的两张区域锦囊起初只支持目标手牌区；装备槽、替换与受支持装备已就绪后，本次把选择范围扩展到目标手牌与装备区。

- **目标与选牌。** `_require_hand_trick_target` 替换为 `_require_area_trick_target`：目标除存活、体力为正、非使用者外，须在手牌或装备区至少有一张牌（提交报错为 `target must have a card in their hand or equipment zone in this slice`）。`_choose_target_area_card` 按固定顺序构造不透明 `Options`：先按手牌现有顺序列出标签均为 `目标的一张暗置手牌` 的暗置选项，再按装备区顺序列出 `装备区：{describe(card)}` 公开选项；选中后重新校验该牌仍在对应区域并返回 `(CardId, TrickCardArea)`。提示改为 `请选择要弃置的目标区域内一张牌`／`请选择要获得的目标区域内一张牌`，决策原因改为 `standard_military.tricks/dismantle_choice`／`snatch_choice`。
- **结果与移动。** `HandTrickUseOutcome` 改名并扩展为 `AreaTrickUseOutcome`，新增 `chosen_area: TrickCardArea | None`（`hand`／`equipment`）。`过河拆桥` 将选中牌弃置（移动摘要标明来源区域），`顺手牵羊` 将选中牌移入使用者手牌（可来自目标装备区，使目标失去该装备）；无懈窗口与锦囊自身的提交/结算/弃置顺序保持不变。无懈交换若耗尽目标手牌但装备区仍有牌，仍只列出剩余装备供选择；仅当手牌与装备区都为空时才 `NO_CARD` 且不开决策。
- **边界。** 只扩展到目标手牌区与装备区；仍未实现判定区选牌（封闭守卫继续拒绝判定区牌）、目标在效果结算前失去全部牌的复杂插入时点、技能/转化或无懈以外的响应修正；装备区选牌读取的是当前实时区域，尚未触发失去装备效果。S0 未冻结与覆盖门禁不变。
- **验证与门禁。** 在 `tests/test_standard_military_tricks.py` 新增 3 项：过河拆桥从混合手牌＋装备中选择公开装备并弃置、顺手牵羊从无手牌但装备【八卦阵】的目标获得该牌、无懈交换耗尽手牌后仍从剩余装备选择并弃置；同步更新既有手牌路径的原因常量、提示与非法用例文案。全套 **737 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。

### 64. 生产规则层【白银狮子】伤害上限与失去装备回复（2026-12-18，尚未准入）

候选防具表的第四张【白银狮子】在 §58 时尚未接入。现在生产层已有装备槽替换以及【过河拆桥】／【顺手牵羊】的装备区选取，本次把它作为生产画像解析并接入两条锁定条款。

- **候选画像与命名空间隔离。** `armor` 模块解析四条防具并给 `EquippedArmor` 增 `max_damage_per_instance: int | None` 与 `recovers_on_loss: int`（仅【白银狮子】为 1／1，其余为 `None`／0）。为保持非正式模拟原型继续拒绝【白银狮子】，`equipped_armor` 与 `candidate_armor_names`／`is_supported_candidate_armor` 仍是八卦阵/仁王盾/藤甲三张；生产侧新增 `equipped_production_armor`、`armor_profile`、`is_production_armor`、`production_armor_names` 识别全部四张。`PRODUCTION_EQUIPMENT_KINDS`、`EquipmentCardRules` 原因映射与导出常量加入【白银狮子】（`SILVER_LION`），封闭守卫和生产助手改用生产查询；`equipped_bagua_card` 也改用生产查询，对【白银狮子】返回 `None`。
- **伤害上限。** `play` 新增 `armor_damage_cap(state, target)`。共享 `_deal_production_damage` 在主要伤害完成火焰加成后、调用领域 `context.damage` 前，将请求值截到目标防具上限（1）；对连环传导的每个后续目标，在按 `primary.dealt + 火焰加成` 计算后同样截到其自身防具上限。`青釭剑` 的 `ignore_target_armor=True` 跳过主要目标的上限（该次【杀】无视其防具），但后续其他目标仍按自身防具上限。截断发生在进入领域操作之前，因此这些候选伤害结果的 `DamageOutcome.requested` 记录的是截断后的 1（不是原始酒/古锭刀叠加值），`prevented` 不变。
- **失去装备回复。** `play` 新增 `armor_loss_recovery(state, card)`。装备替换时若被替换的旧牌为【白银狮子】且持有者已受伤，在 `card_effect` 帧内于移牌后调用 `RuleContext.recover_health(..., 1, ...)`，结果记入 `EquipUseOutcome.recovery`；【过河拆桥】弃置或【顺手牵羊】获得目标装备区【白银狮子】后，若原目标已受伤则同样回复 1 点并记入 `AreaTrickUseOutcome.recovery`。满血时不开回复且字段为 `None`。
- **边界。** 只实现生产伤害上限与通过装备替换/过河拆桥/顺手牵羊失去装备区【白银狮子】后的回复；未实现候选表条目中的 `gain_one_qi_marker`（“铮”标记）、其他失去装备路径（如死亡清理或在手牌中被弃）、濒死插入或多张装备同时失去，也不改变原型对【白银狮子】的拒绝与 S0 门禁。
- **验证与门禁。** 新增 `tests/test_standard_military_silver_lion_rules.py` 8 项：生产画像字段及原型查询仍拒绝、酒+古锭刀【杀】3→1、连环火焰后续 2→1、青釭剑跳过上限、替换【白银狮子】受伤回复／满血不回复、过河拆桥失去回复、顺手牵羊失去回复；并更新既有 `EquippedArmor` 纯查询期望字段。全套 **745 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。

### 65. 模拟原型同步【青釭剑】无视目标防具（2026-12-18，非正式原型）

§61 把【青釭剑】加入共享候选武器查询 `candidate_weapon_names`/`equipped_weapon` 后，非正式模拟原型也会接受该武器，但其【杀】流程尚未读取 `ignores_target_armor`，会让原型接受了装备却忽略效果。本次同步修正原型结算与文档，保持共享候选查询只有一套口径。

- **原型结算。** `BasicUsePrototype.use_slash` 在拥有者装备【青釭剑】时跳过目标防具的【杀】无效、不询问目标【八卦阵】、也不叠加目标【藤甲】的来向火焰 +1；打印范围 2、实体【闪】响应与其余流程不变。原型的 `_require_supported_table` 错误提示与 `use_equip`/`use_slash` 文档同步列出第三把可执行候选武器。
- **边界。** 仅同步原型与共享候选查询的一致性；仍不支持原型装备替换、青釭剑标记或其他武器效果，不改变生产切片与 S0 门禁。
- **验证与门禁。** `tests/test_standard_military_weapons.py` 新增 1 项覆盖原型中【青釭剑】无视【仁王盾】、不询问【八卦阵】且不触发【藤甲】火焰 +1。全套 **746 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。

### 66. 生产规则层武器【麒麟弓】可选弃置坐骑（2026-12-18，尚未准入）

候选武器表的【麒麟弓】是范围 5 的非锁定可选触发：拥有者以【杀】执行效果造成伤害后，可以弃置目标装备区里一张坐骑牌。本次把这一“伤害后可选确认”武器触发接入生产【杀】与【借刀杀人】强制【杀】，并同步共享候选查询所影响的模拟原型。

- **候选查询与装备。** `geometry` 解析【麒麟弓】候选条目并给 `_WeaponEffects`／`EquippedWeapon` 增 `discards_mount_on_slash_damage`（仅【麒麟弓】为真），`candidate_weapon_names` 现含四把武器；`PRODUCTION_EQUIPMENT_KINDS` 与 `EquipmentCardRules` 原因映射加入【麒麟弓】（`QILIN`），可装入/替换武器槽。
- **生产触发。** `ClosedPlayRules._resolve_qilin_bow_mount_discard(attacker, target, weapon, damage)` 仅在武器具备该效果、`damage.dealt > 0`、目标仍存活且目标装备区有至少一张候选坐骑时运行：先经 `RuleContext.confirm` 询问攻击者（原因 `standard_military.weapon/qilin_bow`，按钮“发动麒麟弓”／“不发动”）；接受后单张坐骑直接选中，两张坐骑时经 `Options` 以“坐骑：<describe>”为标签选择（原因 `standard_military.weapon/qilin_bow_choice`），校验仍在目标装备区后移入弃牌堆（原因 `standard_military.weapon/Qilin Bow discards mount`）。`BasicCardRules.use_slash` 与 `TrickCardRules._resolve_forced_slash` 都在造成正伤害后的效果帧内调用它，并把实际弃置的坐骑记入 `BasicUseOutcome.discarded_mount`／`ForcedSlash.discarded_mount`。被【闪】抵消、被防具无效、伤害未正或目标已死时不询问也不触发。
- **原型同步。** `BasicUsePrototype.use_slash` 对装备【麒麟弓】的拥有者实施同一可选确认与双坐骑选择（原因 `standard_military.prototype/qilin_bow`／`_choice`），`BasicUseResult.discarded_mount` 记录弃置结果；原先以【麒麟弓】作为“不支持武器”占位符的原型测试改用仍不支持的【寒冰剑】，原型文档同步为四把可执行候选武器。
- **边界。** 只实现【麒麟弓】在拥有者【杀】正伤害后的可选弃置一张目标坐骑；未实现其他武器触发/主动效果、装备失去触发的通用窗口、正式触发栈或转化【杀】；目标若在伤害后死亡，其装备已由死亡清理弃置，因此不会再触发弃置。S0 未冻结与覆盖门禁不变。
- **验证与门禁。** 新增 `tests/test_standard_military_qilin_bow_rules.py` 6 项：单坐骑确认后弃置、拒绝保留、双坐骑由拥有者选择并校验公开标签、无坐骑与【闪】抵消不询问、射程 5 命中距离 3、【借刀杀人】强制【杀】触发；`tests/test_standard_military_weapons.py` 新增 1 项原型【麒麟弓】可选弃置与候选查询期望更新。全套 **753 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。

### 67. 生产规则层武器【朱雀羽扇】可选改变普通【杀】属性（2026-12-18，尚未准入）

候选武器表的【朱雀羽扇】是范围 4 的非锁定可选触发：拥有者使用普通【杀】时可以改为火【杀】。本次把这一“声明【杀】后可选改变属性”的武器效果接入生产【杀】与【借刀杀人】强制【杀】，并同步共享候选查询所影响的模拟原型。

- **候选查询与装备。** `geometry` 解析【朱雀羽扇】候选条目并给 `_WeaponEffects`／`EquippedWeapon` 增 `changes_normal_slash_to_fire`（仅【朱雀羽扇】为真），`candidate_weapon_names` 现含五把武器；`PRODUCTION_EQUIPMENT_KINDS` 与 `EquipmentCardRules` 原因映射加入【朱雀羽扇】（`ZHUQUE_FAN`），可装入/替换武器槽。
- **生产触发与防具重判。** `BasicCardRules.use_slash` 与 `TrickCardRules._resolve_forced_slash` 在打开的伤害效果帧内，仅当攻击者装备【朱雀羽扇】且实际使用的实体【杀】牌面为普通【杀】时，经 `RuleContext.confirm` 询问攻击者是否发动（原因 `standard_military.weapon/zhuque_fan`，按钮“发动朱雀羽扇”／“不发动”）；接受后该伤害属性改为火焰并记 `BasicUseOutcome.nature_changed_by`／`ForcedSlash.nature_changed_by == "朱雀羽扇"`，拒绝或火/雷实体【杀】不询问且保持原属性。`armor.armor_invalidates_slash`／`ClosedPlayRules.armor_invalidates_slash_card` 接收实际结算性质（`nature`），【藤甲】只对普通性质的【杀】无效；因此转化后的火【杀】不再被【藤甲】无效，转而触发其火焰伤害 +1，并随 `_deal_production_damage` 的火焰性质继续连环传导。
- **原型同步。** `BasicUsePrototype.use_slash` 对装备【朱雀羽扇】的拥有者实施同一可选确认（原因 `standard_military.prototype/zhuque_fan`），接受后同样改为火属性并按实际性质重新执行防具无效与藤甲火焰 +1；`BasicUseResult.nature_changed_by` 记录来源，原型文档同步为五把可执行候选武器。
- **边界。** 只实现【朱雀羽扇】将普通实体【杀】改为火属性的可选确认；不含【酒】/其他武器对性质或伤害的额外改写、虚拟【杀】、其他武器触发/主动效果或正式触发栈。S0 未冻结与覆盖门禁不变。
- **验证与门禁。** 新增 `tests/test_standard_military_zhuque_fan_rules.py` 6 项：接受后对【藤甲】转为火【杀】并造成 2 点火焰伤害、拒绝后仍被【藤甲】无效、火/雷实体【杀】不询问、火属性经铁索连环传播、【借刀杀人】强制【杀】由攻击者发动；`tests/test_standard_military_weapons.py` 新增 1 项原型【朱雀羽扇】效果并更新候选查询与防具纯查询断言。全套 **760 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。

### 68. 生产规则层武器【寒冰剑】可选防止伤害并依次弃牌（2026-12-18，尚未准入）

候选武器表的【寒冰剑】是范围 2 的非锁定可选触发：拥有者的【杀】将要对有牌目标造成伤害时，可以防止此伤害并依次弃置目标两张牌。本次把这一“伤害前可选防止并以弃牌为代价”的武器效果接入生产【杀】与【借刀杀人】强制【杀】，并同步共享候选查询所影响的模拟原型。

- **候选查询与装备。** `geometry` 解析【寒冰剑】候选条目并给 `_WeaponEffects`／`EquippedWeapon` 增 `prevent_slash_damage_discard_count`（仅【寒冰剑】为 2，其余为 0），`candidate_weapon_names` 现含六把武器；`PRODUCTION_EQUIPMENT_KINDS` 与 `EquipmentCardRules` 原因映射加入【寒冰剑】（`HANBING_SWORD`），可装入/替换武器槽。
- **生产触发与依次弃牌。** `ClosedPlayRules._resolve_hanbing_sword_prevention(attacker, target, weapon)` 仅在武器具备计数、目标仍存活且手牌或装备区至少有一张牌时运行：先经 `RuleContext.confirm` 询问攻击者（原因 `standard_military.weapon/hanbing_sword`，按钮“发动寒冰剑”／“不发动”）。接受后不调用伤害领域操作，直接防止本次【杀】伤害（包括所有伤害加成与连环传导），并以 `Options` 逐次让攻击者选择目标手牌（同标签“目标的一张暗置手牌”）或装备区公开牌（“装备区：<describe>”）（原因 `standard_military.weapon/hanbing_sword_choice`）；每次选择后立即移入弃牌堆再询问下一张，至多两次或目标无牌为止。若弃置的是装备区【白银狮子】，仍对受伤目标触发领域回复 1 点（原因 `standard_military.weapon/Ice Sword Silver Lion loss recovery`）。`BasicCardRules.use_slash`／`TrickCardRules._resolve_forced_slash` 分别以 `BasicUseStatus.PREVENTED`、`prevented_by == "寒冰剑"`、`discarded_cards` 与 `recovery` 报告；拒绝发动或目标无牌时继续原伤害流程，目标已打出【闪】/红【八卦阵】、被防具无效或未造成伤害时不会询问。由于伤害被完全防止，连环状态不会被触发或清除。
- **原型同步。** `BasicUsePrototype.use_slash` 对装备【寒冰剑】的拥有者实施同一可选确认与依次弃置至多两张目标手牌/装备区牌（原因 `standard_military.prototype/hanbing_sword`／`_choice`），新增 `status="prevented"`、`prevented_by` 与 `discarded_cards`；原先以【寒冰剑】作为“不支持武器/装备”占位符的原型测试改用仍不支持的【青龙偃月刀】，原型文档同步为六把可执行候选武器。
- **边界。** 只实现【寒冰剑】在拥有者【杀】伤害前的可选防止与至多两张目标牌依次弃置；不含伤害领域操作的“防止”事件、技能防止、其他武器触发/主动效果、正式触发栈或转化【杀】。原型不支持【白银狮子】，因此原型路径不执行失去装备回复；生产路径的回复通过领域操作记录。S0 未冻结与覆盖门禁不变。
- **验证与门禁。** 新增 `tests/test_standard_military_hanbing_sword_rules.py` 7 项：防止并依次弃两张手牌、手牌与装备混合选择并触发【白银狮子】回复、仅一张牌时只弃一张、拒绝后正常伤害并保留牌、无牌目标不询问且打出【闪】后不询问、连环目标防止后不传导且保留连环、【借刀杀人】强制【杀】由攻击者发动；`tests/test_standard_military_weapons.py` 新增 1 项原型【寒冰剑】效果并更新候选查询/不支持占位。全套 **768 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。

### 69. 生产规则层武器【贯石斧】被【闪】抵消后的可选弃牌强伤（2026-12-18，尚未准入）

候选武器表的【贯石斧】是范围 3 的非锁定可选触发：拥有者的【杀】被目标的【闪】抵消后，若目标仍存活，可以丢弃两张自己的牌使该【杀】仍然造成伤害。本次把这一“抵消后付费强制伤害”效果接入生产【杀】与【借刀杀人】强制【杀】，并同步共享候选查询所影响的模拟原型。

- **候选查询与装备。** `geometry` 解析【贯石斧】候选条目（校验可选、触发与 `discard_two_cards` 代价）并给 `_WeaponEffects`／`EquippedWeapon` 增 `forces_damage_after_evade`（仅【贯石斧】为真），`candidate_weapon_names` 现含七把武器；`PRODUCTION_EQUIPMENT_KINDS` 与 `EquipmentCardRules` 原因映射加入【贯石斧】（`GUAN_SHI_AXE`），可装入/替换武器槽。
- **生产触发与代价。** `ClosedPlayRules._resolve_guan_shi_axe(attacker, target, weapon)` 仅在武器具备效果、目标仍存活且攻击者手牌加装备区合计至少两张牌时运行：先经 `RuleContext.confirm` 询问攻击者（原因 `standard_military.weapon/guan_shi_axe`，按钮“发动贯石斧”／“不发动”）。接受后由攻击者以 `Options` 依次选择两张己方手牌（公开标签“手牌：<describe>”）或装备区牌（“装备区：<describe>”）（原因 `standard_military.weapon/guan_shi_axe_choice`），每张校验后立即弃置；弃置装备区【白银狮子】仍对受伤攻击者触发领域回复 1 点（原因 `standard_military.weapon/Guan Shi Axe Silver Lion loss recovery`）。随后 `BasicCardRules.use_slash`／`TrickCardRules._resolve_forced_slash` 在保留原 `response`/`response_use`/`bagua` 抵消记录的同时，照常计算武器加成并结算伤害与连环传导、关闭效果，再弃置【杀】；被抵消并且实际打出【闪】时，效果保持开启直到是否发动与强制伤害结算完成。结果以 `forced_by == "贯石斧"`、`discarded_cards` 与 `recovery` 报告，基础牌 `BasicUseStatus` 为 `DAMAGED`；【借刀杀人】`ForcedSlash.evaded` 仍如实为真且同时带有 `damage` 与 `forced_by`。拒绝、牌数不足或目标死亡时不弃牌、不伤害并保持 `EVADED`。
- **原型同步。** `BasicUsePrototype.use_slash` 对装备【贯石斧】的拥有者在实体【闪】或红【八卦阵】虚拟【闪】后实施同一可选确认与依次弃置两张己方手牌/装备区牌（原因 `standard_military.prototype/guan_shi_axe`／`_choice`），新增 `forced_by` 与 `discarded_cards`；强制伤害结果返回 `"damaged"` 并保留 `response_card` 或 `bagua_judgment`。原型文档同步为七把可执行候选武器。
- **边界。** 只实现【贯石斧】在被实体【闪】或红【八卦阵】虚拟【闪】抵消后的可选两张己方牌代价与强制伤害；对虚拟【闪】是否属于“被【闪】抵消”按候选解释纳入并明示；不含技能防止、其他武器触发/主动效果、正式触发栈或转化【杀】。原型不支持【白银狮子】，因此原型代价弃牌不触发失去装备回复。S0 未冻结与覆盖门禁不变。
- **验证与门禁。** 新增 `tests/test_standard_military_guan_shi_axe_rules.py` 6 项：实体【闪】后接受并弃两张己方手牌强伤、拒绝保留抵消与手牌、己方不足两张牌不询问、代价含【白银狮子】触发受伤攻击者回复、红【八卦阵】虚拟【闪】后仍可强伤、【借刀杀人】强制【杀】由攻击者发动；`tests/test_standard_military_weapons.py` 新增 1 项原型【贯石斧】强伤并更新候选查询。全套 **775 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。

### 70. 统一伤害解析 profile 与低层伤害入口（2026-12-18，生产领域能力，尚未准入）

针对审查指出的“领域 `ctx.damage` 与生产 `_deal_production_damage` 两套入口”问题，本次先建立运行时级完整伤害解析 profile 与低层伤害入口的区分，使通用领域动作和技能上下文自动获得生产伤害语义；装备效果的通用能力注册仍留待后续。

- **领域入口。** `sgs.rules.domain.damage` 新增 `DamageResolver` 协议；`RuleContext` 新增异步 `resolve_damage(...)`（完整解析，带可选 `ignore_armor`）与 `apply_damage(...)`（绕过 profile 的底层 `deal_damage`），并在构造时可通过 `damage_resolver` 把 profile 安装到运行时，后续 `RuleContext.wrap(runtime)` 及 `SkillContext` 都可读取。`DealDamage._execute` 改为调用 `ctx.resolve_damage`，因此 `RuleContext.damage`、`BoundPlayer.damage` 与 `skill.damage` 在安装 profile 的运行时中自动走统一入口；未安装 profile 的既有夹具/领域上下文仍回退到原 `deal_damage` 行为。
- **生产 profile。** `sgs.rules.standard_military.play` 新增 `resolve_standard_military_damage`，把原 `_deal_production_damage` 中的【藤甲】火焰 +1、【白银狮子】主伤害与每次后续伤害上限、`ignore_armor`（青釭剑主要伤害跳过目标防具）以及连环火焰/雷电后续伤害迁移到模块级函数；profile 使用 `ctx.apply_damage` 调底层领域伤害（含后续伤害直接调用以避免二次传播），按存活座次顺序传播并清除连环 marks。`ClosedPlayRules` 构造时安装该 profile；`_deal_production_damage` 保留为薄包装转调 `context.resolve_damage`，现有基本牌/锦囊/装备切片调用点不变。
- **边界。** 本次不把武器/防具效果迁出基本牌或迁移到统一 Capability 注册表，不清除 `EquippedWeapon` 当前字段，也不改变 `ClosedPlayRules` 拒绝技能授予/非空处理区的封闭策略；技能作者若在未安装生产 profile 的运行时中调用伤害仍得到默认夹具语义。`Resolution` 尚未进入正式 Trace，`RuleQuery` 仍为基础查询，`CardUse` 执行器与尝试型响应仍未统一。S0 未冻结与 0/130 门禁不变。
- **验证与门禁。** 新增 `tests/test_standard_military_damage_resolver.py` 3 项：通用 `RuleContext.wrap(runtime).damage` 在安装 profile 后获得【藤甲】火焰 +1 与连环后续伤害并清除连环；通用上下文伤害获得【白银狮子】上限；`apply_damage` 绕过 profile 且 `resolve_damage(ignore_armor=True)` 跳过主要伤害的防具加成。既有 775 项全部通过，全套 **778 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。

### 71. 生产 RuleQuery provider 统一距离与射程口径（2026-12-18，生产领域能力，尚未准入）

针对审查指出“`RuleQuery.attack_range` 仍固定返回 1，而生产规则绕过它使用装备几何”的问题，本次为只读查询增加运行时级 provider，并让生产牌切片和通用上下文共享同一最终查询口径。

- **领域 provider。** `sgs.rules.domain.rulequery` 新增 `RuleQueryProvider` 协议；`RuleQuery` 增加可选 `_provider` 字段（不参与相等比较），未安装时保持原 `living_order`、基础存活座次距离与基础射程 1 的行为，安装后 `distance` 与 `attack_range` 在既有存活参数校验之后委托 provider，`in_attack_range` 自动使用两者。`RuleContext` 新增 `query_provider` 构造参数，将 provider 安装到运行时，并让后续 `RuleContext.wrap(runtime)` 与技能上下文经 `queries` 自动取得同一 provider。
- **生产口径。** `sgs.rules.standard_military.play` 新增 `StandardMilitaryQueryProvider` 与 `STANDARD_MILITARY_QUERY_PROVIDER`，用 `geometry.candidate_distance` 与 `candidate_attack_range` 回答最终定向距离和打印射程（几何错误转为 `RuleViolation`）；`ClosedPlayRules` 安装该 provider。`BasicCardRules.use_slash` 的目标距离/射程检查、`TrickCardRules.use_borrow_sword` 的受害者射程检查与 `use_snatch` 的距离 1 检查均改经 `self.context.queries`，不再直接调用几何查询；错误文案保持不变。
- **边界。** 本次只统一最终 `distance`／`attack_range`／`in_attack_range` 查询；`CanUseCard`、`CanTarget`、`ResponseRequirement` 等完整合法性/请求语境查询尚未实现，生产规则仍保留部分目标合法性内联检查；未安装 provider 的夹具/领域查询语义不变，装备效果注册表仍待后续。S0 未冻结与 0/130 门禁不变。
- **验证与门禁。** 新增 `tests/test_standard_military_rule_query.py` 2 项：生产 provider 对通用上下文返回武器射程、进攻/防御坐骑定向距离，而显式无 provider 的 `RuleQuery(state)` 保持基础值；`in_attack_range` 组合坐骑与武器范围且不同玩家互不影响。既有 778 项全部通过，全套 **780 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。

### 72. 统一 ResponseOffer 尝试型响应管线与八卦阵虚拟【闪】身份（2026-12-18，生产领域能力，尚未准入）

针对审查指出“`_request_evade` 特判八卦阵、尝试型响应未进入统一协议、红判虚拟【闪】没有与实体【闪】一致的 `CardUse` 身份”的问题，本次建立通用响应 offer 协议并把八卦阵接入为第一个尝试型 offer。

- **响应协议。** `sgs.rules.domain.cardrequest` 新增 `ResponseStatus`（`COMMITTED`／`GENERATED`／`ATTEMPT_FAILED`／`DECLINED`／`UNAVAILABLE`）、`ResponseOutcome(status, committed, virtual_use)`、`ResponseOffer` 协议（`available(ctx, request)` 与异步 `offer(ctx, request)`）以及 `request_response(ctx, request, offers)`：按调用方给出的顺序尝试，跳过不可用 offer，`ATTEMPT_FAILED` 继续后续 offer，提交/生成/拒绝或耗尽结束。`CardResponseOffer` 把既有物理/转化 `request_card` 适配为 offer；原 `request_card` API 保持不变。
- **八卦阵迁移。** `ClosedPlayRules._request_evade` 改为按顺序组装 `(BaguaResponseOffer(可选), CardResponseOffer())` 并调用 `request_response`；保持原确认文案、按钮、原因、红色判定成功／黑色失败后继续物理【闪】及拒绝后继续的原行为。红判生成虚拟【闪】时通过 `LogicalCard(generated_by="八卦阵", materials=())` 创建无材料虚拟牌身份，并在八卦阵效果下打开嵌套 `card_use` 帧与 `CardUse`；`EvadeResponse.virtual_use` 记录它，基本牌【杀】、借刀杀人强制【杀】与【万箭齐发】结果中的 `response_use` 在虚拟【闪】路径也记录该身份（物理【闪】路径仍记录实体 `CardUse`）。`BaguaResponseOffer.judgment` 保存本次实际判定的 `BaguaJudgment`。`LogicalCard.virtual` 现在同时覆盖技能转化牌与 `generated_by` 虚拟牌。
- **边界。** 本次只迁移八卦阵这一种尝试型响应；其他技能/装备响应 provider 的发现与注册、完整请求语境（主动使用/借刀要求/濒死等）、可用性剪枝、响应后的统一结算仍待后续；`CardRequest` 本身仍不携带完整语境，声明式技能 offer 尚未接入。`CardResponseOffer` 对物理与转化牌的候选发现仍委托既有 `request_card`。S0 未冻结与 0/130 门禁不变。
- **验证与门禁。** 更新既有八卦阵/借刀杀人/贯石斧红判断言以记录虚拟 `CardUse`；新增 `tests/test_response_offers.py` 3 项：八卦阵红判虚拟【闪】的 `CardUse` 身份、无材料/来源与嵌套 `card_use` 父链；`request_response` 顺序执行并在 `ATTEMPT_FAILED` 后继续提交实体闪；不可用跳过及 `DECLINED` 停止。全套 **783 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。

### 73. 统一失去装备能力注册表与集中移牌时机（2026-12-18，生产领域能力，尚未准入）

针对审查指出“【白银狮子】失去装备后的回复被装备替换、过河拆桥、顺手牵羊、寒冰剑与贯石斧等路径分别重复处理，失去装备时机应由统一机制承载”的问题，本次建立按装备名注册的窄能力表，并把生产规则层全部移牌收口到单一入口。

- **能力注册表。** `sgs.rules.standard_military.capabilities` 新增 `EquipmentLossCapability` 协议（只读名称与异步 `on_lost(ctx, owner, card)`）、`RecoverOnLossCapability(name, amount)`、只读映射 `EQUIPMENT_LOSS_CAPABILITIES`、查询 `equipment_loss_capabilities(name)` 与执行 `resolve_equipment_loss(ctx, owner, card)`；首个注册项为【白银狮子】失去后对受伤存活拥有者回复 1，满血/死亡/非正数量返回 `None`。
- **集中移牌时机。** `ClosedPlayRules._move_cards` 记录移牌前位于装备区的牌及拥有者，调用 `runtime.move_cards` 完成移动与公共事件后，为每张离开装备区的实体牌运行已注册能力并返回回复结果元组。装备替换、`_discard`、过河拆桥/顺手牵羊、寒冰剑与贯石斧代价弃置、麒麟弓卸坐骑、借刀杀人武器转移、铁索连环重铸与五谷丰登均改经 `_move_cards`；删除各路径中的重复【白银狮子】判断与 `armor_loss_recovery` 辅助函数，装备替换与区域锦囊从返回值取得 `recovery`／`loss_recovery`。
- **边界。** 本次只覆盖“实体装备牌离开装备区”这一窄时机与按牌名注册的能力，不包含技能授予、其他装备触发（使用/判定/伤害修正等）、死亡/回复/判定的通用窗口、条件式或强制/可选能力排序，也未统一装备与武将技能的能力模型。S0 未冻结与 0/130 门禁不变。
- **验证与门禁。** 新增 `tests/test_standard_military_equipment_loss_capabilities.py` 2 项：注册表查询【白银狮子】回复能力且未注册装备为空；受伤角色以【八卦阵】替换已装备【白银狮子】时经集中入口触发一次回复并记入装备结果。既有白银狮子、寒冰剑、贯石斧、区域锦囊与装备替换测试保持通过；全套 **785 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。


### 74. 结算帧 Resolution 写入 Trace 与 schema v6（2026-12-18，生产领域能力，尚未准入）

针对审查指出“Resolution 帧台账只存在于运行时内存，Trace 无法观察结算因果链”的问题，本次把每个结算帧的打开与关闭记录为标准轨迹记录，并将 Trace schema 升至 v6。

- **轨迹记录。** `sgs.contracts.trace` 新增 `ResolutionRecord(seq, resolution_id, frame_kind, parent, action)`（`action` 为 `opened`/`closed`，`kind="resolution"`），加入 `TraceRecord` 联合与 `TraceDocument.resolutions` 属性；`SCHEMA_VERSION` 升为 6，`serde` 完成 JSON 往返并拒绝未知 action。
- **运行时台账观察者。** `ResolutionLedger` 接受可选 `ResolutionObserver`，`open`／`close` 在栈更新后按序通知；`resolution_ledger(runtime)` 安装观察者调用 `GameRuntime.record_resolution_frame`，经共享序号分配器写入记录。嵌套帧按打开顺序与逆序关闭进入轨迹，异常退栈仍记录 `closed`；独立构造的 `ResolutionLedger()` 不安装观察者，不写轨迹。
- **边界。** `ResolutionRecord` 只记录帧身份、类型、父帧与开关动作，不携带牌/玩家载荷、不改变既有事件/决策/状态记录语义，也不回滚已提交牌或异常前的状态变更。真实原型的确定性重放因记录顺序确定而继续一致；历史 ADR/路线条目中的 v5 描述保持当时事实，当前合同为 v6。S0 未冻结与 0/130 门禁不变。
- **验证与门禁。** `tests/test_resolution.py` 新增 2 项：致命【杀】的 7 层嵌套帧在 Trace 中按打开/逆序关闭留痕并完成 schema v6 JSON 往返；被拒绝【决斗】异常退栈仍关闭已打开帧。更新 `test_trace_patches.py` 的 schema 断言及 `test_dying_outcomes.py` 的失败画像轨迹断言（无事件/状态变更，仅留帧开关记录）。全套 **787 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。


### 75. 通用 CardUse 结算执行器与提交前身份建立（2026-12-18，生产领域能力，尚未准入）

针对审查指出“`CardUse` 只是记录而非执行者、提交事件发生在 `CardUse`/`Resolution` 创建之前、各牌面重复手写提交与帧嵌套”的问题，本次新增通用 `CardUse` 结算执行器，并迁移全部生产顶层用牌路径。

- **执行器 API。** `sgs.rules.domain.carduse` 新增 `CardUseSettlement(context, committed, use, effects)` 与异步上下文管理器 `settle_card_use(...)`：先以 `CommitCard` 做提交前可用性检查（失败不建帧、不登记 `CardUse`、不留记录），再打开 `card_use` 结算帧并登记 `CardUse`，随后经共享 `CommitCard` 移牌、触发提交点记账并派发 `cards_moved`/`card_committed`，保证身份与因果帧先于提交事件。`settlement.effect(target=..., order=..., target_effect=...)` 打开嵌套 `card_effect` 帧、登记并收集 `CardEffect`，正常退出时关闭效果，异常退帧时保持 pending；执行器不移动最终去向，弃牌等收尾仍由调用方在 `card_use` 帧内完成。
- **生产迁移。** 基本牌【杀】【酒】【桃】、装备 `use_equip`、以及【无中生有】【决斗】【南蛮入侵】【万箭齐发】共享助手【桃园结义】【铁索连环】【借刀杀人】【火攻】【五谷丰登】【过河拆桥】【顺手牵羊】共享助手全部改用 `settle_card_use`/`settlement.effect`，删除各路径手写的 `commit_card` + 帧/台账嵌套。由 `request_card` 已提交的响应性 `PLAY`、虚拟【闪】与濒死救援的已提交/生成牌身份尚未纳入执行器，仍由既有代码打开帧。
- **边界。** 执行器统一提交前身份/帧建立、效果生命周期与提交顺序，但不含完整 Prepare/Commit/Resolve 阶段对象、回滚、跨牌共享的通用牌面效果分发或技能转化承诺的额外入口；失败提交前检查不产生记录，提交后异常按现状保留已移动牌并关闭帧。S0 未冻结与 0/130 门禁不变。
- **验证与门禁。** 新增 `tests/test_card_use_executor.py` 3 项：`card_use` 帧打开先于 `cards_moved`/`card_committed` 且身份关联该帧；非法提交前检查不建帧、不登记 `CardUse`、不改状态；效果上下文正常关闭而异常退栈留下 pending 效果并关闭帧。既有基本牌/装备/锦囊/裁决回归全部通过；全套 **790 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。


### 76. 全部生产 CardUse 身份统一由领域助手打开（2026-12-18，生产领域能力，尚未准入）

§75 的执行器覆盖顶层提交后，响应性 `PLAY`/`USE`（已由 `request_card` 提交）、八卦阵虚拟【闪】、借刀杀人强制【杀】与濒死救援仍手写 `open_use`/`open_effect`/`close_effect`。本次补齐领域助手并迁移剩余路径，使生产规则模块不再直接操作台账的打开/关闭原语。

- **领域助手。** `sgs.rules.domain.carduse` 新增同步上下文管理器 `open_committed_use(ctx, committed, user, targets=())`，为已提交逻辑牌打开 `card_use` 结算帧并登记 `CardUse`，产出可调用 `effect()` 的 `CardUseSettlement`；`open_virtual_use(ctx, logical, user, targets=())` 校验 `generated_by` 非空且材料为空，打开 `card_use` 帧并返回虚拟 `CardUse`。两者与 `settle_card_use` 共用同一帧/身份/效果生命周期。
- **迁移范围。** 响应性实体【闪】、【决斗】双方打出的【杀】、南蛮/万箭目标打出的【杀】/【闪】、【无懈可击】抵消链（含嵌套效果帧）、借刀杀人强制【杀】（含效果帧与武器流程）、濒死救援【桃】/【酒】与【八卦阵】虚拟【闪】全部改经上述助手；`standard_military` 模块内已无直接 `open_use`/`open_effect`/`close_effect` 调用，也未手写 `resolutions.frame`（伤害/濒死/回复帧由领域操作自身维护）。响应牌仍由 `request_card` 先提交、随后打开 `PLAY`/`USE` 帧，提交与身份的先后顺序保持不变，未在本条改变响应提议协议。
- **边界。** 本次只统一打开/帧/效果生命周期与调用入口，不改变各响应窗口的候选发现、尝试型 offer 语义、完整 `CardRequest` 语境或完整 Prepare/Commit/Resolve 回滚。S0 未冻结与 0/130 门禁不变。
- **验证与门禁。** `tests/test_card_use_executor.py` 新增 2 项（共 5 项）：已提交牌助手在帧内关联 `CardUse` 并正常关闭效果；虚拟助手接受无材料生成牌并在帧关闭后保留身份、拒绝非生成带材料逻辑牌且不建帧。既有全部回归通过；全套 **792 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。


### 77. 统一防具能力注册表与规则钩子分发（2026-12-18，生产领域能力，尚未准入）

针对审查指出“装备效果仍以布尔字段散布在基础规则判断中，新增装备需要修改【杀】/伤害/判定实现”的问题，本次把受支持防具的效果收拢为按装备名注册的能力对象，并让生产规则通过钩子分发而非读取专属布尔分支。

- **能力表。** `sgs.rules.standard_military.capabilities` 新增 `EquipmentCapability` 基类（中性默认的 `invalidates_slash`、`invalidates_area_trick`、`incoming_damage_bonus`、`incoming_damage_cap`、`response_offers`、`on_lost` 钩子）与具体能力 `BaguaCapability`／`RenwangShieldCapability`／`VineArmorCapability`／`CappedRecoverOnLossCapability`，注册于 `EQUIPMENT_CAPABILITIES`（四张受支持防具）；`equipment_capabilities(name)` 查询，`EQUIPMENT_LOSS_CAPABILITIES` 由表中的失去回复能力派生，保留原失去装备 API。`BaguaResponseOffer` 与 `BAGUA_REASON` 迁入该模块（`play` 保留导出）。
- **规则分发。** 新增 `resolve_slash_invalidation`、`resolve_area_trick_invalidation`、`resolve_incoming_damage_bonus`、`resolve_incoming_damage_cap`、`resolve_incoming_damage`、`equipment_response_offers`。生产 `resolve_standard_military_damage` 改经 `resolve_incoming_damage`，`play` 的 `armor_invalidates_*`／`armor_fire_bonus`／`armor_damage_cap` 兼容包装委托注册表，`_request_evade` 通过 `equipment_response_offers` 收集能力提供的响应 offer（`ignore_armor` 跳过全部防具 offer），不再直接构造 `BaguaResponseOffer`。
- **边界。** 注册表覆盖当前四张防具的窄钩子；武器/坐骑仍由 `geometry` 与 `EquippedWeapon` 字段描述，武将技能授予与统一 `SkillCapability` 模型尚未迁移，也不支持运行时动态注册、能力排序或来源实例。`armor.py` 的候选档案/原型查询保持不变。S0 未冻结与 0/130 门禁不变。
- **验证与门禁。** 新增 `tests/test_standard_military_equipment_capabilities.py` 4 项：四张防具均有唯一名称能力且无装备武器返回空；【杀】/区域锦囊无效钩子分发；藤甲火焰加成、白银狮子上限与 `ignore_armor` 绕过；八卦阵 offer 仅在可用时由钩子贡献且忽略防具时为空。既有全部回归通过；全套 **796 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。


### 78. CardRequest 类型化响应语境与八卦阵 purpose 判定（2026-12-18，生产领域能力，尚未准入）

针对审查指出“`CardRequest` 仍静态、八卦阵等响应提供者只能根据牌名与操作猜测请求语境、生产各处不传递请求来源”的问题，本次为 `CardRequest` 增加类型化目的与因果字段，并让生产请求与八卦阵可用性使用该语境。

- **语境字段。** `sgs.rules.domain.cardrequest` 新增 `ResponsePurpose` 枚举（`OTHER`、`EVADE`、`NULLIFY`、`SLASH_PLAY`、`SLASH_USE`、`DYING_RESCUE`）与 `CardRequest` 可选字段 `purpose`、`source_card`、`source_use`、`source_effect`、`beneficiary`；构造时校验 purpose 枚举与正整数字段（拒绝布尔、非正与错误类型），字段均有兼容默认值。
- **生产填充与判定。** `ClosedPlayRules._request_evade` 接受来源牌／使用／效果并填充 `EVADE` 语境（基本【杀】、区域【万箭齐发】与借刀强制【杀】均传入）；【无懈可击】请求填 `NULLIFY` 与被抵消效果身份；【决斗】/【南蛮入侵】响应填 `SLASH_PLAY`；借刀目标响应填 `SLASH_USE`；濒死救援填 `DYING_RESCUE` 与濒死受益者。`BaguaResponseOffer.available` 额外要求 `purpose=EVADE`，能力注册表测试验证其他 purpose 不贡献八卦阵 offer。
- **边界。** 语境目前为请求与 offer 提供静态字段，不含任意类型化载荷扩展、条件剪枝 API、动态 offer 注册、技能提供者上下文或完整正式响应合法性合同；各消费方仍按自身规则读取字段。S0 未冻结与 0/130 门禁不变。
- **验证与门禁。** 扩展 `tests/test_card_request.py` 构造校验（默认语境、合法语境字段、非法 purpose 与布尔/非正字段拒绝）及 `tests/test_standard_military_equipment_capabilities.py` 的非 EVADE purpose 不贡献八卦阵 offer 断言；全部既有回归通过，全套 **796 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。


### 79. RuleQuery 使用次数查询与生产 Slash/酒上限委托（2026-12-18，生产领域能力，尚未准入）

针对审查指出“使用次数仍由基础规则直接读取装备布尔字段、RuleQuery 只覆盖距离/射程”的问题，本次把每回合使用次数纳入可安装查询 provider，并迁移生产【杀】/【酒】限制检查。

- **查询扩展。** `sgs.rules.domain.rulequery` 新增基础表 `BASE_USE_LIMITS = {"杀": 1, "酒": 1}` 与 `RuleQueryProvider.use_limit(state, player, name)`；`RuleQuery.use_limit(player, name)` 校验存活玩家与非空牌名后委托 provider，无 provider 时返回基础表上限（未列牌名为 `None`，表示无该限制）。
- **生产实现与规则迁移。** `StandardMilitaryQueryProvider.use_limit` 对其他牌名返回 `None`，对【酒】返回 1，对【杀】在装备支持武器且 `ignores_slash_limit` 为真（【诸葛连弩】）时返回 `None`、否则返回 1；查询抛出的装备几何错误转换为 `RuleViolation`。`BasicCardRules.use_slash` 与 `use_wine` 的次数上限检查改经 `context.queries.use_limit`，保留原报错文案与提交点记账，`SLASH_LIMIT`/`WINE_LIMIT` 常量保留为导出兼容。
- **边界。** 查询只覆盖每回合使用次数（【杀】/【酒】）；手牌上限、技能/装备修正的完整使用合法性、阶段作用域化计数器与正式重置合同仍未实现，计数器本身仍存于现有引擎标记。S0 未冻结与 0/130 门禁不变。
- **验证与门禁。** `tests/test_standard_military_rule_query.py` 新增 1 项（共 3 项）：基础/provider 上限、【诸葛连弩】取消【杀】上限、无 provider 保持基础上限、空牌名与死亡玩家拒绝。既有全部回归通过；全套 **797 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。


### 80. 生产规则层接入静态技能修正与张飞/诸葛连弩组合（2026-12-18，生产领域能力，尚未准入）

针对审查指出“正式规则层整体拒绝带技能授予的桌面，无法验证【张飞·咆哮】与【诸葛连弩】等将装组合”以及“RuleQuery provider 未接触规则源修正器”的问题，本次把纯静态 `ModifierSpec` 技能授予接入生产查询口径并验证组合。

- **provider 合成修正。** `StandardMilitaryQueryProvider` 新增可选 `rule_source` 字段，`ClosedPlayRules` 为每个运行时用 `runtime.triggers` 构造 provider；`STANDARD_MILITARY_QUERY_PROVIDER` 保留为无规则源的默认实例。`use_limit` 对【杀】先以基础值 1 调用规则源的 `query_modifier("strike_limit", 1, state, subject=player)`（新增导出键 `STRIKE_LIMIT_KEY = "strike_limit"`，与既有 SDK 张飞修正键一致），`forbidden` 时返回 0，否则取非负修正值；装备【诸葛连弩】且未被禁止时返回 `None` 表示无上限。因此【咆哮】单独将上限提升到 `UNLIMITED_STRIKES`，与【诸葛连弩】组合后无上限，禁止修正仍优先归零。
- **封闭守卫收窄。** `ClosedPlayRules._require_supported_table` 改为逐授予检查：仅当 `runtime.triggers.definition(grant.skill)` 可解析且定义仅含静态 `ModifierSpec`（`triggers` 为空、`view_as is None`、`active is None`、`modifiers` 非空）时放行；未知技能或含触发/主动/转化能力的技能仍抛出原 `does not execute granted skills` 错误。
- **边界。** 生产切片只消费 `strike_limit` 查询；其他修正键暂不参与生产规则，触发/主动/转化技能仍整体拒绝，规则源缺失/不提供 `query_modifier` 时保持基础上限。S0 未冻结与 0/130 门禁不变。
- **验证与门禁。** 新增 `tests/test_standard_military_modifier_composition.py` 3 项：仅带【咆哮】授予时生产【杀】上限为 `UNLIMITED_STRIKES` 且可连续使用三次【杀】；【咆哮】与装备【诸葛连弩】组合时上限为 `None` 且多次【杀】均结算；带【关羽·武圣】这类非修正技能授予仍被拒绝。既有全部回归通过；全套 **800 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。


### 81. 生产摸牌/弃牌阶段规则与 draw_count/hand_limit 修正（2026-12-18，生产领域能力，尚未准入）

针对“生产切片只有出牌阶段，摸牌/弃牌阶段仅存在于夹具原型；RuleQuery 未覆盖摸牌数/手牌上限及其静态技能修正”的问题，本次新增生产阶段的摸牌与弃牌结算，并把两项计数纳入查询 provider 与规则源修正合成。

- **查询扩展。** `sgs.rules.domain.rulequery` 新增 `BASE_DRAW_COUNT = 2`、`RuleQuery.draw_count(player)` 与 `RuleQuery.hand_limit(player)`，`RuleQueryProvider` 增加对应方法；无 provider 时摸牌数为 2、手牌上限为 `max(0, health)`。`StandardMilitaryQueryProvider` 新增 `_modifier(key, base, state, player)` 经 `RuleBook.query_modifier` 合成修正（禁止返回 0，值截断非负），对 `draw_count` 与 `hand_limit` 生效并导出键 `DRAW_COUNT_KEY`／`HAND_LIMIT_KEY`；`use_limit` 也保持同样修正合成与禁止优先语义。
- **生产阶段规则。** 新增 `sgs.rules.standard_military.phases.TurnPhaseRules` 与 `DrawPhaseOutcome`／`DiscardPhaseOutcome`：`resolve_draw_phase` 要求当前玩家处于自己的 draw 阶段，按 `RuleQuery.draw_count` 调 `draw_with_recycle` 摸牌；`resolve_discard_phase` 要求当前玩家处于自己的 discard 阶段，按 `RuleQuery.hand_limit` 计算超限张数，未超限不询问，超限时以精确 `Subset` 让玩家选择并经理牌钩子弃置到弃牌堆。免费技能授予经既有纯 `ModifierSpec` 守卫放行，【周瑜·英姿】的 `draw_count +1` 与测试用 `hand_limit +1` 均可生效。
- **边界。** 只实现已进入阶段后的结算，不包含准备/结束阶段、调度器推进、阶段跳过、延时锦囊、完整回合生命周期或正式回合合同；弃牌选择仅手牌且不做技能触发的额外询问。S0 未冻结与 0/130 门禁不变。
- **验证与门禁。** 新增 `tests/test_standard_military_phases.py` 4 项：基础摸牌 2 与【周瑜】修正摸 3；弃牌阶段精确选择超限手牌并记录决定与弃置；`hand_limit` 修正及未超限不询问；错误阶段/玩家拒绝。全套 **804 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。


## 仍然未完成/后续顺序

1. 泛型类型化事件与去字符串 payload 的传输；扩大只读触发模式并让 before/after 等事实共用稳定事件合同；更细窗口权限与统一操作结果。正式身份模式仍需冻结 S0.3/S0.5 证据并实现随机分牌、选将/主公先动、死亡技能窗口与完整区域惩罚、正式结算切断及牌堆耗尽规则；原型 §26 只验证候选奖惩/终局可接入真实牌移动与观察，不是正式八人运行时。
2. 作者子集的下一条可组合能力：只读领域集合与 `SelectionSpec` 通用值/己方牌数量、元素过滤、可选取消（§16）以及规则侧 `where_group`/`SameBy` 元组关系校验（§17）已实现首段；公开关系解释/剪枝、依赖选择、跨角色 helpers、Cost、UsageAccount/History、完整 Conversion/UseRequest、类型化 RuleQuery/Constraint/Permission/Exemption 与扩展 Editor/Outcome 仍待实现，详见[可语义组合 DSL 提案](../proposals/semantic-composability-dsl.md)。§32 的 `CommitCard` 只打通把已声明逻辑牌连同材料原子交付给公共处理区的底层动作，不能替代这些选择、费用、次数与结算合同。仍保留更完整观察者 ActionView 投影与文字/key 一致性；查询采用窄接口，避免 `RuleContext` 堆成 God Object。
3. 泛化次数类型与正式作用域/重置合同（当前仅引擎按 turn id 维护的 `OncePerTurn`，更细定义未冻结）、提交前触发参数、伤害以外及其他角色的 EventPattern 目录。`Skill` 多能力容器与统一 `SkillDef` 元组已实现（§15），但跨武将动态共享/获得、所有权查询与按能力权限仍未实现；类型化 RuleQuery、统一 Selection/Cost/Conversion/Constraint 与 History/Account 按新提案分阶段结合正式规则验证。
4. 正式卡牌内容与用牌结算、正式试验策略与分析；这些是实现完整 MVP 的必要工作，不因新 DSL 方向缩减。§18–31 仅落地非正式的目标牌堆用牌/身份原型、候选装备几何、被动坐骑、两种自包含候选武器、更多候选武器效果（青釭剑、麒麟弓、朱雀羽扇、寒冰剑、贯石斧）与三种候选防具（含八卦阵窄判定、白银狮子仅生产）子集及脚本运行/重放适配；§32 已新增生产领域层的共享逻辑牌提交内核；§33–34 已让规则层生产模块用它执行只含实体基本牌的封闭出牌阶段与有限濒死链，§35 再把实体【无中生有】与嵌套【无懈可击】抵消链放进同一规则层封闭桌面，§36 加入实体【决斗】的轮替打出【杀】与失败伤害，§37 引入 `CardUse`／`CardEffect` 身份并把无懈可击的抵消目标从实体牌改为 pending 效果，§38 把四个物理手牌响应窗口统一为 `CardRequest`，§39 把次数/【酒】记账前移到提交点、先于 `cards_moved`/`card_committed` 触发窗口，§40 让【南蛮入侵】按存活座次为每名其他存活目标建立独立效果、逐目标无懈窗口与实体【杀】打出/受伤结算，§41 让 `CardRequest` 在物理手牌后提供规则来源的转化提案并按精确授予归因提交，§42 让【桃园结义】按存活座次为含使用者的每名存活目标建立独立效果、逐目标无懈窗口与回复结算，§43 让基本牌【酒】【杀】【桃】也打开并关闭 `CardUse`／`CardEffect` 身份，§44 引入 `Resolution` 帧台账与 `CardUse`／`CardEffect` 的帧引用，把基本牌与锦囊的嵌套无懈因果链显式化，§45 抽出多目标响应锦囊共享结算并加入【万箭齐发】，§46 以 `RuleQuery` 首段统一存活座次与基础距离/攻击范围查询，§47 加入【过河拆桥】与【顺手牵羊】的暗置手牌选择与无懈结算；§48 把伤害、濒死与回复领域操作纳入 `Resolution` 嵌套帧，形成如致命【杀】的 `card_use → card_effect → damage → dying → recovery` 因果链；§49 为物理 `PLAY` 响应（【闪】、【决斗】/【南蛮入侵】/【万箭齐发】打出的【杀】或【闪】）与濒死救援的【桃】/【酒】补上 `CardUse` 身份和嵌套 `card_use`／`card_effect` 帧；§50 实现生产【五谷丰登】的公开亮牌与逐目标无懈/必选获得；§51 新增不移动牌的公开亮牌领域操作 `reveal_hand_card` 并实现生产【火攻】的展示、同花色弃置与火焰伤害；§52 允许单张预置【八卦阵】并让生产【杀】/【万箭齐发】的【闪】请求先询问可选领域判定（红判虚拟【闪】、黑判继续实体请求），判定纳入 `judgment` 帧；§53 新增生产 `EquipmentCardRules.use_equip`，把手中实体【八卦阵】经共享提交与 `CardUse`/帧装入空装备区；§54 将生产装备扩展到受支持武器【古锭刀】（攻击范围2、对无手牌目标伤害+1且可与酒叠加）与【诸葛连弩】（取消每回合【杀】次数上限），并按护甲/武器槽校验装备区；§55 把七张候选坐骑接入生产装备槽，并让生产【杀】射程与【顺手牵羊】距离 1 检查使用坐骑定向距离；§56 实现生产【借刀杀人】：目标 A 须装备受支持武器，经无懈后 A 可对射程内受害者 B 使用实体【杀】（共享含八卦阵的 Evade 请求与古锭刀加成），否则武器移入使用者手牌；§57 实现生产【铁索连环】的横置/重置状态与连环角色受火焰/雷电伤害时的等量同属性传导（`DamageOutcome.follow_up`）及清除；§58 接入生产【仁王盾】/【藤甲】的【杀】无效与藤甲火焰伤害 +1（含强制【杀】与连环后续伤害）；§59 补齐生产【藤甲】对【南蛮入侵】【万箭齐发】的无效条款；§60 支持生产装备牌的同槽替换与旧牌弃置（`EquipUseOutcome.replaced`）；§61 接入生产武器【青釭剑】射程 2 与【杀】无视目标防具；§62 支持出牌阶段【铁索连环】重铸（非使用动作，置入弃牌堆后摸一张）；§63 把生产【过河拆桥】／【顺手牵羊】的选牌范围扩展到目标手牌与装备区（`AreaTrickUseOutcome.chosen_area`）；§64 解析生产防具【白银狮子】并接入每次伤害上限 1 与失去装备后受伤回复（替换、过河拆桥、顺手牵羊路径）；§65 同步模拟原型【青釭剑】无视目标防具并新增 1 项原型测试；§66 接入生产武器【麒麟弓】范围 5 与【杀】正伤害后可选弃置目标坐骑（含原型同步）；但尚未形成完整牌面包、完成证据冻结或接入准入。下一步按统一结算模型分阶段补齐：完整 Prepare/Commit/Resolve 阶段对象与回滚、需要先判定的尝试型响应 provider（如八卦阵）、扩展的 `RuleQuery`（装备/技能修正、使用次数与正式目标合法性）与作用域化规则状态；同时补齐正式用牌请求、响应/取消/濒死等完整合同、其余牌面与技能，并冻结相应证据、建立可核验的正式覆盖，不能继续用候选原型或狭窄生产切片代替门禁进度。

ADR 不表示 MVP 完成；实际进度与规则门禁见路线表。

### 82. 持续性规则效果与青釭剑按规则时机的防具失效（2026-12-18，生产领域能力，尚未准入）

针对青釭剑把 `ignore_armor` 布尔值穿过伤害解析、八卦阵响应与装备失去查询、无法覆盖结算中嵌套技能效果与失去来源装备后仍应撤回的问题，并依据选定历史基线 `sn=123` 对【青釭剑】的明确条款与长例证，本次把规则临时改变建模为具有独立生命周期的持续性规则效果。

- **规则基线条款（候选证据）。** `sn=123` 写明【青釭剑】为锁定技，当【杀】指定目标后，使用者获得 1 枚“铮”，令该目标的防具技能于以下情况之一发生之前无效：①对该目标无效的此【杀】使用流程结束；②此【杀】被【闪】抵消；③防止该目标因执行此牌效果而造成的伤害；④确定该目标因执行此牌效果而造成的伤害最终值。条文例子区分：张角【雷击】/【鬼道】发生在【闪】响应过程中时白银狮子仍被禁用；庞德【猛进】发生在【杀】被【闪】抵消之后时白银狮子已恢复；多目标【杀】中另一目标在自身效果结算前即使受到来自其他目标结算的技能伤害，其防具仍处于失效；自己目标效果结算结束后其防具恢复而其他目标仍按各自进程独立失效。该蒸馏记录于 [巴哈姆特来源记录](../../references/bahamut-rules.md)，未改写 manifest 的候选未冻结状态。
- **持续性规则效果领域层。** 新增 `sgs.rules.domain.ruleeffects`：`RuleEffectId`／`CapabilityGrantId`、`CapabilityCategory`、`DisableCapabilities(category)`、`RuleEffectUntil`（时机 + 可选 subject／card_use／card_effect 匹配）、`RuleEffectEvent`、`RuleEffect` 与按运行时挂载的 `RuleEffectLedger`。`RuleContext.apply_rule_effect` 施加并返回独立身份句柄，`revoke_rule_effect` 按身份显式撤回，`signal_rule_event` 将规则语义里程碑交给活动效果的声明式终止条件，`capability_disabled(player, category)` 作为统一能力有效性查询。效果身份与来源能力解耦：撤回不查询原装备/技能是否仍有效，同一玩家同类别的多个效果独立存在，撤回其中一个不会在另一个仍生效时恢复能力。观察者把 `applied`／`revoked` 写为 `RuleEffectRecord`（来源、对象、修正类型、类别、因果身份与动作），`TraceDocument.rule_effects` 可筛选，Trace schema 由 v6 升至 v7 并支持 JSON 往返。第一个修正类型为 `DisableCapabilities`，其余修正器与动态 Trigger/Provider 贡献不在本次范围。
- **统一有效性查询与青釭剑迁移。** 生产防具能力 resolver（【杀】/区域锦囊无效、伤害加成/上限、失去装备回复与八卦阵响应 offer）统一接收 `RuleContext` 并先查询 `capability_disabled(owner, capability.category)`；`resolve_incoming_damage`、`equipment_response_offers` 与生产伤害 profile 不再有 `ignore_armor` 参数。`apply_qinggang_armor_disable` 为单个目标效果施加 `DisableCapabilities(ARMOR)`，`correlation_effect` 指向该目标 `CardEffectId`，终止条件枚举四个基线语义时机。生产【杀】与【借刀杀人】强制【杀】在目标效果开始时施加，在目标效果结束发出 `slash.target_effect_settled`、在实体/虚拟【闪】响应结算后发出 `slash.evaded`（早于【贯石斧】等后续效果）；`deal_damage` 接受可选 `source_effect`，在伤害被防止时发出 `damage.prevented`，在最终伤害值确定后、扣血/濒死/`damage.after` 之前发出 `damage.finalized`；连环后续伤害不携带主目标 `source_effect` 并使用各自目标的有效性。因此青釭剑失效持续到目标效果、嵌套技能、【闪】响应及其间伤害/失去装备查询，但在最终伤害确定后与【闪】抵消后按规则恢复防具；结算中移走青釭剑不影响独立效果按语义时机撤回。生产【杀】当前仍为单目标，多目标【杀】的逐目标独立生命周期由领域效果机制与测试验证，尚未接入多目标【杀】入口、铁骑等指定目标触发排序或“铮”标记。
- **验证与门禁。** 新增 `tests/test_rule_effects.py` 8 项：台账施加/信号撤回/按身份重复撤回拒绝/轨迹序列化往返；独立台账；目标维度的防具有效性隔离；集中移牌钩子下被禁用白银狮子失去回复跳过；青釭剑在 `damage.before` 期间有效、`damage.after` 前撤回及轨迹次序；【闪】响应中嵌套技能伤害仍无视目标【藤甲】且移走青釭剑后仍撤回；四个基线语义时机按效果身份结束且其他目标保持失效；伤害防止分支在 `damage.prevented` 事件前撤回。既有回归全部通过；全套 **812 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0）。

### 83. 统一逻辑牌使用入口与借刀杀人强制【杀】收敛（2026-12-18，生产规则层能力，尚未准入）

上一阶段把青釭剑的防具失效改为按规则语义时机的持续性效果，但【借刀杀人】强制【杀】仍在 `TrickCardRules._resolve_forced_slash` 中保留了一份独立【杀】结算副本，既无法自动继承普通【杀】后续规则修正，也使“卡牌效果要求另一张牌使用”缺少统一入口。本次按“用统一请求与权限描述使用，用同一规则结算”的方向收敛【杀】路径。

- **请求与权限模型。** 新增 `sgs.rules.standard_military.usage`：`UseCardRequest` 描述逻辑牌名称、目标、材料、操作、归因、原因与 `UsePermission`，全新请求由 `use_card` 提交，已提交请求（如响应收集或强制使用选出的牌）必须与共享 `CommittedCard` 的牌名、材料、操作及归因严格一致；`UsePermission` 持有 `UseWaiver` 集合，明确区分并豁免普通限制：`PLAY_PHASE`（本人已进入出牌阶段）、`TARGET_RANGE`（目标距离/攻击范围）、`USE_LIMIT`（每回合次数检查且不记提交次数）、`WINE`（忽略已蓄【酒】加成且不消耗），卡牌自身条件与效果结算不可豁免。因此权限不是布尔绕行开关，调用方能声明哪些普通限制不适用，规则仍需验证存活、目标、材料归属等自身语义。
- **统一执行入口。** `use_card(rules, request)` 经 `CardUseRule.plan` 预检并取得提交钩子，再按请求状态选择 `settle_card_use`（全新提交）或 `open_committed_use`（已有提交身份），在同一 `CardUseSettlement` 内调用 `CardUsePlan.resolve`，返回 `CardUseExecution`（共享 `CommittedCard`／`CardUse`／`CardEffect` 身份与卡牌结果）。这消除各调用方自行打开帧、管理提交钩子与结果映射的重复，也保持 `Resolution` 因果帧嵌套与现有提交语义不变。
- **【杀】规则提取与【借刀杀人】迁移。** 原 `BasicCardRules.use_slash` 与 `TrickCardRules._resolve_forced_slash` 的重复结算合并为 `SlashCardRule`／`SlashUsePlan`（位于 `basic`，导入时惰性分派以避免循环依赖）：`plan` 负责条件、距离、次数、【酒】与提交钩子规划，`resolve` 负责防具失效、朱雀羽扇确认、无效判定、【闪】请求、贯石斧/寒冰剑/麒麟弓、伤害与弃牌。`BasicCardRules.use_slash` 仅从实体牌构造普通 `UseCardRequest`；【借刀杀人】不再复制【杀】实现，而以 `UseCardRequest.for_committed` 携带 `PLAY_PHASE`／`USE_LIMIT`／`WINE`／`TARGET_RANGE` 四类豁免调用 `use_card`，并把同一结果映射为 `ForcedSlash`。强制【杀】的【闪】请求现使用共享 `standard_military.basic/evade` 决策原因（原 `standard_military.tricks/borrow_sword_evade` 移除），保持同一【杀】规则行为一致；`BasicUseOutcome` 新增 `evaded` 字段供结果映射。
- **范围与验证。** 其他基本牌、锦囊与技能尚未迁移到 `use_card` 注册表，转化/虚拟【杀】与技能能力统一注册亦未实现；当前仅【杀】规则可被分派，未注册牌名在提交前以原拒绝类型失败。新增 `tests/test_standard_military_card_use.py` 6 项与【借刀杀人】集成 1 项测试覆盖全新请求共享身份、未注册牌零写入拒绝、四类豁免语义、次数/【酒】提交记账及强制【杀】忽略目标【酒】、已用次数与回合外阶段；全套 **819 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；Trace schema 保持 v7，`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0），S0 仍未冻结。

### 84. 拆分生产桌面校验与允许已定义技能共存（2026-12-18，生产规则层能力，尚未准入）

针对审查指出 `ClosedPlayRules._require_supported_table` 同时承担阶段/动作合法性与桌面完整性检查，并且只要桌面上存在技能授予（即使技能定义已完整可执行）就整体拒绝，导致生产卡牌规则无法与武将技能在同一运行时组合验证，本次拆出独立的桌面校验组件并收窄封闭策略。

- **`TableValidator` 与动作合法性分层。** 新增 `sgs.rules.standard_military.play.TableValidator`，只校验桌面结构与封闭切片兼容性：每个技能授予必须能由 `runtime.triggers.definition` 解析出规则内容定义，处理区必须为空，装备区必须仍为已支持的槽/牌形状，判定与移除区必须为空；不检查当前阶段、当前玩家、手牌、距离、次数等动作条件。`ClosedPlayRules.__init__` 持有 `self.table = TableValidator(runtime, self.violation)`，原 `_require_supported_table` 保留为先检查已进入阶段（兼容既有错误与顺序）再调用 `self.table.validate()` 的薄包装；基本牌、锦囊、装备与阶段规则继续通过各自继承的 `violation` 类型抛出原错误。
- **已定义技能与卡牌共存。** 校验不再限制技能能力种类：只要技能定义存在，静态修正、触发、主动与视为牌能力均可出现在生产桌面，各自通过运行时规则源的对应入口执行；未定义技能的授予仍在提交前拒绝。生产【杀】/区域锦囊/伤害派发经同一 `GameRuntime` 事件栈，因此已安装且条件满足的触发技能会在卡牌伤害等窗口真实运行：验证中新安装 `RuleBook(XiahouDun)` 并授予【刚烈】后，生产【杀】命中触发了真实 `invoke`、判定、伤害来源择优与嵌套领域伤害（含决策记录、事件父链与 invocation 记录），说明卡牌与技能共享结算而非并行隔离。桌上带有已定义【关羽·武圣】时普通【杀】也不再被整体拒绝而正常结算；主动技能入口、视为牌转化路径与响应窗口中的转化/虚拟响应提供仍未接入牌切片，因此不宣称这些能力已可用。
- **验证与门禁。** 新增 `tests/test_standard_military_skill_table.py` 2 项：`TableValidator` 不要求已进入阶段但能独立拒绝判定区牌；生产【杀】触发已定义【刚烈】并造成嵌套伤害，校验决策、事件序号与 invocation 归因。原 `tests/test_standard_military_modifier_composition.py` 中“已定义非修正技能必被整体拒绝”的用例更新为普通【杀】在带【武圣】授予的桌上正常结算；未知技能授予的拒绝仍由基本牌/锦囊封闭测试覆盖。全套 **821 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；Trace schema 保持 v7，`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0），S0 仍未冻结。

### 85. 生产动作空间与自动回合循环（2026-12-18，生产规则层能力，尚未准入）

针对审查指出生产切片只有逐动作入口、缺少统一合法动作集合和能持续驱动回合的自动循环，测试只能手工逐个调用牌方法的问题，本次新增 `ActionSpace`、由卡牌规则提案驱动的出牌动作生成，以及消费调度器的 `run_game`。

- **规则提案与共享规划。** `usage.CardUseRule` 协议增加 `accepts(name)` 与 `propose(rules, player)`；`registered_card_use_rules()` 返回当前已迁移规则（目前仅 `SlashCardRule`，因此只提案手中实体【杀】面与存活其他角色的组合），`plan_card_use(rules, request)` 暴露与 `use_card` 共用的零副作用规划校验。动作生成与执行因此共享同一合法性来源，不重复手写距离/次数/阶段条件；注册新牌规则并实现提案后，动作空间会自动扩展。
- **动作空间。** 新增 `sgs.rules.standard_military.actions`：`ActionSpace[T]` 持有有序不可变动作元组并提供 `iter_actions()`、`contains(action)` 与 `sample(random.Random)`（空集采样报错，采样只用调用方 RNG，不触碰游戏随机源）；`EndPlay(player)` 与 `UseCardRequest` 组成 `PlayAction`；`generate_play_actions` 校验当前玩家已进入 play 阶段和桌面结构有效后固定加入 `EndPlay`，再以 `plan_card_use` 过滤各规则提案中的非法目标/次数等请求，`describe_play_action` 为决策视图生成玩家可见标签。当前出牌动作空间只包含结束出牌与合法【杀】请求；【酒】【桃】、装备和锦囊仍走原有便捷方法，尚未迁入 `use_card` 注册，不会出现在该空间中。
- **自动回合循环。** 新增 `sgs.rules.standard_military.loop.run_game(runtime, max_phases=200, max_actions=500)`：只接受 draw／play／discard 调度阶段的子集；按 `TurnScheduler.next_phase` 推进，`set_phase_context` 发布回合/阶段上下文后调用 `TurnPhaseRules` 结算摸牌与弃牌；play 阶段反复生成动作空间并通过 `runtime.choose(..., reason="standard_military.play_action")` 请求玩家选择，选中 `UseCardRequest` 后经统一 `use_card` 执行并重新生成空间，选中 `EndPlay` 后退回调度器。存活玩家不超过一名返回 `last_alive`，调度器耗尽、触达 `max_phases` 或 `max_actions` 也返回带阶段/回合/动作计数与存活玩家的 `GameLoopResult`，保证有限集成运行不会无限循环。
- **验证与门禁。** 新增 `tests/test_standard_military_play_loop.py` 5 项：`ActionSpace` 迭代/包含/可复现抽样与空集拒绝；出牌空间只列出结束出牌及合法【杀】请求、使用后受次数限制刷新、非 play 阶段/非当前玩家拒绝；`run_game` 自动摸牌、选择【杀】、真实击杀并返回 `last_alive`；无攻击脚本经 max_phases 跨两回合完整结算摸/出/弃阶段并检查弃牌选择。全套 **826 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；不新增 Trace schema 字段，`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0），S0 仍未冻结。

### 86. 基本牌与装备统一接入 `use_card` 及动作空间（2026-12-18，生产规则层能力，尚未准入）

上一轮建立统一 `use_card` 入口时仅【杀】规则迁入注册表，【酒】【桃】与装备仍各自实现合法性、提交钩子和结算流程，导致动作空间只能列出【杀】。本次把这三类已实现牌面统一迁入同一入口，并让动作空间自动覆盖它们。

- **统一规则与规划。** 在 `basic` 新增 `WineCardRule`／`WineUsePlan` 与 `PeachCardRule`／`PeachUsePlan`，在 `equipment` 新增 `EquipCardRule`／`EquipUsePlan`：`plan` 验证全新请求、`USE` 操作、单实体材料、目标的适格性（【酒】【桃】与装备均以使用者本人为目标）、`_require_supported_table`、`_require_play_card`，以及【酒】每回合次数、 【桃】受伤条件或装备槽位/被替换牌；【酒】的提交钩子仍写 `wine_used`／`wine_pending` 标记，【桃】与装备不写提交钩子。`resolve` 在同一 `CardUseSettlement` 中打开目标 `CardUse`/`CardEffect` 身份，完成弃牌、回复或装备替换（保留失去【白银狮子】的恢复结果），分别返回原 `BasicUseOutcome`／`EquipUseOutcome`。`BasicCardRules.use_wine`／`use_peach` 与 `EquipmentCardRules.use_equip` 改为仅构造 `UseCardRequest` 的薄包装，旧调用方与错误类型保持不变；`usage.registered_card_use_rules()` 现返回【杀】【酒】【桃】与装备四条规则。
- **提案驱动的动作空间。** 三条新规则实现 `accepts` 与 `propose`，只从使用者手牌提出实体牌候选（【酒】【桃】/装备指向本人）；`generate_play_actions` 经共享 `plan_card_use` 过滤后自动把合法【酒】、【桃】（仅受伤时）与受支持装备加入出牌空间，并在每次使用后重新计算（【酒】次数耗尽、满血【桃】、装备离手等自动消失）。【锦囊】尚未迁移，故仍不出现在动作空间；转化/虚拟牌、技能主动动作也不在范围内。
- **验证与门禁。** 更新动作空间测试以期待【酒】请求、验证满血【桃】被过滤，并新增 1 项测试在同一运行时中通过 `use_card` 依次执行【酒】【桃】【八卦阵】，观察动作空间随状态缩减与装备区落位；未注册牌拒绝测试改用尚未迁入的【无中生有】。既有 Wine／Peach／Equipment 测试全部通过；全套 **827 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；Trace schema 保持 v7，`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0），S0 仍未冻结。

### 87. 主动技能进入出牌动作空间与自动循环（2026-12-18，生产规则层能力，尚未准入）

前一轮已允许定义技能与卡牌共存并让触发技能在生产伤害中运行，但出牌动作空间仍只枚举已注册卡牌规则，主动技能只能由专用测试代码直接调用 `active_requests`/`execute`，自动循环无法选择它们。本次把主动技能 offer 纳入同一动作空间与执行入口。

- **动作与执行。** `actions` 新增不可变 `UseActive(player, instance, skill, offer)`（校验玩家、授予实例、技能 ID 与 `ActiveRequest`），`PlayAction` 扩展为 `EndPlay | UseCardRequest | UseActive`。`generate_play_actions` 在阶段/桌面校验和卡牌提案过滤后，从 `runtime.triggers.active_requests(runtime, state, player)` 枚举当前可用 offer 并转为 `UseActive`，`describe_play_action` 直接使用 offer 标签；`execute_play_action` 在执行前重新查询当前 offer 列表确认该技能/实例/offer 仍合法，再调用 `SkillDef.active.execute`（进入既有 `committed_invocation`、参数选择与 skill 上下文），对 `UseCardRequest` 则仍委托共享 `use_card`。`run_game` 现在既可选择使用卡牌，也可选择执行主动技能并计入 `actions_taken`。
- **验证与门禁。** 新增 1 项测试在带【孙权·制衡】授予的生产运行时中运行 `run_game(max_phases=3)`：策略在第一次出牌行动选择动作空间中的“制衡”offer，处理 `standard.zhiheng/discard` 的 `Subset` 选择后观察到真实 `InvocationRecord`（`committed`/`completed`），第二次出牌行动因 `OncePerTurn` 已扣除而不再提供制衡并选择结束出牌，最终以 `max_phases` 停止且 `actions_taken == 1`。既有动作空间、卡牌使用与循环测试全部通过；全套 **828 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；仍不支持视为牌转换/响应转化、锦囊动作、阶段事件或身份胜负，Trace schema 保持 v7，`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0），S0 仍未冻结。

### 88. 视为牌转换【杀】接入统一出牌规则与动作空间（2026-12-18，生产规则层能力，尚未准入）

规则源已经能通过武将类的 `@view_as` 提供带来源技能/实例的虚拟牌视图（例如【关羽·武圣】把红色非【杀】手牌视为【杀】），但生产出牌切片此前只提案实体手牌中的【杀】，动作空间也看不到转换使用。本次将单材料出牌阶段转换【杀】接入既有 `SlashCardRule`／`UseCardRequest`／`ActionSpace`，不新增平行结算路径。

- **提案与提交前复核。** `SlashCardRule.propose` 在实体【杀】请求之外，读取运行规则源的 `virtual_cards(state, player, "play")`，仅接纳牌名属于【杀】牌面且带完整 `source_skill`／`source_instance` 的视图，为每个存活其他目标生成带材料与归因的 `UseCardRequest`。`SlashCardRule.plan` 对转换请求要求 `source_skill` 与 `source_instance` 同时存在、恰有一张材料，并在任何提交前通过 `CommitCard.available` 复核该技能授予与材料当前仍被精确提供；不符合的请求（如黑色材料或无实例）以 `RuleViolation` 拒绝且零状态/轨迹写入。预提交的转换请求在本切片明确拒绝；次数、目标距离、【酒】加成与提交钩子仍复用与实体【杀】相同的规划。
- **虚拟牌面结算与材料弃置。** `SlashUsePlan` 记录全部材料与转换标记：解析阶段以虚拟牌名与材料的花色/点数构造有效牌面参与防具无效检查，因此【藤甲】仍无效普通【杀】而【仁王盾】按材料实际花色判断；伤害事件不附物理牌 ID，结算完成后经泛化的 `_discard_cards` 将全部材料移入弃牌堆。实体路径保持原物理牌面与事件载荷；`describe_play_action` 为转换请求显示规则内容提供的技能名与“将<材料>当【杀】使用”。
- **范围与验证。** 新增 `tests/test_standard_military_view_as.py` 3 项测试：出牌动作空间提供武圣转换请求且 `use_card` 产生共享 `card_commit`／`card_use` 身份、虚拟归因与材料弃置；藤甲按虚拟牌名无效转换普通【杀】；黑色材料与缺失实例在提交前拒绝且状态/记录不变。全套 **831 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；仍不支持视为牌响应、多材料视为、预提交转换、锦囊动作或正式阶段时序，Trace schema 保持 v7，`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0），S0 仍未冻结。

### 89. 首个锦囊【无中生有】接入统一出牌规则与动作空间（2026-12-18，生产规则层能力，尚未准入）

统一 `use_card` 注册表已覆盖基本牌、装备与单材料视为【杀】，但所有锦囊仍只能通过 `TrickCardRules` 的专用方法直接调用，动作空间与自动循环看不到任何锦囊动作。本次先把【无中生有】接入同一规则协议，并抽出可复用的无懈窗口助手。

- **规则与规划。** 新增 `InsightCardRule`／`InsightUsePlan`：`accepts("无中生有")`；`propose` 为当前存活玩家手牌中的每张【无中生有】生成 `targets=(user,)` 的请求；`plan` 在没有提交前要求全新 `USE` 请求、受支持桌面、恰好一张材料、目标为使用者本人，经 `_require_play_card` 校验本人已进入的出牌阶段与手牌归属，并保留“牌堆至少两张、不重洗”的旧拒绝。`resolve` 在共享 `CardUseSettlement` 中打开目标效果并运行 `resolve_nullification`，外层有效取消时弃置锦囊并返回 `NULLIFIED`，否则从牌堆顶真实摸两张、弃置锦囊并返回 `DRAWN`。公共 `resolve_nullification(rules, target_effect)` 从原专用方法提取，仍使用 `CardRequest`、`open_committed_use` 与递归无懈链；`TrickCardRules._resolve_nullification` 委托它以保留既有调用。
- **统一入口与循环。** `use_insight` 保留原有预检与错误类型后仅构造 `UseCardRequest` 并调用 `use_card`，返回同一 `TrickUseOutcome`。`registered_card_use_rules()` 加入 `INSIGHT_CARD_RULE`，因此 `generate_play_actions` 经 `plan_card_use` 自动过滤并加入合法的【无中生有】动作，`run_game` 可自动选择、执行并继续到结束出牌；描述沿用物理牌 `使用「无中生有」花色点数`。
- **范围与验证。** 新增 `tests/test_standard_military_trick_use.py` 3 项测试：动作空间提供【无中生有】并经 `use_card` 产生共享身份、抽牌与弃置；错误目标与短牌堆在提交前零写入拒绝；`run_game` 选择并完成该动作。原锦囊/无懈/动作空间测试通过（未注册牌用例改用【决斗】）；全套 **834 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；其他锦囊、延时锦囊、正式阶段时序与身份胜负仍未接入，Trace schema 保持 v7，`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0），S0 仍未冻结。

### 90. 【决斗】接入统一出牌规则与动作空间（2026-12-18，生产规则层能力，尚未准入）

在【无中生有】验证首个锦囊路径后，本次把单目标响应型锦囊【决斗】接入同一规则协议，重点验证无懈链与轮替响应助手不依赖 `TrickCardRules` 专用实例方法。

- **规则与规划。** 新增 `DuelCardRule`／`DuelUsePlan`：`propose` 为每张手牌【决斗】与每名其他存活且体力为正的玩家生成一项目标明确的 `UseCardRequest`；`plan` 要求全新 `USE`、恰好一张材料、恰好一名非本人的存活正体力目标，并经 `_require_play_card` 校验出牌阶段与手牌归属。`resolve` 在共享 `CardUseSettlement` 中打开目标效果并运行 `resolve_nullification`；未取消时调用从 `TrickCardRules` 提取的公共 `resolve_duel_slashes` 助手（仍经 `CardRequest` 轮替询问实际打出实体【杀】、不占【杀】次数/不享【酒】），首个未打出者受另方 1 点普通伤害，随后弃置【决斗】并保留 `TrickUseOutcome` 的 `damage`／`duel_slashes`／`nullifications`。
- **统一入口与循环。** `use_duel` 保留原有预检与错误类型后仅构造请求并委托 `use_card`；`DUEL_CARD_RULE` 加入 `registered_card_use_rules()`，动作空间按存活目标生成多个【决斗】动作，`describe_play_action` 显示物理牌与目标，`run_game` 可直接选择并执行。原 `TrickCardRules._resolve_duel_slashes` 保留为公共助手的委托方法。
- **范围与验证。** 新增 3 项测试覆盖动作空间多目标提案与统一结算、非法目标/多目标/打出操作在提交前零写入拒绝、`run_game` 选择带目标【决斗】动作并结束出牌；原【决斗】/无懈/锦囊/动作空间测试通过（未注册牌用例改用【南蛮入侵】）。全套 **837 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；其余锦囊、延时锦囊、正式阶段时序与身份胜负仍未接入，Trace schema 保持 v7，`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0），S0 仍未冻结。

### 91. 【桃园结义】接入统一出牌规则与动作空间（2026-12-18，生产规则层能力，尚未准入）

本次把全体存活目标的多目标回复锦囊【桃园结义】接入同一规则协议，验证多目标自动目标列表与逐目标无懈结算。

- **规则与规划。** 新增 `PeachGardenCardRule`／`PeachGardenUsePlan`：`propose` 按规则查询的存活座次从使用者起环绕生成全体存活目标 `targets`（含使用者本人）；`plan` 要求全新 `USE`、一张材料、经 `_require_play_card` 校验的出牌阶段手牌，并要求请求目标列表与当前存活顺序完全一致（缺目标、换序或额外目标均在提交前零写入拒绝）。`resolve` 在共享 `CardUseSettlement` 内按目标顺序打开独立 `CardEffect` 并运行 `resolve_nullification`，有效无懈只取消该目标的回复；未取消且受伤的存活目标经领域回复 1 点，满血目标合法且不产生回复，最后弃置锦囊并返回既有 `PeachGardenUseOutcome`。
- **统一入口与循环。** `use_peach_garden` 保留原有预检与错误类型后仅构造带计算目标的请求并委托 `use_card`；`PEACH_GARDEN_CARD_RULE` 注册进 `registered_card_use_rules()`，动作空间与 `run_game` 因此提供全体目标动作（描述带箭头目标列表）。
- **范围与验证。** 新增 3 项测试覆盖全体目标动作与统一治疗后结算、错误目标列表/顺序/操作在提交前拒绝、`run_game` 选择并完成【桃园结义】；同步既有循环测试对动作列表的新合法选项断言。全套 **840 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；其余锦囊、延时锦囊、正式阶段时序与身份胜负仍未接入，Trace schema 保持 v7，`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0），S0 仍未冻结。

### 92. 【南蛮入侵】与【万箭齐发】接入统一出牌规则与动作空间（2026-12-18，生产规则层能力，尚未准入）

本次将两张共用逐目标响应流程的群体锦囊接入统一卡牌规则，并把原 `TrickCardRules` 专用结算方法提取为接收共享 `CardUseSettlement` 的公共助手。

- **公共助手与规则规划。** `resolve_area_response_trick(rules, settlement, ...)` 不再自行开启 `settle_card_use`，而是在 `use_card` 已建立的提交/身份中按目标顺序打开 `CardEffect`、运行 `resolve_nullification`，未取消目标经 `request_card`/`_request_evade` 响应（【南蛮入侵】打【杀】、【万箭齐发】打【闪】且保留八卦阵确认/判定）否则由使用者造成 1 点普通伤害，最后弃置锦囊。新增 `AreaResponseCardRule`／`AreaResponseUsePlan`：`propose` 对每张手牌群体锦囊按存活座次从使用者后一名起环绕生成全体其他存活目标；`plan` 要求全新 `USE`、一张手牌、目标列表与当前存活顺序完全一致，缺目标或目标顺序不符在提交前零写入拒绝；`resolve` 将公共助手结果转换为既有 `SavageUseOutcome`／`ArcheryUseOutcome` 并核对共享身份。
- **统一入口与循环。** `use_savage`／`use_archery` 保留预检与错误类型后委托 `use_card`；`AREA_RESPONSE_CARD_RULE` 加入 `registered_card_use_rules()`，动作空间为两张牌提供带全体目标的动作，`run_game` 可自动选择并执行。
- **范围与验证。** 新增 3 项测试覆盖两牌动作提案、共享结算下多目标伤害/响应与弃置、错误目标/操作提交前拒绝、`run_game` 选择并完成群体动作；原群体锦囊与无懈/动作空间测试通过（未注册牌用例改用【借刀杀人】）。全套 **843 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；其余锦囊、延时锦囊、正式阶段时序与身份胜负仍未接入，Trace schema 保持 v7，`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0），S0 仍未冻结。

### 93. 【过河拆桥】与【顺手牵羊】接入统一出牌规则与动作空间（2026-12-18，生产规则层能力，尚未准入）

本次将两张共用目标区域选牌流程的单目标锦囊接入统一卡牌规则与动作空间，继续提取共享助手使规则不依赖 `TrickCardRules` 专用实例。

- **公共助手与规则规划。** 将原目标卡选择与结算提取为模块级 `require_area_trick_target`、`choose_target_area_card` 与接收共享 `CardUseSettlement` 的 `resolve_area_trick`；后者在已提交身份内打开目标效果、运行 `resolve_nullification`，未取消时用暗置手牌/公开装备区选项选牌并按牌名弃置或收入手牌，保留区域记录与【白银狮子】失去回复，最后弃置锦囊。新增 `AreaTargetCardRule`／`AreaTargetCardUsePlan`：`propose` 为每张手牌与每名持有手牌或装备区牌的其他存活角色生成目标动作；`plan` 要求全新 `USE`、一张材料、恰一名合法且持有牌的目标，【顺手牵羊】追加距离 1 检查；不合法请求在提交前零写入拒绝。
- **统一入口与循环。** `use_dismantle`／`use_snatch` 保留预检与错误类型后委托 `use_card`；`AREA_TARGET_CARD_RULE` 加入 `registered_card_use_rules()`，动作空间按牌名与目标生成多项，`run_game` 可自动选择并完成弃置/获取及后续选牌决策。
- **范围与验证。** 新增 3 项测试覆盖 4 人桌的目标/距离动作提案与共享结算弃置/获取、非法目标/空目标/超距/操作提交前拒绝、`run_game` 选择【过河拆桥】并完成选牌；原区域锦囊/无懈/动作空间测试通过（未注册牌用例改用【火攻】）。全套 **846 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；其余锦囊、延时锦囊、正式阶段时序与身份胜负仍未接入，Trace schema 保持 v7，`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0），S0 仍未冻结。

### 94. 【火攻】接入统一出牌规则与动作空间（2026-12-18，生产规则层能力，尚未准入）

本次把需要目标亮牌与使用者二次确认/同花色弃牌的单目标伤害锦囊【火攻】接入统一卡牌规则与动作空间。

- **规则与规划。** 新增 `FireAttackCardRule`／`FireAttackUsePlan`：`propose` 为每张手牌【火攻】与此前规则一致的“存活、体力为正且持有至少一张手牌”的玩家（包括使用者自己）生成明确目标动作；`plan` 要求全新 `USE`、恰好一张材料与恰好一名上述合法目标，并经 `_require_play_card` 校验出牌阶段手牌；非法目标/多目标/操作均在提交前零写入拒绝。`resolve` 在共享 `CardUseSettlement` 内打开目标效果并运行 `resolve_nullification`；未取消时若目标手牌为空返回 `NO_CARD`，否则由目标从公开标签选项中选牌并经领域 `reveal_hand_card` 公开（牌留手牌），使用者有同花色手牌时可拒绝或用 `Optional` 选一张弃置并造成 1 点火焰伤害（致命走生产濒死），最后弃置锦囊并返回既有 `FireAttackUseOutcome`。
- **统一入口与循环。** `use_fire_attack` 保留原有预检与错误类型后构造请求并委托 `use_card`；`FIRE_ATTACK_CARD_RULE` 加入 `registered_card_use_rules()`，动作空间按合法目标枚举，`run_game` 可自动选择、处理亮牌与可选弃牌并结束出牌。
- **范围与验证。** 新增 3 项测试覆盖亮牌/同花色弃牌/火焰伤害动作与共享身份、非法目标/多目标/操作提交前拒绝、`run_game` 选择【火攻】并处理亮牌与弃牌决策；原【火攻】/锦囊/动作空间测试通过（未注册牌用例改用【铁索连环】）。全套 **849 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；其余锦囊、延时锦囊、正式阶段时序与身份胜负仍未接入，Trace schema 保持 v7，`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0），S0 仍未冻结。

### 95. 【五谷丰登】接入统一出牌规则与动作空间（2026-12-18，生产规则层能力，尚未准入）

本次将亮牌共享与逐目标选牌的多目标锦囊【五谷丰登】接入统一卡牌规则与动作空间。

- **规则与规划。** 新增 `HarvestCardRule`／`HarvestUsePlan`：`propose` 为每张手牌【五谷丰登】生成按使用者起存活座次环绕的全体存活目标；`plan` 要求全新 `USE`、一张本人手牌、目标列表与该顺序完全一致，并保留“牌堆已有至少目标数张、不重洗”的提交前拒绝。`resolve` 在共享 `CardUseSettlement` 内先把牌堆顶等同目标数的牌亮入公共处理区，按目标顺序为每人打开独立 `CardEffect` 并运行 `resolve_nullification`；未取消目标从剩余亮牌中按公开标签必选一张收入手牌，全部目标结束后先弃置剩余亮牌、最后弃置锦囊，返回既有 `HarvestUseOutcome` 与共享身份。
- **统一入口与循环。** `use_harvest` 保留原有预检与错误类型后委托 `use_card`；`HARVEST_CARD_RULE` 加入 `registered_card_use_rules()`，动作空间与 `run_game` 可自动选择、依次处理各目标选牌并结束出牌。
- **范围与验证。** 新增 3 项测试覆盖全体目标动作、亮牌/选牌/弃置与共享身份、非法目标/短牌堆/操作提交前拒绝、`run_game` 选择【五谷丰登】并完成双方选牌；原【五谷丰登】/锦囊/动作空间测试通过。全套 **852 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；其余锦囊（【铁索连环】使用/重铸、【借刀杀人】）、延时锦囊、正式阶段时序与身份胜负仍未接入，Trace schema 保持 v7，`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0），S0 仍未冻结。

### 96. 【铁索连环】使用接入统一出牌规则与动作空间（2026-12-18，生产规则层能力，尚未准入）

本次将选择一至两名目标并让其选择横置/重置的【铁索连环】使用接入统一卡牌规则与动作空间；重铸仍保持原直接规则方法。

- **规则与规划。** 新增 `IronChainCardRule`／`IronChainUsePlan`：`propose` 为每张手牌【铁索连环】枚举每名存活且体力为正角色的一目标请求以及所有有序二目标请求；`plan` 要求全新 `USE`、一张本人手牌、一或二名互异的存活正体力目标，否则提交前零写入拒绝。`resolve` 在共享 `CardUseSettlement` 中逐目标打开独立 `CardEffect` 并运行 `resolve_nullification`；有效无懈只取消该目标选择并保持原连环状态，未取消目标选择横置或重置（非布尔选择被拒绝）并写入生产连环标记，最后弃置锦囊并返回既有 `IronChainUseOutcome`。
- **统一入口与循环。** `use_iron_chain` 保留原有预检与错误类型后委托 `use_card`；`IRON_CHAIN_CARD_RULE` 加入 `registered_card_use_rules()`，动作空间按目标组合枚举，`run_game` 可自动选择并处理各目标连环选择；`recast_iron_chain` 未改动，重铸仍不进入动作空间。
- **范围与验证。** 新增 3 项测试覆盖单目标/有序二目标动作与共享结算横置、非法目标数/重复/死亡目标/操作提交前拒绝、`run_game` 选择二目标【铁索连环】并完成双方选择；原【铁索连环】/连环/动作空间测试通过（未注册牌用例改用【借刀杀人】）。全套 **855 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；【借刀杀人】、重铸动作空间、延时锦囊、正式阶段时序与身份胜负仍未接入，Trace schema 保持 v7，`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0），S0 仍未冻结。

### 97. 【借刀杀人】接入统一出牌规则与动作空间（2026-12-18，生产规则层能力，尚未准入）

本次将需要同时选择武器目标与被迫【杀】被杀者的【借刀杀人】接入统一卡牌规则与动作空间，并为请求补充通用的卡牌专属玩家选择字段。

- **请求选择与动作区分。** `UseCardRequest` 新增可选 `selections: tuple[PlayerId, ...] = ()`（校验为正整数元组），用于承载不进入 `CardUse.targets` 的卡牌专属玩家选择，例如【借刀杀人】的被杀者；`CardUse.targets` 仍只记录原牌目标，保持既有结算身份与轨迹兼容。`describe_play_action` 在目标箭头后追加“（选择：…）”以便策略区分同一目标下的不同被杀者动作。
- **规则与规划。** 提取模块级 `resolve_forced_slash(rules, attacker, victim, committed_slash)` 共享助手（仍经带四类豁免的已提交 `UseCardRequest` 调用统一 `use_card` 解析【杀】）；新增 `BorrowSwordCardRule`／`BorrowSwordUsePlan`：`propose` 为每张手牌【借刀杀人】枚举每名装备受支持武器的其他存活目标与每名存活正体力且在目标攻击范围内的被杀者（被杀者可包括使用者，不能是目标本人）；`plan` 在提交前按原顺序校验目标、受支持武器、被杀者与目标攻击范围，非法请求零写入拒绝。`resolve` 在共享 `CardUseSettlement` 内运行无懈链；未取消时经 `CardRequest` 请目标使用实体【杀】，接受则经 `resolve_forced_slash` 结算该强制【杀】，拒绝或无可打【杀】则把目标武器牌移给使用者，最后弃置锦囊并返回既有 `BorrowSwordUseOutcome`。
- **统一入口与循环。** `use_borrow_sword` 保留原有预检与错误类型后构造带 `targets=(target,)`／`selections=(victim,)` 的请求并委托 `use_card`；`BORROW_SWORD_CARD_RULE` 加入 `registered_card_use_rules()`，至此全部十一种已实现普通锦囊均进入统一注册表；动作空间为每组合法目标与被杀者生成独立动作，`run_game` 可自动选择并完成强制【杀】或武器转移。
- **范围与验证。** 新增 3 项测试覆盖动作提案/描述/共享结算（【杀】被【闪】抵消与 `CardUse.targets` 保持 `(target,)`）、非法目标/缺少被杀者/同目标/无武器/超距/操作提交前拒绝、`run_game` 选择并完成武器转移；原【借刀杀人】/锦囊/动作空间测试通过（未注册牌用例改用【闪】）。全套 **858 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；【铁索连环】重铸动作空间、延时锦囊、正式阶段时序与身份胜负仍未接入，Trace schema 保持 v7，`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0），S0 仍未冻结。

### 98. 【铁索连环】重铸进入统一重铸入口与出牌动作空间（2026-12-18，生产规则层能力，尚未准入）

普通锦囊已全部接入 `use_card`，但【铁索连环】的重铸仍只能直接调用专用规则方法，动作空间与自动循环无法选择这一“非使用/非打出”的牌操作。本次为重铸建立独立于 `UseCardRequest` 的统一请求与执行入口，并接入动作空间。

- **请求与共享入口。** `usage` 新增不可变 `RecastRequest(user, name, card, reason)`、`CardRecastExecution(card, outcome)`、`CardRecastPlan`／`CardRecastRule` 协议以及 `registered_recast_rules`／`plan_recast`／`recast_card`。重铸不创建 `CardUse`／`CardEffect` 身份、不打开 `card_use` 帧、不派发 `card_committed` 或调用 `use_card`；`recast_card` 只做零副作用规划再执行规则计划。
- **规则与动作空间。** `IronChainRecastRule`／`IronChainRecastPlan` 为手牌中的【铁索连环】提案重铸请求；`plan_recast` 校验受支持桌面、使用者本人已进入的出牌阶段与手牌归属，以及牌堆非空（不重洗），非法请求提交前零写入拒绝；`resolve` 将牌移入弃牌堆并真实摸一张（经 `draw_with_recycle` 路径保持原行为）。`TrickCardRules.recast_iron_chain` 保留原有预检与错误类型后委托 `recast_card`。`PlayAction` 扩展为 `EndPlay | UseCardRequest | RecastRequest | UseActive`，`describe_play_action` 输出“重铸<牌>”，`execute_play_action` 与 `run_game` 可自动选择和执行重铸，并按动作空间重新计算后续动作。
- **范围与验证。** 新增 3 项测试覆盖重铸动作提案/描述/直执行、空牌堆动作空间排除与零写入拒绝、`run_game` 选择重铸并结束出牌；同步既有【铁索连环】动作空间断言包含重铸动作，原重铸/连环/动作空间测试通过。全套 **861 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；延时锦囊、正式准备/判定/结束阶段与时序、视为牌响应/多材料转换、身份胜负仍未接入，Trace schema 保持 v7，`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0），S0 仍未冻结。

### 99. 完整六阶段回合顺序与阶段生命周期事件（2026-12-18，生产规则层能力，尚未准入）

此前 `TurnPhaseRules` 只认识 draw/discard，`run_game` 只允许 draw/play/discard 且不派发任何阶段事件，规则源技能无法感知进入/结束某个阶段。本次补齐候选六阶段生命周期骨架与实际事件，为后续延时锦囊、阶段跳过与技能时机提供挂载点。

- **六阶段与阶段规则。** `phases` 定义 `PREPARE_PHASE`／`JUDGE_PHASE`／`DRAW_PHASE`／`PLAY_PHASE`／`DISCARD_PHASE`／`END_PHASE` 及顺序元组 `TURN_PHASES`；`TurnPhaseRules` 新增 `resolve_prepare_phase`、`resolve_judge_phase` 与 `resolve_end_phase`，均先验受支持桌面与当前玩家已进入对应阶段，分别返回 `PreparePhaseOutcome`、`JudgePhaseOutcome(judged=())`、`EndPhaseOutcome`。准备/判定/结束阶段暂不执行官方时点工作（判定区仍由 `TableValidator` 拒绝，待延时锦囊机制接入）。
- **自动循环与阶段事件。** `run_game` 的调度阶段校验收宽为 `TURN_PHASES` 内任意子集（既有 `PRODUCTION_PHASES=draw/play/discard` 保持兼容）；对每个存活当前玩家的阶段，在 `set_phase_context` 后派发 `phase.start`、阶段结算完成后派发 `phase.end`，载荷包含 `player`／`phase`／`turn`／`phase_id`／`round`，actor 与 target 均为当前玩家。出牌阶段若因终局或 `max_actions` 提前返回，不补发当前阶段 `phase.end`；出牌阶段正常结束出牌后派发。规则源技能可通过普通 trigger timing 监听两个事件并进入既有 Invocation/决策/轨迹体系。
- **范围与验证。** 新增 3 项测试覆盖阶段规则结果/错误校验（含死亡与错误当前玩家）、六阶段 12 个阶段自动循环中的 24 个阶段事件顺序及阶段触发技能调用、非法调度阶段拒绝。全套 **864 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；阶段跳过、判定区延时锦囊、正式准备/结束时点、视为牌响应/多材料转换与身份胜负仍未接入，Trace schema 保持 v7，`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0），S0 仍未冻结。

### 100. 延时锦囊【乐不思蜀】/【兵粮寸断】、判定阶段与阶段跳过（2026-12-18，生产规则层能力，尚未准入）

本次在六阶段生命周期骨架上实现两张跳过阶段延时锦囊的完整放置、判定与阶段跳过切片，继续采用“候选语义明确、未冻结、未准入”的窄实现；【闪电】及其特殊转移规则仍留待后续。

- **规则与放置。** 新增 `sgs.rules.standard_military.delayed`，定义 `INDULGENCE`／`SUPPLY_SHORTAGE`、规格表、`DelayedTrickUseStatus`／`DelayedTrickUseOutcome`／`DelayedTrickResolution` 与 `DelayedTrickCardRule`／`DelayedTrickUsePlan`。`propose` 为手牌中的每张牌枚举其他存活正体力目标（【乐不思蜀】全体，【兵粮寸断】按定向距离 1 过滤且跳过已有同名牌的目标）；`plan` 在任何副作用前校验新鲜 `USE`、一张手牌材料、一名其他存活目标、无额外选择、实体牌面与同名判定区冲突；`resolve` 在共享 `CardUseSettlement` 中打开目标效果并运行 `resolve_nullification`，外层有效无懈则弃置锦囊，否则把牌从处理区移入目标判定区。`DELAYED_TRICK_CARD_RULE` 加入 `registered_card_use_rules()`，动作空间与 `run_game` 可自动提案与执行；`TrickCardRules.use_indulgence`／`use_supply_shortage` 保留薄包装委托 `use_card`。
- **判定与跳过。** `TurnPhaseRules.resolve_judge_phase` 校验受支持桌面与本人已进入判定阶段后，按“后置先判”候选顺序（判定区列表逆序）逐张处理延时锦囊：通过领域 `RuleContext.judge` 执行真实顶牌判定并派发 `judgment` 事件，判定结果非红桃的【乐不思蜀】经调度器新方法 `schedule_turn_phase_skip` 安排跳过即将到来的出牌阶段，非梅花的【兵粮寸断】安排跳过摸牌阶段；随后锦囊移入弃牌堆并派发 `delayed_trick.resolved` 载荷（含玩家、牌名、判定牌、花色点数、是否跳过、阶段名与 phase_id）。`JudgePhaseOutcome` 新增逐牌类型化 `resolutions` 字段。`TableValidator` 允许每位玩家判定区至多各一张互不重名的受支持延时锦囊并仍拒绝其他判定区牌、重名与移除区牌；共享低层死亡清理同步弃置判定区牌。
- **阶段事件与范围。** `run_game` 在调度器 `next_phase()` 消费掉跳过阶段后为其派发 `phase.skipped` 事件（载荷含玩家、阶段、phase_id 与原因），不对被跳过阶段派发 `phase.start`／`phase.end`；`GameLoopResult.phases_played` 仍只统计实际进入的阶段。判定阶段无懈窗口、改判、【闪电】及其默认转移、准备/结束官方时点、重复阶段跳过与正式身份胜负不在本切片。
- **验证与门禁。** 新增 14 项测试覆盖两张延时锦囊的动作空间/目标距离过滤/共享结算放置、非法请求与重复判定区零写入拒绝、无懈取消置入、判定阶段红桃/非红桃与梅花/非梅花结果、逆序多牌判定、`run_game` 跳过出牌/摸牌阶段及 `phase.skipped` 事件、调度器新方法、薄包装与死亡判定区清理。全套 **878 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；Trace schema 保持 v7，`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0），S0 仍未冻结。

### 101. 延时锦囊【闪电】判定伤害与默认转移（2026-12-18，生产规则层能力，尚未准入）

本次补齐目标牌表三张延时锦囊中的【闪电】，在既有放置、判定与阶段跳过切片上加入候选的雷电伤害与默认转移语义；判定阶段无懈窗口、改判与正式死亡时点仍未冻结。

- **放置与取消转移。** `delayed` 扩展 `LIGHTNING` 规格与 `DelayedTrickCardRule`：`propose` 仅在持有者判定区尚无【闪电】时为目标为使用者自身的 `UseCardRequest` 提案；`plan` 在提交前校验目标为使用者本人且本人判定区无【闪电】，非法目标/重复均零写入拒绝；`resolve` 提交后经共享无懈窗口，未取消时置入本人判定区，取消时按 manifest 的特殊默认目的地待决说明而非普通弃置：将实体【闪电】移往按座次从使用者之后开始的第一名存活正体力且判定区无【闪电】的角色判定区，若无合法目标则弃置。`DelayedTrickUseOutcome` 新增 `destination` 记录实际落入的判定区拥有者（取消且无目标为 `None`）；`TrickCardRules.use_lightning` 加入薄包装。
- **判定结果。** `resolve_delayed_trick_judgment` 对【闪电】判定为黑桃 2–9 时经 `ClosedPlayRules._deal_production_damage(None, player, 3, nature=DamageNature.THUNDER, card=card)` 走共享生产伤害解析，因此真实产生伤害事件、连环传导、防具修正与濒死/死亡流程；伤害结算后若实体牌仍在判定区（即未因致命死亡被共享清理弃置）则移入弃牌堆。判定失败时将实体牌移往下一名合法存活目标判定区，跳过死者与已有【闪电】者，无合法目标则弃置。`DelayedTrickResolution` 新增 `damage` 与 `moved_to`；`delayed_trick.resolved` 载荷新增 `damage_dealt` 与 `moved_to`。致命【闪电】使共享死亡清理弃置剩余判定区牌，`resolve_judge_phase` 在拥有者死亡后停止处理剩余牌。
- **范围与验证。** 判定阶段无懈窗口、改判、同时机触发排序、正式死亡窗口与技能无懈仍不在切片。新增 7 项测试覆盖【闪电】动作目标自身与非法拒绝、取消后的下一合法目标转移及无目标弃置、成功 3 点雷电伤害与事件、失败转移跳过死者/已有闪电及无目标弃置、致命死亡清理与判定阶段停止、雷电连环传导。全套 **885 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；Trace schema 保持 v7，`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0），S0 仍未冻结。

### 102. 武器【青龙偃月刀】后续【杀】效果（2026-12-18，生产规则层能力，尚未准入）

本次为生产规则层接入第八种候选武器【青龙偃月刀】；为避免未实现该效果的原型误接纳，几何层将原型候选武器表与生产武器表分离。

- **候选档案与查询分离。** `geometry.py` 保留 `weapon_effects`／`candidate_weapon_names`／`equipped_weapon` 的七个原型候选；新增解析校验【青龙偃月刀】manifest 条目（范围 3、可选、触发 `after_owner_slash_negated_by_dodge`、`use_another_slash_on_that_character`、忽略距离与待决目标限制）到 `production_weapon_effects`，并新增 `equipped_production_weapon`／`equipped_production_weapon_card` 供生产规则读取；`EquippedWeapon` 新增 `follow_up_slash_on_evade`（默认 `False`）。`PRODUCTION_EQUIPMENT_KINDS` 与 `EquipmentCardRules` 接纳【青龙偃月刀】入武器槽，生产【杀】、武器次数查询、区域锦囊/武器转移和【借刀杀人】改用生产查询，原型查询仍拒绝该武器。
- **后续【杀】结算。** 在 `SlashUsePlan` 的实质抵消分支（含实体【闪】与红【八卦阵】虚拟【闪】，排除防具无效与【贯石斧】强制伤害分支），经 `CardRequest` 向拥有者请求另一张实体【杀】面；拥有者拒绝或手中无【杀】则不询问/不追加。选择后请求的牌先经共享提交，再以已提交 `UseCardRequest` 走共享 `use_card`，权限继承外层豁免并追加 `PLAY_PHASE`／`TARGET_RANGE`／`USE_LIMIT`，目标固定为原目标。嵌套【杀】结算记录于 `BasicUseOutcome.follow_up_slash`；外层保持 `EVADED` 并记录原抵消；若嵌套【杀】再被抵消且仍有【杀】则可递归继续。`ForcedSlash.follow_up_slash` 同步映射【借刀杀人】强制【杀】的后续结果。
- **范围与验证。** 目标限制的后续时点语义、其他技能/武器交互与正式触发窗仍未冻结。新增 7 项测试覆盖生产档案与装备使用、接受后续【杀】伤害与弃置顺序、拒绝保留手牌、无第二张【杀】不询问、未被抵消不触发、二次抵消递归与【借刀杀人】强制【杀】集成；全套 **892 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；Trace schema 保持 v7，`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0），S0 仍未冻结。

### 103. 生产规则层八人身份模式切片（2026-12-18，生产规则层能力，尚未准入）

本次把候选八人身份纯契约接入生产规则层：在既有共享死亡清理与生产濒死切片之后执行身份死亡义务与终局判断，并提供生产角色观察投影与自动循环终局停止。规则文本仍是候选整理、未自由冻结，本切片不是完整官方身份模式，也不构成正式覆盖证据。

- **设置与识别。** 新增 `sgs.rules.standard_military.identity`。`assign_identity_roles(state, roles)` 在写入前校验八席、名册键与座位精确匹配、`validate_role_assignment` 的精确角色多重集、主公占据最低座位、开局前状态（回合 0 且无当前玩家）、全员存活且满体力且尚无角色；通过后写入 `PlayerState.role` 字符串，并把主公的 `max_health` 与 `health` 依 `lord_max_health` +1。`identity_roster(state)` 仅当八名玩家均有合法角色且满足契约时返回角色映射，其余桌面返回 `None`，因此普通角色无关对局不会触发身份结算。
- **死亡义务与终局。** 生产 `resolve_basic_dying` 在 `die` 后调用 `settle_identity_death`：`death_consequences` 决定义务，反贼被杀时对其杀手（可为任意身份）调用真实无回收 `runtime.draw_cards` 摸顶三张；主公杀死忠臣时按 `hand`、`equipment` 区域顺序收集主公牌并整批移入弃牌堆，对其中离开装备区的牌经 `resolve_equipment_loss` 触发装备失去能力（如【白银狮子】回复），记录 `IdentityDeathSettlement(consequences, drawn, discarded, recoveries)` 并通过 `identity.death_settled` 事件公开；随后 `victory` 依据结算后存活集合计算并立即写入运行时，若有终局则再派发 `identity.victory`。所有义务在同一异常保护内：短牌堆等失败在真实死亡已完成后标记 `identity_interrupted` 并重新抛出，之后该桌所有新行动因桌面中断被拒绝。配套新增 `identity_deaths`／`identity_victory`／`identity_interrupted` 只读查询。
- **观察投影。** 新增 `sgs.rules.standard_military.observation.build_production_observation(runtime, observer)`：校验已知座位观察者；身份桌经 `revealed_roles` 给出主公与亡者的公共 `revealed_role`，仅观察者自己的视图携带私有 `own_role`，存活非主公保持隐藏；手牌仅本人可见、装备公开、弃牌/处理区与牌堆计数按既有观察形状投影；非身份桌沿用亡者角色揭示且不暴露存活角色。该投影独立于原型内部 `_observe`，不导入模拟装配层。
- **终局封闭与循环。** `ClosedPlayRules._require_active_identity_game` 拒绝身份终局后的规划、出牌、重铸与主动行动，并将其接入共享桌面/出牌者检查、`SlashCardRule.plan`（含预提交【杀】）、`generate_play_actions` 与 `execute_play_action`；共享伤害解析在首目标或任一后续目标触发身份终局后停止连环传导，`resolve_area_response_trick` 在下一目标前停止，`TurnPhaseRules.resolve_judge_phase` 在致命判定后停止其余延时锦囊。`GameLoopResult` 新增默认 `None` 的 `victory: Victory | None` 与 `identity_victory` 停止原因；`run_game` 在每个阶段与出牌动作后、`phase.end` 事件前检查并立即返回，同时保留原有最后存活/上限/调度耗尽返回行为。
- **范围与验证。** 未实现随机角色发牌、选将、主公技、正式死亡窗口/同时多死/技能死亡触发顺序、身份胜利后的完整剩余结算或新身份规则文本冻结。新增 17 项测试覆盖设置与非法名册零写入拒绝、主公体力加成、角色感知观察防泄露与非身份桌兼容、反贼被杀三方杀手摸顶三张与事件载荷、主公杀忠臣整批弃手牌/装备及【白银狮子】回复、非主公杀忠臣无奖惩、主公死亡叛军胜与终局后拒绝新行动、独存内奸胜与观察、诛杀最后威胁先摸奖励再主公方胜（含已死忠臣）、无独存内奸时主公死亡仍叛军胜、获救反贼无结算且响应者观察私密角色、短牌堆失败后桌面中断、连环与万箭/南蛮剩余目标停止、`run_game` 因致命【闪电】或终局出牌动作返回 `identity_victory`。全套 **909 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；Trace schema 保持 v7，`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0），S0 仍未冻结。

### 104. 延时锦囊判定阶段无懈可击窗口（2026-12-18，生产规则层能力，尚未准入）

本次在既有延时锦囊放置与判定切片上补充判定阶段、执行判定之前的【无懈可击】窗口，复用普通锦囊的嵌套抵消管线；规则文本仍未冻结，不构成正式覆盖证据。

- **待结算效果与原始使用身份。** `delayed.py` 在通过共享 `use_card` 放置（含取消后转移到下一合法判定区）的路径中，把实体牌映射到放置时的真实 `CardUseId`；判定阶段取出该 `CardUse`，为直接放入判定区的测试/初始化牌创建仅用于效果身份的合成实体牌 `CardUse`（用户与目标为当前判定角色），随后在 `card_effect` 结算帧内调用 `CardUseLedger.open_effect(target=player)` 打开待结算效果，并把该效果交给 `tricks.resolve_nullification`。因此响应【无懈可击】提交的真实 `CardUse`／`CardEffect.target_effect` 与 `source_use`／`source_effect` 均指向可追踪的待结算身份；结算完成即关闭效果。
- **抵消与未抵消结果。** 有效抵消时不执行 `rules.context.judge`、不消耗牌堆顶牌、不派发 `judgment` 事件、不安排阶段跳过：【乐不思蜀】／【兵粮寸断】直接弃置并移出判定区；【闪电】复用特殊默认目的地逻辑，移动到下一名无【闪电】的合法存活正体力角色判定区（跳过死者与已有【闪电】者），无目标则弃置。嵌套无懈链最终未抵消时，仍按原判定与跳过/伤害/转移流程执行，并把从外到内的完整承诺链保留在 `DelayedTrickResolution.nullifications` 与事件载荷 `nullifications` 中。`DelayedTrickResolution` 的 `judgment`／`judgment_suit`／`judgment_rank` 改为可为 `None` 并新增 `nullified` 属性；`delayed_trick.resolved` 载荷新增 `nullified` 布尔与逐项 `{player, card, effective}` 的 `nullifications`，抵消时判定字段为 `None`。判定转移/弃置后维护实体牌到 `CardUse` 的运行时映射，允许被抵消后转移的【闪电】在下一名角色判定阶段继续使用同一原放置使用身份。
- **范围与验证。** 判定修改、正式死亡窗口/同时多死、完整技能无懈与视为牌响应仍未接入；本窗口仍受既有 `TableValidator`、身份终局与阶段冻结约束。新增 4 项测试覆盖判定阶段抵消【乐不思蜀】后不判定/不跳过/牌堆不变、抵消【闪电】后跳过已有闪电与死者并移动到下一合法目标、仅剩自身时抵消【闪电】弃置，以及双层无懈链最终失败时继续判定、安排跳过并记录内层先行弃置顺序与事件载荷。全套 **913 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；Trace schema 保持 v7，`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0），S0 仍未冻结。

### 105. 武器【雌雄双股剑】与武将性别元数据（2026-12-18，生产规则层能力，尚未准入）

本次为【雌雄双股剑】补齐目标异性判断所需的通用性别元数据，并把该武器作为第九种生产规则层候选武器接入（原型七武器表保持不变）。规则文本仍未冻结，不构成正式覆盖证据。

- **性别元数据。** `PlayerState` 新增可选 `gender: str | None = None` 并写入状态快照；`General` 新增可选类属性 `gender`，`GeneralDef` 新增尾随默认 `gender` 字段，`General.compile()` 只接受 `"male"`、`"female"` 或 `None`，夹具 `make_state` 透传定义值，六个内置夹具武将显式标为 `"male"`。这是通用角色元数据，不改变既有构造位置参数与无性别桌行为。
- **生产武器档案。** `geometry.py` 解析校验 manifest 中【雌雄双股剑】的触发、可选与目标二择结构，加入 `_PRODUCTION_WEAPON_NAMES`，在 `_WeaponEffects`／`EquippedWeapon` 增加 `sex_difference_choice`；`equipped_production_weapon`／`equipped_production_weapon_card` 接纳它，原型 `equipped_weapon` 仍拒绝。`PRODUCTION_EQUIPMENT_KINDS`、装备使用切片与原因映射接入该牌（范围 2）。
- **【杀】结算触发。** 生产 `SlashUsePlan.resolve` 在效果打开后、防具无效与【闪】询问前调用 `_resolve_cixiong_swords`：仅当有效武器带 `sex_difference_choice`、双方存活且性别集合恰为 `{"male", "female"}` 时，经 `confirm` 询问拥有者是否发动。接受后由目标通过 `Options` 在可得选项中二择：持有手牌时提供“弃置一张手牌”，始终提供“令其摸一张牌”；选择弃牌后目标再从自己的实体手牌中精确选择一张弃置（目标无手牌时不提供弃牌项），选择摸牌则拥有者经 `draw_with_recycle` 摸一张。结果以 `CixiongSwordsEffect(target, choice, discarded, drawn)` 记录在 `BasicUseOutcome.cixiong_swords`，并镜像到【借刀杀人】的 `ForcedSlash.cixiong_swords`；拒绝、同性或未知/非法性别不询问且不触发。
- **范围与验证。** 未实现【丈八蛇矛】两牌视为【杀】、【方天画戟】多目标【杀】、其他性别相关技能或将性别暴露到观察投影。新增 11 项测试覆盖性别元数据编译/非法值拒绝/夹具六将均男、生产装备档案与装备使用及原型拒绝、目标弃置手牌（含二择与选牌弃置顺序）、无手牌只能令拥有者摸牌与真实顶牌事件、拥有者拒绝不询问目标、五种同性/未知/非法性别不触发，以及【借刀杀人】强制【杀】触发镜像。全套 **924 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；Trace schema 保持 v7，`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0），S0 仍未冻结。

### 106. 八人身份模式完整开局设置与随机发牌（2026-12-18，生产规则层能力，尚未准入）

本次把身份模式从“调用方准备桌面后直接赋角色”推进到可由生产规则层在一张空白八人桌上完成完整开局；规则文本仍未冻结，不构成正式覆盖证据。

- **开局设置入口与零写入校验。** `identity.setup_identity_game(runtime, roles=None)` 在首次随机或写入前校验：运行时应为 `GameRuntime`，状态恰为八名按座次排列的玩家，开局前（回合 0、无当前玩家）、全员存活满体力且无角色，所有手牌／装备／判定／移除区与弃牌／处理区均为空，牌堆至少为契约四张起始手牌乘八席即 32 张，且调度器尚未启动任何回合或阶段。`roles` 省略时随机发角色；显式提供时复用 `assign_identity_roles` 的键匹配、契约角色多重集与主公首座校验且不抽取角色随机。任一类拒绝都在随机、状态与轨迹写入前抛出 `IdentityContractError`。
- **随机角色与回旋等价。** 随机路径通过 `runtime.random_int` 的 `identity:roles` 流对 `role_deck()` 八张角色牌执行完整 Fisher-Yates（七次机会记录），再把结果循环旋转使唯一主公落在第一座；因为座次是循环的，这等价于随机把主公派给某位玩家后把回合顺序旋转到主公起身，其余七个角色在七个座位间均匀分布。新增 `GameRuntime.set_role` 作为可记录的状态变更原语，身份设置以 8 条状态记录写入角色，再经 `change_max_health`／`change_health` 记录主公 +1 加成。
- **洗牌、发牌与就绪运行态。** 角色写入后经 `runtime.shuffle_zone` 在 `shuffle:deck` 流上真实洗牌（160 次机会记录），随后从主公起按座次逐人调用 `runtime.draw_cards` 发四张起始手牌（八条 `cards_drawn` 事件只含数量、不公开牌面）；安装全新的六阶段 `TURN_PHASES` 调度器且其 `order` 从主公开始，设置 `runtime.observer = build_production_observation`，派发 `identity.setup` 公共事件，载荷仅含 `lord`、`first_player`、`role_assignment`（`random`／`explicit`）、`initial_hand_size` 与逐人 `{player, count}` 发牌数量。返回不可变 `IdentitySetupOutcome(lord, roles, hands, turn_order, role_assignment)`。
- **范围与验证。** 未实现选将、主公技、其他授权角色、正式死亡窗口、多死裁定、身份规则文本冻结或新门禁覆盖。新增 5 项测试覆盖：随机设置后角色计数与主公首座、主公体力+1、牌堆洗牌与 32 张不重复起始手牌、生产观察仅本人手牌且主公公开/存活非主公隐藏、`identity.setup` 公共载荷、角色/体力/洗牌机会与状态记录、调度器六阶段主公先行；同种子结果与轨迹完全一致且跨种子角色/手牌有变化；显式名册不产生角色机会记录；脏手牌/装备/弃牌、31 张短牌堆、非八席、已启动调度器、非法主姓名册等拒绝均零写入；设置后 `run_game` 从主公的准备与判定阶段开始。全套 **929 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；Trace schema 保持 v7，`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0），S0 仍未冻结。

### 107. 响应窗口视为牌转化与【甄姬·倾国】／【华佗·急救】（2026-12-18，生产规则层能力，尚未准入）

本次把作者侧的 `@view_as` 能力接入生产响应窗口，并以两张标准武将的单技能切片验证转化牌在真实【闪】与【桃】响应中的材料、归因与结算身份。规则文本仍未冻结，不构成正式覆盖证据。

- **回合归属只读查询。** `RuleContext`、`ReadOnlySkillContext` 与 `BoundPlayer` 新增 `is_current_player()`，使只读 `view_as` provider 与 `@active(when=...)` 能区分“当前回合玩家”与出牌阶段；只读绑定仍在 grant 失效后抛错。该查询只读 `state.current_player`，不改变阶段或行动权限。
- **【甄姬·倾国】。** 新增 `generals/zhen_ji.py`（`standard.zhen_ji`，魏，female，3 体力），声明 `QINGGUO = SkillId("standard.qingguo")`，仅以 `@view_as` 在 `use == "respond"` 时返回黑色（非红桃/方块）且牌面非【闪】手牌的 `VirtualCard(name="闪", materials=(card,), use="respond")`。共享 `CardRequest` 按 `CardOperation.PLAY` 使用 `virtual_cards(state, player, "respond")` 收集转化候选，`CardResponseOffer`／`request_card` 在无实体【闪】时提供并提交转化牌；生产【杀】的实体【闪】抵消路径与【万箭齐发】的区域响应路径都通过 `open_committed_use` 获得虚拟【闪】的 `CardUse`、真实材料弃置、`card_committed` 事件与 `source_skill`／`source_instance` 归因。红色手牌不转化，实体【闪】仍按原顺序优先提供且保持实体身份。
- **【华佗·急救】。** 新增 `generals/hua_tuo.py`（`standard.hua_tuo`，群，male，3 体力），声明 `JIJIU = SkillId("standard.jijiu")`，仅以 `@view_as` 在 `use == "play"`（`CardOperation.USE` 的提供器参数）且 `not self.is_current_player()` 时返回红色且牌面非【桃】手牌的 `VirtualCard(name="桃", materials=(card,), use="play")`。生产濒死救援以 `CardRequest(operation=CardOperation.USE, names={桃})` 请求，故拥有者在其回合外可经转化【桃】救援自己或他人，并走真实恢复、回复事件、材料弃置与 `DyingRescue.use` 身份；拥有者为当前回合玩家、黑色牌与实体【桃】均不进入转化候选。
- **内容包与范围。** `generals/__init__.py` 的 `SGS_EXTENSION` 增列 `HuaTuo` 与 `ZhenJi`，夹具打包现含八名武将、八个技能；甄姬为第一个 `female` 内置武将。未实现【洛神】、【青囊】、装备区材料转化、其他武将技能或正式响应时机；转化牌仍受既有单材料、拥有区域与牌名匹配约束。新增 5 项测试覆盖倾国对【杀】的转化【闪】与提交事件/`CardUse` 身份、红牌不转化与实体【闪】照常、倾国转化回应【万箭齐发】、急救回合外濒死转化【桃】与救援身份/事件，以及急救在拥有者回合内不可用、黑色/实体【桃】被忽略。全套 **934 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；Trace schema 保持 v7，`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0），S0 仍未冻结。

### 108. 只读角色名册查询与【华佗·青囊】主动技能（2026-12-18，生产规则层能力，尚未准入）

本次为作者绑定补充按座次读取全部角色代理的通用只读能力，并用【华佗·青囊】验证“预选费用牌、提交后选择受伤目标并执行绑定恢复行动”的完整主动技能路径。规则文本仍未冻结，不构成正式覆盖证据。

- **只读角色名册。** `RuleContext` 与 `ReadOnlySkillContext` 新增 `player_ids()`，按 `seat` 升序返回所有已入座玩家 ID；`BoundPlayer` 新增只读属性 `players`，将每个 ID 绑定为同一上下文的 `BoundPlayer` 代理。只读绑定中虽可读取每个角色的 `alive`／`hp`／`max_hp` 等公开查询，但任何行动或决策仍由 `_action_context` 拒绝；代理关闭后读取抛 `InvocationClosedError`。这为 `when` 谓词、`SelectionSpec` 惰性来源与 handler 提供了不接触 `GameState` 的角色枚举。
- **【华佗·青囊】。** `generals/hua_tuo.py` 在既有【急救】`@view_as` 之外新增 `QINGNANG = SkillId("standard.qingnang")` 与 `@qingnang_skill.active`：`offer` 为“青囊：弃置一张手牌，令一名已受伤角色回复1点体力”，`when` 要求本人处于出牌阶段且 `self.players` 中存在存活且 `hp < max_hp` 的角色，`parameters=SelectOwnCards(zones={HAND}, minimum=1, maximum=1, key="discard")`，并声明 `OncePerTurn()`。提交前只读检查含至少一张手牌；提交前参数选择记录无 Invocation 归因，接受后才扣 `used_this_turn` 并写 `committed` 进入 handler。handler 先调用 `discard_selected` 支付真实弃牌代价，再由只读 `players` 枚举存活受伤角色，为每人构造一个绑定 `recover` 行动选项，经 `choose_one(auto_single=True)` 择一执行；仅一名目标时不额外询问，零目标在 offer 层已不可用，handler 内仍经 Action 可用性重新验证。结果以 `RecoveryOutcome`、`healed` 事件（带 `source_skill=QINGNANG` 归因）与 `skill_used` 载荷（弃牌、目标、回复量）记录。
- **范围与验证。** 未实现其他武将技能、装备区材料、完整回合外/出牌阶段时机或正式规则文本冻结。新增 4 项测试覆盖：出牌阶段、受伤目标与手牌前提（满血、无手牌、死者不算受伤目标均不提供 offer）；预选弃牌与 `choose_one` 目标选择的决策顺序/Invocation 归因/推迟到提交后的状态记录/`healed` 与 `skill_used` 载荷/每回合一次限制及跨回合恢复；单一受伤目标自动执行且不询问目标；行动空间中失效 offer 在目标痊愈后零写入拒绝。全套 **938 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；Trace schema 保持 v7，`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0），S0 仍未冻结。

### 109. 阶段生命周期事件模式与【貂蝉·闭月】触发技能（2026-12-18，生产规则层能力，尚未准入）

本次把生产游戏循环已经派发的 `phase.start`／`phase.end` 公开事件接入类型化触发资格目录，并用【貂蝉·闭月】验证“仅在拥有者自己的结束阶段开始获得机会、显式询问提交后摸牌”的完整触发技能路径。规则文本仍未冻结，不构成正式覆盖证据。

- **阶段事件模式。** `sgs.rules.domain.patterns` 新增 `PHASE_START = EventPattern("phase.start", decoder)` 与 `PHASE_END = EventPattern("phase.end", decoder)`，decoder 原样返回完整公开 `GameEvent`，谓词可读取 `event.actor`、`event.payload["phase"]` 等公共字段；`EventPattern.matches` 仍在机会记录前以 grant 绑定的只读 `BoundPlayer` 评估资格，不改写事件载荷或状态。两者连同既有伤害模式从 `sgs.rules.domain` 与 `sgs.rules.authoring` 导出。`run_game` 在每个存活当前玩家阶段前后派发的既有事件因此可以直接驱动技能，不需新增引擎钩子或事件。
- **【貂蝉·闭月】。** 新增 `generals/diao_chan.py`（`standard.diao_chan`，群，female，3 体力），声明 `BIYUE = SkillId("standard.biyue")`，以 `PHASE_START.where(lambda self, event: event.actor == self.id and event.payload.get("phase") == "end")` 声明机会前资格：只有拥有者自己的结束阶段 `phase.start` 才产生机会，其他角色或阶段不产生机会/发动记录。handler 再次确认仍存活后调用 `self.invoke("是否发动【闭月】摸一张牌？", ...)`，接受写 `committed`，随后经绑定 `draw(1)` 使用真实 `draw_with_recycle` 摸一张牌并 `record_use` 发布 `skill_used`；拒绝写 `declined` 且不摸牌，普通返回不伪造提交。
- **范围与验证。** 未实现【离间】、其他结束阶段技能、完整阶段时点或正式规则文本冻结。新增 3 项测试覆盖：`run_game` 首个完整回合中仅【闭月】在结束阶段 `phase.start` 与 `phase.end` 之间询问、接受后完整 `opportunity→started→committed→completed` 记录、`cards_drawn`／`skill_used` 均归因 `standard.biyue` 且实际多摸一张；拒绝记录 `opportunity→started→declined→completed` 且无摸牌/`skill_used`；双人两回合中其他玩家结束阶段不产生闭月机会，仅拥有者获得一次机会。全套 **941 项**在 CPython 3.12.9 通过（本环境未安装 PyPy 未复跑），Ruff/格式/ty 通过；Trace schema 保持 v7，`uv run sgs-gate` 仍为 `blocked`（required 130，covered 0），S0 仍未冻结。

### 110. 武器【方天画戟】多目标【杀】（2026-12-18，生产规则层能力，尚未准入）

本次在共享卡牌使用、提交与效果身份架构上加入生产武器【方天画戟】的多目标【杀】：目标选择仍由动作空间/请求给出，但受最后手牌条件、行动顺序和每个目标合法性约束，结算共享一次使用身份并逐目标独立打开效果。规则文本仍未冻结，不构成正式覆盖证据。

- **档案与规划。** `geometry.py` 的生产武器档案新增【方天画戟】，解析锁定效果 `slash_target_limit_add`（额外 2 目标，条件为 Slash 材料恰是拥有者全部手牌）为 `EquippedWeapon.extra_slash_targets = 2`，原型 `equipped_weapon` 仍拒绝；`equipment.py`／`play.py` 把【方天画戟】登记进生产装备种类与武器槽，桌面校验同步列出生产武器名单。`SlashCardRule.propose` 在满足装备且材料覆盖全部手牌时，以 `living_order(start=player)` 为目标顺序，在单目标请求之外生成二至三目标的 `combinations`，标签带多个目标名。
- **校验与逐目标结算。** `SlashCardRule.plan` 在任何写入前校验请求非空、目标互异、每名目标为其他存活正体力玩家且逐目标满足攻击范围（无 `TARGET_RANGE` 豁免时），多目标还必须按使用者起存活座次顺序且不超过 1+额外目标；条件不满足时以 `方天画戟 last-hand-card` 等明确原因抛出 `RuleViolation`。单目标仍返回 `SlashUsePlan`／`BasicUseOutcome`；多目标返回 `MultiTargetSlashUsePlan`，共享一次 `CommitCard`、一个 `CardUse` 与一次【杀】使用次数提交钩子，逐个目标调用提取的公共 `_settle_slash_target`／`_resolve_slash_effect` 打开 `CardEffect(target=..., order=...)`，独立完成【雌雄双股剑】等前置、防具无效、酒加成、【闪】请求、伤害/濒死与武器副作用，身份终局已分时停止余下目标，最后仅弃置一次材料；`MultiTargetSlashOutcome` 记录已结算目标、提交/使用身份、全部效果与逐目标 `BasicUseOutcome`，`BasicCardRules.use_slash_targets` 提供多目标便捷入口。
- **范围与验证。** 未实现【丈八蛇矛】多材料视为、非【杀】多目标路径、改判、完整规则文本冻结或正式覆盖。新增 7 项测试覆盖：生产装备档案/装备使用与原型拒绝；最后手牌条件满足时枚举全部目标组合且多一张手牌即消失；三目标混合【闪】/伤害顺序结算、单次使用与递增效果 `order`、共享身份关闭与材料单次弃置；已蓄【酒】加成每个目标；无最后手牌条件/无武器/其他武器、乱序目标与超上限多目标均在提交前零写入拒绝；单目标既有路径保持。全套 **948 项** CPython 3.12.9 通过（本环境无 PyPy 未复跑）；Trace schema 保持 v7，`sgs-gate` 仍为 `blocked`（required 130、covered 0），S0 未冻结。

### 111. 吕布【无双】响应次数修正与多连续响应结算（2026-12-18，生产规则层能力，尚未准入）

本次把“响应需要几张牌”变成可组合的只读规则查询，并用吕布【无双】验证【杀】需要连续两张【闪】以及【决斗】对手需要连续两张【杀】的完整结算路径；同时把多张连续响应建模为逐次提交的独立 `CardUse` 与逐次可观察结果。规则文本仍未冻结，不构成正式覆盖证据。

- **查询与修正。** `sgs.rules.domain.rulequery.RuleQuery` 新增 `slash_evade_count(source)` 与 `duel_slash_count(opponent)`，校验查询对象存活并在无 provider 时返回 1，结果始终至少 1。`StandardMilitaryQueryProvider` 通过既有 `_modifier` 读取 `slash_evade_count`／`duel_slash_count` 修正键，与 `RuleBook.query_modifier` 的 owner-scoped 组合架构一致（多个同键修正按层/优先级/座次/实例排序并累加）。新增 `generals/lv_bu.py`（`standard.lv_bu`，群，male，4 体力），以 `SkillTag.LOCKED` 的【无双】`@modifier` 一次返回两个 `ModifierOp.ADD` +1 的 `ModifierSpec`。
- **多连续响应。** 生产【杀】在目标效果内按 `slash_evade_count(user)` 循环调用 `_request_evade`：每次独立处理【八卦阵】/实体或转化【闪】响应，成功实体【闪】各自以 `open_committed_use` 建立独立 play `CardUse` 后立即弃置；仅当连续成功次数达到需求时才发出 `SLASH_EVADED` 并进入贯石斧/青龙偃月刀等后续；若中途无牌或拒绝则停止请求，已经打出的【闪】保留消耗，【杀】继续走寒冰剑/伤害分支。`BasicUseOutcome` 新增 `responses`、`response_uses`、`bagua_judgments`、`evade_requirement`，旧 `response`/`response_use`/`bagua` 字段保留并镜像序列第一项；`ForcedSlash` 同步镜像这些字段。`resolve_duel_slashes` 在每位响应者回合开始时按对手的 `duel_slash_count(other)` 连续要求多张实体【杀】，每张独立提交并弃置；未完成时仍由对方造成 1 点普通伤害且此前已打出的【杀】保留在记录中，完成后才换边。
- **范围与验证。** 未实现其他响应数量修改、转化/技能【杀】响应（仍仅实体【杀】面）、【无双】以外技能交互、完整规则文本冻结或正式覆盖。新增 5 项测试覆盖：修正叠加与基础查询/死亡拒绝；【杀】双【闪】连续消耗后抵消及两个独立响应使用；仅一张【闪】时消耗后仍然受伤；【无双】拥有者使用【决斗】时目标连续两张【杀】；【无双】拥有者成为【决斗】目标时对手需两张【杀】而拥有者只需一张。全套 **953 项** CPython 3.12.9 通过（本环境无 PyPy 未复跑）；Trace schema 保持 v7，`sgs-gate` 仍为 `blocked`（required 130、covered 0），S0 未冻结。

### 112. 赵云【龙胆】双向视为牌转化（2026-12-18，生产规则层能力，尚未准入）

本次新增标准武将赵云并用其【龙胆】验证既有一元响应/出牌视为牌框架无需新引擎分支即可表达双向转换，同时固定出牌阶段与响应阶段的时机边界。规则文本仍未冻结，不构成正式覆盖证据。

- **【龙胆】范围。** 新增 `generals/zhao_yun.py`（`standard.zhao_yun`，蜀，male，4 体力，`LONGDAN = SkillId("standard.longdan")`）。`@longdan_skill.view_as()` 在 `use == "play"` 且 `self.is_play_phase()` 时遍历手牌把实体【闪】返回为 `VirtualCard(name="杀", materials=(card,), use=use)`；在 `use == "respond"` 时把牌名属于【杀】【火杀】【雷杀】的手牌返回为 `VirtualCard(name="闪", ...)`，把实体【闪】返回为 `VirtualCard(name="杀", ...)`；其他阶段不提供。
- **既有路径复用。** 出牌阶段【闪】当【杀】请求由 `SlashCardRule.propose` 从 `runtime.triggers.virtual_cards` 发现并进入动作空间，`describe_play_action` 显示「龙胆：将…当【杀】使用」，`plan` 通过 `CommitCard.available` 校验精确技能/实例归因并沿用距离、次数与【酒】规划，`resolve` 以虚拟牌面进行防具无效与伤害结算，弃置实体【闪】并记录技能归因。响应阶段转换由共享 `CardRequest` 枚举为「打出…（视为闪/杀）」候选：对生产【杀】的【闪】响应提供【杀】当【闪】，对【决斗】等【杀】响应提供【闪】当【杀】，承诺经 `CommitCard` 保留来源技能与实例并在自身响应流程结束时弃置材料。
- **范围与验证。** 未实现【龙胆】以外的赵云技能、装备区材料转化、正式规则文本冻结或正式覆盖。新增 4 项测试覆盖：出牌阶段动作空间只把【闪】转为【杀】并成功使用与结算；非出牌阶段不提供出牌转化；【杀】当【闪】抵消生产【杀】；【闪】当【杀】响应【决斗】并保留技能归因。全套 **957 项** CPython 3.12.9 通过（本环境无 PyPy 未复跑）；Trace schema 保持 v7，`sgs-gate` 仍为 `blocked`（required 130、covered 0），S0 未冻结。
