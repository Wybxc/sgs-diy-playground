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

**一名武将就是一个类。** 顶层 `generals/` 在 `sgs` 模拟器包之外；每名武将的元数据与全部已实现技能都封装在一个 `sgs.rules.sdk.General` 子类中。主要作者接口是在类体内声明 `skill = Skill("技能名", id=..., description=..., tags=...)`，再以 `@skill.trigger`、`@skill.view_as`、`@skill.modifier`、`@skill.active` 挂接方法；原 `@trigger`、`@view_as`、零参数 `@modifier`、单一 `@active` 保留为单能力简写。`General.compile()` 将元数据与按声明顺序排列的 `SkillCapability` 不可变元组冻结为 `SkillDef`；`SkillTag` 只是分类元数据，不强制发动或提交。编译只保存原始函数并生成规则值，不创建“绑定方法的类实例外壳”，也不给对局数据建立技能单例。运行时触发与主动 handler 的 `self` 是绑定实际角色与 Invocation 权限的 `BoundPlayer`；视为牌 provider 与主动 `when` 得到只读 grant 绑定；对局状态、次数仍归运行时的角色与技能授予实例，不放进方法 `self`。理由和取舍见 [ADR-0002](adr/0002-general-as-a-class.md)。

命名技能与可选能力由同一快照驱动之后，规则侧新增首个统一 `SelectionSpec[T]` 切片（`sgs.rules.domain.selection`，经 `authoring` 导出）：`select(source, *, count, prompt, label, detail, key, optional)` 描述可信通用值空间，`select_cards` 用当前只读 grant 渲染牌面；`Exactly/Between/AtLeast/AtMost` 约束数量，`.where` 按元素过滤后才生成既有 `Choice`/不透明句柄。`BoundPlayer.select(spec)` 在已进入的 Invocation 内选择并归因，`@active(parameters=spec)` 在提交前调用同一解析入口，仍需只读懒来源与纯谓词；接受后的 tuple 交给已提交 handler，取消沿用 declined 不扣次。普通值/己方牌元素过滤之后，`SelectionSpec.where_group(predicate)` 与 `SameBy(key)` 可约束完整已选元组，由现有 `Filtered` 解码器对合法组合放行、对非法组合记拒绝；尚无关系剪枝或结构化公开解释。它仍不支持依赖选择或完整 Player/Card 集合，更未实现 Cost/Conversion v2/RuleQuery。`tests/test_newer_generals.py` 另以真实一将成名2012 荀攸原版「智愚」的非官方子集探针验证新武将可使用 `Skill`、typed trigger、显式提交和来源自己的嵌套选择；详见 ADR-0004 §16 与[较新武将夹具清单](proposals/newer-general-fixtures.md)。

`ExtensionPackage.from_generals(...)` 从武将类派生武将表与技能表，内容包不必维护平行登记表。夹具的 `sgs.rules.fixture.package` 只指向 `generals/` 并调用通用装载器，不含具体武将名称或行为；引擎、规则簿和模拟运行器都不知道这些类。当前六个真实武将类是非官方双人夹具的消费者，不能算正式规则包。

`ExtensionLoader`（实现在 `sgs.rules.sdk.loader`，`sgs.extensions` 保留兼容导出）只导入可信 Python 源码；每个源码摘要对应独立模块名，避免同名扩展不同版本在 `sys.modules` 中互相污染，并对相同摘要复用已装载模块以保持定义比较与重复安装幂等。源码摘要覆盖文件相对路径和内容，因此相同源码跨 CPython/PyPy 得到相同锁。

`ContentRegistry` 验证包名／版本、摘要、内部技能引用及精确依赖，`resolve()` 冻结不可变 `ContentBundle`。`RuleBook(bundle)` 是该快照的执行视图，不再接受对局中的热注册。状态初始化从 `RuleBook.bundle.general(name)` 读取武将定义。轨迹记录完整锁 `name==version#sha256`，重放先校验它。

这解决了内容硬编码、同名冲突、版本漂移和装载顺序不确定的问题；并没有把它们包装成安全沙箱。

## 领域操作与类型化伤害首段

[ADR-0003](adr/0003-domain-operations-and-typed-settlement.md) 决定把三国杀领域语义从具体技能和引擎内部抽出来。`RuleContext` 只包装当前 `GameRuntime`，不产生第二份状态：`discard_hand_cards` 构造并复核选择后原子弃牌；`draw_with_recycle`、`judge`、`damage` 通过领域函数执行。`RuleContext`、`SkillContext` 是低层领域/引擎工具；武将作者不再接收这些上下文。只读 `ReadOnlySkillContext` 仅绑定现有 grant 的读查询，供 `view_as` 与 `@active(when=...)` 包装成 `BoundPlayer`，不是 `RuleContext`，也不能行动或决策。

伤害领域过程区分不可变 `DamageProposal`、before 窗口唯一写入口 `DamageEditor`（只能改数值/防止，进入核心结算即关闭）、返回调用者的 `DamageOutcome`、after 窗口不可变 `Damage` 与已落盘的 `EventRecord`。`DamageOutcome` 分开 `hp_after_application` 与 `hp_after_resolution`，后续回复不会冒充原伤害的直接结果。窗口结束或异常退出后持有编辑器再写会失败。当前模型仍以夹具事件载荷为内部传输，只实现首段所需权限；完整窗口合同取决于 S0.5 正式规则，不能把现有类型当成官方时序已经冻结。

[ADR-0004](adr/0004-skill-context-invocation-and-authoring-direction.md) 增加 `SkillContext`：编译后的触发与主动执行方法从绑定的上下文读取拥有者/技能/实例/发动 ID，不再手填 `source_skill`；领域操作自动归因，主动技使用通过 `record_use` 发布。保留上下文在发动结束后只能查看元数据，不能继续决策或变更。返回 `RuleViolation` 子类 `InvocationClosedError`。

运行时将技能生命周期记录为 `InvocationRecord`：触发有 `opportunity`，处理器进入为 `started`，返回为 `completed`，异常为 `failed`。所有 `@active` 都在处理器进入前写 `committed`；声明 `parameters` 时预提交选择先于提交，接受后扣 `OncePerTurn` 并过滤后续 offer；可选参数显式选空写 `declined`，不进入处理器也不计次。无参数主动技在被选中的行动即声明发动，直接进入 `committed`→`started`。进入后的触发 handler 以 `await self.invoke(prompt, accept_label=..., decline_label=..., key=...)` 显式询问发动：决定先被普通是非选择记录，同 id 随后按答案写 `committed` 或 `declined`，handler 正常返回仍写 `completed`、异常写 `failed`。已确定发动的 handler 可用同步 `self.commit_skill()` 直接写 `committed`；`SkillContext.decline_skill()` 保留给组合原语。进入路径的决定是最终的：重复提交/拒绝或在已提交主动技上再决定抛 `RuleViolation` 且不追加记录；invoke 在第二次询问前先检查可决定性，不产生额外决策。grant 在 handler 内被撤销、Invocation 已结束或绑定身份不符也拒绝。`@trigger(..., limit=OncePerTurn())` 把声明计数编译进 `TriggerSpec.counter`：`RuleBook.collect` 对该 grant 已消耗计数的触发在机会/资格前跳过；`record_invocation_decision` 在显式提交时先用该 Invocation 归因写计数状态，再写 `committed`，`invoke` 的预检也检查计数。拒绝、普通 `confirm`、只观察返回均不扣；提交后失败保留提交与计数，不证明收益。该计数与同名主动 `OncePerTurn` 共用 `used_this_turn`。引擎在扣次时把计数键关联到 `usage_scopes` 的 `("turn", 当前 turn_number)`；`set_phase_context` 检测到新的 turn id 就清除所有玩家上一回合的框架计数，并作为归因空的计数状态写入轨迹。这样在他人回合消耗的触发不会漏重置；夹具 `reset_turn_state` 仍通过 `set_counter(...,0)` 显式清零并解除旧标记，其余自定义计数器不被误清。普通 `confirm` 与未显式决定的触发 handler 只有 `started`/`completed`，不伪造提交。类型化 `EventPattern` 在收集窗口参与者时先判资格，只有资格通过且未耗尽声明的实际技能实例才写 `opportunity`、进入 `started`；谓词抛错让派发走 `failed` 并保留异常。父子发动 ID 保留嵌套关系，状态变更、决策、随机与事件记录可携带当前 `invocation_id`；提交前参数决策只有 `source_skill`，没有发动 ID，实际弃牌等效果归入已提交的 ID。失败的事件仍以 `EventRecord.status="failed"` 保留并重新抛出原异常。**`committed` 只证明运行时记录了显式决定，不证明效果或收益；触发 handler 与普通 `confirm` 不自动提交；目前只有 `OncePerTurn` 一种共用回合计数且重置归夹具，通用次数类型、正式条件及收益标签仍未实现。** 完整草案见 [设计记录](proposals/authoring-dsl-draft.md)，其中领域 Selector、EventPattern、RuleQuery 等尚未实现。

## 共享领域内核：逻辑牌提交

`sgs.rules.domain.cardplay` 是正式规则包可复用的生产领域操作，不依赖 `standard_military` 原型或任何具体牌名。`CardOperation` 区分“使用”和“打出”；不可变 `CommitCard` 经 `RuleContext.commit_card` 或活动 Invocation 内的 `BoundPlayer.commit_card` 提供，后者自动绑定本技能的授予归因。实体提交只接受角色手牌中牌名相符的一张牌；转换提交必须由实际持有的技能实例及当前 provider 精确提案授权，材料可同时来自自己的手牌与装备区。`RuleBook.virtual_cards` 的通用所有权校验相应接纳这两个己方区域，但具体可转换牌、阶段和操作仍由 provider 决定。

合法性在构造/可用性及执行前重验，失败不移动牌；成功由引擎一次批量移牌将全部材料按序追加到公共 `processing`，返回带真实 `CardMove` 与事件 ID 的 `CommittedCard`，并依次留下 `cards_moved` 与 `card_committed`。提交在引擎侧分为只改状态的 `apply_card_move` 与派发 `cards_moved` 的 `dispatch_card_move`；`CommitCard.on_commit`（经 `RuleContext.commit_card` 传入）在移牌后、任何触发窗口派发前同步执行规则记账，失败提交不调用钩子。`ActionView("commit_card", ...)` 省略可能隐藏的材料 ID，内部轨迹保留完整审计载荷。提交不等于结算：目标、响应、取消、伤害、牌面效果、弃牌去向、次数/费用以及正式阶段时序都不在此操作内。它提供后续正式规则包的统一入口，本身不改变 S0 冻结状态或覆盖门禁。

## 领域牌使用与效果身份

`sgs.rules.domain.carduse` 为正式牌结算提供独立于提交事件的身份：不可变 `CardUse(id, logical, user, targets)` 表示一次使用/打出，`CardEffect(id, use, target, order, target_effect)` 表示其中一个待结算效果——普通效果按目标玩家与序号标识，抵消效果（如无懈可击）以 `target_effect` 指向被反对的待结算效果而无玩家目标。`RuleContext.card_uses` 返回按运行时懒挂载的 `CardUseLedger`，确定性分配递增 ID、记录值并维护 pending 集合；关闭后的效果不能再被无懈可击指向。它只做领域簿记，不复制牌区/体力、不移动牌、不写事件；领域伤害、濒死结算与回复也在彼此嵌套的 `damage`／`dying`／`recovery` 帧中执行，与牌使用/效果帧共同形成如致命【杀】的 `card_use → card_effect → damage → dying → card_use → card_effect → recovery` 因果链（领域判定也在 `judgment` 帧内运行）（救援【桃】／【酒】自身作为完整 `USE` 拥有 `CardUse`/`CardEffect` 身份与帧）；【闪】响应、【决斗】及区域锦囊打出的物理 `PLAY` 也在所属效果帧内打开自己的 `card_use` 帧与无目标 `CardUse` 身份。`CardUse`/`CardEffect` 可从 `sgs.rules.domain` 导入。`sgs.rules.domain.resolution` 另提供按运行时挂载的 `ResolutionLedger`（`RuleContext.resolutions`）：确定性分配 `Resolution(id, kind, parent)` 帧并严格按栈开关，`frame(kind)` 在正常或异常退出时回弹，`ancestors`／`lineage` 沿父链回溯，已完成帧仍可查询。`CardUse` 与 `CardEffect` 末尾可选 `resolution` 指向所属帧；生产基本牌与锦囊的使用及每个目标效果在 `card_use`／`card_effect` 帧内结算，链式无懈在嵌套 `card_use`／`card_effect` 帧中形成完整因果链，异常只退帧而不回滚已提交牌。生产锦囊切片的无中生有、决斗、无懈可击、南蛮入侵、桃园结义与基本牌切片的【酒】【杀】【桃】现已各自打开使用与效果身份（`BasicUseOutcome.use/effects`、`TrickUseOutcome.use/effects` 等暴露身份，效果在各自流程结束时关闭），`NullificationUse.effect.target_effect` 暴露被抵消的效果链；响应候选已统一为 `sgs.rules.domain.cardrequest`：`CardRequest(player, names, operation, prompt, options_prompt, label_prefix, reason, commit_reason)` 与 `request_card(ctx, request)`／`RuleContext.request_card` 先查找请求玩家手牌中牌名匹配的实体牌，再按声明的 `USE`／`PLAY` 操作从规则来源 `virtual_cards`（`play`／`respond`）收集匹配牌名的转化提案（实体在前、转化在后，标签为 `{前缀}{材料描述}+…（视为{牌名}）`），fail-closed 校验材料属于请求玩家手牌/装备区与授予归因；无候选不询问、拒绝返回 `None`、选中后重验并经 `CommitCard` 以声明的 `USE`／`PLAY`、提交原因及精确 `source_skill`／`source_instance` 与全部材料提交（提交点再次重验授予与 provider 当前提案）。生产基本牌【闪】、濒死【桃】／【酒】、无懈可击、决斗、南蛮入侵与万箭齐发响应均已改用它。`sgs.rules.domain.rulequery` 提供只读 `RuleQuery`（经 `RuleContext.queries` 获取）：`living_order` 统一按座次返回存活角色（可从指定存活角色环绕）、`distance` 返回存活座次环形基础距离、`attack_range` 返回本切片基础攻击范围 1、`in_attack_range` 判断范围；基本牌【杀】距离检查与【南蛮入侵】【万箭齐发】【桃园结义】目标顺序已改用它，`basic.seat_distance` 保留为转换 `BasicRuleViolation` 的兼容包装。需要先判定的尝试型响应（如八卦阵）、无实体材料的纯虚拟牌、完整 Prepare/Commit/Resolve 阶段对象与回滚、伤害/濒死等非牌效果帧、装备/技能修正与使用次数/目标合法性的扩展 `RuleQuery` 及作用域化规则状态仍待后续增量。

## 规则层基本牌生产切片（未准入）

`sgs.rules.standard_military.basic` 是直接运行在目标牌面、空规则簿运行时上的规则层生产代码，不是模拟层 `BasicUsePrototype` 的入口。`BasicCardRules` 只通过 `GameRuntime` 与 `RuleContext` 操作状态：实体三杀面按存活座次基础距离 1 选择一名其他角色，提交后由目标的实体【闪】`PLAY` 抵消或走领域非致命类型化伤害；【酒】法①每回合一次为下一张已提交的【杀】+1 基础伤害（被闪也消耗、跨回合失效）；【桃】仅为出牌阶段受伤本人回复 1。成功使用都经 `CommitCard` 进入公共处理区并留下提交事实，再在对应结算后移入弃牌堆；次数记入按玩家/回合/规则键隔离的引擎标记。

该切片对未实现语义封闭：有技能授予、任何装备/判定/移除区牌、未清空的处理区或超出切片范围的牌均拒绝。致死伤害经注入的真实 `RuleContext(dying=...)` 进入 `sgs.rules.standard_military.dying.resolve_basic_dying`：按当前回合角色起存活座位序询问实体【桃】（濒死者本人还可用【酒】法②），响应牌经 `CommitCard` 提交、领域回复1后结算弃牌；仍非正则从实际用牌者重开窗口，耗尽后走共享低层死亡清理。这里没有导入模拟原型或夹具档案，也不含身份奖惩/胜负。它证明了规则层可以直接使用共享内核和真实物理牌面执行受测试的行为链；仍未建模完整牌生命周期、其他牌面、通用结算窗口或正式身份模式，不构成任何正式义务覆盖，S0 仍未冻结。

## 规则层锦囊生产切片（未准入）

`sgs.rules.standard_military.tricks` 与 `basic` 共用 `sgs.rules.standard_military.play.ClosedPlayRules` 的封闭桌面守卫、出牌阶段实体牌检查和按命名空间写原因的弃牌收尾；`BasicCardRules` 与 `TrickCardRules` 仍各自保留具体拒绝类型 `BasicRuleViolation`／`TrickRuleViolation`，既有基本牌条件与错误信息不变。`TrickCardRules.use_insight` 只允许存活使用者在本人的已进入出牌阶段、牌堆已有至少两张牌时从手牌使用实体【无中生有】：经共享 `CommitCard` 进入处理区后，从当前回合角色起按存活座位升序询问每名存活角色（含本人）是否使用自己手牌中的实体【无懈可击】；持有者得到 `Optional(Options(...))` 不透明候选，无牌者不被询问，拒绝不移动牌。实际承诺的无懈再次 `CommitCard` 并打开一个无玩家目标的 `CardUse` 与以 `target_effect` 指向当前待结算效果的抵消 `CardEffect`，递归开启新窗口、最内层先结算；内层是否有效抵消决定本层 `NullificationUse.effective`，只有最外层有效无懈取消【无中生有】。被取消时不摸牌，否则经领域摸牌真实取顶两张；每张已提交牌在自身流程结束时从处理区进入弃牌堆（最内层先），`TrickUseOutcome` 记录 `DRAWN`/`NULLIFIED`、实际摸牌与按承诺顺序的 `NullificationUse`。伪造策略答案由引擎记拒绝并抛错，已提交牌不回滚并留在处理区使切片封闭。`TrickCardRules.use_duel` 在同一切片中执行实体【决斗】：目标是另一名存活且体力为正的角色（无基础距离限制），提交后复用同一嵌套无懈窗口；未取消时目标先答、双方交替把各自手牌中的实体【杀】/【火杀】/【雷杀】作为 `CardOperation.PLAY` 提交入处理区并立即弃置（无候选不询问、拒绝保留手牌），首个未打出者受另一方 1 点普通伤害，致命时走注入的生产濒死档案，伤害返回后无论生死都弃置【决斗】；打出的【杀】不写每回合次数、不消耗【酒】蓄伤，决斗伤害也不被【酒】加成。`TrickCardRules` 用共享私有助手 `_resolve_area_response_trick` 执行多目标响应锦囊：`use_savage`（【南蛮入侵】）与 `use_archery`（【万箭齐发】）都以从使用者下一名存活角色起环绕排列的所有其他存活角色为目标（跳过死者、无其他存活目标则提交前拒绝），每名目标按顺序在 `Resolution` 帧内打开自己的待结算 `CardEffect` 与嵌套无懈窗口，有效无懈只取消该目标；未取消目标经 `CardRequest` 以 `PLAY` 打出各自响应实体牌（【南蛮入侵】为【杀】/【火杀】/【雷杀】，【万箭齐发】为【闪】）并立即弃置（不占次数、不受【酒】影响）或受使用者 1 点普通伤害，致命时经生产濒死后其余目标仍继续，全部完成后才弃置锦囊；`SavageUseOutcome`／`ArcheryUseOutcome` 记录逐目标结果、效果身份与全部无懈。`TrickCardRules.use_peach_garden` 执行实体【桃园结义】：目标为从使用者本人起按存活座次环绕排列的所有存活角色（含使用者、跳过死者，全员满血仍合法），每名目标按顺序打开自己的待结算效果与无懈窗口，有效无懈只取消该目标；未取消的受伤目标经领域回复 1 点体力，满血目标不产生回复，全部完成后弃置锦囊；`PeachGardenUseOutcome` 记录逐目标结果与无懈。`TrickCardRules.use_dismantle`／`use_snatch` 执行只选手牌区的【过河拆桥】／【顺手牵羊】：目标为另一名存活且体力为正并持有手牌的玩家（后者经 `RuleQuery` 要求基础距离 1），经共享提交与待结算效果过嵌套无懈窗口后，以标签相同的“目标的一张暗置手牌”不透明选项由使用者选择真实手牌，分别弃置或收入使用者手牌；无效无懈交换耗尽目标手牌时不选牌并以 `NO_CARD` 结算；`HandTrickUseOutcome` 记录结果与实际选中的 `chosen`。`TrickCardRules.use_harvest` 执行【五谷丰登】：目标为从使用者本人起按存活座次环绕的所有存活角色，提交前要求牌堆已有至少等同目标数的牌，提交后把牌堆顶 X 张牌亮入公共处理区；逐目标打开待结算效果与嵌套无懈窗口，有效无懈只取消该目标的获得，未取消目标以公开牌面标签的必选选项从剩余亮出牌中取一张收入手牌，全部结束后剩余亮出牌先弃置、锦囊最后弃置，`HarvestUseOutcome` 记录 `revealed` 与逐目标 `chosen`。`sgs.rules.domain.reveal.reveal_hand_card`（经 `RuleContext.reveal_hand_card`）是不移动牌的公开亮牌领域操作，校验目标手牌后派发 `card_revealed` 公共事件并携带实体牌与原因；`TrickCardRules.use_fire_attack` 执行【火攻】：目标为任一存活且体力为正并持有手牌的角色（可为使用者本人），经嵌套无懈窗口后由目标以公开标签选择并展示一张手牌，使用者可选择弃置一张同花色手牌以造成 1 点火焰伤害（致命进入生产濒死），拒绝或无同花色牌则不伤害；无懈交换使目标手牌耗尽时不展示并返回 `NO_CARD`；`FireAttackUseOutcome` 记录 `revealed`／`discarded`／`damage` 与无懈。封闭守卫允许装备区至多一张真实【八卦阵】；`BasicCardRules.use_slash` 与 `TrickCardRules.use_archery` 共用 `ClosedPlayRules._request_evade`，在目标需要【闪】时先询问是否发动【八卦阵】，接受则经领域 `judge`（嵌套 `judgment` 帧）揭示并弃置顶牌：红判产生不耗手牌的虚拟【闪】并记录 `BaguaJudgment(produced_evade=True)`，黑判保留记录并继续实体【闪】请求或受伤；牌堆为空时不判定也不回收弃牌堆。`sgs.rules.standard_military.equipment.EquipmentCardRules.use_equip` 另在空装备区前提下把手中实体【八卦阵】经共享提交与 `CardUse`/帧移入装备区（`EquipUseOutcome`，不接受替换）。其他锦囊、技能无懈、不同版本的【无懈可击】、延时/判定与短牌堆回收仍拒绝；不导入模拟原型或夹具规则簿，不改变 S0 或覆盖门禁。

## 目标牌堆基本牌结算原型（非正式）

`src/sgs/simulation/standard_military_basic_use.py` 是首个在真实目标牌堆而非夹具上运行的用牌结算原型，因此位于模拟装配层、可组合策略与轨迹，不反向进入规则层。它以空 `RuleBook` 构造 `BasicUsePrototype`，用普通引擎状态、批量移牌、策略观察/选择、领域伤害与回复执行有限语义：普通杀/火杀/雷杀提交后先由目标候选防具判定是否无效：未被无效者才询问目标是否实际打出实体【闪】，取消或结算对应普通/火/雷性质的基础伤害（基础1，酒可+1；受支持的候选【古锭刀】对实际结算时无手牌目标另+1；目标候选【藤甲】另令来向火焰伤害+1，可与前项叠加而雷电不增伤；候选【仁王盾】无效黑色实体【杀】、候选【藤甲】无效普通【杀】，均为已提交但不问【闪】/不请求伤害，返回 `invalidated`，仍不含技能、其他防具效果、连环传导或其他武器效果），致命时经显式注入的 `resolve_basic_dying` 原型档案求桃或确认死亡（按选定历史稿 `sn=118` 的候选对齐当前回合起、承诺者重开连续窗口，回应牌只处理实体桃与濒死本人实体酒）；领域 `DamageOutcome.dying` 与 `DyingOutcome/DyingRescue` 类型化记录进入濒死、已承诺的救援牌及最终生死/体力，`RuleContext` 可注入并校验档案而不把夹具顺序写死。响应顺序与牌法已有部分主稿出处，仍缺技能回应，无身份桌的死亡后果仍简化，未冻结；原型另实现 `use_wine` 两法窄行为：出牌阶段每回合一张实体酒令同回合下一张提交的杀伤害基数+1并即被消费，濒死本人可酒自救但其他角色不可用酒救他人。【桃】普通出牌阶段回复不同于该档案。【无中生有】先把物理锦囊移入处理区，再询问存活角色是否用实际手牌的无懈可击；每次承诺都成为以刚用牌为目标的新嵌套无懈，当前回合角色起逆时针（原型升序座位）重新询问，内层先结算，奇偶交替决定原锦囊被取消或真实摸顶两张。`NullificationUse` 按承诺顺序记录目标牌与最终生效，`BasicUseResult.nullifications` 与 `nullified`/`drawn` 呈现结果；这是单目标候选，`sn=112/117/122` 蒸馏依据和不采用线上特殊询问的取舍见原型说明，未冻结。原型另以 `use_duel` 在无基础距离限制的另一名存活目标上复用该无懈候选：未取消则目标先、双方交替经不透明选择实际打出普通/火/雷实体杀至弃牌，无杀或拒绝者保留手牌并受另一方1点普通伤害（【古锭刀】只作用于其拥有者执行【杀】造成的伤害，不增加【决斗】伤害）；`DuelSlash` 按顺序列出实际打出的杀。打出不是使用：不耗本阶段杀次数/酒，决斗不被酒加成，伤害可落在原使用者而非原目标，致命时仍走注入原型濒死并最终弃决斗。原型以 `use_dismantle`/`use_snatch` 将同一单目标无懈候选用于仅手牌区的暗置选牌：过河拆桥无距离限制，顺手牵羊限候选坐骑修正后距离等于1，均要求另一存活且当前有手牌者。使用者经同公开标签的不透明 handles 选择实际目标手牌，目标观察只露数量；所选实体被弃置或追加至使用者手牌，目标在无懈交换中耗掉最后手牌时返回 `no_card` 不伪造选择。原型公开 `BasicUseResult`（含 `target_hand_card`）、`DuelSlash`、`NullificationUse` 与 `UseRejected`，使用独立 `standard_military.basic-use.prototype.v7` 版本；原型类自身用内存记录器，另有下述脚本运行/重放适配生成可验证 Trace。它们不是正式事件/Outcome schema，未接正式模式或准入台账。

原型可选八人身份桌以 `roles` 接入 `sgs.rules.identity` 的候选纯契约（来源是公开摘要整理，尚未冻结）：构造校验精确角色多重集、座位1..8、主公首座与四张真实发牌，主公上限/初始体力+1。`PlayerView.own_role` 仅观察者自己可见，`revealed_role` 由纯公开投影给出主公与亡者；`BasicUsePrototype.observe` 与策略使用同一裁剪入口。`resolve_basic_dying` 的可选受信任 `on_death` 只在共享 `die` 清理后调用，原型借此由纯义务驱动 `runtime.draw_cards`/`move_cards`：来源杀反贼真实摸顶三张，主公杀忠臣按契约强行弃置手牌和装备区一批牌（整桌仅允许原型支持的候选坐骑、两种自包含候选武器与三种候选防具，惩罚路径已以真实非空装备区验证，通用清理会收回任何已装备的支持牌）；`IdentityDeathSettlement` 记录义务与实际移动。共享 `die` 在确认死亡时把死者手牌与装备区牌作为一批弃置，判定区/标记/正式死亡窗口仍不在范围内。随后按当前存活计算并存入 `victory`，已确认的当前用牌完成自身记账后返回，此后所有新原型动作与 `enter_play` 拒绝；奖励短牌堆则真实死亡已发生、抛错并封闭原型桌，不回滚/不伪造胜负。该层不随机分牌、不选将、不自动主公先动，不含技能或正式死亡时点/多死裁定，不改变夹具或无身份桌。其余牌、通用技能、其余九种武器的触发/主动效果、白银狮子及八卦阵其他窗口等剩余防具效果、宝物实际效果、装备替换、属性连环传导、其他锦囊的无懈与多目标、酒/技能救援、正式身份模式与完整回合均明确拒绝或未实现；七种坐骑的候选被动几何、【诸葛连弩】不限【杀】次数和【古锭刀】的无手牌伤害候选行为、【仁王盾】/【藤甲】的锁定目标无效与藤甲来向火焰增量，以及【八卦阵】在目标需实体【闪】时的单次可选领域判定与红判虚拟【闪】是当前已接入的全部装备子集。范围、证据依据和未冻结假设见[基本牌用牌结算原型](proposals/basic-use-settlement-prototype.md)及 [ADR-0004](adr/0004-skill-context-invocation-and-authoring-direction.md) §18–31；正式覆盖仍为零。

候选装备位于规则层 `sgs.rules.standard_military.geometry`，只解释规范化目标装备/坐骑/武器表中明确未冻结的静态数值和两个可由当前窄原型完整解释的武器效果：`equipped_mounts` 从装备区识别七种真实坐骑并拒绝未知或重复槽；`candidate_distance` 以存活座次环最短距离为基数，只把来源拥有的进攻坐骑（-1）与目标拥有的防御坐骑（+1）计入有向结果，最低为一，并返回基础值、方向贡献、原始值与是否触底；`candidate_attack_range` 返回所有真实武器的打印范围供纯查询，无武器为1、重复武器拒绝。`candidate_weapon_names`/`equipped_weapon` 则只承认已实现完整候选效果的【诸葛连弩】（范围1、拥有者【杀】不限每阶段次数）与【古锭刀】（范围2、拥有者以【杀】对实际结算时无手牌目标造成伤害另+1）；其余装备即使范围可查询也抛出错误，不能被当成无效果装备。`BasicUsePrototype.use_equip` 把手中的真实支持装备移入空对应槽，无锦囊式无懈或次数标记，不实现替换；其他武器/防具/宝物留在装备区或尝试装备时失败关闭。`use_slash` 实际以候选有向距离对照范围1或武器打印范围，并应用上述两种候选效果；【古锭刀】只改【杀】伤害，不增【决斗】，与【酒】可叠加为3；【顺手牵羊】仍只查候选距离等于1。各原型动作因整桌允许挂载而重新校验装备合法性。领域共享 `die` 也把死者手牌与装备区牌一并批量弃置。相邻规则模块 `sgs.rules.standard_military.armor` 从 `armor-effects.target.json` 只读校验并精确解释三张真实防具：`EquippedArmor(name, invalidates_black_slash, invalidates_normal_slash, fire_damage_bonus, optional_judgment_evade)` 中【仁王盾】为 `(True, False, 0, False)`（黑色实体【杀】目标无效）、【藤甲】为 `(False, True, 1, False)`（普通实体【杀】无效、来向火焰+1），可选触发【八卦阵】为 `(False, False, 0, True)`；其余真实条目仍不执行。`equipped_armor` 接受这三件且拒绝同栏多张、未知牌名及剩余不支持的【白银狮子】，`armor_invalidates_slash` 对真实实体【杀】检查颜色/牌面，`armor_judgment_evades` 是只对【八卦阵】且真实红桃/方块判定牌为真的纯谓词。`use_slash` 在实体【杀】合法提交并移入处理区后、任何确认或【闪】询问前处理目标防具：锁定甲无效时弃置【杀】、返回 `invalidated`、不问确认/实体【闪】也不请求伤害，`bagua_judgment=None`，但已消耗次数与酒；有效时仅对目标实际受到的火焰伤害加1，不增强穿戴者出向或【决斗】。未被无效的【杀】若目标装备【八卦阵】且牌堆或弃牌堆有可供应判定牌，先经普通 `RuleContext.confirm` 询问发动/不发动；拒绝不翻牌，接受则 `await RuleContext.judge` 让共享领域操作把真实顶牌经处理区揭示、派发公共 `judgment` 事件并弃置（牌堆空时沿用共享夹具回收，不是正式洗牌合同）。红桃/方块返回 `evaded`、`response_card=None`、`damage=None` 与记录真实牌面及 `produced_evade=True` 的 `BaguaJudgment`，不使用也不移走实体手牌【闪】，实体杀随后弃置；黑桃/梅花只报告 `produced_evade=False`，仍进入既有实体【闪】询问（可真实响应或留手受伤）并应用既有伤害加值。每条未失效【杀】至多一次确认/判定，同步路径在判定中无重入甲触发入口；普通确认不记 `InvocationRecord` 或技能次数，两堆皆空不提供确认，【决斗】所需【杀】不触发，其他需闪窗口、分组概率合同、虚拟牌实体与正式触发时序未实现。`use_equip` 允许把三件真实防具移入空甲槽，白银狮子仍失败关闭。原型版本为 `v9`，Trace schema 仍 v5 且通用封套未变；原型专属 outcome 的 `BasicUseResult` 新增可空 `bagua_judgment` 字段并由真实重放核对，夹具未改。九种其他武器的触发/主动效果、白银狮子与八卦阵其他窗口等剩余防具效果、宝物、替换及正式装备/触发时序仍未实现。

原型的可复现运行在模拟组合层 `sgs.simulation.standard_military_basic_run`：`PrototypeConfig` 固定种子、人数、发牌数、可选真实牌序与身份阵容以及显式 `PrototypeAction` 脚本；`run_prototype_game` 用正常 `PolicyDecisionOracle` 回答实际响应，把引擎原有记录写入 Trace schema v5，并在 `outcome` 保存类型化动作结果（伤害/濒死、摸牌、无懈链等）、`victory` 与 `identity_deaths` 的规范 JSON 形式。`BasicUsePrototype` 允许可信组合代码注入 `DecisionOracle`/`ChanceOracle` 替代公开策略，规则路径不变。`replay_prototype` 校验 schema、规则版本与场景，重新构造初始状态，只从 `Playback`/`PlaybackChanceOracle` 取答案，校验决策请求与全部记录，并在请求不匹配、被拒绝/后续命令失效、记录或快照/结果偏离时抛 `ReplayMismatch`。这是脚本驱动原型的从开局重放，不是正式八人完整对局运行器或中途检查点。实现期间补上公共轨迹补丁的别名漏洞：`apply_operations` 的 `SetValue`/`InsertValue` 现在拷贝操作载荷，重建快照后续的原地修改不会回写日志记录；新增直接回归并验证真实原型状态差分可无损重建终态。

## Action 与显式选择首段

`sgs.rules.authoring` 是新的绑定作者入口（只导出真实可用项，不再导出 `RuleContext`/`SkillContext`/`ViewContext`、`ActiveOffer` 或旧主动双装饰器）；低层类型仍在 `sgs.rules.domain`。`DealDamage`、`DiscardHandCards` 等是冻结且按完整行动参数比较的 dataclass Action：构造与显式 `available(ctx)` 只检查、不写状态；`describe()` 返回不含闭包、隐藏牌 ID 或引擎结构的 `ActionView`；执行必须重新校验。`bind(ctx)` 返回独立且不可重绑的 `BoundAction(action, context)`；`RuleContext`/`SkillContext` 工厂返回该类绑定句柄，作用域关闭后它的可用性、执行和由上下文派生的归因均不可绕过。纯 Action 可以独立绑定不同对局，每次执行都是新结算；不替代 one-shot Effect。

低层 `RuleContext/SkillContext` 的 `damage`、`discard_hand_cards`、`draw_with_recycle`、`judge` 与 `recover_health` 返回惰性 Action，仍支持原 `await` 写法；`RecoverHealth` / `BoundPlayer.recover` 由领域 `recover_health` 执行，只对存活且未满体力的目标可用，回复量取请求量与此前缺失体力之较小者，返回请求量、前后体力与实际回复量，写入 `healed` 公开事件并自动归因。夹具正常【桃】路径已复用；满体力直接走旧夹具辅助入口的退化 no-op 仍保留，不是正式卡牌时序。其他夹具摸牌路径仍可直接使用引擎或夹具兼容入口。`DealDamage` 的公开描述明确省略物理牌 ID（可能关联隐藏手牌）。`option(label, action)` 与 `choose_one` 先检查每个 Action 的纯可用性，排除不可用项再询问策略，私有不透明句柄仍解析为 Action；选中后重新检查可用性再执行。可用不代表成功：例如合法伤害仍可被 before 窗口防止。策略/轨迹看到 `OptionView.action`；其他上下文的绑定选项不会被接受。`PlayerRef` 是稳定角色引用，`BoundPlayer` 把该引用与活跃 Invocation 权限或只读 grant 权限组合为作者代理；新签名的运行时 `self` 是该代理，可读取 `id/name/hp/max_hp/alive/skill/hand/equipment/card/counter`，前者的行动包括 `damage/recover/draw/discard_hand/discard_selected/judge/confirm/choose_one/record_use/commit_skill/invoke`，归因来自当前执行上下文。只读绑定用于同步 `@view_as(self, use)`：返回带 `name/materials/use` 的 `VirtualCard`，运行时统一附加来源技能与 grant 实例；以及用于 `@active` 的 `when` 谓词、次数与最少可选牌在框架侧再检查。只读 `BoundPlayer` 的读取遵循 grant 生命周期，任何行动或决策由 `_action_context` 拒绝。它现在也用于类型化触发谓词 `DAMAGE_BEFORE.where(...)` / `DAMAGE_AFTER.where(...)`：`DAMAGE_AFTER` 给不可变 `Damage`，`DAMAGE_BEFORE` 给初始不可变 `DamageProposal` 快照而非可写 `DamageEditor`；`.where` 返回新值并按 AND 组合，同一窗口按打开时资格收集，谓词异常不伪装成不匹配。当前仅伤害两个窗口有目录模式，裸 timing 仍保持不筛选语义。触发器与主动 handler 的绑定在 Invocation 关闭后读和行动均不可用。

制衡使用单一 `@active(..., offer=..., when=出牌阶段, parameters=SelectOwnCards(zones=手牌|装备区, minimum=1, key="discard"), limit=OncePerTurn())`；运行时在提交前询问一次并校验实体牌，接受后独立记录 `committed`、扣次数，再进入 `(self: BoundPlayer, selected: SelectedCards)`，`discard_selected` 只原子弃置已选牌、不重新询问，随后摸等量牌并记录使用。黄盖以无参数 `@active(..., offer=..., when=出牌阶段)` 迁移同一入口：进入前检查存活拥有者、grant、次数与 `when`，被选中即写 `committed` 后进入 `(self: BoundPlayer)`；仍保留失去体力、若存活则摸两张的夹具语义，不宣称正式规则时序。任意 coroutine factory、通用 Selector/完整 `EventPattern` 目录、依赖选择与声明式触发次数尚未实现；已有显式触发 `invoke`/`commit_skill` 见上文生命周期。

## 仍需补全的架构工作

1. 规则 SDK 与领域层：低层 `RuleContext`/`SkillContext`、只读 `ReadOnlySkillContext`、发动作用域及行动已落地；六名武将已全部迁移到绑定 self 的 `@trigger/@view_as/@modifier/@active`，旧签名、旧双主动接口与 `ViewContext` 已移除，也不再导入引擎运行时或 fixture。仍需正式规则语义、更细窗口权限、泛型事件、完整弃牌/用牌/拼点/发动提交与次数生命周期、动态技能组合、查询专用类型及更多行动语义；当前领域实现不等于完整官方 SDK。`Skill` 元数据与统一 `SkillDef.capabilities` 已实现，但只是可组合 DSL 的结构首段。共享领域 `CommitCard` 已落地物理/转换逻辑牌的统一提交与归因事实，却不包含正式用牌请求、目标/费用校验、结算栈或最终弃置；这些仍是正式规则包必须补齐的工作。
2. 作者体验：`Skill` 与统一 `SelectionSpec` 的通用值/己方牌元素过滤、数量、可选取消、handler 和提交前参数入口已落地首段；[可语义组合 DSL 提案](proposals/semantic-composability-dsl.md)中的其他部分仍是目标：公开关系解释与剪枝、依赖选择、只读领域集合、Cost/UsageAccount/History、Conversion/UseRequest、类型化 RuleQuery/Constraint/Permission/Exemption 与 Outcome/Editor。须先窄接口并结合正式规则验证，不能把 `RuleContext` 堆成第二运行时。较新真实武将按[扩展性夹具清单](proposals/newer-general-fixtures.md)逐项实施，已有原版荀攸「智愚」探针，不代表界一将成名或正式覆盖已落地。
3. 卡牌定义与牌堆构建器：当前扩展包的 `cards` 只是已实现牌名声明；牌面文本、效果绑定、目标参数、完整牌堆 manifest 还没建模。
4. 实验门禁：`sgs.experiment.admission` 已有静态义务清单、摘要绑定、缺口报告和 `require()` 拒绝入口，真实候选清单为 0/130 覆盖，候选义务虽已覆盖各类别，但规则集尚未冻结且没有正式实现证据；仍需冻结 S0 清单、绑定实际测试运行与实现摘要，并由正式运行入口强制调用后才算完成。详见 [覆盖门禁](coverage-gate.md)。
5. 检查点与 Worker：当前只支持从开局重放。任意 coroutine 不序列化；搜索和不可信策略以后使用安全边界上的检查点及独立受控 Worker。
6. 轨迹分析只是对记录的直接统计，尚无独立指标注册表、分组置信区间、配对对照或生成式分析产物。

## 当前不变量

- 每张物理牌恰在一个牌区；批量移动先完整校验再提交，并作为同一事件记录。
- 每次决策句柄只在当前决策位置有效；规则解码时重新校验结构、数量、重复与私有条件。拒绝不改变状态。
- 玩家观察仅含自己的手牌和公开区域；他人手牌只有数量。
- 随机流由种子和名称经 SHA-256 派生，使用纯整数 SplitMix64 与拒绝采样。
- 修正器只作用于其拥有者，按层、优先级、座次、技能实例排序；不依赖注册顺序。
- 事件参与者窗口在打开时收集；结算中失去的技能在轮到时跳过，新授予的技能不自动加入已开窗口。
- 状态轨迹使用 schema v5 的结构化操作（v4 增加 `ActionView`，v5 增加 `committed`/`declined` 发动状态） `SetValue`/`InsertValue`/`DeleteValue`，元组路径保真，`None` 是普通值，列表增长与缩短有独立操作；畸形操作整体拒绝。`OptionView.action` 是可空的 `ActionView`，策略与轨迹共享结构化行动语义，旧 schema 显式拒绝。
- 轨迹序号按逻辑开始顺序分配，输出按序号排序；嵌套事件必然晚于父事件，成功或失败的事件都保留其预留序号。状态差分可重建终局；重建时写入快照的映射/列表载荷是拷贝，原地修改重建结果不会改变已记录的操作。失败处理器留下 `failed` 事件与发动记录后仍抛出原异常，不将模拟错误伪装为普通结果。
