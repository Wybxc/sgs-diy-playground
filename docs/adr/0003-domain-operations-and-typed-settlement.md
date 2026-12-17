# ADR-0003：以领域操作和类型化结算隔离武将作者与引擎内部

- 状态：接受；首段部分由 [ADR-0004](0004-skill-context-invocation-and-authoring-direction.md) 修订（`DamageDraft` → 不可变 `DamageProposal` + `DamageEditor`，`RuleContext` 衍生绑定 `SkillContext`，Trace 升为 v3，并新增发动归因）；其余为后续工作
- 日期：2026-12-17

> 下文保留最初决定的历史表述。当前实现以 ADR-0004、架构说明和测试为准。- 关联：[ADR-0001](0001-complete-mvp-goal.md)、[ADR-0002](0002-general-as-a-class.md)、[架构说明](../architecture.md)

## 背景

ADR-0002 把一名武将收进一个类并搬到 `generals/`，解决了目录与代码内聚，但没有解决语义耦合。迁移前，关羽、孙权、夏侯惇仍直接导入 `GameRuntime`、`GameState`、夹具规则操作或底层牌区；刚烈自己解析伤害 payload、构造弃牌选项、重新检查手牌并移动牌、处理嵌套伤害，实际上在编写引擎的一部分。若复制到数百名武将，重复的结算细节会产生不一致，也让生成式分析和策略难以利用统一的领域概念。

项目评估进一步指出三个同等重要的目标：规则可组合性、策略可泛化性、对局可分析性。这些目标共享三国杀领域语义，但规则仍是唯一能改变对局的层。该评估不要求推翻 one-shot Effect、规则与策略分离、类武将等已有设计。

## 决定

### 1. 引入位于引擎之上、内容之下的领域层

```text
effects ← contracts ← engine ← rules.domain ← rules.sdk（作者 API/装载）
                                      ↑             ↑
                               fixture 兼容层   generals/（内容）
```

- `sgs.engine` 仍不知道牌名、伤害、判定、身份或具体技能。
- `sgs.rules.domain` 承载三国杀共有领域操作与只读查询，当前包含低层 `RuleContext`、`SkillContext`、只读 `ReadOnlySkillContext`、`Damage` 模型以及抽牌回收、判定、回复、濒死/死亡、伤害、弃手牌操作。早期的 `ViewContext` 已删除。
- `generals/` 只依赖 `sgs.rules.sdk`、`sgs.rules.domain` 与公共 `contracts`。`tests/test_domain.py` 用 AST 强制此边界，禁止武将导入 `sgs.engine`、`GameRuntime` 或 `sgs.rules.fixture`。
- 夹具不再拥有第二份伤害、判定、回复、濒死和弃手牌实现；旧函数仅保留兼容委托。夹具牌与模式规则仍在 fixture 中，直到正式 S2/S3 实现替换它们。

### 2. `RuleContext` 是对局的领域门面，不是第二份状态

`RuleContext` 仅短暂包装同一个 `GameRuntime`，不持有独立状态、不另建随机源。作者通过明确命名的操作改变局面：

- 查询：`is_alive`、`player_name`、`is_play_phase`、`hand`、`card`、`describe_card`、`counter` 等只读方法。
- 决策：`choose` 仍交给引擎签发不透明句柄、验证并记录选择。
- 牌区领域操作：`discard_hand_cards` 自己构造选项与子集约束、重新校验当前手牌归属并原子移入弃牌堆，调用者不再移动裸牌。决策原因与移动事件原因分别传入，不混为一个字符串。当前固定上限须不超过持有数，越界在询问与变更前失败。
- 判定/摸牌/伤害：`judge`、`draw_with_recycle`、`damage`。
- 公共事实：`skill_used` 统一填充玩家、技能与授予实例字段，技能不直接写统计。

`_engine` 仅为领域包实现内部使用，不属于作者 API；它不是安全边界。可信 Python 扩展仍可绕过约定，真正不可信代码日后必须在受控 Worker 中执行。

这是早期迁移阶段的分层方式，当前作者签名的现状见下方修订。新的 `@trigger` 与 `@active` handler 只接收 `BoundPlayer`，内部由 SDK 建立真实 Invocation `SkillContext` 并包装，不向作者暴露 `RuleContext`；`@view_as` 与 `when` 接收由 `ReadOnlySkillContext` 包装的只读 `BoundPlayer`，不能行动或决策。领域层仍负责完整领域过程。

**当前实现修订（2026-12-17）：**`RuleContext`/`SkillContext` 仍是底层领域工具，但已从 `sgs.rules.authoring` 公开导出中移除，也不再是 General 处理器参数。`domain/view.py` 与原 `ViewContext` 已删除，只读查询改用 `ReadOnlySkillContext`（仅能读取现有 grant 对应角色，由 `BoundPlayer` 包装）。六名内置武将均已迁移到新接口，见 ADR-0004 §10。上述具名字符串调用作为早期历史记录保留，不应当作当前作者语法。

### 3. 将伤害的提案、结果与记录分开

首段领域模型在同一次 `RuleContext.damage` 中区分：

- `DamageDraft`：只在 `damage.before` 提案窗口出现，可 `set_amount` 或 `prevent(reason)`；不能读取结算后的体力事实。
- `DamageOutcome`：领域协程的返回值，包含请求值、实际值、是否防止、属性、目标存活与结算后体力，供调用者决定后续行动。
- `Damage`：`damage.after` 的不可变事实视图，包含来源、目标、实际伤害、属性、来源牌/技能与结果；底层事件后续变化不改变已读取值。
- `EventRecord`：仍是轨迹中已经落盘的记录；领域层的 `payload` 是内部传输，不是作者接口。

属性现为 `DamageNature.NORMAL/FIRE/THUNDER`。普通夹具牌默认 normal；刚烈触发的嵌套伤害由领域函数统一处理，事件来源技能、父链与状态差分不因迁移改变。领域窗口用 `DamageTiming` 表达，不再要求武将比较裸字符串。

已实测：+1 伤害修正改变最终扣减与 after 事实；防止伤害跳过扣体与 after；零伤害不进入 after；非法数值、未知玩家、已死亡目标在记录事件或修改状态前失败；旧夹具整局仍为 1546 条记录、143 次决策、161 次随机请求，可逐条重放。这里不声称验证了所有官方伤害时机；正式时序仍受 S0.5 未决问题约束。

### 4. 保留并逐步实现其余架构方向

评估中的其他建议保留为明确工作项，不在本次一次性堆入：

- **P0 类型化结算扩展**：其他领域过程使用各自不可变结果/受权限窗口；目前 `Damage` 仍以引擎 `GameEvent.payload` 为传输，`cancelled` 也不是通用类型化权限系统。需要等 S0.5 正式口径后固化完整窗口。
- **P0 正式卡牌定义**：`cards` 仍是名称声明；需要独立 `cards/` 内容、牌面数据与行为绑定，不能把夹具 `use_strike/use_mend` 直接冒充正式规则。
- **P0 Trace 因果结构**：已有父事件和技能来源，但尚无 `SkillInvocation`、`CardUseId`、行动实际结果或结构化路径 Patch；`diff_snapshots` 的字符串路径与 `None` 边界需单独迁移并有兼容版本。
- **P1**：查询专用类型与组合规则（距离、合法性、手牌上限）、Choice 行动语义与依赖选择、SkillDef 改为普通 dataclass Capability 元组、公共策略知识/评估库。
- **P2/P3**：统一 Feature/Metric/Diagnostic、批量 Worker、显式检查点。暂不引入多 shot continuation；分支搜索先用确定性重放。

Effect 仍只用于玩家/策略决策与随机性，领域伤害是普通 coroutine 调用领域操作，不把全部规则操作 Effect 化。

## 后果与验收边界

武将与夹具规则实现解耦了一大步：当前四类只写领域意图，改领域结算不必逐个修改武将。另一方面，领域语义仍是**非官方夹具配置**，只覆盖现有四名真实技能所需操作；`RuleContext.discard_hand_cards` 还不是完整官方弃牌流程，`choose_one` 延迟候选项、完整用牌/拼点/技能生命周期等尚未实现。S1 仍为进行中，正式规则覆盖仍为 0/130，不得以架构测试替代 MVP 功能验收。

### 5. 类型化濒死与档案注入（2026-12-18）

伤害的 `DamageOutcome` 现可携带类型化 `DyingOutcome`/`DyingRescue`，默认夹具档案仍为原有求桃顺序；`RuleContext` 可由规则显式注入 `DyingResolver`，并在返回时核对结果与实际状态一致。`SkillContext` 继承注入档案，夹具默认对局和重放保持兼容。此接口用于隔离版本相关策略与宿主的致命伤害流程，不等于 S0.5 濒死/死亡时序已经锁定；模拟层基本牌原型的求桃顺序是独立的非官方假设。详见 ADR-0004 §19。
