# 设计草案：以 Python 原生控制流为核心的浅嵌入武将 DSL

- 记录日期：2026-12-17
- 来源：用户提供的统一设计草案（综合前两版评审）；本文件保存设计意图，不是已实现 API 文档。
- 状态：**保留为第一版设计记录；后续语义组合边界以[可语义组合 DSL 提案](semantic-composability-dsl.md)为准。** 下面所有代码片段都是目标语法示意，不能当作仓库当前支持的接口。当前接口以 `generals/README.md`、`docs/adr/0004-*` 与源码测试为准。

## 目标与原则

目标是让技能代码的每一部分都有规则意义，而不是让代码尽可能短。采用 Python 原生 `if`、`for`、函数和 `async/await`；领域对象作为操作接口；显式决策作为交互边界。保留现有“一名武将一个类”和不可变内容定义，不把作者 DSL 做成另一套解释器或执行系统；它应编译或委托到现有 SDK／领域层／引擎。

| 原则 | 要求 |
| --- | --- |
| 武将即类 | 保留 `General` 类分发与编译 |
| 角色即对象 | 作者使用绑定本局的角色代理，而非到处传 `PlayerId` |
| 技能即能力组合 | 同一技能可含多个触发、主动、修正等能力 |
| 决策显式化 | 作者决定何时询问、询问什么、如何呈现，不推断两次选择等价 |
| 行动结构化 | 领域行动可执行、选择、描述、记录，并向策略提供公共语义 |
| 上下文隐式化 | 自动传播技能来源、授予实例、发动、事件归因与日志 |
| 控制流原生化 | 不用声明式 DSL 强行编译技能整体逻辑 |
| 抽象可穿透 | 普通行为用简洁接口，复杂行为可退回较低层受控 SDK |

避免两种极端：作者直接操作引擎内部；为消除样板而造出复杂声明式语言。

## 目标 API 参考例（草案，不是现语法）

- **刚烈**：`@trigger("刚烈", Damaged, description=...)` 的 async 方法接收 `event`；`self.confirm(...)` 显式询问发动，`self.judge()`；让 `source.choose_one(prompt, option(label, action), ...)` 选择并执行弃两张手牌或 `self.damage(source, 1)`。不可用行动由选择执行器按合法性排除，作者不手拼 `ChoiceOption`、区域移动或来源字段。
- **制衡**：`@active("制衡", limit=OncePerPlayPhase, description=..., when=...)`；`await self.discard_cards(zones=Hand | Equipment, count=AtLeast(1), prompt=...)`，然后 `await self.draw(len(cards))`。次数是标准技能机制可声明；弃牌选择由作者表达。
- **武圣**：`@view_as("武圣", description=...)`，`Conversion(materials=self.cards.red, count=1, result=Slash, prompt=...)` 生成合法素材与虚拟牌，不让每个转化技重复素材枚举、构造和时机校验。
- **咆哮**：`@modifier("咆哮", SlashLimit, description=...)`，`(query, value) -> Unlimited`；修正作用于当前角色的类型化查询，而非跨技能猜字符串键。

这四类能力形式不同，不应强迫统一成一种声明式模板。

## 分层与核心抽象

```text
武将作者 DSL：类、技能描述、Python 原生控制流
  → PlayerRef / Skill / EventPattern / Action / Selector / Decision / RuleQuery / Invocation
  → Rule SDK + Domain：SkillDef · RuleContext · Choice · 类型化结算
  → Engine / Effect Handler：状态事务、事件调度、随机性、决策执行
```

### PlayerRef 与绑定 self

- 类保留为全局内容定义；`PlayerRef` 绑定某局角色；技能执行对象／上下文绑定角色与当前调用。
- `PlayerRef` 拟提供 `hp`、`hand`、`alive` 等，以及可等待的 `draw`、`damage` 等领域行动。可考虑让 `self` 在技能执行期间代理当前拥有者的操作。
- `General` 实例不能持有对局状态。技能可以被其他角色获得，所以 `self` 必须代表**当前技能拥有者**，不是技能原始武将或全局共享实例。
- 卡牌、阶段、技能实例、牌的使用也应有对应引用类型（`CardRef`、`CardUseRef`、`SkillRef` 等）；具体范围未定。

### Skill：统一能力组合

- 单一能力保留简写装饰器；复杂技能可显式构造 `skill = Skill("某技能", description=...)`，再挂 `skill.trigger(...)`、`skill.active(...)`、`skill.modifier(...)`。两种写法编译到 `SkillDef(id, name, description, capabilities)` 的统一表示。
- 技能可被其他武将共享／获得：目标 API 如 `await target.grant_skill(GuanYu.wusheng)`、`if target.has_skill(...)`。身份应引用可版本化的稳定技能定义，不仅是显示名。
- 技能 ID 可从稳定武将 ID 与声明名派生，但必须允许显式指定，以支持共享、跨版本与重命名。初稿时 `SkillDef` 仍是固定字段的临时形式；现已在 ADR-0004 §15 落地 `Skill` 作者对象、元数据与有序 `SkillCapability` 元组。动态共享/获得与独立次数账户等仍以新提案的现状表为准。

### EventPattern：区分窗口与规则关系

- 首个落地切片见文末“与当前实现的关系”：目前只有 `DAMAGE_BEFORE`/`DAMAGE_AFTER` 两个伤害目录值，不是下面的全部目录。引擎伤害窗口是结算窗口；玩家文本“当你受到伤害后”还包含角色关系。拟引入 `EventPattern[T]`，如 `Damaged = Damage.After.where(lambda owner, event: event.target == owner)`；`DamageDealt`、`DamageInflicted`、`CardUsed`、`CardTargeted`、`CardsLost`、`PhaseStart(Draw)`、`OtherPlayerDying` 等是不同模式，可共享底层事件。
- 可用 `Damaged.where(lambda self, event: event.amount >= 2)`，或在处理器体内 `if`。前者影响**触发资格、机会统计、顺序与可用性**；后者是取得机会后处理器内部的控制流。哪些条件应在资格阶段公开/可分析须明确，不能把两者当同一种筛选。

### Action：惰性、不可变、可描述、可执行

- 拟议 `Action[T]` 协议：`available(ctx) -> bool`、`describe(ctx) -> ActionDescription`、`async execute(ctx) -> T`、`__await__`。`action = self.draw(2)` 仅构造描述；`await action` 才执行。
- `self.damage(target, 1)` 是 `DealDamage` 等类型化行动的一个例子。Action 是规则、策略、轨迹共享的领域语义；Effect 是须外部解释的计算请求（玩家选择、随机性）。不必把 Action 变成 Effect；领域执行仍走状态事务、领域操作。
- `available()` 只说明可尝试，不代表预期一定发生（合法伤害可被防止）；执行前必须重新检查。构造与可用性检查不得有游戏副作用。Action 的执行协议、如何绑定上下文、是否所有领域操作都成为 Action 尚待正式规则验证。
- 与 `Effect` 的区别：Action 由领域系统执行且可能更改状态，可以作为选择项语义；Effect 由处理器回答且通常不直接暴露给策略。

### Selector：领域化选择空间

在现有 `Choice[T]` 上提供角色、卡牌、数值集合的过滤、并集和数量约束，如 `self.others.alive.where(...)`、`self.hand.red | self.equipment.red`、`Between(1,3)`、`range(...)`、`label=lambda ...`。用泛型和 overload 表达 `PlayerRef`／`PlayerRef | None`／`tuple[PlayerRef, ...]` 等结果，作者不需要每次断言或强转。不追求复杂链式查询语言，普通 Python 迭代器与谓词足够。

### Decision：少量显式交互原语

- 核心原语：`confirm`（普通是非询问）、`choose`（对象／数值／集合）、`choose_one`（选择一项行动并执行）、`choose_dependent`（有依赖的组合选择）。统一编译到现有 Choice／不透明句柄机制。
- 文本由作者决定。`option(label, action)` 最终给策略的结构应不只是字符串标签，例如 `OptionView(handle=..., label="弃置两张手牌", action=DiscardHandView(count=2))`。行动描述是公共语义；隐藏信息仍受现有观察与句柄裁剪约束。
- 不是所有选项都是单一内置 Action。允许普通 coroutine factory（如 `revenge` 依次伤害再摸牌）或多个步骤的自定义行动；SDK 不自动分析任意 Python 函数行为。可让作者附加 `when` 和结构化语义描述，未描述时明确只有 opaqueness 而非假装理解。
- 保持“决策文本与机器语义分离”：内部 `DecisionId`、来源技能、行动类型、Patch、事件 ID 不要求作者重复填写；玩家可见提示、选项文本由作者或标准对象名称/牌面内容层提供。

### Skill Lifecycle：机会、进入、提交与结果不同

- 声明式机制适合稳定 lifecycle（主动／触发次数、觉醒等）；不得默认隐藏玩家决策。
- “先问是否发动，再选择目标”与“选择目标即发动”是不同交互与统计。`optional=True` 只能是显式便利语法，允许指定提示，不能成为所有非锁定技默认行为。
- 首个落地切片：普通 `confirm()` 仍只问是非；`BoundPlayer.invoke(prompt)` 已把是非回答显式记录为同 id 的 `committed`/`declined`；同步 `commit_skill()` 在作者已确定发动时直接提交，低层 `SkillContext.decline_skill()` 供组合原语记录拒绝。决定在已进入的触发 handler 内是最终的，主动技仍由框架在进入前自动提交。`@trigger(..., limit=OncePerTurn())` 已声明单次/回合计数：耗尽时在机会前抑制，显式接受时扣次，拒绝/普通 confirm/未决定不扣，提交失败保留；运行时在新 turn id 自动过期所有玩家旧回合标记的计数，夹具 helper 仍可显式清零。尚无通用次数类型系统、自动决定或正式收益标签。目标仍是在次数统计与 Trace 中区分**触发机会、处理器进入、实际发动提交、结算完成/效果结果**。`started/completed` 本身不等于已发动或产生收益。
- 次数限制可在装饰器声明；哪些规则可自动保证次数、何时扣次、取消是否还次数须结合正式规则，不凭装饰器猜。

### Invocation：隐式传播归因

- 拟议 `InvocationContext` 包含当前领域对局、拥有者／角色代理、技能、授予实例、发动 ID、父结算/父发动。执行中领域行动自动继承当前归因；嵌套触发（如某技能内部再触发另一技能）完成或失败后恢复父上下文。
- 角色代理负责绑定对局与角色，Invocation 负责动态技能归因。可考虑绑定运行时代理或隔离的动态上下文；不把所有运行环境塞进隐式全局。现有 Effect Driver 无 asyncio，若引动态上下文，隔离/恢复须由 Driver 明确保证，并测试异常、嵌套、重入。
- 作者不应手填 `source_skill`、授予实例、InvocationId 或统计；这些应由 SDK／运行时生成。领域日志可用默认标准文案，也可接受作者覆盖显示消息，但显示文案不能充当内部归因主键。

### RuleQuery：类型化修正

持续规则修正不应直接改状态。拟议 `@modifier("咆哮", SlashLimit)`、`Distance`、`CanTarget`、手牌上限等各有明确参数、结果、组合规则和查询上下文。距离、次数、合法性不应硬塞入同一种整数加减器；简单技可用默认 helper，复杂技拿到完整查询。当前仅有通用 owner-scoped 修正式加/覆盖/禁止，尚未正式化这些查询类型。

### 文字所有权与三层作者接口

| 文字／信息 | 来源 |
| --- | --- |
| 技能描述、决策提示、选项描述 | 武将作者明确提供 |
| 【杀】等标准对象名、角色名、牌面信息 | 内容定义与 SDK |
| DecisionId、InvocationId、source_skill、ActionKind、StatePatch、EventId | 引擎／领域／生命周期自动生成与记录 |

- **Level 1 常用领域 DSL**：如 `await self.draw(2)`、`await self.damage(target, 1)`，覆盖多数普通技能。
- **Level 2 可组合作者 SDK**：构造 `DealDamage(...)`、自定义 Action/Selector/EventPattern、复杂能力；仍与原协议组合。
- **Level 3 受控领域操作**：执行自定义领域操作／特殊结算，仍经事务与结算，不绕过领域直接改 `GameState`。

渐进复杂度：简单行为简写，复杂行为可组合，不应超出预设语法就改引擎。当前 `RuleContext` 是过渡的统一门面；分批命名空间门面如 `ctx.cards`、`ctx.combat`、`ctx.judgment` 的方向仍需避免 God Object 与循环依赖，草案尚未定具体拆分。

## 建议代码组织（尚未创建）

```text
src/sgs/rules/
  authoring/   # 拟议：公开作者体验、引用/行动/选择/模式/lifecycle 的编译或委托
  sdk/         # 内容模型、编译、装载、RuleBook、兼容当前入口
  domain/      # 三国杀实际规则领域操作与类型化结算
  fixture/     # 非官方测试夹具与兼容委托
generals/      # 外部可信武将内容，将来优先只导入公开作者入口
```

未来作者可从一个稳定公开入口导入 `General`、势力、类型化事件、技能装饰器与 `option` 等；不需要理解内部模块布局。现在真实路径仍是 `sgs.rules.sdk` 与 `sgs.rules.domain`，`authoring` 只是规划，不冒充现有包。

## 建议实施顺序（每阶段以真实武将迁移验证）

1. **角色代理与隐式归因**：`PlayerRef`、绑定 self、Invocation Context；先消除 `PlayerId` 与手填 `source_skill` 样板。
2. **Action 与 Decision**：惰性行动、作者文案、`confirm/choose/choose_one`；建立策略共享的结构化行动视图。
3. **Selector 与 EventPattern**：领域化选择空间、角色相关事件模式、类型化事件处理。
4. **Skill 定义与 lifecycle**：显式 Skill 多能力、提交点、次数限制、共享／技能授予。
5. **复杂机制与完整规则**：RuleQuery、依赖选择、正式用牌结算、动态技能组合，结合真实武将推进。

除现有四名武将，应尽早选包含技能获得/失去、伤害转移、目标修改、额外阶段、限定技、复杂转化的武将作压力测试；不能为提案提前堆完整 DSL。该路线不缩小正式 MVP：完整身份局规则、牌池、参考武将、策略与门禁仍是验收目标。

## 待验证与未决问题

- Action 执行协议、awaitable 与 one-shot、嵌套/取消/失败语义、如何与现有 Effect mutation 边界协调。
- 技能发动提交点：机会、处理器进入、提交、完成、失败、取消、次数扣除和归因的准确规则；主动技“选择行动即发动”是否原子选择，选目标前哪些合法性可公开。
- 可选/依赖选择与真实隐藏信息、策略动作语义、重放日志结构如何稳定版本化；不能为了结构化描述泄漏牌堆、身份或隐藏手牌。
- 正式版本差异与规则政策；提案不预先裁定 S0 未冻结的官方时序。
- 文本描述所有权及覆盖、DIY 扩展稳定 ID、安全边界仍按可信 Python 非沙箱处理。

## 与当前实现的关系

> 本节的实现进度记录以来，已继续落地 `Skill` 对象统一能力快照与 `SelectionSpec` 通用值/己方牌元素过滤首段，并把后续元组关系/依赖选择、Cost、Conversion v2、规则查询、账户/历史与 Editor 方向整理为[可语义组合 DSL 提案](semantic-composability-dsl.md)；较新真实武将的探针见[扩展性夹具清单](newer-general-fixtures.md)。若两文对下一步有不同表述，以新提案和代码测试为准；本文保留原初稿内容。

初记时仓库已有类武将、静态 `SkillDef`、显式 `Choice`、不可变伤害提案、`SkillContext` 与 `InvocationRecord`。随后落地 `sgs.rules.authoring`：不可变惰性 Action 与不可重绑 `BoundAction`、`PlayerRef`/`BoundPlayer`、`option`/`choose_one` 的 `ActionView`、普通 `confirm`（只是是非询问），以及隐式归因和关闭后拒绝。2026-12-17 的完整迁移把六名内置武将统一到新的绑定作者接口：`@trigger` 的 `(self: BoundPlayer, event)`、同步 `@view_as(self, use) -> Iterable[VirtualCard]`、编译时求值一次的零参数 `@modifier`，以及单一 `@active(offer=..., when=..., parameters=..., limit=...)`。旧 `active_offers`/`active_execute`、显式上下文/`(self, offer)` handler 签名与 `ViewContext` 已移除；`RuleContext`/`SkillContext` 仅作为低层领域工具保留，`ReadOnlySkillContext` 只供 `view_as` 与 `when` 的只读 `BoundPlayer`，行动/决策被拒绝。

主动技统一由框架检查 grant、存活、次数与 `when`。制衡在提交前以 `SelectOwnCards` 选择手牌/装备区牌，接受后写次数状态→`committed`→`started` 进入 `(self: BoundPlayer, selected: SelectedCards)`，`discard_selected` 原子弃置已选牌并随后摸等量；`declined` 只由可选参数显式选空产生。黄盖的无参数 `@active` 选中即提交，再进入 `(self: BoundPlayer)`。Trace schema v5 保留这些记录；触发仍不自动提交，但已可通过 `invoke`/`commit_skill` 显式记录决定，普通 `confirm` 仍不提交。刚烈已改用 `self.invoke`：接受写 `committed`、拒绝写 `declined`，均在同一已 started 的 id 上。恢复领域操作 `recover_health`/`RecoverHealth`/`BoundPlayer.recover` 已实现并接入正常【桃】路径。触发资格落地首个 `EventPattern[T]` 纵切片：`DAMAGE_BEFORE`/`DAMAGE_AFTER` 的只读、不可变 `.where(...)` 在 `opportunity` 之前筛选实际技能拥有者，刚烈已迁移；引擎仍以原始 timing 驱动，仅伤害窗口有类型化模式目录。限制：触发显式 `invoke`/`commit_skill` 与首个 `limit=OncePerTurn()` 声明计数已实现，但不会自动决定、只支持一种由引擎回合标记维护的计数，尚无正式次数/重置合同与参数类型库、Selector、完整 EventPattern 目录/自定义 decoder、RuleQuery、`choose_dependent`、完整观察者 ActionView 投影、动态技能组合或完整次数规则；六将只是夹具语义，不是完整官方技能实现或正式覆盖。引用、事件归属、提交/拒绝/完成与收益的区别、操作生命周期仍以现状与正式规则为准；不能把目标代码示例当运行语法或验收证据。
