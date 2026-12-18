# 三国杀 DIY Playground

面向三国杀 DIY 武将和卡牌的规则、策略与轨迹实验平台。完整目标、MVP 边界和验收口径见 [docs/goals.md](docs/goals.md)。当前仓库实现的是**核心运行时纵切片**、可选的类武将内容层，以及一个明确不计入正式规则覆盖的目标牌堆用牌结算原型；不是完整 MVP，也不能用于正式强度结论。规则目标已选定为《三國殺官方規則集２０１８．３－１６》巴哈姆特历史转载稿（[ADR-0005](docs/adr/0005-bahamut-2018-historical-baseline.md)）；这是项目历史语义基线，不是现代官方现行版本，正式规则清单仍待逐条冻结。

## 现在能做什么

- 面向作者的领域层：武将只依赖 SDK、领域操作与公共契约，不直接接引擎运行时、牌区或事件 payload；`RuleContext` 提供受控领域操作，`SkillContext` 绑定当前技能拥有者、授予实例与发动作用域，自动传播技能归因并拒绝作用域结束后的操作。伤害提案不可变，写入由窗口内 `DamageEditor` 独占，结果区分即时扣血与最终体力。
- 共享逻辑牌提交内核（生产领域 API，不计正式覆盖）：`sgs.rules.domain.cardplay` 的 `CommitCard`／`LogicalCard`／`CommittedCard`／`CardOperation` 区分正式“使用”和“打出”，从 `sgs.rules.domain` 与 `sgs.rules.authoring` 导出。实体牌必须是有且仅有一张、牌面名相符的己方手牌；转换牌必须匹配实际持有的技能授予实例和 provider 当前精确提案，允许一次消耗己方手牌与装备区多张材料。`RuleContext.commit_card` 显式声明归因，活动 Invocation 内的 `BoundPlayer.commit_card` 自动绑定本技能归因并重验；声明、可用性检查与畸形/非法拒绝均不改状态。成功时由引擎一次原子批量移牌按序进入公共处理区，返回真实移动并依次记录 `cards_moved`、`card_committed`；`ActionView` 不暴露材料牌 ID。它只负责提交与事实，不选择目标、不结算牌面、不造成伤害、不自动弃置、不写使用次数；正式卡牌规则、S0 冻结和门禁覆盖未因此改变。
- 规则层基本牌生产切片（未准入、不计覆盖）：`sgs.rules.standard_military.basic.BasicCardRules` 在目标牌面、空规则簿的生产运行时上直接经共享提交内核执行封闭的出牌阶段路径。实体【杀】/火杀/雷杀三种牌面共用每回合一次限制，按存活座次基础距离 1 选另一角色，提交后由目标的真实手牌【闪】作为独立“打出”抵消，或请求非致命普通/火/雷电伤害；【酒】法①每回合一次令本回合下一张已提交杀基础伤害+1（被闪也消耗、跨回合失效）；【桃】为出牌阶段受伤本人回复 1。成功使用均真实进入处理区并结算后弃置，提交前拒绝零写入。致死伤害进入生产 `sgs.rules.standard_military.dying`：从当前回合角色起按存活座位序询问实体【桃】，濒死者本人可用【酒】法②；响应牌经共享提交、领域回复1后弃置，未脱离则从实际用牌者重开，窗口耗尽才经共享低层清理确认死亡。不含技能救援、身份奖惩或胜负。有技能、装备/判定/移除区牌、未清空处理区、转换或其他牌仍明确拒绝；不是完整正式牌面，不改变 S0 未冻结与 0/130 门禁状态。
- 规则层锦囊生产切片（未准入、不计覆盖）：`sgs.rules.standard_military.tricks.TrickCardRules` 与基本牌切片共用 `sgs.rules.standard_military.play.ClosedPlayRules` 的封闭桌面守卫，在同一类空规则簿生产运行时上经共享提交内核执行【无中生有】与嵌套【无懈可击】链。存活使用者仅在自己已进入的出牌阶段、牌堆已有至少两张牌时可使用手牌中的实体【无中生有】：先提交入处理区，再从当前回合角色起按存活座位升序询问每名存活角色（含使用者本人）是否从手牌使用一张实体【无懈可击】；持有者只看到自己的真实牌与不透明选项，无牌者不被询问，拒绝不移动牌。实际承诺的无懈以刚用牌为目标立即开启新嵌套窗口，最内层先结算，按是否被内层有效抵消交替决定生效/失效；最外层有效无懈取消原锦囊（不摸牌），否则经领域摸牌真实取顶两张，每张已提交牌在自身流程结束后从处理区进入弃牌堆（最内层先）。成功使用留下 `cards_moved`/`card_committed`；伪造选择由引擎拒绝且已提交牌不回滚并留在处理区使切片封闭。有技能授予、装备/判定/移除区牌或未清空处理区仍整体拒绝；不含其他锦囊、多目标逐目标无懈、技能无懈、不同无懈版本、短牌堆洗牌回收、正式时序或正式覆盖。
- 规则层锦囊生产切片扩展（未准入、不计覆盖）：`TrickCardRules.use_duel` 在同一封闭生产桌面上执行【决斗】。目标为另一名存活且体力为正的角色（无距离限制）；实体【决斗】经共享提交进入处理区后复用嵌套【无懈可击】链，最外层有效无懈整场取消。未取消时目标先答、双方交替经不透明可选询问实际打出一张手牌中的实体【杀】/【火杀】/【雷杀】（作为独立 `PLAY` 提交进入处理区后立即结算至弃牌，再询问另一方；无候选不空问，拒绝保留手牌）；首个未打出的参与者受另一方 1 点普通伤害（不因火/雷杀面改性质、不被【酒】加成），致命时进入生产濒死救援，伤害流程返回后不论生死都弃置实体【决斗】。决斗中打出的【杀】不是“使用”：不耗每回合【杀】次数、不消耗【酒】蓄伤；伪造响应由引擎拒绝且已提交【决斗】留在处理区使切片封闭。仍不含其他锦囊、装备/判定、技能、属性连环、正式时序或正式覆盖。
- 规则层锦囊生产切片扩展（未准入、不计覆盖）：`TrickCardRules.use_savage` 在同一封闭生产桌面上执行【南蛮入侵】，目标是按存活座次从使用者下一名存活角色起环绕排列的所有其他存活角色（无距离限制、至少一名目标）。实体【南蛮入侵】经共享提交进入处理区后，为每名目标打开独立 `CardEffect`；每名目标各自先经过嵌套【无懈可击】窗口，有效无懈只取消该目标的效果。未取消的目标经统一 `CardRequest` 询问是否从手牌实际打出一张实体【杀】/【火杀】/【雷杀】（作为独立 `PLAY` 提交入处理区后弃置，不计每回合【杀】次数、不消耗/触发【酒】），否则保留手牌并受到使用者造成的 1 点普通伤害；致命伤害进入生产濒死后其余目标仍继续结算，全部完成后【南蛮入侵】才弃置。结果记录 `SavageUseOutcome`／`SavageTargetOutcome` 与每个目标的效果身份；不含技能、装备/判定区或其他锦囊。
- 规则层锦囊生产切片扩展（未准入、不计覆盖）：`TrickCardRules.use_peach_garden` 在同一封闭生产桌面上执行【桃园结义】，目标是按存活座次从使用者本人起环绕排列的所有存活角色（含使用者、跳过死者，人人满血也可使用）。实体【桃园结义】经共享提交进入处理区后，为每名目标按顺序打开独立 `CardEffect` 并各自运行嵌套【无懈可击】窗口，有效无懈只取消该目标的回复；未取消的受伤目标经领域回复 1 点体力，未取消的满血目标合法且不产生回复；全部完成后才弃置锦囊。结果记录 `PeachGardenUseOutcome`／`PeachGardenTargetOutcome`；不含技能、装备/判定区或其他锦囊。
- 规则层锦囊生产切片扩展（未准入、不计覆盖）：`TrickCardRules.use_archery` 在同一封闭生产桌面上执行【万箭齐发】，目标为按存活座次从使用者下一名存活角色起环绕排列的所有其他存活角色（跳过死者、无目标时提交前拒绝）。实体【万箭齐发】经共享提交进入处理区后，为每名目标打开独立 `CardEffect`；每名目标各自先经过嵌套【无懈可击】窗口，有效无懈只取消该目标的效果。未取消的目标经统一 `CardRequest` 询问是否从手牌实际打出一张实体【闪】（作为独立 `PLAY` 提交入处理区后弃置），否则保留手牌并受到使用者造成的 1 点普通伤害；致命伤害进入生产濒死后其余目标仍继续结算，全部完成后【万箭齐发】才弃置。【南蛮入侵】与【万箭齐发】共用同一逐目标无懈/响应/伤害结算助手，差异仅在响应牌名与提示；结果记录 `ArcheryUseOutcome`／`ArcheryTargetOutcome`。
- 规则层锦囊生产切片扩展（未准入、不计覆盖）：`TrickCardRules.use_dismantle` 与 `use_snatch` 在同一封闭生产桌面执行【过河拆桥】与【顺手牵羊】（仅手牌区）。目标是另一名存活且体力为正、提交时至少有一张手牌的角色；【过河拆桥】无距离限制，【顺手牵羊】经 `RuleContext.queries.distance` 要求基础存活距离 1。实体锦囊经共享提交进入处理区后打开独立 `CardEffect` 与嵌套【无懈可击】窗口；有效无懈取消整张锦囊且不打开选牌，其余情况下由使用者通过标签全为“目标的一张暗置手牌”的不透明选项选择目标实际手牌，【过河拆桥】弃置之、【顺手牵羊】收入使用者手牌；若目标在无懈交换中用尽手牌则不作选择并以 `NO_CARD` 结算；锦囊自身最后弃置。结果记录 `HandTrickUseOutcome` 与 `DISCARDED`／`GAINED`／`NO_CARD`／`NULLIFIED` 状态；不含装备/判定区选牌、技能或其他锦囊。
- 规则层锦囊生产切片扩展（未准入、不计覆盖）：`TrickCardRules.use_harvest` 在同一封闭生产桌面执行【五谷丰登】，目标为从使用者本人起按存活座次环绕排列的所有存活角色（含使用者、跳过死者）；提交前要求牌堆已有至少等同存活人数的牌，提交后把牌堆顶 X 张亮入公共处理区。每名目标按顺序打开独立 `CardEffect` 并各自运行嵌套【无懈可击】窗口，有效无懈只取消该目标的获得；未取消目标以公开牌面标签的必选不透明选项从剩余亮出牌中取一张收入手牌。全部目标结束后，未被获得的亮出牌先弃置、【五谷丰登】最后弃置；结果记录 `HarvestUseOutcome`／`HarvestTargetOutcome` 与 `revealed`，`TrickUseStatus.HARVESTED` 表示完成。不含短牌堆回收、技能无懈、其他区域或锦囊，不改变 S0 未冻结与 0/130 门禁。
- 规则域公开亮牌操作与生产【火攻】（未准入、不计覆盖）：新增 `sgs.rules.domain.reveal.reveal_hand_card` 与 `RuleContext.reveal_hand_card`，校验牌在目标手牌后不移动牌、派发公共 `card_revealed` 事件（含玩家、实体牌、牌名、花色、点数与原因）；`TrickCardRules.use_fire_attack` 执行实体【火攻】，目标为任一存活且体力为正并持有手牌的角色（可为使用者本人）。经嵌套【无懈可击】窗口后，未取消且目标仍有手牌时，目标以公开牌面标签选择并展示一张手牌（牌留在手牌），使用者可选择弃置一张同花色手牌，弃置则经领域造成 1 点火焰伤害（致命走生产濒死），拒绝或没有同花色牌则不伤害；无懈交换使目标手牌耗尽时不展示且结果为 `NO_CARD`。结果记录 `FireAttackUseOutcome`（`revealed`／`discarded`／`damage`）与 `TrickUseStatus.REVEALED`；不含技能、装备/判定/移除区牌或其他锦囊，不改变 S0 未冻结与 0/130 门禁。
- 生产规则层【八卦阵】可选判定响应（未准入、不计覆盖）：封闭桌面守卫现允许装备区至多一张真实【八卦阵】，其余装备、判定区与移除区牌仍拒绝；`BasicCardRules.use_slash` 与 `TrickCardRules.use_archery` 共用 `ClosedPlayRules._request_evade`：目标需要打出【闪】且已装备【八卦阵】、牌堆非空时，先询问是否发动（普通确认，不产生技能 invocation 或次数），接受则经领域 `judge` 在嵌套 `judgment` Resolution 帧内揭示并弃置真实顶牌；红桃/方块判定产生不耗手牌的虚拟【闪】（`BaguaJudgment.produced_evade=True`，不问也不移走实体【闪】），黑桃/梅花则继续普通实体【闪】请求或受伤并保留黑判记录；牌堆为空时不提供判定也不回收弃牌堆。结果类型新增 `BaguaJudgment`，记入 `BasicUseOutcome.bagua` 与 `ArcheryTargetOutcome.bagua`；仍不含装备使用/替换、仁王盾/藤甲等其他装备效果、正式时序或技能转化，不改变 S0 未冻结与 0/130 门禁。
- 生产规则层【八卦阵】装备使用切片（未准入、不计覆盖）：新增 `sgs.rules.standard_military.equipment` 的 `EquipmentCardRules.use_equip`；只允许存活使用者在自己已进入的出牌阶段把手中实体【八卦阵】经共享 `CommitCard` 提交入处理区，打开 `card_use`／`card_effect` 帧与 `CardUse`（目标为使用者本人），再经引擎移入其空装备区并关闭效果，结果记录 `EquipUseOutcome` 与 `EquipUseStatus.EQUIPPED`。非【八卦阵】、非本人手牌、错误阶段、未知牌与装备区已有牌时提交前零写入拒绝；未实现装备替换、其他装备牌或触发窗口，不改变 S0 未冻结与 0/130 门禁。
- 生产规则层武器【古锭刀】与【诸葛连弩】（未准入、不计覆盖）：装备使用切片现接受三种受支持装备牌——护甲【八卦阵】与武器【古锭刀】／【诸葛连弩】，分别装入各自空槽且允许一甲一武器并存，同槽替换仍在提交前拒绝；封闭守卫按槽位校验至多一张受支持武器与护甲，其余装备仍拒绝。`BasicCardRules.use_slash` 读取实际装备武器：装备【古锭刀】时攻击范围变为 2，且对实际结算时无手牌的目标追加 1 点伤害（与【酒】可叠加，随 `BasicUseOutcome.weapon_bonus` 记录）；装备【诸葛连弩】时跳过每回合【杀】次数上限（范围仍为 1）。距离仍经实时 `RuleQuery.distance` 比较，不含坐骑/技能修正、其他武器、替换或正式时序，不改变 S0 未冻结与 0/130 门禁。
- 生产规则层坐骑距离修正（未准入、不计覆盖）：封闭守卫与 `EquipmentCardRules.use_equip` 进一步支持七张候选坐骑，分别占用进攻坐骑槽与防御坐骑槽（同一槽至多一张、允许与护甲/武器共存，同槽替换提交前拒绝）；`BasicCardRules.use_slash` 的范围比较与 `TrickCardRules.use_snatch` 的距离 1 检查改用候选定向距离：来源装备的进攻坐骑令其出向距离 −1、目标装备的防御坐骑令来向距离 +1，求和后下限为 1，不改变他人方向；不接入技能/其他装备修正、装备替换或正式时机，不改变 S0 未冻结与 0/130 门禁。
- 规则层锦囊生产切片扩展（未准入、不计覆盖）：`TrickCardRules.use_borrow_sword` 执行实体【借刀杀人】，目标 A 为另一名存活且体力为正并装备受支持武器的角色，受害者 B 为 A 攻击范围内（按坐骑定向距离与 A 武器打印范围）的另一名存活且体力为正的角色（可为使用者本人、不可为 A）。经嵌套【无懈可击】窗口后，A 经 `CardRequest` 可选择对自己手中一张实体【杀】/【火杀】/【雷杀】作为独立 `USE` 使用；实际使用则建立独立 `CardUse`/效果帧并对 B 运行共享 `_request_evade`（含实体【闪】与【八卦阵】判定），未抵消时按实体【杀】牌面属性由 A 对 B 造成 1 点伤害，并叠加 A 装备【古锭刀】对无手牌 B 的 +1（不计 A 的【酒】与每回合【杀】次数）；A 拒绝或无【杀】时其武器牌移入使用者手牌。结果记录 `BorrowSwordUseOutcome`／`ForcedSlash`；不含其他武器/技能转化、正式时机或结算修正，不改变 S0 未冻结与 0/130 门禁。
- 领域牌使用与效果身份（生产领域能力，不计正式覆盖）：`sgs.rules.domain.carduse` 提供不可变 `CardUse`／`CardEffect` 与 `RuleContext.card_uses` 台账。一次使用有自己的稳定 ID、逻辑牌、使用者与按结算顺序排列的玩家目标；每个待结算效果属于某次使用，普通效果按目标玩家与序号标识，抵消效果（如无懈可击）以 `target_effect` 指向被反对的待结算效果而没有玩家目标。台账确定性分配 ID、记录值与 pending 状态，关闭后的效果不能再被抵消；它不复制牌区/体力、不移动牌也不写事件，不改变 S0 冻结或覆盖门禁。生产锦囊切片已让无中生有、决斗与无懈可击各自打开使用/效果身份，`NullificationUse.effect.target_effect` 与 `TrickUseOutcome.use/effects` 暴露效果链基本牌生产切片的【酒】【杀】【桃】也已各自打开 `CardUse`／`CardEffect`，`BasicUseOutcome.use/effects` 暴露身份并在流程结束时关闭效果。
- 基本牌生产切片接入牌使用与效果身份（未准入、不计覆盖）：`BasicCardRules.use_wine`、`use_slash`、`use_peach` 在提交后按结果打开 `CardUse`（目标分别为使用者/目标角色）与对应 `CardEffect`，在伤害、闪避或回复流程结束后关闭效果并随 `BasicUseOutcome.use/effects` 返回；被【闪】抵消的杀仍关闭其实体效果身份，实体【闪】仍作为独立 `PLAY` 承诺。未为【闪】打出的响应建立 `CardUse`／`Resolution` 作用域，也不改变既有结算、S0 或覆盖门禁。
- 结算作用域 Resolution（生产领域能力，不计正式覆盖）：`sgs.rules.domain.resolution` 提供 `Resolution(id, kind, parent)`、`ResolutionLedger` 与 `RuleContext.resolutions` 台账；帧严格嵌套，新帧父级为打开时活动帧，关闭必须为栈顶，`frame(kind)` 上下文管理在正常或异常退出时回弹。`CardUse`/`CardEffect` 新增可选 `resolution` 引用所在帧；生产基本牌与锦囊的使用及各目标效果在 `card_use`/`card_effect` 帧内结算，嵌套无懈可击形成完整因果链，失败时帧退栈但不回滚已提交牌。伤害/濒死等非牌效果帧、`RuleQuery`、作用域化规则状态与完整 Prepare/Commit/Resolve 阶段对象在该条提交时仍未实现（后续条目已补齐部分领域帧与 `RuleQuery`）。
- 伤害、濒死与回复接入 Resolution 帧（生产领域能力，不计正式覆盖）：`deal_damage` 在最终伤害窗口与结果返回外开 `damage` 帧；`RuleContext.resolve_dying` 包住整个濒死档案校验与结算在 `dying` 帧内；`recover_health` 在状态变更、事件派发与结果外开 `recovery` 帧。于是致命【杀】的因果链为 `card_use → card_effect → damage → dying → recovery`，濒死救援与出牌阶段【桃】的回复帧均嵌套在所属效果内；帧不进入事件载荷或轨迹归因，异常退帧不回滚既有状态。摸牌/弃牌/移牌等其余非牌操作、作用域化规则状态与完整 Prepare/Commit/Resolve 阶段对象仍未实现。
- 物理打出与濒死救援接入 CardUse／Resolution 身份（未准入、不计覆盖）：【闪】响应【杀】、【决斗】双方打出的【杀】、【南蛮入侵】／【万箭齐发】目标打出的【杀】／【闪】等物理 `PLAY` 承诺在所属效果帧内打开自己的 `card_use` 帧与无目标 `CardUse`，并将该身份记入 `BasicUseOutcome.response_use`、`DuelSlash.use`、`SavageTargetOutcome.response_use`、`ArcheryTargetOutcome.response_use`；生产濒死救援的【桃】／【酒】作为完整 `USE` 打开 `card_use` 与 `card_effect` 帧并记入 `DyingRescue.use/effect`，使致命【杀】因果链扩展为 `card_use → card_effect → damage → dying → card_use(救援) → card_effect → recovery`。不含技能/装备、作用域化规则状态与完整 Prepare/Commit/Resolve 阶段对象，不改变 S0 未冻结与 0/130 门禁。
- 统一只读规则查询 RuleQuery 首段（生产领域能力，不计正式覆盖）：`sgs.rules.domain.rulequery.RuleQuery` 经 `RuleContext.queries` 提供，读取实时 `GameState` 不缓存：`living_order(start=None)` 按座次返回存活角色（给定起始存活角色则环绕，非法或死者抛 `RuleViolation`）、`distance(source, target)` 返回存活座次环形基础距离、`attack_range(player)` 返回本切片基础攻击范围 1、`in_attack_range(source, target)` 判定范围内。基本牌【杀】的距离/攻击范围检查与锦囊目标顺序已改用该查询；`basic.seat_distance` 保留为转换 `BasicRuleViolation` 的兼容包装。尚未建模装备/技能修正、使用次数、正式目标合法性与作用域化规则状态。
- 统一响应请求 CardRequest（生产领域能力，不计正式覆盖）：`sgs.rules.domain.cardrequest` 提供不可变 `CardRequest(player, names, operation, prompt, options_prompt, label_prefix, reason, commit_reason=None)` 与 `request_card`（经 `RuleContext.request_card` 调用）。只在请求玩家当前手牌中查找牌名属于 `names` 的物理牌：无候选不询问直接返回 `None`；有候选时生成 `Optional` 私有选项、标签 `{label_prefix}{describe(牌)}`；拒绝返回 `None`；接受后重验并经共享 `CommitCard` 以声明的 `USE`/`PLAY` 操作与原因提交，返回真实 `CommittedCard`。生产基本牌【闪】、生产濒死救援【桃】/【酒】、无懈可击与决斗【杀】四处响应已全部迁移；转化牌、虚拟牌与需要判定/尝试的响应 provider（武圣、龙胆、八卦阵）仍未建模。
- 提交点钩子与事件窗口边界（生产领域与引擎能力，不计正式覆盖）：`GameRuntime.move_cards` 拆出只改状态不派发的 `apply_card_move` 与只派发 `cards_moved` 的 `dispatch_card_move`；`CommitCard`／`RuleContext.commit_card` 新增可选同步 `on_commit` 钩子，执行顺序为校验→移牌入处理区→钩子→派发 `cards_moved`／`card_committed`，钩子不参与相等/描述/序列化，非法提交不调用。生产基本牌切片把【杀】次数与【酒】消耗、【酒】使用与待生效加成记账移入该提交点，使任何触发窗口都看不到未完成记账的中间状态；未实现完整 Prepare/Commit/Resolve 阶段对象、回滚、`RuleQuery` 或作用域化规则状态。
- 统一响应请求的转化候选扩展（生产领域能力，不计正式覆盖）：`request_card` 在请求玩家手牌实体牌之后，按声明的 `USE`/`PLAY` 操作从规则来源 `virtual_cards`（`play`/`respond`）收集牌名匹配的转化提案，去重并 fail-closed 校验材料归属与授予归因；物理牌标签不变，转化标签为 `{前缀}{材料描述}+…（视为{牌名}）`。选中转化项时以精确 `source_skill`/`source_instance` 与全部材料经 `CommitCard` 提交，并在提交时重验授予与 provider 当前提案；无任何候选不询问。需要先判定的尝试型响应（八卦阵）、无实体材料的纯虚拟牌、完整 Prepare/Commit/Resolve 阶段对象与回滚、`Resolution`、`RuleQuery` 与作用域化规则状态仍未实现。
- 绑定角色作者接口与命名技能：`Skill(name, *, id=..., description=..., tags=...)` 是主要技能作者对象，类体中以 `@skill.trigger`、`@skill.view_as`、`@skill.modifier`、`@skill.active` 挂接多个正交能力，编译为含元数据与有序 `capabilities` 的不可变 `SkillDef`；`SkillTag` 仅是分类元数据，不会强制询问或自动提交。统一 `SelectionSpec` 已有首个规则侧选择切片：`select(...)`/`select_cards(...)` 以 `Exactly/Between/AtLeast/AtMost` 约束数量、`.where(...)` 在公开前过滤、`optional=True` 区分选空与取消；`await self.select(spec)` 可在已进入 handler 中选择，`@active(parameters=spec)` 在提交前用只读绑定求值懒来源并沿用扣次/提交路径。此外 `.where_group(...)`/`SameBy(key)` 可在现有解码器中校验完整已选元组的规则侧关系，非法组合形成拒绝而非被接受；尚无公开关系解释/剪枝，依赖选择与完整领域集合仍未实现。`sgs.rules.authoring` 保留单能力简写 `@trigger`、`@view_as`、零参数 `@modifier` 与单一 `@active`；旧 `active_offers`/`active_execute`、旧显式上下文签名与 `ViewContext` 已移除，低层 `RuleContext`/`SkillContext` 仅留在 `sgs.rules.domain` 供运行时与测试使用。六名内置武将都已迁移：触发为 `(self: BoundPlayer, event)`，视为牌为同步 `(self: BoundPlayer, use) -> Iterable[VirtualCard]`，修正为编译时求值一次的零参数静态声明，主动技为 `@active(offer=..., when=..., parameters=..., limit=...)` 下的单一 async handler。触发 handler 持有真实 Invocation 的 `BoundPlayer` 权限；视为牌 provider 与主动 `when` 只拿绑定现有 grant 的只读 `ReadOnlySkillContext`，包装为只读 `BoundPlayer`，尝试决策或变更会抛 `InvocationClosedError`。`DealDamage`/`DiscardHandCards`/`DrawCards`/`Judge`/`RecoverHealth` 是不可变惰性 Action，可检查可用性、给出不含隐藏牌的 `ActionView`，执行时重新校验；纯 Action 与不可重绑的 `BoundAction` 已分离。`PlayerRef`/`BoundPlayer` 组合稳定角色身份与短生命周期技能权限，刚烈以 `await self.invoke(...)` 询问是否发动：接受才在同一已启动 Invocation 上记录 `committed`，拒绝记录 `declined`，随后以 `source.choose_one(... source.discard_hand(...) self.damage(...))` 完成惰性判定和第二段择优；`choose_one` 自动过滤不可用选项并保留结构语义。制衡在提交前以 `SelectOwnCards` 声明手牌/装备区选择，接受后扣 `OncePerTurn`、写 `committed`，再以 `discard_selected` 原子弃牌并摸等量；黄盖无参数 `@active` 同样先写 `committed` 再进入 handler。`RecoverHealth`/`BoundPlayer.recover` 经领域恢复操作回复体力，最多补到上限，返回请求量、前后体力与实际回复量并拒绝死亡、满体力及非正整数；夹具正常【桃】已复用。普通 `confirm` 仍只是是非询问；触发 handler 也可同步调用 `self.commit_skill()` 显式记录 `committed`；低层 `SkillContext.decline_skill()` 为组合原语提供显式拒绝。同一 Invocation 的决定只能记录一次，不证明收益。`@trigger(..., limit=OncePerTurn())` 现在声明框架计数：已消耗时在收集资格前跳过后续机会；经 `invoke`/`commit_skill` 接受时先扣 `used_this_turn` 再写 `committed`，拒绝、普通 `confirm`、未显式决定或非法选择不扣，提交后失败保留计数。运行时在新回合 id 的 `set_phase_context` 中自动清除所有玩家上一回合的计数，不限于新回合角色；夹具 `reset_turn_state` 仅保留为显式重置/兼容入口。这不是正式全量次数规则。濒死结算等正式规则仍未冻结。触发资格新增首个类型化 `EventPattern`：`DAMAGE_BEFORE`/`DAMAGE_AFTER` 可用不可变 `.where(...)` 组合；资格谓词在写机会前以只读 grant 绑定和类型化事件求值，条件不符不产生 `opportunity`/`started`，谓词异常则走失败派发而非静默当作不匹配。
- 无事件循环的 one-shot Effect 驱动：`src/sgs/effects`。规则与策略使用不同的处理器，未知效果显式报错。
- 规则侧 `Choice`／公开 `ChoiceView` 分离：选项句柄按决策签发，不含内部值或谓词；策略返回纯数据 `Selection`，规则再次校验。
- 私有状态、原子批量移牌、嵌套事件与父事件链、调度器、修正器确定性组合、技能授予实例。
- 观察投影、集中记录、JSON 轨迹（schema v5）、从开局逐条校验的确定性重放；轨迹用保真结构化操作记录状态变更，并记录技能触发机会、主动技提交/拒绝、触发 handler 的显式 invoke/commit 提交或拒绝、处理器进入/完成或失败、嵌套发动及决策/事件/状态/随机归因；随机数使用跨解释器一致的整数流，不依赖 `random` 实现或哈希顺序。从轨迹补丁重建快照时写入的是操作载荷的拷贝，后续对重建容器的原地修改不会污染记录中的 `SetValue`/`InsertValue`。
- 一份自然对局轨迹可以离线统计结果、判定、主动技、决策漏斗和移牌记录；同一进程不重新模拟即可反复分析。
- 动态扩展装载：`ExtensionLoader` 用 `importlib` 加载可信 Python 扩展，生成内容摘要和不可变 `ContentBundle`；`RuleBook` 只能从快照构建。
- 正式实验准入检查（S0.6 机制）：从候选清单派生 130 条规则义务（含身份模式 6 条、结算／修正／计数 16 条），校验台账版本、实现与测试引用是否齐全；当前真实结果为 `blocked`，夹具不计入覆盖。详见 [覆盖门禁说明](docs/coverage-gate.md)。
- 目标牌堆上的首个用牌结算原型（非正式、不计覆盖）：`sgs.simulation.standard_military_basic_use` 以空规则簿在 161 张真实目标牌面上运行普通杀/火杀/雷杀三种实体面的【闪】响应/取消或对应普通/火/雷类型的1点基础伤害（酒可+1；候选【古锭刀】另对实际结算时无手牌目标+1且可与酒叠加为3；候选【诸葛连弩】移除其拥有者每阶段【杀】次数上限，其余情况每阶段一次；候选【仁王盾】令黑色实体【杀】对其拥有者无效且不问【闪】，候选【藤甲】令普通【杀】无效并令其拥有者受到的火焰伤害+1、雷电伤害不变，其火焰增量可与基础、酒、古锭刀叠加至4；不含技能、其余防具效果或属性连环传导；含致命时进入显式原型濒死档案、真实桃或濒死本人酒自救、拒绝后确认死亡时手牌与装备区全部牌一批弃置）、【桃】出牌阶段回复、【酒】出牌阶段每回合一次蓄力下一张杀+1基数以及濒死自救；【无中生有】支持候选单目标嵌套【无懈可击】链：实际手牌中的无懈逐层以刚用的牌为目标，从当前回合角色起重新询问，内层先结算、奇偶交替决定原锦囊被取消还是真实摸顶两张；候选【决斗】实现单目标轮替：目标先、双方依次实际打出普通/火/雷实体杀至弃牌，无杀或拒绝者保留手牌并受另一方1点普通伤害，打出不耗杀次数或酒且决斗不被酒加成；候选【过河拆桥】/【顺手牵羊】仅操作对方手牌区，经同标签不透明选项选一张实际暗置牌弃置或获得，后者限候选坐骑修正后距离1，目标在无懈交换中空手后不伪造选择。策略只经普通观察与不透明选项作答。候选装备几何从三份规范化目标装备/坐骑/武器表读取候选值：七种真实坐骑只在对应打印槽空缺时经 `use_equip` 从手牌进装备区，进攻坐骑仅缩短拥有者到其他角色的方向距离，防御坐骑仅增加其他角色到拥有者的方向距离，结算后下限为1；顺手牵羊仍只按该候选距离等于1判断。原型还接受两种可由现有窄范围完整解释的候选武器：【诸葛连弩】打印范围1并放开拥有者每阶段【杀】次数，【古锭刀】打印范围2并在拥有者用【杀】对实际结算时无手牌的目标造成伤害时额外+1（不改变【决斗】伤害，与酒可叠加为3）；以及三种候选防具（前两种为锁定条目，第三种为可选触发候选）：【仁王盾】令指定拥有者为目标的黑桃/梅花实体【杀】无效，【藤甲】令指定拥有者的普通【杀】无效、令其受到的火焰伤害+1（雷电不增伤）；【八卦阵】令其拥有者作为【杀】目标而需要实体【闪】时，先经普通确认选择是否经共享领域操作真实判定，接受才揭示并弃置顶牌、派发公共 `judgment` 事件；红桃/方块判定视为打出一张不占手牌的虚拟【闪】（`evaded`、`response_card=None`、`bagua_judgment.produced_evade=True`），即使持有实体闪也保留，黑桃/梅花不抵消并仍可实际打出实体【闪】或受伤，拒绝则不判定也不改牌堆/弃牌堆；牌堆与弃牌堆皆空时不提供无法执行的判定。每次未失效的实体【杀】至多一次可选确认与一次判定，普通确认不是技能 invocation，【决斗】所要求的【杀】不触发，其他需闪窗口、白银狮子、通用触发/虚拟牌/正式时序仍不在内。被锁定防具无效的【杀】仍是已提交使用，已耗次数与酒不返还、不询问确认或【闪】、不进伤害结算且返回 `invalidated`；防具只影响其拥有者作为目标的实际【杀】结算，不增强其出向伤害或【决斗】。这些支持装备均在真实原型的空对应槽中生效并可由脚本重放，其余九种武器的完整触发效果、白银狮子及八卦阵其他窗口等剩余防具效果、宝物实际效果、通用技能修正、装备替换和正式判定区/判定牌效果仍拒绝或未实现，其余武器即使可作纯打印范围查询也不能装备。共享死亡清理把死者手牌与装备区牌（含已装备的候选坐骑/支持武器/支持防具）一批弃置，仍不含判定区、装备失去时点与完整死亡时点。可选八人身份层仅在传入 `roles` 时启用，并校验候选角色多重集、座位与四张开局；主公体力上限与初始体力加1，`PlayerView.own_role` 只在自己的视图有值、`revealed_role` 只公开主公与亡者。确认死亡后按候选纯契约经真实引擎移动牌：杀反贼的来源摸实际顶三张，主公杀忠臣强制弃置其手牌/装备区（受支持的原型坐骑/武器/防具可实际位于装备区，惩罚路径已用真实非空集合测试），`IdentityDeathSettlement` 记录义务与真实移动；随后从存活集合计算并存入 `Victory`，此后拒绝所有原型动作。身份分配、选将、主公首动调度、死亡技能和正式死亡时点仍未实现，此层不是正式身份模式。原型可由 `sgs.simulation` 的 `PrototypeConfig`、`PrototypeAction` 与 `run_prototype_game` 按外部显式脚本执行全部现有动作、由真实策略回答响应，并输出既有 Trace v5（含初始/终态、有序记录和原型结果/胜负/身份死亡摘要）；`replay_prototype` 从 JSON 重放时重新运行真实规则与脚本，仅从日志取决策，逐项校验请求、记录、牌区不变量、终态与原型结果。它是脚本驱动的原型复现工具，不含正式完整对局或自动决策循环，也不改变正式门禁。领域层同时新增类型化 `DyingOutcome`/`DyingRescue` 与可注入 `DyingResolver`，默认夹具档案保持兼容；原型求桃连续窗口已按选定历史稿 `sn=118` 候选对齐（当前回合起、实际回应未救回则从回应者重开），回应牌为实体桃/濒死本人实体酒。无身份桌的死亡后果仍简化；身份桌只接入上述候选奖惩/终局，整套正式时序未冻结。其余牌、装备区/判定区的拆顺操作、其余九种武器的触发/主动效果、白银狮子与八卦阵其他窗口等剩余防具效果、宝物实际功能、装备替换、通用技能、其他锦囊或多目标的无懈、技能替代杀、属性连环传导、技能救援、正式身份模式与完整回合未实现且拒绝冒充；无懈顺序只按目标历史稿一般规则取候选，未按线上实现或正式冻结。范围、假设和测试见[原型说明](docs/proposals/basic-use-settlement-prototype.md)与 [ADR-0004](docs/adr/0004-skill-context-invocation-and-authoring-direction.md) §19–31。

## 夹具内容

夹具是**非官方的双人运行时测试环境**，只用于验证引擎机制：

- 牌面来自标准版真实牌：杀、闪、桃、无中生有的 57 张实际花色点数副本；实现了出牌阶段使用杀、闪响应、桃回复与濒死救援、无中生有摸牌、基础弃牌和死亡。
- 武将和技能是标准版真实内容：关羽「武圣」、张飞「咆哮」、孙权「制衡」、夏侯惇「刚烈」、黄盖「苦肉」、周瑜「英姿」。每名武将是顶层 `generals/` 中独立的一个类，元数据与已实现技能全部写在类内；各模块与 [generals/README.md](generals/README.md) 说明夹具覆盖范围，不代表完整官方技能文本。
- 没有装备、判定区延时锦囊、无懈可击、身份局、军争篇牌堆或其余武将。夹具不是标准模式／1v1 规则包，不输出正式强度报告。

## 架构

| 层 | 位置 | 约束 |
| --- | --- | --- |
| 效果与公共契约 | `sgs.effects`、`sgs.contracts` | 不依赖游戏内部状态 |
| 规则无关内核 | `sgs.engine` | 只依赖 `effects`、`contracts`，不导入规则、策略或轨迹 |
| 三国杀领域操作 | `sgs.rules.domain` | 底层 `RuleContext`/`SkillContext`、只读 `ReadOnlySkillContext`、类型化伤害窗口与弃牌/判定/回复等领域操作；当前语义仍为夹具配置 |
| 武将作者 API、规则 SDK 与内容快照 | `sgs.rules.sdk`、`sgs.rules.domain` | `General` 子类编译为不可变定义；`SkillContext` 绑定发动并自动归因；扩展包、依赖校验与 `RuleBook` |
| 作者体验与行动语义 | `sgs.rules.authoring`；[可语义组合提案](docs/proposals/semantic-composability-dsl.md) | 命名 `Skill` 对象是主要作者接口，把元数据与 `@skill.trigger/@skill.view_as/@skill.modifier/@skill.active` 的正交能力冻结为统一有序 `SkillDef.capabilities`；标签只是分类，`LOCKED` 不自动提交。独立 `@trigger`、`@view_as`、零参数 `@modifier`、单一 `@active` 保留为单能力简写（`offer`、只读 `when`、可选 `SelectOwnCards` 或统一 `SelectionSpec` 参数、`OncePerTurn`、提交记录）。`SelectionSpec` 现支持可信通用值/己方牌的不可变数量区间、元素过滤、`where_group`/`SameBy` 规则侧元组关系、可选取消与不透明 handles，同一入口用于提交前参数与已进入 handler；公开关系解释/剪枝、依赖选择、Cost、Conversion v2 与规则查询仍待实现。旧 `active_offers`/`active_execute` 双方法、旧显式上下文签名与 `ViewContext` 已移除；只读视图/条件由 `BoundPlayer` 执行，任何决策或变更要求真实 Invocation。制衡提交前手牌/装备区选择、`discard_selected` 与黄盖统一 `@active` 都走显式 `committed`；恢复操作 `RecoverHealth`/`BoundPlayer.recover` 有上限截断与事件归因并接入正常【桃】回复。既有六个真实技能的最低行为仍是夹具语义；刚烈现已用 `DAMAGE_AFTER.where(...)` 在机会前筛掉非本人目标/无来源/死亡等不合格触发。触发 `BoundPlayer.invoke`/`commit_skill` 已实现并用于刚烈；`@trigger(..., limit=OncePerTurn())` 可按 grant 在机会前过滤并在显式提交时扣次，失败保留；运行时的回合标记在新 `turn_number` 自动使所有玩家旧计数过期，夹具 helper 可显式清零。仍只有这一种触发次数类型，通用事件目录、Selector、任意 coroutine factory 与正式覆盖未完成 |
| 可信扩展装载 | `sgs.rules.sdk.loader`（`sgs.extensions` 兼容导出） | 按源码 SHA-256 隔离模块名；不提供安全沙箱 |
| 武将内容 | 顶层 `generals/`，在 `src/sgs` 之外 | 一名武将＝一个类；`Skill` 对象命名并聚合元数据与正交能力，装饰方法归它所有；模拟器不导入具体武将 |
| 策略 | `sgs.strategy` | 只能用 `contracts` 与自身 SDK，禁止导入 `engine`、`rules` |
| 轨迹与重放 | `sgs.trace` | 只依赖公共记录类型，不读取引擎状态 |
| 实验准入与后续实验层 | `sgs.experiment` | 静态覆盖门禁只读 manifest 与台账，不把夹具当作正式覆盖 |
| 组装 | `sgs.simulation` | 唯一同时知道规则、策略、记录和内核的组装层 |

层方向由 `tests/test_imports.py` 检查。

### 一个武将就是一个类

作者只写一个 `General` 子类：类属性给出 `id`、`name`、`faction`、`max_health` 与命名的 `Skill` 声明，再用该对象绑定 `@skill.trigger`、`@skill.view_as`、`@skill.modifier` 或 `@skill.active`；独立装饰器仍是单能力简写。方法不再接收显式 `SkillContext`、`RuleContext`、`ViewContext`、`PlayerId` 或 `instance` 参数。`General.compile()` 冻结元数据与有序能力元组为不可变 `SkillDef`；运行时只消费定义，不创建持有对局状态的技能对象或导入武将类。

```python
# generals/zhang_fei.py（节选）
class ZhangFei(General):
    id = "standard.zhang_fei"
    name = "张飞"
    faction = "蜀"
    max_health = 4

    paoxiao_skill = Skill("咆哮", id=PAOXIAO)

    @paoxiao_skill.modifier()
    def paoxiao() -> ModifierSpec:
        return ModifierSpec(...)
```

内容包在 `__init__.py` 导出 `SGS_EXTENSION: ExtensionPackage`，用 `ExtensionPackage.from_generals(name=..., version=..., generals=(GuanYu, ZhangFei, ...))` 显式选择类；也可精确依赖其他包摘要。装载器计算目录全部 `.py` 的 SHA-256，在唯一模块名下导入，再由 `ContentRegistry.resolve()` 检查缺失依赖、摘要不符、重复技能 ID、重复武将及引用未实现技能。完整示例见 [generals/](generals/README.md) 与 `tests/extension_examples/two_generals`。设计决定见 [ADR-0002](docs/adr/0002-general-as-a-class.md)，对无名杀的参考与边界见 [参考记录](docs/references/noname.md)。

现在武将类只依赖领域 API，夹具内置操作已委托给领域层；但这些操作的语义仍是**非官方夹具配置**，不是完整官方规则。已实现结构化 Trace 与技能归因首段，但 `started/completed` 仅表示处理器进入/返回，不等于发动提交或收益；`@active` 在 handler 前显式写入 `committed`（可选参数选空为 `declined`）；触发处理器仅在作者显式 `invoke`/`commit_skill` 时记录 `committed` 或 `declined`（刚烈已使用 `invoke`），普通 `confirm` 与正常返回不补造提交记录。统一浅嵌入作者 DSL 的[第一版草案](docs/proposals/authoring-dsl-draft.md)与后续[可语义组合 DSL 提案](docs/proposals/semantic-composability-dsl.md)区分了已落地首段和目标方向：命名的 `Skill` 对象与统一能力快照刚作为 P0 首段落成；惰性 Action、绑定角色代理、类型化伤害模式、显式提交与回合计数已有纵切片，其中 `SelectionSpec` 刚完成通用值/己方牌的首段，其余公开关系解释与剪枝、依赖选择、Cost、Conversion v2、类型化 RuleQuery/Constraint、History/Account、Action 组合及更多 Editor/Outcome 仍不是现有 API。较新真实武将的[扩展性夹具清单](docs/proposals/newer-general-fixtures.md)记录首个一将成名2012 荀攸「智愚」非官方探针与后续界／一将成名候选。正式卡牌定义、伤害以外事件的类型化模式目录、完整结算权限、行动语义、查询类型、策略知识库与覆盖门禁的后续阶段仍未完成，进程内加载也不是不可信代码隔离。完整开发边界见 [docs/architecture.md](docs/architecture.md)；领域层决定及其修订见 [ADR-0003](docs/adr/0003-domain-operations-and-typed-settlement.md)、[ADR-0004](docs/adr/0004-skill-context-invocation-and-authoring-direction.md)；持续目标、当前基线和逐项状态见 [docs/adr/0001-complete-mvp-goal.md](docs/adr/0001-complete-mvp-goal.md) 与 [MVP 推进表](rulesets/standard-military/ROADMAP.md)。

## 运行

需要 uv 和 Python 3.12+ 或 PyPy3.12。

```sh
uv sync
uv run pytest
uv run ty check
uv run ruff check
uv run ruff format --check

# 检查真实规则覆盖准入；候选阶段按设计返回退出码 1 与 blocked 报告
uv run sgs-gate

# 跑一局真实武将技能的夹具对局并保存轨迹，然后只凭日志重放
uv run sgs-demo --seed 7 --first 孙权 --second 夏侯惇 --trace-out demo.trace.json
uv run sgs-demo --replay demo.trace.json
```

篡改日志中的决策、随机结果或最终快照，重放会报告不一致；规则与内容摘要不匹配时拒绝重放。
