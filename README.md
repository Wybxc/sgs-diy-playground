# 三国杀 DIY Playground

一个面向 DIY 武将与卡牌设计的 **Agent-first 规则实验平台**。用 Python 编写可组合的原创能力，在可复现的对局中分析其强度、发挥空间、资源收益和潜在规则问题。

平台不需要在每次游戏决策时调用大模型。规则、策略和实验分析是独立的程序，外部 Agent 可以编写扩展、生成策略、运行模拟，再从语义轨迹中提出并验证设计假设。

**当前状态：MVP 开发中。** 统一领域效果解释器和复杂技能组合已进入生产模拟路径，开发对局、批量种子与确定性重放可用；正式规则集尚未冻结，实验准入仍为 `blocked`。开发结果不能当作正式强度结论。具体完成度见 [MVP 推进表](rulesets/standard-military/ROADMAP.md)。

## 主要能力

| 模块 | 做什么 |
| --- | --- |
| 规则 SDK | 声明技能、触发条件、主动技、视为牌、规则修正及动态技能；使用类型化领域效果描述完整结算 |
| 规则解释器 | 统一的 one-shot Effect Driver；处理嵌套结算、授权、材料提交、作用域及终局控制 |
| 策略 | uniform/structured 对照基线；仅消费合法 Observation 的联合身份信念与阵营关系估计、默认推荐策略、可随技能转授移植的技能级认知与按公开稳定武将 ID 激活的跨技能认知、可替换公开资源估值（响应容量、目标响应风险、目标压力、保留与救援/无懈关系判断）、可替换公开威胁/生存暴露与敌我方向估值及覆盖率/理由记录 |
| 模拟与轨迹 | 固定种子和内容版本的开发对局、批量运行、状态与事件记录、确定性重放 |
| 实验与诊断 | 已保存语义轨迹的只读 Trace-first 报告：身份/座次胜率及相对决胜终局座次池化基线的边际胜率、技能漏斗、资源流、目标/响应代理、复杂度及原始事件定位；支持外部追加指标 |

## 快速开始

需要 [uv](https://docs.astral.sh/uv/) 和 Python 3.12+。项目同时以 CPython 和 PyPy 为运行目标；具体版本的测试结果见 CI 与推进表。

```sh
uv sync

# 运行两个开发种子的对局，保存语义轨迹及批量摘要
uv run python -m sgs.simulation.development_cli run \
  --seed 7 --seed 8 --policy structured --max-phases 24 \
  --trace-dir traces --summary traces/summary.json

# 从开局重执行一份轨迹
uv run python -m sgs.simulation.development_cli replay \
  traces/standard-military-development-7.trace.json

# 不重新模拟，直接从已保存轨迹生成机器可读与可读分析报告
uv run python -m sgs.simulation.development_cli analyze traces \
  --json-out traces/analysis.json --markdown-out traces/analysis.md

# 只读配对两组已保存轨迹（共同 seed；不兼容场景与失败样本不伪装成胜负）
uv run python -m sgs.simulation.development_cli compare baseline-traces treatment-traces \
  --expected-skill diy.user_design.cao_cao.mou_ci=other \
  --json-out traces/comparison.json --markdown-out traces/comparison.md

# 查看某一条已保存决策的公开选项、实际选择与轨迹定位（可加 --json）
uv run python -m sgs.simulation.development_cli decision \
  traces/standard-military-development-7.trace.json 1

# 运行用户原创曹操草案〖谋刺〗的开发性消融实验
uv run python experiments/run_cao_cao_experiment.py

# 固定种子比较 uniform、structured、认知补全/消融与作者推荐策略
uv run python experiments/run_strategy_comparison.py

# 预定义合法身份/座次块内的混合阵容单因子配对实验（开发）
uv run python experiments/run_mixed_cognition_experiment.py
```

开发运行明确标记为 `development-not-admitted`。胜者终局、平局终局、预算截断、非法策略和运行失败分别记录；截断或失败不计为胜负，平局单独统计。
Trace-first 报告的按身份、座次与武将胜率同时给出相对“决胜终局座次池化胜率”的显式边际胜率，报告记录基线定义、分子与分母；capped、平局和失败仍分别排除，不进入胜率或边际基线。
`analyze` 支持通过 `--metric <path>` 加载受信 Python 文件或包（导出 `SGS_METRICS: Sequence[TraceMetric]`），在不修改引擎或重新模拟的情况下对已保存轨迹追加只读指标；报告记录逐局值、可用性原因、数值摘要（全为有限数值时）和原始记录定位符，度量仍须遵守只读轨迹约定并保持单位一致。
`compare` 同样只读两组轨迹并按 seed 配对：允许内容版本与场景策略标签按对照设计不同，其余场景字段不一致的配对会列入不兼容清单并排除；兼容且双方成功/截断的配对比较进度、技能漏斗、状态变化与终局结果一致性，pair 按 seed 定位回原轨迹，capped 继续按截断处理。
开发 CLI 的 `run` 与 `replay` 支持显式加载 `--strategy <path>`，并用 `--strategy-policy recommended|cognitive|belief` 选择应用方式：默认按稳定武将 ID 使用作者推荐策略、未匹配座位回退到 `--policy`；也可让通用认知或联合信念策略消费该策略包的认知贡献。策略包内容指纹会进入推荐策略版本，重放时须同时提供相同的 `--extension`、`--strategy` 与 `--strategy-policy`。
启用策略包时，`run --json` / `--summary` 还会为每局附带策略侧遥测：覆盖与 fallback 计数、来源统计、代表性评分/认知理由、响应门槛与已核对的轨迹 decision/event 定位；遥测不写入规则轨迹，也不改变胜负或截断状态。
上述对照实验还会落盘 `experiments/results/strategy_comparison/report.json` 与 `summary.md`（含身份信念变体、资源估值与威胁/生存估值消融、同种子消融直接配对、技能漏斗、配对差异、逐决策策略来源/选项评分边际/认知评估理由/响应门槛判定与轨迹定位样例、预算/截断诊断及 seed 1 重放）。`PublicResourceModel@2` 从类型化动作和公开体力区分主动失去体力与减少体力上限的即时风险，例如〖崩坏〗在健康与濒危时作出不同选择；参数、消融和版本均记录在策略版本与报告中。来源、覆盖、评分边际、评估理由与响应门槛均是策略侧估计，不是规则事实；结果只验证策略与实验工具，不代表正式强度结论。开发报告默认使用经固定种子探针校准的 `384` 阶段 / `1000` 行动预算；探针证据见 `experiments/results/strategy_comparison/budget_probe.md`，仍会用停止原因、预算利用率和截止尾段诊断暴露任何 capped 对局。
可配置的响应门槛、身份权重以及公共资源、威胁与行为模型参数都会纳入来源标识或策略版本配置摘要，避免同一策略版本号对应不同算法配置。
策略对照实验支持固定八席的同武将或混合阵容；每席实际策略版本、按身份/座次/武将的终局统计与重放都保留在报告中，混合阵容不会按单一武将名合并策略来源。

`PolicyExperimentSpec(blocks=..., research_question=...)` 与 `PolicyVariant.block_policy_factory` 支持预定义合法身份/座次块的块内单因子配对：同一块的两臂共享种子、身份、座次、阵容、预算，只改变声明的处理因素；`balanced_identity_blocks(...)` 生成主公固定一号位且焦点座位按合法身份配额轮换的块。块级主分析以每块一个预声明焦点座位胜负为独立观测，报告正常终局概率、完整配对差与块级 bootstrap 区间、capped/失败/平局计数及全部计划块的最坏/最好界；同局其他座位的池化胜率仅列为描述统计。当前实跑样例见 [混合阵容认知补全配对报告](experiments/results/mixed_cognition_experiment/summary.md)（开发未准入）。

```sh
# 查询正式实验准入状态：未冻结或缺乏覆盖证据时预期返回 blocked
uv run sgs-gate

# 校验 130 项义务的审阅就绪映射、生产符号/测试/证据摘要及正式门禁摘要
uv run sgs-rules-audit --check

# 回归与静态检查
uv run pytest
uv run ty check
uv run ruff check .
uv run ruff format --check .
```

## 编写原创技能

一个武将以 `General` 类定义元数据与一组命名 `Skill`。技能的规则组合使用普通 Python 和 `async def`，通过角色绑定的 `BoundPlayer` 接口请求领域操作。策略负责合法行动之间的选择，而不是替作者绕过规则。

用户原创设计快照与实现边界见 [user-diy-designs.md](docs/references/user-diy-designs.md)。当前公开可运行的示例：

- [曹操·谋刺（部分草案）](experiments/original_designs/cao_cao.py)：出牌阶段开始时获得公开装备牌，以及将己方装备区的牌当作无距离、无次数限制且不可响应的【杀】使用；两项能力独立运行。
- [董卓（部分草案）](experiments/original_designs/dong_zhuo.py)：唯一最高体力上限时的〖入京〗觉醒与技能替换、结束阶段〖崩坏〗二选一，以及〖僭极〗按体力上限禁止响应的条款。
- [郭嘉（部分草案）](experiments/original_designs/guo_jia.py)：〖遗计〗授予永久〖胜论〗并减体力上限，以及每轮一次安排真实额外回合；〖胜论〗自身条款仍未实现。
- 刘备及其他用户设计已保存原文快照，尚未实现的技能不会伪装成完整角色；用于保障底层机制的最小合成反例保留在 `tests/fixtures/diy/`。

使用 `ExtensionPackage.from_generals` 导出内容，开发 CLI 支持 `--extension` 加载受信 Python 扩展和 `--general` 指定八个座位；重放扩展对局时应使用相同内容。作者标记可通过 `sgs.rules.authoring` 的 `mark` / `set_mark` 在同一技能上下文内读写，并记录当前发动的技能授予来源，供非终局离场清理区分死者自身、死者技能授予他人和无关存活状态；来源仅表示单值标记最近一次作者更新。更多用法见 `development_cli run --help` 和 [作者接口设计](docs/adr/0004-skill-context-invocation-and-authoring-direction.md)。

原创扩展还可以通过独立的 `SGS_STRATEGY: StrategyPackage` 同版发布策略知识：`recommended_policies` 按稳定武将 ID 提供可选默认策略；`cognition` 中的技能级贡献按稳定 `SkillId` 发布、可随公开授予/失去移植，武将级贡献用 `CognitionContribution.for_general(...)` 绑定公开稳定 `GeneralDef.id`，表达跨技能联动。实验组合根把已解析 bundle 构建成同一不可变公共认知索引并注入所有通用与推荐策略；推荐算法可以替换，但不能在工厂内静默裁剪公共认知，需要消融时使用 `StrategyBundle.without_cognition(...)` 只移除指定贡献。`CognitionContext` 只包含当前决策者的合法 `Observation` 与类型化查询上下文。`ActionValueQuery` 可评估完整的主动技/自定义动作，`TargetResponseQuery` 以 `[0,1]` 估计目标对一次提议用牌的响应风险并在覆盖时替换通用公开手牌数代理，`PlayerAssessmentQuery(..., "survival")` 以 `[0,1]` 风险估计影响通用策略保留己方防御牌，`BehaviorSignalQuery` 可基于基线之后的公开事件发布带角色似然和公开来源的 `BehaviorEvidenceEstimate`。推荐策略只决定合法选项的偏好，规则执行器不会导入或调用策略包。示例见 [cao_cao_strategy.py](experiments/original_designs/cao_cao_strategy.py)、[dong_zhuo_strategy.py](experiments/original_designs/dong_zhuo_strategy.py) 与 [guo_jia_strategy.py](experiments/original_designs/guo_jia_strategy.py)。

扩展在同一进程内运行，**不是不可信 Python 代码的安全沙箱**。

## 架构

```text
    原创武将 / 卡牌规则         策略程序
            │                    │
      作者 SDK / 领域 Effect    Observation / ChoiceView
            │                    │
       RuleSession + 递归效果解释器
                    │
              游戏状态内核
                    │
       语义轨迹 → 重放 → 实验分析
```

规则定义合法性和结算，策略只在可见的合法选项中决策，实验分析消费轨迹而不改变规则。每局由显式 `RuleSession` 管理规则配置和领域台账；一次性提交授权、稳定触发身份、正常终局与故障中断均由共享机制处理。
规则执行器不导入策略层；技能级认知、跨技能认知与推荐策略分别按稳定 `SkillId` 和公开武将 ID 绑定策略包版本，可按实验 manifest 替换或消融。

完整计算模型和权限边界见 [ADR-0007](docs/adr/0007-unified-effect-interpreter-cutover.md)。

## 文档

- [文档导航](docs/index.md)：按用户、作者及开发者任务找到对应资料。
- [项目目标与 MVP 验收](docs/goals.md)：为什么开发这个项目，什么才算完成。
- [MVP 推进表](rulesets/standard-military/ROADMAP.md)：当前状态、关键路径及剩余工作。
- [规则符合性与正式准入](docs/coverage-gate.md)：证据要求、覆盖台账和门禁。
- [规则语义基线](docs/adr/0005-bahamut-2018-historical-baseline.md)：项目选定的历史参考，不代表现代版本。
