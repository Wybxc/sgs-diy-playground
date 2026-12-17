# 架构与当前边界

Notion 设计的总原则是规则定义可能发生什么，策略决定实际发生什么，实验理解发生了什么。本仓库当前只完成其中可运行的内核纵切片，不把设计当作已实现能力。

## 依赖方向

```text
generals/（顶层可信武将内容，一名武将 = 一个 General 子类）
    │ SGS_EXTENSION：编译为不可变 GeneralDef / SkillDef
    ▼
sgs.rules.sdk（内容模型、General 作者 API、importlib 装载、摘要锁、RuleBook）
    ▲
sgs.extensions（兼容导出）

effects ← contracts ← engine ← rules.domain ← rules.sdk（作者 API/夹具）
                                 ↑               ↑
                    fixture 兼容委托      generals/（外部内容）
                 ↑          ↑
           strategy      trace
                 ↑          ↑
              simulation ──┘
```

- `engine` 不知道任何具体武将、牌名、策略或报告。它提供 Effect 请求类型、选择执行、随机流、状态事务、事件分发及记录调用点。
- `rules.domain` 是规则作者与引擎之间的受控三国杀领域层：`RuleContext` 统一执行伤害、判定、弃牌、摸牌回收、回复与濒死，并返回类型化结果。`generals/` 不直接导入 `engine` 或 `fixture`。
- `fixture` 现有操作改为委托领域层；其伤害、判定等语义仍是双人非官方测试配置，不是正式 S2/S3 规则。
- `strategy` 接收 `Observation` 与 `ChoiceView`。策略效果的处理器与规则处理器分离，策略包不导入引擎。进程内类型隔离不是安全边界。
- `trace` 保存事实，不制造「不动白」等设计标签。分析应消费轨迹，而不是让引擎或技能写统计。
- `simulation` 是组合根：加载/选择内容快照，构造规则簿、状态、策略处理器和记录器。

## 武将作者接口与内容装载

**一名武将就是一个类。** 顶层 `generals/` 在 `sgs` 模拟器包之外；每名武将的元数据与全部已实现技能都封装在一个 `sgs.rules.sdk.General` 子类中。`@trigger`、`@view_as`、`@modifier`、`@active_offers`、`@active_execute` 标记同一类上的具名方法，同一技能 ID 的方法在 `General.compile()` 时归并为既有 `SkillDef`。类实例只是绑定方法的编译期外壳；对局状态、次数的归属仍是运行时的角色与技能授予实例，不放进 `self`。理由和取舍见 [ADR-0002](adr/0002-general-as-a-class.md)。

`ExtensionPackage.from_generals(...)` 从武将类派生武将表与技能表，内容包不必维护平行登记表。夹具的 `sgs.rules.fixture.package` 只指向 `generals/` 并调用通用装载器，不含具体武将名称或行为；引擎、规则簿和模拟运行器都不知道这些类。当前四个真实武将类是非官方双人夹具的消费者，不能算正式规则包。

`ExtensionLoader`（实现在 `sgs.rules.sdk.loader`，`sgs.extensions` 保留兼容导出）只导入可信 Python 源码；每个源码摘要对应独立模块名，避免同名扩展不同版本在 `sys.modules` 中互相污染，并对相同摘要复用已装载模块以保持定义比较与重复安装幂等。源码摘要覆盖文件相对路径和内容，因此相同源码跨 CPython/PyPy 得到相同锁。

`ContentRegistry` 验证包名／版本、摘要、内部技能引用及精确依赖，`resolve()` 冻结不可变 `ContentBundle`。`RuleBook(bundle)` 是该快照的执行视图，不再接受对局中的热注册。状态初始化从 `RuleBook.bundle.general(name)` 读取武将定义。轨迹记录完整锁 `name==version#sha256`，重放先校验它。

这解决了内容硬编码、同名冲突、版本漂移和装载顺序不确定的问题；并没有把它们包装成安全沙箱。

## 领域操作与类型化伤害首段

[ADR-0003](adr/0003-domain-operations-and-typed-settlement.md) 决定把三国杀领域语义从具体技能和引擎内部抽出来。`RuleContext` 只包装当前 `GameRuntime`，不产生第二份状态：`discard_hand_cards` 构造并复核选择后原子弃牌；`draw_with_recycle`、`judge`、`damage` 通过领域函数执行；`ViewContext` 只提供只读查询。编译后的武将方法由 SDK 自动注入这些上下文。

伤害领域过程区分不可变 `DamageProposal`、before 窗口唯一写入口 `DamageEditor`（只能改数值/防止，进入核心结算即关闭）、返回调用者的 `DamageOutcome`、after 窗口不可变 `Damage` 与已落盘的 `EventRecord`。`DamageOutcome` 分开 `hp_after_application` 与 `hp_after_resolution`，后续回复不会冒充原伤害的直接结果。窗口结束或异常退出后持有编辑器再写会失败。当前模型仍以夹具事件载荷为内部传输，只实现首段所需权限；完整窗口合同取决于 S0.5 正式规则，不能把现有类型当成官方时序已经冻结。

[ADR-0004](adr/0004-skill-context-invocation-and-authoring-direction.md) 增加 `SkillContext`：编译后的触发与主动执行方法从绑定的上下文读取拥有者/技能/实例/发动 ID，不再手填 `source_skill`；领域操作自动归因，主动技使用通过 `record_use` 发布。保留上下文在发动结束后只能查看元数据，不能继续决策或变更。返回 `RuleViolation` 子类 `InvocationClosedError`。

运行时将技能生命周期记录为 `InvocationRecord`：触发有 `opportunity`，处理器进入为 `started`，返回为 `completed`，异常为 `failed`。声明 `parameters` 的主动技在预提交选择被接受后写 `committed`，`OncePerTurn` 次数在进入处理器前计入并过滤后续 offer；可选参数显式选空写 `declined`，不进入处理器也不计次。旧触发与尚未迁移的旧主动入口从 `started` 开始，不伪造提交。父子发动 ID 保留嵌套关系，状态变更、决策、随机与事件记录可携带当前 `invocation_id`；提交前参数决策只有 `source_skill`，没有发动 ID，实际弃牌等效果归入已提交的 ID。失败的事件仍以 `EventRecord.status="failed"` 保留并重新抛出原异常。**除参数化主动技的 `committed` 外，其他阶段不自动证明提交或收益；EventPattern 与通用 invoke/commit 仍未实现。** 完整草案见 [设计记录](proposals/authoring-dsl-draft.md)，其中领域 Selector、EventPattern、RuleQuery 等尚未实现。

## Action 与显式选择首段

`sgs.rules.authoring` 是已实现接口的稳定公开入口（只导出真实可用项）。`DealDamage`、`DiscardHandCards` 等是冻结且按完整行动参数比较的 dataclass Action：构造与显式 `available(ctx)` 只检查、不写状态；`describe()` 返回不含闭包、隐藏牌 ID 或引擎结构的 `ActionView`；执行必须重新校验。`bind(ctx)` 返回独立且不可重绑的 `BoundAction(action, context)`；`RuleContext`/`SkillContext` 工厂返回该类绑定句柄，作用域关闭后它的可用性、执行和由上下文派生的归因均不可绕过。纯 Action 可以独立绑定不同对局，每次执行都是新结算；不替代 one-shot Effect。

`RuleContext/SkillContext` 的 `damage`、`discard_hand_cards`、`draw_with_recycle`、`judge` 与 `recover_health` 返回惰性 Action，仍支持原 `await` 写法；`RecoverHealth` / `BoundPlayer.recover` 由领域 `recover_health` 执行，只对存活且未满体力的目标可用，回复量取请求量与此前缺失体力之较小者，返回请求量、前后体力与实际回复量，写入 `healed` 公开事件并自动归因。夹具正常【桃】路径已复用；满体力直接走旧夹具辅助入口的退化 no-op 仍保留，不是正式卡牌时序。其他夹具摸牌路径仍可直接使用引擎或夹具兼容入口。`DealDamage` 的公开描述明确省略物理牌 ID（可能关联隐藏手牌）。`option(label, action)` 与 `choose_one` 先检查每个 Action 的纯可用性，排除不可用项再询问策略，私有不透明句柄仍解析为 Action；选中后重新检查可用性再执行。可用不代表成功：例如合法伤害仍可被 before 窗口防止。策略/轨迹看到 `OptionView.action`；其他上下文的绑定选项不会被接受。`PlayerRef` 是稳定角色引用，`BoundPlayer` 把该引用与活跃 `SkillContext` 组合为作者代理；新签名技能的运行时 `self` 是该代理，可读取 `id/name/hp/max_hp/alive/hand/equipment` 或组合 `damage/recover/draw/discard_hand/discard_selected/judge/confirm/choose_one`，归因来自当前执行上下文，关闭后不再可用。刚烈整段已采用 `(self: BoundPlayer, event)`：显式是非确认、惰性判定、第二段择优、玩家提示/记录消息/局部 key 分开；普通 confirm 不产生提交。旧技能方法仍可接收 `SkillContext`，迁移期不强制一步替换。制衡的主动执行也迁为 BoundPlayer，并以 grant 作用域计数器/记录接口封装实例细节。其执行现已声明 `SelectOwnCards(zones=手牌|装备区, minimum=1)`、局部 key `discard` 与 `OncePerTurn`：运行时在发动前询问一次并校验手牌或装备区实体牌，接受后独立记录 `committed`、扣次数、再进入 `(self: BoundPlayer, selected: SelectedCards)`；新增的 `discard_selected` 只原子弃置已选牌，不再重复询问。可选参数显式选空可产生 `declined`。制衡的 offer 可用性枚举仍使用过渡只读 `RuleContext`，次数过滤由声明自动执行；任意 coroutine factory、完整受限 self、Selector/`EventPattern`、依赖选择与通用 `invoke/commit_skill` 尚未实现。

## 仍需补全的架构工作

1. 规则 SDK 与领域层：`RuleContext`/`SkillContext`/`ViewContext`、发动作用域及伤害/弃牌 Action 首段已迁移，四名武将不再导入引擎运行时或 fixture。仍需正式规则语义、更细窗口权限、泛型事件、完整弃牌/用牌/拼点/发动提交与次数生命周期、动态技能组合、SkillDef Capability 化、查询专用类型及更多行动语义；当前领域实现不等于完整官方 SDK。
2. 卡牌定义与牌堆构建器：当前扩展包的 `cards` 只是已实现牌名声明；牌面文本、效果绑定、目标参数、完整牌堆 manifest 还没建模。
3. 实验门禁：`sgs.experiment.admission` 已有静态义务清单、摘要绑定、缺口报告和 `require()` 拒绝入口，真实候选清单为 0/130 覆盖，候选义务虽已覆盖各类别，但规则集尚未冻结且没有正式实现证据；仍需冻结 S0 清单、绑定实际测试运行与实现摘要，并由正式运行入口强制调用后才算完成。详见 [覆盖门禁](coverage-gate.md)。
4. 检查点与 Worker：当前只支持从开局重放。任意 coroutine 不序列化；搜索和不可信策略以后使用安全边界上的检查点及独立受控 Worker。
5. 轨迹分析只是对记录的直接统计，尚无独立指标注册表、分组置信区间、配对对照或生成式分析产物。

## 当前不变量

- 每张物理牌恰在一个牌区；批量移动先完整校验再提交，并作为同一事件记录。
- 每次决策句柄只在当前决策位置有效；规则解码时重新校验结构、数量、重复与私有条件。拒绝不改变状态。
- 玩家观察仅含自己的手牌和公开区域；他人手牌只有数量。
- 随机流由种子和名称经 SHA-256 派生，使用纯整数 SplitMix64 与拒绝采样。
- 修正器只作用于其拥有者，按层、优先级、座次、技能实例排序；不依赖注册顺序。
- 事件参与者窗口在打开时收集；结算中失去的技能在轮到时跳过，新授予的技能不自动加入已开窗口。
- 状态轨迹使用 schema v5 的结构化操作（v4 增加 `ActionView`，v5 增加 `committed`/`declined` 发动状态） `SetValue`/`InsertValue`/`DeleteValue`，元组路径保真，`None` 是普通值，列表增长与缩短有独立操作；畸形操作整体拒绝。`OptionView.action` 是可空的 `ActionView`，策略与轨迹共享结构化行动语义，旧 schema 显式拒绝。
- 轨迹序号按逻辑开始顺序分配，输出按序号排序；嵌套事件必然晚于父事件，成功或失败的事件都保留其预留序号。状态差分可重建终局。失败处理器留下 `failed` 事件与发动记录后仍抛出原异常，不将模拟错误伪装为普通结果。
