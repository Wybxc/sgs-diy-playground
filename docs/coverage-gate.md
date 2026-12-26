# S0.6 覆盖台账与正式实验准入门禁

实现：`src/sgs/experiment/admission.py`；CLI：`uv run sgs-gate`；测试：`tests/test_admission.py`。

配套的[义务审阅映射](../rulesets/standard-military/s0/obligation-audit.md)由 `src/sgs/experiment/obligation_audit.py` 生成，CLI：`uv run sgs-rules-audit --check`，测试：`tests/test_s0_obligation_audit.py`。它把全部 131 项映射到分组依赖、来源定位、独立条件、共享规范解释、候选证据、生产符号与全责测试，并绑定相关源码摘要。规范解释的 `confirmed`／`provisional`／`ambiguous` 状态记录声明版本的来源依据、例外、结构化来源交叉核对（跨章节、原文示例、独立来源或版本差异）、竞争解释与最小区分场景；生产观察放在单独的 `conformance_checks` 中，不能充当来源忠实度的核对。`confirmed` 至少要有一条非“实现符合性”的来源核对锚点和一个区分不同解释的关键案例，且不得保留未决歧义或矛盾核对；`ready_for_freeze` 还要求生产证据完整，但只表示单项可提交冻结审阅，**不写入覆盖台账，也不改变正式门禁**。该机制约束抽取规范和验证证据是否分离，不把人工语义审阅或模型共识变成正确性证明。

## 正式版本

`bahamut-2018.3-16.identity8.s0.1` 按 [ADR-0005](adr/0005-bahamut-2018-historical-baseline.md)限定历史身份环境。发布时的 `sgs-gate` 为 `admitted`，覆盖 131/131，缺项、未决范围和错误均为空。可核对[冻结目录](../rulesets/standard-military/s0/manifest/requirements.frozen.json)、[覆盖声明](../rulesets/standard-military/s0/coverage.frozen.json)和[实际执行记录](../rulesets/standard-military/s0/verified-tests.json)。

1. 161 张实体牌含 4 张 EX，与同稿 44 个牌名规则对照。方块五木牛流马由身份牌堆明确选入，依同一稿件的宝物、定量材料、区域和移动条款结算。保留早期范围问题及其全部来源，裁决位于冻结目录的 `resolutions`。
2. 25 名标准/標参考武将、40 个技能、6 条身份模式义务及 16 条共享契约与候选逐项同序。各自绑定全部已审生产符号和测试函数。79 条已确认解释中 13 条含独立来源或版本对照，其他条目使用原稿的章节或实例等证据。审阅范围及区分案例见[映射](../rulesets/standard-military/s0/obligation-audit.md)。
3. `REVIEWED_S0_SNAPSHOT` 固定规范化的完整冻结文档。即使重算台账，一并改写版本、规则摘要、范围裁决或来源仍触发 `UNREVIEWED_SNAPSHOT`。换版要重新确认受影响的依据和反例，显式写入新版本、范围及绑定，重跑验证。发现规则错误即重新打开对应义务。
4. 规则准入不能改变历史轨迹的研究级别。扩展内容、阵容分布、策略的行为边界和实验独立性仍需逐项说明。不能把规则测试通过解释为武将平衡性或策略最优性。

## 运行证据

[验证器](../experiments/verify_rule_evidence.py)从全责节点与全部候选审查引用取并集，保留跨义务复用。只接受完整的模块级 pytest 测试函数。对每个参数实例，按序检查准备、执行和清理各通过恰好一次。缺少函数、重复收集、筛选、跳过、预期失败或意外通过都不能形成对应证据。验证运行整个 `tests/`，任一测试失败都会中止。

```sh
uv run sgs-rules-audit --check
uv run python -m experiments.verify_rule_evidence --check
```

更新测试、策略或其他不改变已审规则和来源的 Python 代码后，用以下顺序刷新。先生成反映当前输入的审计报告，证据过期时应显示阻断。验证成功后再生成发布状态，最后检查差异并一并提交。

```sh
uv run sgs-rules-audit --write
uv run python -m experiments.verify_rule_evidence --refresh
uv run sgs-rules-audit --write
uv run sgs-rules-audit --check
uv run sgs-gate
```

`--write` 只更新通过完整测试产生的回执。`--refresh` 也必须重新执行完整测试，只允许在其他条件已全部满足时绑定新的 `verified_tests_digest`，先在临时副本核验，再原子替换台账。规则、规范、冻结目录、实现和测试引用的变动不能靠刷新绕过。CI 在两种解释器上独立重跑、核对回执并要求真实门禁通过。

[输入摘要](../src/sgs/experiment/rule_evidence.py)涵盖 `src/sgs`、`generals`、`tests` 的 Python 源文件及验证器、工程配置、依赖锁、候选清单、审查映射和义务规范。执行前后必须一致。生成的审计报告与冻结输出不反向参与摘要。记录不写机器路径、时间或自造的 CI 状态。CI 在 3.12、3.13 上各自重新执行并核对完整的参数列表。静态摘要不能证明某人曾实际运行测试，提交的运行记录也不自动赋予正式覆盖，仍需检查 CI 与语义裁决。

## 跨版本裁决的复核

早期 `*.candidate.json` 和 `*.target.json` 是原始整理快照，保留当时的说明和疑问。当前范围以 [ADR-0005](adr/0005-bahamut-2018-historical-baseline.md)、[适用性裁决](../rulesets/standard-military/s0/manifest/applicability.reviewed.json) 与[逐义务依据](../rulesets/standard-military/s0/obligation-audit.md)合读。裁决覆盖全部清单的历史待核位置，保留每个原始文件的字节摘要。单独的同楼注解不能充当第二位审校者或独立版本依据。

`sgs-rules-audit` 与冻结工作区门禁均校验每条疑问只出现一次，检查所连义务、牌名和实体所选标签。161 张中 105 张适用界限突破条目（含单独选入的方块五木牛流马），52 张适用军争条目，4 张适用 EX 条目。这是规则版本的标签分布，牌包构成仍是 108＋52＋1。早期藤甲备注写成减伤，采用正文及数值字段的火焰伤害 +1。改动历史输入时须复核受影响的决定、位置、来源与测试。通过此检查不能替代实际执行、范围冻结和正式准入。

## 当前事实

历史目标清单 `cards.target.json` 是 44 个牌名的来源。`cards.candidate.json` 保留为前 160 张逐项对照。加载器校验目标行的有序摘要，防止缺牌、错名、换面或换序仍通过旧台账。下方旧批次中的 130 是当时的范围。

- 从候选 manifest 派生 **131 条义务**，含 44 个按牌名归并的卡牌规则（历史目标库 161 张实体牌均有稳定来源 ID）、25 名武将、40 个技能、6 条八人身份局模式义务，以及 16 条结算／修正器／计数义务（12 timing、2 modifier、2 counter）。保留派生输入的 `candidate-not-locked`，正式版本使用单独快照。
- 候选台账 `rulesets/standard-military/s0/coverage.candidate.json` 有 0 条覆盖声明。夹具/开发扩展中的真实武将类、57 张真实牌面副本和可重放对局都不计入正式覆盖。
- `manifest/scope-gaps.candidate.json` 保留原始问题。加载候选时仍会得到 `UNRESOLVED_SCOPE_GAP`。加载冻结目录时核对木牛流马裁决的内容、来源及台账绑定。
- [延时锦囊复核](references/bahamut-rules.md#延时锦囊置入和生效)修正了出牌时提前询问无懈的偏差。[补充证据](../tests/test_delayed_special_use.py)覆盖三张延时锦囊、无懈可击、三项时机与国色。现有 131 项义务均达到 `ready_for_freeze`。79 条解释具来源锚点和区分场景，其中 13 条含独立来源或版本对照。详见[固定池修正来源](references/bahamut-rules.md#固定池的修正来源)和[主动限定技重获](references/bahamut-rules.md#出牌阶段主动技与限定额度)。[武将牌置牌](references/bahamut-rules.md#武将牌上与牌旁)已处理两种位置与离场顺序。[`counter:grant-instance-scope`](references/bahamut-rules.md#授予离场与未完成结算)已绑定授予实例、计数、标记、附牌和未完成效果的组合证据，[同阶段装备重获](../tests/test_standard_military_warehouse.py)已有生产用例。选将作为身份范围决定绑定 `interp.identity-mode`。[木牛流马和装备移动](references/bahamut-rules.md#身份牌堆的宝物和装备移动)已定点核对。[仓廪材料组合](../tests/test_s0_wooden_ox_evidence.py)及六项参考转化已有生产证据，已审版本已将木牛流马纳入 161 张身份牌堆并核销相应范围缺口。[失去前标记与延时结算](../tests/test_standard_military_equipment_loss_capabilities.py)已覆盖白银狮子的双向有效性变化、满体力、重获与死亡清理。新发现的偏差须重开相应候选，正式覆盖和准入以事实台账和实际 gate 为准。

## 冻结前的历史核对记录

下方计数与状态均为当时批次，供追查来源和修复过程。

- 2026-12-22 的同一时机触发顺序批次按 `sn=112` 与独立 `gltjk-3.0-2014 rule/principle.html` 补齐 `timing:trigger-order` 的全责候选证据：生产按当前回合角色起座次分块，角色在同一最高优先级别有多个作者触发时以显式 `rule.trigger_order` 决策由角色选择先后，单事件内优先级不回升，同优先新授予可在同一时机加入而更高优先新授予只留待后续事件；锁定技无优先特权，强制/可选按声明执行；`sn=112` 明确标注的 OL 无懈询问特例作为平台差异排除。独立 oracle、反事实变异（无视选择、低先于高、跨角色跳跃、重复声明）与实际生产路径测试见 `tests/test_s0_trigger_order_evidence.py`，`timing:trigger-order` 达到候选 `ready_for_freeze`，候选就绪 127/130；正式 gate 仍为 `blocked`、`required=130`、`covered=0`。
- 2026-12-22 的标准/標吕布〖无双③〗批次按 `sn=127`、`sn=117`、`sn=112`（二.2(2)b、腳註1、專題二）补齐来源规范、独立预期与生产证据：`无双③` 在成为【决斗】目标后按强制 `CARD_TARGET` 触发执行，施加绑定当前 `CardUseId` 的独立数值规则效果，并通过共享 `CARD_USE_CLOSED_EVENT` 在该次用牌结算关闭时撤销。生产覆盖目标持有、机会前撤销、机会后撤销、同窗内获得（含目标座次已过）、与②并存、强制提交和后续用牌无残留；独立 `Clause3Observation`、实际牌序/伤害目标/账本核对及反事实变异见 `tests/test_s0_wushuang_clause3_evidence.py`。`skill:std-general-24:无双` 达到候选 `ready_for_freeze`，候选就绪 128/130；规范解释 74 条确认、1 条暂行，候选审阅台账 92 条，正式 gate 仍为 `blocked`、`required=130`、`covered=0`。
- 2026-12-22 的授予标记贡献批次按 `sn=112` 专题二、`sn=118 O` 与 `sn=110` 补齐多来源叠加、撤销差额扣除、绝对值覆盖和死亡双集合清理：新增 `add_mark`、`AddMarkEffect`、`ClearDepartedMarksEffect`，`GameRuntime` 保存逐 `(发动角色, SkillId, 授予实例)` 贡献，`set_mark` 继续绝对值覆盖；撤销一个授予只减其贡献，死亡清理清空死者持有标记并只移除死者来源在其他角色上的贡献。`tests/test_s0_mark_contributions_evidence.py` 用真实强制触发、覆盖、撤销、死亡和独立反事实观测器验证；Trace schema 升到 v12 记录 `mark_contributions`，v11 不得作为当前逐记录重放。`review.additive-mark-contributions` 登记为候选窄证据，`counter:grant-instance-scope` 仍因一般卡位、完整效果类别与主动限定技重获暂行歧义未冻结；候选审阅 93 条，正式 gate 仍为 `blocked`、`required=130`、`covered=0`。
- 2026-12-19 的 `review.draw-refill` 候选证据试点（独立约束检查、反事实变异见证与真实摸牌路径测试）只记录为可复核候选证据，仍不加入台账；门禁保持 `blocked`、`required=130`、`covered=0`。
- 2026-12-20 在 `review.draw-refill` 之外已有二十一项新增或加固候选证据：`review.response-permission-conflict`、`review.modifier-denial-precedence`、`review.dynamic-grant-phase-lifecycle`、`review.nullification-chain-evidence`、`review.terminal-absorption-evidence`、`review.damage-finalization-evidence`、`review.dying-window-evidence`、`review.trigger-order-evidence`、`review.card-use-window-evidence`、`review.multi-target-insertion-evidence`、`review.chain-evidence`、`review.modifier-scope-evidence`、`review.identity-setup-evidence`、`review.identity-death-terminal-evidence`、`review.delayed-judge-membership-evidence`、`review.turn-phases`、`review.turn-round-boundary-evidence`、`review.counter-grant-scope`、`review.grant-mark-cleanup`、`review.slash-phase-scope` 与 `review.acquired-skill-same-timing-evidence`；后续新增 `review.lijian-generated-duel`、`review.invalid-target-vs-nullification`、`review.qixi-converted-dismantle`、`review.qianxun-target-prohibition`、`review.lianying-atomic-hand-loss`、`review.huang-yueying-jizhi-qicai`、`review.xuchu-luoyi-evidence`、`review.guo-jia-tiandu-evidence`、`review.zhuge-liang-kongcheng`、`review.daqiao-guose-conversion`、`review.daqiao-liuli-target-transfer`、`review.guo-jia-yiji-evidence`、`review.zhuge-liang-guanxing-evidence`、`review.lv-meng-keji`、`review.cao-cao-jianxiong-damage-channel`、`review.zhangba-two-hand-slash`、`review.cao-cao-hujia-assisted-response`、`review.liu-bei-rende`、`review.liu-bei-jijiang` 与 `review.death-window-evidence`。逐项义务、来源、独立预期、范围限制与反事实见证见[候选审阅台账](../rulesets/standard-military/s0/review-map.candidate.json)；它们均含真实生产路径测试并由 CI 运行，只记录窄范围候选证据，不等同于正式覆盖。候选审阅台账共 89 条记录（含未通过/证据不足状态），仍不修改 manifest 或候选台账；门禁仍为 `blocked`、`required=130`、`covered=0`。
- 本轮同时纠正了候选审阅台账中两条仍指向旧模拟原型同名测试的无懈证据引用，改绑到生产 `TrickCardRules` 测试并新增独立生产证据；原型输出仍不计入规则符合性覆盖。
- `review.draw-refill` 已补上此前缺失的生产分支：两堆合计不足时发布一次 `game.draw` 并通过统一解释器进入吸收性 `GameDraw`，不移动或重洗牌、不虚构胜者、不继续外层结算；真实八人开发对局和确定性重放均通过，Trace-first 报告将平局与决胜终局、capped 分开。该候选证据仍不改变冻结状态或正式门禁。
- 2026-12-21 的四防具与七武器批次补齐独立生产证据：八卦阵/仁王盾/藤甲/白银狮子的响应、目标无效、来向火伤、伤害封顶与失去回复，以及古锭刀/寒冰剑/贯石斧/青釭剑/青龙偃月刀/麒麟弓/朱雀羽扇的攻击范围、伤害时点、顺序代价、目标防具失效与属性转换。独立来源复核同时纠正了贯石斧的两处偏差：按 `sn=113` 两张代价牌须作为一次同时操作而非两个中间窗口，按 `sn=110` 贯石斧不能以自身支付；寒冰剑的“依次”仍为两次独立弃牌，且按 `sn=113` 仅限手牌区与装备区、不含判定区。`review.guanshi-axe-cost-sequence`、`review.hanbing-sword-cost-sequence` 与新增观测器绑定上述正反例与变异拒绝；这 11 条义务达到候选 `ready_for_freeze`，正式 gate 仍为 `blocked`、`required=130`、`covered=0`。
- 2026-12-21 的判定窗口与司马懿批次补齐独立来源规范与全责证据：`timing:delayed-trick-judgment` 绑定判定阶段固定成员/逆序、判定牌揭示与处理区、结果确定前类型化替换、最终结果读取、弃牌和死亡/终局边界；标准/標司马懿及〖反馈〗〖鬼才〗绑定 `sn=124`/`sn=118` 并覆盖真实【杀】伤害后的隐藏手牌、装备区、判定区取牌、两点伤害单次机会、多伤害事件重复机会，以及真实【杀】对八卦阵判定黑转红的响应与终局。四条义务达到候选 `ready_for_freeze`，共 95 条；规则集仍未冻结，正式 gate 为 `blocked`、`required=130`、`covered=0`。
- 2026-12-21 的黄月英与共享用牌事件批次：类型化只读 `card_use.opened` 覆盖正式 `USE` 的实体、生成与嵌套无懈入口，集智绑定 `sn=124`/`sn=117`/`sn=115`/`sn=112` 验证非延时锦囊的可选摸一张及负例；奇才通过共享只读 `RuleQuery.trick_distance_limit` 对拥有者的【顺手牵羊】【兵粮寸断】移除距离限制，并在提案与提交复验共用。黄月英定义与两项技能达到候选 `ready_for_freeze`，共 98 条；规则集仍未冻结，正式 gate 为 `blocked`、`required=130`、`covered=0`。
- 2026-12-21 的共享用牌窗口矩阵批次：`timing:card-use-windows` 以 `bahamut-2018.3-16 sn=116`/`sn=117`/`sn=112`/`sn=118 O` 独立推导提交、正式 `card_use.opened`、主 `CardUse` 与逐目标 `CardEffect` 帧顺序、响应/无懈嵌套作用域、无实体生成牌、延时锦囊置入、转化牌材料与即时终局收束。`tests/test_s0_card_use_window_matrix_evidence.py` 对实体【杀】与【闪】响应打出、多目标【南蛮入侵】嵌套正式【无懈可击】、生成【决斗】、延时【乐不思蜀】和〖奇袭〗转化【过河拆桥】五种真实生产路径逐项核对，并以错误事实/顺序/父帧/嵌套/链接/去向和逆序目标提交变异拒绝；`review.card-use-window-matrix` 绑定该全矩阵证据。`timing:card-use-windows` 达到候选 `ready_for_freeze`，共 99 条；目标新增/移除/改写、具体牌起末子窗口和同时机完整优先级仍单列，规则集仍未冻结，正式 gate 为 `blocked`、`required=130`、`covered=0`。
- 2026-12-21 的标准/標许褚〖裸衣〗批次：按 `sn=124` 标准/標许褚（魏、男、体力上限4、唯一技能裸衣）实现并核验可选摸牌阶段额定摸牌数 -1 与“若如此做，本回合使用者因执行【杀】或【决斗】效果造成伤害时伤害值 +1”。共享类型化 `DamageQuery` / `DamageRuleModifier` 经 `RuleEffectLedger.damage_contributions` 在 `resolve_standard_military_damage` 结算前合成，不把许褚分支写入牌效；决斗伤害调用补传真实 `source_effect`。`tests/test_s0_reference_xuchu_evidence.py` 覆盖接受/拒绝、额定摸牌与真实摸牌、普通/火/雷三面杀与决斗、同来源南蛮入侵负例、对手杀负例、阶段/回合到期、已获独立效果在技能撤销后保留及反事实变异；`general:std-general-05` 与 `skill:std-general-05:裸衣` 两条达到候选 `ready_for_freeze`，共 101 条，正式 gate 仍为 `blocked`、`required=130`、`covered=0`。

- 2026-12-21 的标准/標郭嘉〖天妒〗批次：按 `sn=124` 标准/標郭嘉（魏、男、体力上限3）先补齐〖天妒〗——拥有者自己的判定结果确定后可选获得最终判定牌；`tests/test_s0_reference_tiandu_evidence.py` 通过真实 `RuleContext.judge`/`BasicCardRules`、`JUDGMENT_RESULT` 与 `ObtainPublicCard(PROCESSING)` 核对接受、拒绝、无授予、他人判定及判定前替换后的最终牌/原牌归属，并验证获得后跳过默认弃置与移动归因；反事实变异拒绝。当时〖遗计〗尚未实现；本页末尾的共享私有牌堆批次已补齐完整郭嘉。

- 2026-12-21 的标准/標诸葛亮〖空城〗批次：按 `sn=125`/`sn=117`/`sn=121` 先补齐锁定技〖空城〗——没有手牌的拥有者不是逻辑【杀】（普/火/雷三实体面）或【决斗】的合法目标。测试通过真实 `TargetQuery`/`RuleQuery.can_target`、`generate_play_actions` 与 `use_card` 核对空手禁止、仅装备仍禁止、有一张手牌移除禁止、撤销授予恢复、他人持有授予不影响空手目标、纯查询贡献来源/理由及拒绝前零变更，并拒绝反事实变异。当时〖观星〗尚未实现；本页末尾的共享私有牌堆批次已补齐完整诸葛亮。

- 2026-12-21 的标准/標大乔〖国色〗批次：按 `sn=126`/`sn=117`/`sn=122`/`sn=115` 当时先实现部分参考类〖国色〗——声明使用【乐不思蜀】时把手牌或装备区的一张方块牌作为对应实体牌。共享延时锦囊提案现接受 `@view_as` 转化，提交后物理菱形材料仍真实移动；延时锦囊会话保留逻辑牌名，使判定区验证、同名重复检查与判定阶段都按【乐不思蜀】而非材料实体牌名执行。`tests/test_s0_reference_daqiao_guose_evidence.py` 覆盖菱形手牌/装备转化、真实提交与判定流程、重复目标抑制、非方块不提供、撤销授予与伪造转化拒绝前零变更，并拒绝反事实变异。当时 `skill:std-general-20:国色` 达到候选 `ready_for_freeze`；同日的下文〖流离〗批次已补齐完整大乔定义，正式 gate 仍为 `blocked`、`required=130`、`covered=0`。

- 2026-12-21 的标准/標郭嘉〖遗计〗、诸葛亮〖观星〗与共享私有牌堆批次：新增通用受信动作 `ViewDeckTop` / `PlaceViewedCards` / `GiveViewedCards` 及 `BoundPlayer.view_deck_top` / `place_viewed_cards` / `give_viewed_cards`，由统一解释器在活动技能内执行，并通过会话私有卡视野与生产观察投影把私有处理区牌面仅呈现给拥有者；牌离区清除，跨发动、伪造或终局后使用在移动前拒绝，牌堆不足继承共享平局终局。`tests/test_s0_reference_yiji_evidence.py` 用真实伤害事件覆盖〖遗计〗每点伤害一次可选发动、同目标/拆分/自留分配、两点伤害两次发动、拒绝停止与不足牌堆平局；`tests/test_s0_reference_guanxing_evidence.py` 用真实准备阶段事件覆盖〖观星〗存活角色数上限 5、死者不计、顶/底自选顺序、拒绝/作用域负例、共享补牌保留原顶与不足牌堆终局；`tests/test_private_deck_actions.py` 检查私有面可见性、跨发动复用、伪造、离区清理。四项义务（`skill:std-general-06:遗计`、`general:std-general-06`、`skill:std-general-11:观星`、`general:std-general-11`）达到候选 `ready_for_freeze`，累计 108 条；完整郭嘉与诸葛亮参考类版本随 `generals-as-classes-v8` 发布，规则集仍未冻结，正式 gate 仍为 `blocked`、`required=130`、`covered=0`。

- 2026-12-21 的标准/標吕蒙〖克己〗与共享开始前窗口批次：按 `sn=126` 标准/標吕蒙（吴、男、体力上限 4、唯一技能克己）与 `sn=115 A.6` 在弃牌阶段开始前判定，若本回合出牌阶段未使用或打出逻辑【杀】（`sn=121` 三实体面、`sn=120` 脚注 35 同牌名口径）则可跳过该阶段。生产循环新增 `phase.before_start` 窗口和仅在窗口内、仅拥有者有效的受信 `SkipCurrentPhase` 动作；跳过发布 `phase.skipped` 而不生成阶段起止边界且不消耗阶段预算，仍正常进入结束阶段并只收束回合一次。新增只读 `BoundPlayer.used_or_played_in_phase` 从 `CardUse` 台账按回合/阶段/角色/逻辑牌名查询真实使用与打出记录，不绑定技能授予实例；共享 `RuleBook.collect_with_runtime` 让只读谓词可消费该查询。`tests/test_s0_reference_lv_meng_evidence.py` 通过完整回合计时覆盖接受/拒绝、普通/火/雷/武圣转换杀、决斗中自己打出杀、对手打出杀、跨回合与无授予负例，`tests/test_phase_skip_actions.py` 覆盖根上下文/非拥有者/阶段开始后越权拒绝与查询只读性；反事实变异与负例均拒绝。`general:std-general-17` 与 `skill:std-general-17:克己` 达到候选 `ready_for_freeze`，累计 110 条，候选审阅 79 条；完整吕蒙参考类随 `generals-as-classes-v9` 发布，正式 gate 仍为 `blocked`、`required=130`、`covered=0`。

- 2026-12-21 的标准/標曹操〖护驾〗与共享响应协助批次：按 `sn=124` 标准/標曹操护驾、其特殊使用/打出流程及 `sn=117`/`sn=112`/`sn=118 O` 接入通用 `@skill.response_assist` / `ResponseAssistSpec` 与受信 `CommitAssistedCard`。共享 `CardRequest` 在拥有者需要 `USE`/`PLAY` 【闪】且非回应协助时提供显式发动选项，按当前回合行动座序询问其他魏势力角色；helper 的实体或依法转化【闪】以独立归属提交（材料/转化归 helper，逻辑牌归曹操），拒绝继续下一名，无提供者不伪造牌且可回退自有牌；非魏、撤销授予、错误牌名、伪造作用域/提供者、重复提交授权与递归协助均在移动前拒绝。`tests/test_s0_reference_cao_cao_hujia_evidence.py` 用独立 `HujiaObservation` 观测器、反事实变异与真实八人 `generals-as-classes-v11` 初始化覆盖上述正反例及公开选项隐藏信息边界；`general:std-general-01` 与 `skill:std-general-01:护驾` 达到候选 `ready_for_freeze`，累计 114 条、候选审阅 82 条，完整曹操（奸雄/护驾）已就绪；正式 gate 仍为 `blocked`、`required=130`、`covered=0`。
- 2026-12-21 的标准/標刘备〖仁德〗与通用交出手牌批次：按 `sn=125` 刘备条目、`sn=117` 交给移动规则与 `sn=112` 每阶段规则，新增受信 `GiveHandCards` 与 `BoundPlayer.give_cards`，以一次原子移牌把至少一张己方手牌交给另一名存活角色。共享 `phase_instance`／`turn_number` 只读游标用于具体阶段计数；同阶段累计因仁德交给其他角色的手牌数首次从 `<2` 跨到 `>1` 时回复 1 点体力，满体力跨门槛不储存回复且后续给牌不追溯回复，新具体出牌阶段重新计数。`tests/test_s0_reference_liu_bei_rende_evidence.py` 以独立 `RendeObservation` 观测器、反事实变异与真实生产路径覆盖单次两张、逐次跨门槛、新阶段重置、满体力、无其他存活受赠者、自我排除、陈旧/重复/死者/终局拒绝；`skill:std-general-08:仁德` 达到候选 `ready_for_freeze`，同将〖激将〗与完整定义由上一条补齐。
- 2026-12-21 的标准/標刘备〖激将〗、完整武将定义与通用用牌协助批次：按 `sn=125` 的激将正文及特殊使用/打出流程、`sn=117` 使用/打出与实体/转化牌、`sn=112` 当前回合顺序和 `sn=118 O` 终局，补齐主动出牌与响应全路径。共享层新增 `ResponseAssistSpec.provider_operation`、`BoundPlayer.request_assistance`／`complete_assisted_use` 及只读 `in_attack_range`／`use_limit`／`used_in_phase`；`CardUse` 保存 `phase_instance` 使主动〖激将〗、普通【杀】与响应路径共用具体出牌阶段次数。其他存活蜀势力角色按行动座序决定是否打出实体或依法转化的【杀】，拒绝继续、非蜀/死者/撤销不询问，提供牌由 `CommitAssistedCard` 受信提交，材料与转化归帮助者、逻辑使用/打出归刘备；帮助者侧以 `PLAY` 上下文转化，即使最终为刘备的 `USE`（如借刀杀人）。`tests/test_s0_reference_liu_bei_jijiang_evidence.py` 以独立 `JijiangObservation`、反事实变异及真实生产主动出牌、决斗 PLAY、借刀杀人强制 USE、武圣转化、共享次数/新具体阶段重置、范围目标过滤、无提供者不伪造与真实八人主公初始化验证；`general:std-general-08`、`skill:std-general-08:激将` 达到候选 `ready_for_freeze`，累计 117 条、候选审阅 84 条，完整刘备（仁德/激将）已就绪；正式 gate 仍为 `blocked`、`required=130`、`covered=0`。
- 2026-12-21 的标准/標大乔〖流离〗与共享目标清单改写批次：按 `sn=126` 流离、`sn=117` 成为目标时/目标清单改写案例与 `sn=112` 顺序、`sn=118 O` 终局，新增共享 `CARD_TARGET_BECOMING` 窗口、`CardUseLedger` 当前目标条目/替换稳定排序、受信 `TransferCardTarget` 动作与只读 `BoundPlayer.legal_retarget_candidates`。新目标须在自己攻击范围内且仍是该【杀】的合法目标（距离关系限制规则不阻挡该次合法性检测，非距离目标规则如〖空城〗仍阻挡）；原条目被新条目替换后按当前回合起点稳定排序，新条目取得自己的 becoming 机会，重复目标角色保留独立条目并各自进入目标后窗口与效果结算，`CardUse.targets` 保留原始提交历史。`tests/test_s0_reference_daqiao_liuli_evidence.py` 以独立 `LiuliObservation`、反事实变异与真实生产单/多目标【杀】（方天画戟）、独立攻击范围、〖空城〗、白银狮子失去回复、外授持有者、拒绝/无资源/无目标跳过以及伪造/过期/重复转移拒绝验证；`general:std-general-20`、`skill:std-general-20:流离` 达到候选 `ready_for_freeze`，标准/標参考池 64 条，累计 119 条、候选审阅 85 条，内容版本 `generals-as-classes-v14`，正式 gate 仍为 `blocked`、`required=130`、`covered=0`。
- 2026-12-21 的共享死亡窗口与死亡流程证据批次：按 `sn=118 O` 的确认身份前／死亡时／离场前／死亡后四段与 `sn=112` 插入结算，共享 `die` 先标记死亡、确认身份并检查即时终局，再依次发出 `death.time`、`death.before_leave` 窗口，随后执行一次性离场弃牌/标记清理、非自杀凶手奖惩，最后以既有 `death` 事件作为死亡后窗口。`RuleBook.collect_with_runtime` 与运行时执行点共同限制死者授予机会，只对当前死亡事件的上述两个窗口开放，嵌套事件和之后普通事件均不继承；新增公开 `DEATH_TIME`/`DEATH_BEFORE_LEAVE`/`DEATH_AFTER` 模式与 `interp.death-window-order` 已确认解释。`tests/test_s0_death_window_evidence.py` 以独立 `DeathWindowObservation` 检查阶段顺序、真实弃牌/摸牌/奖惩、嵌套事件隔离与反事实拒绝，并验证身份确认终局跳过所有死亡阶段、死亡时嵌套终局吸收外层后续流程；`timing:death-and-terminal` 达到 `ready_for_freeze`，候选累计 120 条、候选审阅 86 条。所有 manifest 仍为候选，正式 gate 保持 `blocked`、`required=130`、`covered=0`。
- 2026-12-21 的共享回合时机目录与精确条目时机批次：按 `sn=115 A.6`、`sn=113`、`sn=118 O` 补齐公开 `TURN_AFTER_START`（槽位 1–9）、六阶段开始前/开始时/结束、`DRAW_PHASE_START_SECOND`/`DRAW_PHASE_BODY`（真实摸牌前）与 `TURN_BEFORE_END`（槽位 1–7），并按活跃声明按需落迹。当前角色于阶段内或 `turn.after_start` 槽位中非终局早亡时，先完成当前事件，抑制余下槽位/阶段，再为存活角色发出结束前窗口与一次早亡标记的 `turn.end`，之后才开始下家；本回合内 `RuleEffect` 在槽位 7 前撤销。逐字复核 `sn=115`/`sn=124`/`sn=126` 后确认所选（標）张辽〖突袭〗绑定开始时❷、周瑜〖英姿〗与许褚〖裸衣〗绑定摸牌阶段主体，未标（標）的旧条目及其他模式不合并。此后已补齐[第 5 槽翻面终止回合](references/bahamut-rules.md#身份局翻面与终止回合)。独立序列/反事实测试、完整循环真实编译技能执行与 `review.turn-phases` 绑定见 `tests/test_s0_turn_timing_catalog_evidence.py`；`timing:turn-phases` 达到候选 `ready_for_freeze`，候选累计 121 条、9 条仍阻塞，规范解释 67 条已确认/1 条暂行，正式 gate 仍为 `blocked`、`required=130`、`covered=0`，不代表正式覆盖或强度结论。
- 2026-12-21 的共享濒死窗口与嵌套插入批次：按 `sn=118 N/J/L/O`、`sn=112` 插入结算与 `sn=121`/`sn=126`/`sn=127` 的资源牌与转换/恢复条款，生产濒死路径按需发布 `DYING_ENTER`、`DYING_AFTER_ENTER`、每个仍濒死回应窗口的 `DYING_RESPONSE`（`window`/`anchor`/`start`/`health`）与 `DYING_SETTLED`。入口技能回复至正体力会立即结束濒死；回应者实际承诺救援但仍未脱离时，下一窗口从该回应者起至当前回合上家；回应窗口技能回复可跳过牌响应。嵌套濒死（外层濒死窗口内造成另一次致命伤害）完成内层与死亡/恢复流程后才恢复外层，所有恢复或未救回后的死亡流程均先于结算结束窗口；外层 `damage.after` 在濒死收束后继续。具名濒死触发技与多技能逐人穿插、无实体虚桃仍排除。独立观测器、反事实变异与真实伤害/恢复/牌请求场景见 `tests/test_s0_dying_flow_evidence.py`；`timing:dying-interruption` 达到候选 `ready_for_freeze`，候选累计 122 条、8 条仍阻塞，规范解释 68 条已确认/1 条暂行，正式 gate 仍为 `blocked`、`required=130`、`covered=0`。
- 2026-12-21 的共享无懈可击、无效与目标清单改写批次：按 `sn=114`（無效／取消）、`sn=117`（逐目标生效前／生效时／被抵消后与目标清单改写）、`sn=122`（普通无懈可击）、`sn=120` 脚注[40]、`sn=123`（仁王盾／藤甲无效与青釭剑效果期）及 `sn=112` 插入结算，生产对提交后 becoming 窗口改写过的实时目标清单逐一建立独立效果帧与无懈窗口，重复角色条目独立结算；提交 `CardUse.targets` 保留原始历史。选中标准/標牌池的无效条件（桃园结义满体力、藤甲区域锦囊与普通杀、仁王盾黑杀、青釭剑仅在其杀目标效果期禁制防具能力）不打开无懈窗口且不记作抵消；嵌套无懈奇偶生效、最内先弃、多材料记录与终局吸收保持完整。独立观测器、反事实变异与合成多目标南蛮改写场景见 `tests/test_s0_nullification_invalidity_evidence.py`；`timing:nullification-and-invalidity` 达到候选 `ready_for_freeze`，候选累计 123 条、7 条仍阻塞，规范解释 68 条已确认/1 条暂行，正式 gate 仍为 `blocked`、`required=130`、`covered=0`。
- 2026-12-21 的完整伤害事件编号窗口批次：按 `sn=118` H/J、`sn=120` 脚注 31 与 `sn=123`，共享伤害管线按序运行伤害结算开始前❶/❷、兼容编辑窗 `damage.before`、造成伤害时❶/❷、受到伤害时❶-❸、最终值确定、扣减体力与濒死插入、造成伤害后、受到伤害后与伤害结算结束；编号时点仅在存在活跃授予声明时发布并带 `slot`。古锭刀在造成伤害时❶、麒麟弓/寒冰剑在❷（寒冰剑防止在收到伤害窗前停止后续窗口）、藤甲在受到伤害时❷、白银狮子封顶在❸，同编号时点先派发作者技能再由规则档案执行装备效果；即使目标在前序窗口中已死亡，后续编号时点对存活观察者仍发布，但不再扣体力、触发濒死或提供防具效果。独立序列/反事实观测器见 `tests/test_s0_damage_window_evidence.py`；`timing:damage-windows` 达到候选 `ready_for_freeze`，规范解释 69 条已确认/1 条暂行，候选累计 124 条、6 条仍阻塞，正式 gate 仍为 `blocked`、`required=130`、`covered=0`。

## 判定规则

内存中的 `evaluate_admission(catalog, ledger)` 仅对照结构，便于诊断。正式入口必须加载工作区并执行 `evaluate_s0_workspace(s0).require()`。结构比较汇总全部问题，不因发现第一个缺口而提前返回。只有没有任何问题时报告才是 `admitted`：

1. 规则集状态必须为 `frozen`；候选状态明确阻止正式准入。
2. 必须存在 `REQUIRED_FACETS` 的全部义务类别：`card`、`general`、`skill`、`mode`、`timing`、`modifier`、`counter`。每个类别都需要其实现和测试依据。
3. 已声明的范围缺口必须全部解决；任一 `unresolved` 项产生 `UNRESOLVED_SCOPE_GAP`，不因 131 项义务被声明覆盖而放行。
4. 台账的 `ruleset` 必须匹配目录名。
5. 台账的 `catalog_digest` 必须匹配当前义务及范围缺口清单的规范化 JSON SHA-256。义务 ID、类别、标题、来源、范围缺口或目录版本变化都会使旧台账失效，必须重新评审，不能复用旧证据。
6. 每个义务 ID 至多一条声明；未知 ID、空实现引用、缺失或空白的测试引用均被拒绝。
7. 每项义务必须由有效声明覆盖。缺失、无测试引用或实现为空的条目都出现在 `missing` 中。报告统计探明的声明数量，但只要有任一问题，状态仍是 `blocked`。

调用 `report.require()` 会在未准入时抛出 `ExperimentNotAdmitted`，携带完整报告；准入时正常返回。这对调用者是不可覆盖的条件。当前尚无正式规则运行入口，夹具 `sgs-demo` 不是正式实验，故意不调用该门禁；以后新增正式运行、批量模拟或 MCP 运行接口时必须先调用它。

## 台账格式与证据绑定

候选台账保留 `sgs.coverage-ledger/1` 及空声明。即使在冻结清单旁放置条目齐全的旧格式，工作区也会报告 `UNVERIFIED_LEDGER`，覆盖为零。冻结工作区不允许通过 `--ledger` 替换已审台账。

冻结台账用 `sgs.coverage-ledger/2`。每项保留 `requirement`、完整有序的 `implementations` 和 `tests`。漏列一个辅助实现、换成其他义务的测试、只保留一个参数，都产生 `COVERAGE_BINDING_MISMATCH`。绑定检查还要求义务和解释全部确认、规范完整、无待办生产路径、具备独立预期。缺失证据的声明不计覆盖。

| 校验 | 变化的后果 |
| --- | --- |
| 已审范围摘要 | 即使同步修改冻结副本，也不能删除 131 项中的任意一项、跳过木牛流马或删去范围来源 |
| `catalog_digest` | 纳入冻结文档全部字段，包括范围问题的裁决正文和来源。变更后旧台账失效 |
| `review_digest`、`rule_digest` | 分别绑定审查输入和执行规则的源文件。后者含参考包、规则层、契约、引擎与 Effect Runtime。任一变化需要复核 |
| `verified_tests_digest` | 核对整份实际运行记录，包含每个参数 ID。另逐项复算其输入摘要，防止单独复用旧运行结果 |

静态检查不执行测试。通过记录可以检测漂移，但不能替代 CI 重跑与规则语义审查。即使通过规则门禁，独立策略、数据划分和统计证据仍然需要单独评估。

## 发布后的变更

遇到新的版本冲突、未覆盖的有效组合或不符来源的行为时，保留原版本及其对局，增加能区分两种语义的生产测试。规则修复要同步调整相应审查依据、规则摘要和版本，发布新的冻结目录及台账。确定性重演使用原版本。夹具与干预实验保留独立标记。
