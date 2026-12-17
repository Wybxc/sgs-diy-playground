# ADR-0004：技能绑定上下文、发动归因与浅嵌入作者 DSL 方向

- 状态：方向接受；底层技能上下文、归因 Trace 与惰性 Action / 公共行动语义首段已实现，其余作者 DSL（角色代理、Selector、EventPattern、提交点、RuleQuery 等）仍是设计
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

**边界：** `started/completed` 只表示处理器进入/返回，不代表玩家已确认发动、消耗次数、产生有效效果或对拥有者有利。`opportunity` 仅表示进入处理器的资格机会，当前没有 EventPattern 资格筛选、显式提交点或收益标签。分析必须用决策、领域结果及后续状态判断，不能把 completed 当发动/收益。

### 4. 作者体验采用浅嵌入 DSL 的长期方向

完整建议保存在 [统一设计草案](../proposals/authoring-dsl-draft.md)：原生 Python 控制流；`PlayerRef` 与受限 self；统一 Skill/Capability；EventPattern 资格；惰性可描述 Action 与 Effect 分工；领域 Selector；显式 confirm/choose/choose_one/choose_dependent；机会/提交/结果 lifecycle；隐式 Invocation；类型化 RuleQuery；文字所有权；Level 1–3 可穿透接口及分阶段以真实武将验证。该层次位于现有 SDK/domain 之上，不另造执行系统。

草案是**待验证方向**，不是冻结语法或已完成验收。Action 执行协议、提交点与主动技原子语义未定，必须结合 S0.5 正式时序与真实规则；不凭本 ADR 声称已实现。

### 5. Trace schema v4、结构化状态补丁与行动语义

在已提交的 schema v2 上加入 `InvocationRecord` 及归因字段升为 v3，随后在选项视图加入 `ActionView` 并升为 v4；旧版和畸形记录显式拒绝，不猜兼容。状态记录仍是保真元组路径的 `SetValue/InsertValue/DeleteValue`；普通 `None` 与删除分开，列表增长/缩短无需拆字符串路径。Trace 序列号为全局逻辑顺序：触发机会位于 start 前，started/completed 位于处理器实际期间；状态、决策、随机和事件可在记录类型中交叉读取。

### 6. 惰性 Action 与显式 choose_one 首段已实现

新增 `sgs.rules.authoring` 公开入口，仅导出当前真实可用项。`DealDamage`、`DiscardHandCards`、`DrawCards`（由 `draw_with_recycle` 返回）与 `Judge` 是不可变 Action：构造/`available` 无副作用，`describe` 输出策略安全的结构化参数，`execute/await` 重新校验并委托领域结算。绑定到同一局上下文后才可无参 await；禁止跨局，保留到作用域结束后的 SkillContext 绑定 Action 会抛 `InvocationClosedError`。`OptionView.action: ActionView | None` 使策略看到行动种类与公开参数（例如伤害数值/属性、弃牌数量与区域），不暴露内部值或隐藏牌，随决策进入 v4 Trace。

`option` + `choose_one` 自动排除当前不可用的行动，再使用现有不透明 Choice 询问，取得内部 Action 后在执行前重新检查。显式 `auto_single=True` 允许调用方在仅一个行动可用时直接重新校验并执行，不产生多余决策；默认仍询问。刚烈第二段选项已通过 SkillContext 迁移：ActionView 自动带来源技能，弃牌/伤害可用性由 Action 判断，仅伤害可用时不询问，两选项时标签和决策结构保持兼容。可用不代表效果发生：测试覆盖合法伤害在 before 窗口被防止。当前有伤害、单手牌弃置、摸牌回收与判定四类 Action；其他摸牌路径仍可直接使用引擎或夹具兼容入口。随后补充普通是非原语 `confirm`：显式可读标签编译为 Options，SkillContext 自动归因，不附带发动提交。尚未实现任意 coroutine factory、`choose_dependent`、通用 `when`、`invoke/commit_skill`、atomically committing active choice、PlayerRef 绑定 DSL 或把现有四名武将全部迁到新决策原语。

## 仍然未完成/后续顺序

1. 泛型类型化事件与去字符串 payload 的传输；更细窗口权限、统一操作结果；无 `DamageDraft` 旧名兼容负担。
2. 在现已落地的 Action / `choose_one` 上继续实现 PlayerRef/受限 self 绑定拥有者、加载更丰富行动结果的结构化语义、领域 Selector、显式 confirm/依赖 Decision；逐步迁移真实武将验证而非只做示例。`RuleContext` 后续按能力分命名空间，避免继续堆成 God Object。
3. 提交点与次数规则、EventPattern、Skill 多能力/共享技能、类型化 RuleQuery。
4. 正式卡牌内容与用牌结算、正式试验策略与分析；这些是实现完整 MVP 的必要工作，不因新 DSL 方向缩减。

ADR 不表示 MVP 完成；实际进度与规则门禁见路线表。
