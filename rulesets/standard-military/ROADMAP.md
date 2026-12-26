# MVP 推进表

验收依据：[项目目标 §9](../../docs/goals.md#9-mvp-边界与验收)、[ADR-0001](../../docs/adr/0001-complete-mvp-goal.md)。[八人 MVP 证据表](../../docs/mvp-evidence.md)按原始范围列出规则版、实际配对、离线报告、正常失败语义与尚未验证的推断。

**状态快照：2026-12-27。** 这不是实时的门禁结果；新提交后以实际 `uv run sgs-gate`、证据台账和 CI 为准。

- [跨池实验程序与开发核对](../../experiments/results/equipment_pools/README.md)已复跑 64 局，8 份索引及全部原始摘要与试跑一致。每块验证初牌、随机流、背景席及分席策略。按共同决胜块选参数，留出段须先提供训练选择。已实现保留单边观测的二元差值与四格交互缺失界限。
- 已登记[装备转化与环境对照](../../experiments/plans/equipment_pools.md)。8 个开发块按两种焦点、两种观察池与两种同场策略共跑 64 局，初牌、身份和六个背景席逐块对齐。55 局决胜、9 局触顶。这些种子只供开发，后续单独处理训练和留出评估。
- [环境批量命令](../../docs/experiment-environments.md#批量运行和复核)支持 `lock / run / replay / analyze`。同名归档两局 411 次决定均与策略遥测对应。[从报告到 #366](../../experiments/results/trace_cases/shared_name/README.md#从同一批统计跳入回放)实测出现 396 项比较、前两项同分，整次决定的认知来源不足以解释具体选项。Chrome 可从统计链接进入原始选择。85 份回放核对 243,003 条记录。
- [武将包与环境](../../docs/experiment-environments.md)支持依赖、互斥、共享成员、私选、分组抽样和分席策略。两种环境各两局，12,084 条记录重演一致。[同名实战](../../experiments/results/trace_cases/shared_name/README.md)实测区分 4、6 号郭嘉。84 份回放全量核对 237,392 条记录和 2,436 次跳转。
- [示例策略独立加载](../../docs/authoring.md#让规则和策略包可以分别搬运)已去除对仓库工作目录的依赖。真实控制台入口核对 16 对信念策略和 4 对推荐策略，36,207 条记录与迁移前一致。策略包独立升版，保留旧版来源检查。
- [观弈首版](../../docs/replay.md)可由 `sgs-replay --demo` 打开真实八人对局。83 份 v12–18 归档共 236,513 条记录，45,213 次状态变更与 2,407 次跳转对照生产差分读取结果一致。已用 Chrome 测试[策略解释与同名异档](../../experiments/results/replay_workflow/README.md)、参考选将、跨版本与异常。全知数据只供离线检查。
- [代付留出段](../../experiments/results/declared_assistance/README.md#留出对照) 64 对全部决胜并重演一致。指向自己时支付从 18 次变为 0 次，8 次转由其他人提供，两侧胜方逐对相同。[逐局限时](../../docs/experiments.md#不再交还控制的作者代码)让未交还控制的作者代码、工作进程故障、记录失败和触顶分别进入批次索引。
- [已声明的攻击目标](../../experiments/results/declared_assistance/README.md)进入策略响应查询。默认不代付指向自己的攻击，专属估值优先。64 对原创混合开发实战中此类支付从 20 次降至 0 次，有 6 次其他人接手。公开目标、材料、实际使用及询问均可追溯。
- [选将对照留出段](../../experiments/results/reference_draft/README.md#观测结果) 64 对初始牌和身份相同，128 局均重演一致。主公选择末两项从 0 增至 27 局，抽样适用范围改变。109 局决胜、19 局删失。保留 47 对两侧均决胜的标识、逐局摘要、原始样本与同批轨迹的多指标报告。
- [受检参考池](../../docs/experiments.md#受检参考池) `sgs-study` 先后两次核对发布，只接入完整参考池和自然随机身份，沿用生产解释器。记录逐局摘要、策略版本、私选和分配，支持同发布重演与只读报告。[CI 实测](../../experiments/verify_reference_smoke.py)走真实门禁，核对决胜、删失、篡改拒绝及[首次出牌机会](../../experiments/metrics/first_play.py)。
- [真实八人选将](../../experiments/results/reference_draft/README.md)已接入开发批量、重演和只读报告。32 局实际覆盖参考池 25 人，28 局正常结束、4 局触顶。256 席全选首项，100 次动作缺少策略语义。已登记[位置偏好对照](../../experiments/plans/reference_draft.md)，随后核查协助与宝物决策。
- [S0 历史身份规则包](s0/STATUS.md)已冻结。发布时 `sgs-gate` 报告 `admitted`，131/131。规则准入范围与旧开发轨迹、策略研究以及未单独验证的新增内容分别记录。
- [主动代价留出对照](../../experiments/results/voluntary_loss/README.md)显示，64 对中 41 对在高体力阶段已改变行动顺序，必须结合支付、摸牌与存活复核。此前的[防御协助](../../experiments/results/defensive_assistance/README.md)和[主动代付](../../experiments/results/trace_cases/declared_targets/README.md)分别暴露身份目标判断与无进展重试问题。
- 下一步核对谋刺转换链的材料、承诺和实际开用，分开检验跨池固定策略和等预算策略适应。随后结合谋刺的装备选择及胜论的同分候选，验证[规则与 AI 作者工作流](../../docs/proposals/author-workflow.md)。

## 工作项

| ID | 交付目标 | 当前状态 | 剩余验收 |
| --- | --- | --- | --- |
| GOAL | MVP 范围和非目标 | 完成 | 保留既有验收口径 |
| S0.1 | 选择规则语义版本 | 完成 | 按 [ADR-0005](../../docs/adr/0005-bahamut-2018-historical-baseline.md)限定历史稿及适用标签 |
| S0.2 | 目标牌表、规则语义冻结 | 完成 | 161 张实体，44 个牌名。含 EX 与唯一方块五木牛流马，保留旧范围问题和单独裁决 |
| S0.3 | 八人身份模式契约 | 完成 | 6 项模式义务含真实选将与主公技能适用。实验须记录实际阵容分配方式 |
| S0.4 | 参考池能力规范冻结 | 完成 | 标准/標 25 名角色、40 个技能。额外包独立检查 |
| S0.5 | 结算、修正器、次数契约 | 完成 | 12 项时序、2 项修正器、2 项计数。含移动中判胜与普通死亡对照 |
| S0.6 | 正式规则准入 | 完成 | [冻结目录](s0/manifest/requirements.frozen.json)与[台账](s0/coverage.frozen.json)，任一来源、解释、代码或测试回执漂移重新核验 |
| S1 | 共享内核及稳定作者 SDK | MVP 路径验收 | 递归 Driver、权限、终局、显式会话、一次性提交、逐能力强制触发声明与回合/阶段/整局次数作用域、注册技能池与武将初始技能清单分离、类型化响应/目标/恢复查询与临时规则贡献均已落地；未提交或已拒绝的外层 invocation 不能借嵌套已提交调用（例如响应协助）取得正式权限；生产程序接整局共享 `max_effects`（耗尽归 `capped/max_effects` 且清理不产生新语义），内容身份允许同名不同稳定 ID 且旧名称仅在唯一时兼容，公开观察投影判定区实体/逻辑牌名、连环与公开技能标记，实现 provenance 绑定引擎/标准规则/目标牌堆/schema；继续补齐精确用牌范围、通用移动、声明式临时能力等实际需求 |
| S2 | 目标规则包完整结算 | 规则门禁通过 | 受检参考局与开发局共用生产路径，实战发现偏差即重开义务 |
| S3 | 完整模式、参考池、原创扩展 | 八人实战验收 | 董卓、郭嘉、曹操的原创快照可运行。已核对私选、分配、重演、配对初始牌与身份。原创扩展仅用于开发实验，正式使用须独立准入 |
| S4 | 策略、批量实验与分析 | MVP 路径验收 | 已核对完整受检批次与原创混合局、消融、隐藏信息隔离、终态和只读追加分析。仓储、协助邀请、目标顺序与隐藏牌概率校准仍影响适用性 |

## MVP 验收与回归要求

1. **规则与正式准入**：以实际源码校正候选义务与缺口；优先共享结算（终局、死亡/濒死、牌堆不足、用牌/响应、修正器、计数和状态生命周期）。逐项建立独立于实现的可检验预期与测试、规范版本、证据及准入状态。有来源缺口或未决条款则标明，不能用假设填补。
2. **原创内容与作者体验**：完成实际复杂多技能原创扩展，通过完整绑定作者 API 与同一生产解释器执行；验证转换、用牌实例局部修正、技能授予和独立效果生命周期。跨层的权限/一致性问题即时修，局部非阻塞内容缺口记录后推进。
3. **策略与可复现对局**：从已有开发对局继续补合法观察下的身份、关系、资源、响应、威胁及行动估值；记录合法 fallback。固定内容、策略版本、种子和预算，隔离不同对局。正式实验只在准入后启用。
4. **Trace-first MVP 报告**：从同一批自然轨迹，无需再次模拟即可产出分层胜负与不确定性、技能发动漏斗、资源流、存活/目标选择、结算复杂度及原始事件定位；至少一组可复现的配对/消融实验。正常终局、预算截断、策略非法、规则及记录失败分别统计。
5. **交付**：提供可运行的注册、验证、批量模拟、重放和分析入口；以真实规则准入、完整回归、类型检查、lint、CI 及可复现实验报告证明验收。高级搜索、自动进化、UI 和更多模式不阻塞。

任务 1 与任务 2–4 可并行以开发模式验证；开发对局与候选证据不等于正式准入。未完成的真实规则义务不因某个实验跑通而消失。

## 设计诊断与后续迭代

[回放验收与实验迭代计划](../../docs/design-diagnostics.md)定义了从原创设计问题、自然对局、离群样本到对照验证的工作流。已验收的范围以[证据表](../../docs/mvp-evidence.md)为准。历史语义仍有歧义时保留竞争解释与区分案例，继续验证不依赖争议条款的功能。

[观弈](../../docs/replay.md)可由离线报告跳入技能授予、材料支付、反制及嵌套结算，含原始记录和全知状态，仅用于分析。下一步把跨池配对的证据入口带入报告，按各自摘要定位，不默认两个世界序号相同。合法观察的逐帧投影尚待单独验证。

[武将分包与可配置环境](../../docs/experiment-environments.md)作为回放之后的优先实验能力。分开锁定内容包与抽样环境，支持子集、权重、身份和阵容约束、依赖冲突检查及版本化重放。先用现有原创曹操跨多个武将池实战，分别比较固定策略环境效应、同席基准和独立重优化后的适应性，按身份、队友、对手与同场机制给出分母、区间及回放定位。目标参考池真实准入后，再根据缺失的机制和生态位扩展武将包。新内容须单独验证公开认知、生产交互和适用范围，未准入组合保持隔离。

[公开项目功能差距](../../docs/references/noname.md#2026-12-27-功能差距复核)作为场景发现清单。每轮实战诊断、包准入或相关版本变更后复访。优先检验私有牌区、离场清理、响应、时机和策略可见性，规则裁决仍回到选定历史基线。

[规则 DSL 与 AI 作者任务](../../docs/proposals/author-workflow.md)以原创曹操、董卓、郭嘉及合成组合为基准。在规则缺口中提炼受控原语，回放与跨环境对照就绪后验证完整作者工作流。通过同种子行为、隐私、报错定位与作者步骤衡量改进，保留统一解释器、通用策略和可消融的局部 AI。

## 证据入口

- [候选证据台账](s0/review-map.candidate.json)：重点查看 `review.draw-refill`、`review.response-permission-conflict`、`review.modifier-denial-precedence`、`review.dynamic-grant-phase-lifecycle`、`review.nullification-chain-evidence`、`review.terminal-absorption-evidence`、`review.damage-finalization-evidence`、`review.dying-window-evidence`、`review.trigger-order-evidence`、`review.card-use-window-evidence`、`review.multi-target-insertion-evidence`、`review.chain-evidence`、`review.modifier-scope-evidence`、`review.identity-setup-evidence`、`review.identity-death-terminal-evidence`、`review.delayed-judge-membership-evidence`、`review.turn-phases`、`review.turn-round-boundary-evidence`、`review.counter-grant-scope`、`review.acquired-skill-same-timing-evidence`、`review.skill-mark-departure-cleanup`、`review.qixi-converted-dismantle`、`review.qianxun-target-prohibition`、`review.lianying-atomic-hand-loss`、`review.guo-jia-yiji-evidence`、`review.zhuge-liang-guanxing-evidence`；明确各证据的窄范围。
- [固定种子策略对照与认知消融](../../experiments/results/strategy_comparison/summary.md)；策略实现与注册见 `src/sgs/strategy/` 和 `experiments/original_designs/*_strategy.py`。
- [混合阵容认知补全块级配对实验](../../experiments/results/mixed_cognition_experiment/summary.md)：64 个独立合法身份/座次块、两臂共 128 局开发对局、块级区间与重放。
- [正式准入规则](../../docs/coverage-gate.md)。
- [131 项义务审阅映射](s0/obligation-audit.md)：逐项来源、规范、生产路径、全责证据、阻塞与真实门禁摘要。
- [统一解释器及架构验收](../../docs/adr/0007-unified-effect-interpreter-cutover.md)。
- [原创机制综合测试](../../tests/test_original_designs_mechanisms.py)（完整用牌、响应修正、技能动态生命周期与真实对局重放）。
- [当前运行方式](../../README.md)。

## 历史记录与维护

[S0 冻结前各批次](BEFORE_S0.md)保留实战诊断、回归、修正与对应证据。重整前的逐次开发记录保存在[原 ROADMAP 快照](https://github.com/Wybxc/sgs-diy-playground/blob/611102764b2e5da082e103f00ae5139323a26d0a/rulesets/standard-military/ROADMAP.md)，完整保留所有历史细节与提交引用。之后维护本表的当前状态、真实门禁及验收缺口；具体实现事实和证据归入对应规范、测试、候选台账及 Git 提交。

整体 MVP 只有在既有目标规则准入通过及端到端工作流实际完成后才标记完成。
