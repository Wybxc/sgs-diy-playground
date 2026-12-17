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

伤害领域过程区分 before 窗口的 `DamageDraft`（仅可改数值/防止）、返回给调用者的 `DamageOutcome`、after 窗口不可变 `Damage` 与已经落盘的 `EventRecord`。作者不再从 payload 猜字段。当前模型仍以夹具事件载荷为内部传输，只实现首段所需权限；完整窗口合同取决于 S0.5 正式规则，不能把现有类型当成官方时序已经冻结。

## 仍需补全的架构工作

1. 规则 SDK 与领域层：`RuleContext`/`ViewContext` 首段已迁移，四名武将不再导入引擎运行时或 fixture。仍需正式规则语义、更细窗口权限、完整弃牌/用牌/拼点/技能生命周期、动态技能组合、SkillDef Capability 化、查询专用类型及行动语义；当前领域实现不等于完整官方 SDK。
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
- 轨迹序号按逻辑开始顺序分配，输出按序号排序；嵌套事件必然晚于父事件，状态差分可重建终局。
