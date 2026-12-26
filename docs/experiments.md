# 实验使用指南

本项目采用 Trace-first 实验工作流：先运行自然对局并保存语义轨迹，再从同一批数据提取多个指标。只有需要对照、消融或反事实时，才追加相应模拟。

有两条使用同一生产执行器的入口。任意 DIY、策略包、固定座次等探索走 `sgs-dev`，记录为 `development-not-admitted`。要验证[准入门禁](coverage-gate.md)覆盖的历史参考池，用 `sgs-study`。规则准入对策略有效性、抽样设计、武将强度不作保证。

## 受检参考池

在源码仓库的同一提交运行。每次指定尚不存在的批次或报告目录，避免旧文件混入。

```sh
uv run sgs-study run --seed 1228201 --draft-policy first --output-dir /tmp/sgs-first
uv run sgs-study replay /tmp/sgs-first/1228201.trace.json
uv run sgs-study analyze /tmp/sgs-first --output-dir /tmp/sgs-first-report --metric experiments/metrics/first_play.py
```

- `run` 在读取参考包前及批次结束后检查已审发布、覆盖与本地全量测试回执。只允许该版本完整的 25 人包和自然随机身份，无外部扩展、指定武将、预设手牌、替换台账或规则覆写。每局保存文件及逐字节摘要，在 `study.json` 记录批次配置、版本、准入证据、选项、分配、策略解释摘要与逐局状态。每个 `--seed` 对应一局。全部正常终局返回 0，有删失或失败返回 1 并保留证据。输入错误、准入阻断或 I/O 错误返回 2，缺失索引的批次不可分析。
- 各席独立使用 `belief`。选将暂时没有武将估值，`--draft-policy first` 取菜单首项，默认 `uniform` 用每席独立的策略随机流在可见候选中等概率打破同分。固定 `--draft-seed`（默认 1228299），与游戏种子及座号一起派生。该流不消耗发牌或分配身份的随机数。主公先选可以改变其他席位候选。均匀选择不能解释为择优。
- `replay` 需要相同发布、测试回执和内容，使用存档的随机结果与合法选择重走生产执行路径，核对整份文档。支持原始 JSON 和 gzip。核对策略本身需按原提交和参数重新启动独立对局，再比较原始轨迹。失败局的流可能不完整。
- `analyze` 不重演，不需要旧发布可执行。它检查种子序列、相对路径、字节摘要、版本、选将、终局或删失状态，输出 `analysis.json` 和 `analysis.md`。归档是全知分析材料，含私选、手牌和身份。记录声明只供复核，不能认证来源或让外来文件自动取得准入。只加载显式指定且信任的分析模块，轨迹数据不得传给策略。

上例的 [first_play 分析器](../experiments/metrics/first_play.py)读取 `extensions.first_play.per_run` 各席第一次出牌菜单、首次有结束以外的操作、此前首个出牌跳过事件、死亡记录和其他询问数。用同一 `game_id` 下的 `seq` 查原始记录。仅分析可验证的决胜局，缺少菜单和被迫结束出牌分开，触顶也不补零。回合外能否响应或发动技能要另外检查。

## 开发命令入口

在仓库根目录运行：

```sh
uv run python -m sgs.simulation.development_cli --help
```

| 子命令 | 用途 |
| --- | --- |
| `run` | 批量运行固定种子的开发对局，保存轨迹与摘要 |
| `replay` | 从初始设置确定性重执行一局 |
| `analyze` | 只读分析已有轨迹，可追加自定义指标 |
| `compare` | 按 seed 对照两组已有轨迹 |
| `decision` | 按决策 ID 检查公开选项、实际选择、拒绝原因和事件定位 |

各子命令支持 `--help`。最小运行、分析和重放示例见 [README](../README.md#快速开始)。

### 批量运行与扩展加载

`run` 支持重复提供 `--seed`、指定 `--max-phases`、`--max-actions` 和全局 `--max-effects`、`--trace-dir`、`--summary`。`max_effects` 统计整局同一 Driver 解释的 Effect 请求（含嵌套结算，不在子程序重置）；耗尽时记为 `capped`、停止原因 `max_effects`，不当作失败或胜负，且重新解释前已关闭全部帧。不重复使用同一批次中的 seed，避免冲突。内置基线为 `uniform` 和 `structured`，通过 `--policy` 选择。

通过 `--extension <path>` 加载受信规则模块，使用 `--general` 指定八席武将的稳定 `GeneralDef.id` 或唯一显示名；同一扩展环境存在同名不同定义时必须使用稳定 ID，否则显式报歧义。运行清单与轨迹同时记录显示名和逐席 `general_ids`，重放、策略推荐和报告归因按稳定 ID。通过 `--strategy <path>` 加载策略包，`--strategy-policy` 控制应用方式：

- `recommended`：使用匹配武将的作者推荐策略；未匹配座位使用 `--policy`。
- `cognitive`：通用结构化认知策略。
- `belief`：组合身份联合信念和公共认知的通用策略。

重放必须使用相同的规则扩展、策略包与策略应用方式。策略来源和配置进入版本指纹；规则或轨迹 schema 不兼容时，不应把旧轨迹当作当前版本的有效重放证据。

### 不再交还控制的作者代码

给可受信的自定义模块试跑时，`--max-effects` 只能约束已经交还控制的代码。开发批量可选择每局独立进程和墙钟截止时间，包括 Python 启动、导入、策略、结算与临时文件落盘。需要全新的轨迹目录。

```sh
uv run sgs-dev run --seed 71 --seed 72 --extension generals --policy belief --draft --timeout-seconds 45 --max-phases 384 --max-actions 1000 --trace-dir /tmp/sgs-timed
uv run sgs-dev analyze /tmp/sgs-timed --json-out /tmp/sgs-timed-report.json --markdown-out /tmp/sgs-timed-report.md
```

父进程按种子运行，每个进程独立导入同一配置的受信模块。执行隔离不限制文件、网络、内存或创建子进程，不能用于不可信插件。墙钟受机器负载影响，不能代替确定性的阶段、行动和解释步预算。已审参考池的 `sgs-study` 无自定义代码入口，不使用这个选项。

- 限时模式自动创建 `supervision.json`。逐局 `trace_path` 相对此目录，未留下完整可核对轨迹的任务没有胜负、序号、伪造的空局或策略解释。截止时间到了记 `timeout`，工作进程启动失败或异常退出记 `worker-error`，轨迹缺失、字节校验或写入失败记 `recording-error`。继续处理其他种子。有失败时退出 1。若整个输出介质不可用，索引也可能无法写出，此时以非零退出和错误为准。普通开发命令写轨迹或摘要失败返回 74。
- 已有轨迹的 `invalid-policy`、`rule-violation`、`simulation-error` 各自保留。确定性步数耗尽为 `capped`。开发入口仅出现正常终局或触顶时返回 0，要看逐局分类才能判断是否有胜负。
- 分析整个限时目录以核对全体种子、文件摘要和状态。`supervision` 显示计划局数、已记录数、未记录种子和原因。`dataset` 只统计有轨迹的部分。没有一份完整轨迹、索引未完成、混入其他文件或摘要不符时拒绝出报告。单独打开一份轨迹只分析该局，不能得出原批次完成率。

### 使用参考池私下选将

```sh
uv run sgs-dev run --seed 1228201 --extension generals --draft --policy belief --max-phases 384 --max-actions 1000 --trace-dir /tmp/private-draft --summary /tmp/private-draft/summary.json
uv run sgs-dev analyze /tmp/private-draft --json-out /tmp/private-report.json --markdown-out /tmp/private-report.md
uv run sgs-dev replay /tmp/private-draft/standard-military-development-1228201.trace.json --extension generals
```

`--draft` 使用规则包本身的八人身份选将，和八个固定 `--general` 互斥。主公先从五项选，公开所选武将。其余七席各自拿到三个候选，全部选完才一起分配。每人只知道自己的非公开身份和自己的候选。未选中的主公候选可能回到后续分配。开局前需要已加载的合规池。已经固定座位和选将后才确定策略的 `recommended` 映射不可用于私选，加载策略贡献时显式用 `--strategy-policy belief` 或 `cognitive`。无作者策略时 `--policy belief` 为各席使用独立的身份信念、威胁和资源估值。默认同分首项带来[位置偏差](../experiments/results/reference_draft/README.md)。

离线全知分析的 `drafts` 与批量摘要的 `runs[].draft` 从当次选择的句柄追到稳定 ID，再对照归档池里的定义和实际分配差分。开局时分配的技能可能在之后失去，不能通过终局的技能反推最初选了谁。选将预算中断、字段缺失或分配不符时标明不可用，武将分组使用 `unknown-draft`。固定阵容和早期没有选将的轨迹沿用原有读法。完整归档含其他席位的候选和身份，不得传给运行中的策略。

### 从轨迹检查决策与比较

```sh
uv run python -m sgs.simulation.development_cli decision \
  traces/standard-military-development-7.trace.json 1

uv run python -m sgs.simulation.development_cli compare \
  baseline-traces treatment-traces \
  --expected-skill diy.user_design.cao_cao.mou_ci=other \
  --json-out traces/comparison.json --markdown-out traces/comparison.md
```

`compare` 不会重新模拟对局；只有符合比较契约的同 seed 轨迹才参与配对，不兼容场景与失败样本会单独报告。允许按对照设计改变内容版本与策略标签，而不能任意混合其他不同场景。更严格的场景分块实验通过下面的程序接口构造。

## 指标和报告

内置 Trace-first 报告包括：

- 身份、座次和武将分层胜负与显式基线；
- 技能漏斗（发动机会、提供、提交、失败）、分母及不可用原因；
- 资源流、伤害、治疗、目标与响应行为及技能来源；
- 决策参与、可见选项规模、结算复杂度和阶段/行动/Effect 预算截断诊断；`complexity` 同时给出无条件的 `resolution_nodes`（按 `frame_kind` 的系统结算帧，不受空监听器影响）和受稀疏窗口派发/监听器数量影响的 `events`、`invocations` 轨迹量，归类见报告 `metric_scope`；
- 原始轨迹中的事件、自动技能生命周期记录与决策定位。

`analyze --metric <path>` 加载受信 Python 模块导出的 `SGS_METRICS: Sequence[TraceMetric]`，对已有轨迹追加只读指标。报告记录逐局值、可用性原因、有限数值摘要、单位及证据定位，不要求重新运行模拟。

加载策略包的开发批次另附策略侧遥测：认知贡献、覆盖、fallback、未知动作、评分/理由与决策定位。这些是策略侧估计，并非规则事实，不应混同。

区分胜者终局、平局终局、预算截断、非法策略和其他运行失败；平局单列，截断/失败不计为胜负。分层描述中的池化座次胜率及相对座次基线的边际胜率，不是控制身份和阵容后的因果强度，也不意味着同局座位独立。

## 配对实验与科学性

选择明确的处理因素，例如是否启用某项技能、是否采用专属策略、其他座位是否获得某项认知，或仅将焦点席位的武将定义替换为参考角色。保持可控制的其余分配和版本一致；角色替换实验通过 `PolicyVariant.content` 在各臂固定不同内容包，并在报告中逐臂保存内容版本与每席实际稳定武将 ID。

`PolicyExperimentSpec(blocks=..., research_question=...)`、`PolicyVariant.block_policy_factory` 与 `balanced_identity_blocks(...)` 支持预声明合法身份/座次/阵容块，并在块内改变指定因素。主分析以每块一个预声明焦点座位胜负为单位，报告完整配对差、块级 bootstrap 区间、正常终局概率、平局/截断/失败数以及所有计划块的最坏/最好界。同 seed 不保证改变行动后的随机事件路径一致。

固定实验结果应记录代码、规则、策略与内容版本、分配、seed、预算、实际处理因素、纳入规则和重放证据。实验设计及实现仍有边界，不能据少量对局、单一策略的表现或认知调用次数直接宣布强度变化。

生产轨迹 `scenario.provenance`、批量摘要和实验报告现记录 `sgs.implementation-provenance/1`：核心引擎/领域解释器源码摘要、标准规则实现摘要、策略运行时摘要、目标牌堆摘要、目标牌表 manifest 摘要与状态，以及 trace/observation schema 版本；扩展内容仍由内容包 pin 绑定，策略包由策略 pin 绑定，seed/预算及业务 schema 在各报告顶层字段记录。带 provenance 的新轨迹在重放时严格复验实现与 schema，摘要变化会拒绝；缺少该字段的旧开发轨迹仍可确定性重放，但 CLI/API 标为 `legacy-unrecorded`，不能据此声称证明了同一实现版本。目标牌表状态当前仍为 `structure-locked-effects-pending`，该摘要只标识版本，不是冻结或准入证明。

## 可运行示例

原创曹操（`snapshot-2026-12-19-complete.1`）可经 `BoundPlayer.card(...).kind` 将手牌或装备区的装备牌视为【杀】，〖献刀〗引用标准〖奸雄〗定义；从 CLI 加载该规则时同时传入 `--extension generals --extension experiments/original_designs/cao_cao.py`，并用稳定 ID `diy.user_design.cao_cao` 选择角色（标准与原创曹操同场时显示名“曹操”会按设计报歧义）。未加载提供 `standard.jianxiong` 的规则包时〖献刀〗不会被提供，不会伪造技能。

```sh
uv run python experiments/run_cao_cao_experiment.py
uv run python -m experiments.run_strategy_comparison
uv run python -m experiments.run_mixed_cognition_experiment
uv run python -m experiments.run_candidate_substitution_experiment
```

对应的可复核报告：

- [曹操开发消融](../experiments/results/cao_cao_comparison/summary.md)
- [策略对照](../experiments/results/strategy_comparison/summary.md)及[预算敏感性探针](../experiments/results/strategy_comparison/budget_probe.md)
- [混合阵容认知补全配对](../experiments/results/mixed_cognition_experiment/summary.md)
- [单席候选角色替换配对](../experiments/results/candidate_substitution_experiment/summary.md)

现有实验样例是工具验证，并非正式平衡性结论，报告已按 `complete.1`（曹操认知 `@3`、董卓认知 `@2`）及各自记录的 observation/实现 provenance 生成。`cao_cao_comparison` 的 8 个固定种子 `structured` 开发游戏里，完整曹操 8/8 正常终局并实际发生 101 次【谋刺】手牌装备转化，无技能消融对照 3 局正常终局、5 局因阶段预算截断；截断不作输赢。`strategy_comparison` 为 11 变体 × 8 种子共 88/88 正常终局；`mixed_strategy_comparison` 为 5 变体 × 8 种子共 40/40 正常终局；`mixed_cognition_experiment` 为 64 个合法块、两臂 128/128 正常终局，块级配对差 −0.016、95% 区间跨零；`candidate_substitution_experiment` 在 64 个合法块中仅把焦点席位由标准参考曹操替换为原创曹操，两臂 128/128 正常终局，焦点胜 31 对 34、配对差 +0.047、95% 区间 −0.062 至 +0.141，同样没有稳定差异证据。上述只验证策略、内容替换、消融、配对分析与重放工作流。实际进展及剩余验收查看 [ROADMAP](../rulesets/standard-military/ROADMAP.md)。

存档报告和轨迹均绑定当次实现、配置与协议。v12 记录多来源技能标记，v13 在连续响应候选上增加[支付进度](authoring.md#连续响应的进度)。v14 增加 `general:<座位>`、`beside:<座位>` 和按实体 ID 索引的 `general_placements`，记录来源授予、名称与扣置。移牌事实在进出时携带相应元数据。观察协议 v3 仅对持有者揭示扣牌。v15 增加无主的 `warehouse:`、辎到实体宝物的映射 `containers`、装备进入序号 `equipment_serial`、当前实例 `equipment_instances` 和本阶段耗用 `equipment_charges`。入仓支付和耗用属于同一条差分。离开装备区时移除本次实例和对应耗用，阶段变化也清除耗用。移牌事件可含 `from_container`、`to_container`、`exchange` 和已在前窗登记的 `loss_marks`。观察协议 v4 只给当前获准的装备者查看辎的牌面，他人只能看对应装备与数量。交换经过处理区时没有装备者。原始移动中 `from_owner` 保持空值。只有辎离开时容器仍在装备区，才记录 `from_container_holder`。该字段用于追溯当时的装备者，用牌权限在移动前另行复验。

v16 用 `judge_placements` 按实体牌 ID 记录逻辑名 `name` 和原置入 `use`（预设局面可为空）。移动事件的 `from_judge` 和 `to_judge` 与状态差分对应。特殊使用从判定区进入处理区时保留这份关联，在弃置、取得等离开路径清除。闪电转入新判定区保留初次使用 ID，每次生效有独立的 `card_effect`。`delayed_trick.before_effect` 和 `delayed_trick.resolved` 的 `user` 为空，`player` 是当次目标，`placement_use` 仅作回溯。进入处理区后若终局截断，读者必须显示记录中的位置。

v17 的八人生产轨迹附带 `scenario.card_catalog`（按目标牌堆次序的实体 ID、名称、花色、点数、类别）和 `skill_catalog`（稳定 ID 到展示名）。只读工具可以脱离扩展源码解析牌面。读入时校验实体唯一性，并对有目标牌堆摘要的记录核对完整顺序和数值。摘要校验只能证明记录内部一致。展示名不参与规则，目录也不会进入策略观察。

[胜论的双材料无懈](../experiments/results/trace_cases/multimaterial_nullification/README.md)展示 `delayed_trick.resolved.nullifications` 的变化。每条按承诺顺序保存 `card_use.opened` 的用牌信息、`card_effect`、`effect_resolution`、`target_effect` 和最终是否生效。用 `materials` 查付款，旧 `card` 只标识首张。旧轨迹若只有单张摘要，不能假定实际只付了一张。

v18 在快照及状态差分中记录布尔值 `turn_scope_active`，与合法观察 `sgs.observation/5` 对齐。座次锚点 `current_player` 在回合开始与结束窗口都可能存在，而“回合内”条件只在[对应时段](authoring.md#区分当前座位和回合内条件)满足。读取旧记录时该字段未知。回合边界新增状态记录会改变后续序号，跨版本不能按相同序号配对。

`document_from_json` 可读取 v12–18，保留记录原版，不向历史快照补造仓廪、置入或效果 ID。执行验证仍要求当前 schema 与 provenance 匹配。历史五组 v12 对照保留原运行结果。复核旧版本请使用当次提交，研究新实现请在单独目录生成新批次。

[延时锦囊与原创胜论](../experiments/results/trace_cases/delayed_placement/README.md)提供 24 对跨实现回归的决策索引、四对完整轨迹和逐条检查命令。从 1227322 的胜论实例 16 可核对，一处多余的无懈询问怎样改变后续转化材料。该归档只允许明示的 v15 到 v16 初始结构迁移，正式门禁和普通配对要求不变。

[原始连续闪避样本](../experiments/results/trace_cases/partial_response/README.md)和[濒死救援样本](../experiments/results/trace_cases/pre_treasure/README.md)可直接读档。1227032 按原配置和旧策略重跑 v13，去掉唯一新增的响应进度后 2,836 条记录、终态和结果均与 v12 一致。这是语义差异检查，不代替同版本完整重放。

## 主动技的实际资源流

[单席对照](../experiments/plans/voluntary_loss.md)检验策略是否因看不见代价而多次付至濒死。可从空目录开始跑开发段，再任选一局离线复核。触顶或异常会保存结果并返回非零状态，保留全部配对记录。

```sh
uv run python -m experiments.run_voluntary_loss --stage development --output-dir /tmp/self-cost
uv run sgs-dev analyze /tmp/self-cost/traces/baseline/1228001.trace.json \
  --metric experiments/metrics/voluntary_loss.py --json-out /tmp/self-cost-observed.json
```

`--metric` 只加载可信的本地 Python 代码。[示例](../experiments/metrics/voluntary_loss.py)固定 4 号、技能 ID 与声明的顺序。更换研究对象时，向 `active_resource_report` 传自己的三项条件。它从决策和状态差分还原体力、实际摸牌及死亡，关联救援方、技能和决定号。身份与手牌证据只用于事后分析。旧菜单缺少步骤、同名触发嵌套造成歧义或缺少直接结算证据时返回不可观测及原因，不能按零次计入。一个决定可能同时给出多个入口，核对时使用同一决定内的动作标识。

先对照 `summary.json` 的 `first_difference`，再逐项看原始记录。分歧后的机会数已经受策略影响，不能把每个菜单当成一次独立实验，也不能只报减少了多少次死亡而略去损失的摸牌。

## 连续支付的实际代价

分析谁在为谁承担防御成本时，用 `sgs-dev analyze PATH --defensive-assistance` 对照[协助对照的完整样例](../experiments/results/defensive_assistance/README.md)。用 `--json-out` 保存每个提供者的询问、所选材料、移牌序号、实际承诺位置、调用及结算帧。如果一人拒绝而同一调用下另一人支付，`later_payment_seq` 指向后者的承诺。一笔付款可以对应多名先前拒绝者。按人次解释 `declined_then_covered`，按实际承诺解释 `committed`。这些字段能定位机制和策略疑点，无法直接说明是否最终避免了伤害。

可直接复核[已归档的八人对照和十份轨迹](../experiments/results/consecutive_responses/README.md)。种子 1227223 演示了为什么少一次询问不一定代表少一次受伤。

研究部分支付后是否仍直接受伤，先读[对照设计](../experiments/plans/consecutive_responses.md)。开发种子与独立评估分目录运行。以下命令从仓库根目录执行。

```sh
uv run python -m experiments.run_consecutive_responses --stage development --output-dir /tmp/sgs-pay-dev
uv run sgs-dev analyze /tmp/sgs-pay-dev/traces/baseline/1227032.trace.json --response-payments \
  --markdown-out /tmp/sgs-pay-dev/payments.md --json-out /tmp/sgs-pay-dev/payments.json
uv run python -m experiments.run_consecutive_responses --stage evaluation --output-dir /tmp/sgs-pay-eval
```

`analyze`、`decision`、`compare` 和 `replay` 支持直接指定 gzip 文件。前两项和比较只读存档，`replay` 仍要验证当前实现。连续支付诊断对 v12、截断、异常或无法核对的证据返回不可用。它只纳入第一次本人支付的合法菜单已实际出现、需连续支付两次且没有其他公开响应路径的窗口。没有候选而未询问的角色不在机会分母中，不能由此估计整局发动率。

核对支付时，程序进入具体目标的结算帧，匹配选择和真实提交的逻辑牌、实体材料及角色。同一帧直接子伤害事件下的体力变更、伤害防止与手牌或装备入弃牌堆分别记录。失去体力、连环传导、嵌套用牌或后续触发造成的其他损失不能都记作该次未完成响应的代价。输出中 `locator.seq` 为首次决策，`choices`、`commitments`、`health_seq`、`prevented_seq` 和 `direct_discards` 给出后续记录。完整支付也不意味着最终必然免伤。

`summary.json` 保存所有计划种子及两臂状态、轨迹相对路径和 SHA-256、具体策略参数、首次分歧、逐局观测、分层原始计数与按整局重抽的配对区间。首次分歧之前的所有记录（含身份分配、洗牌、发牌）必须相同，分歧本身必须是完全相同决策菜单中的不同选择。每一阶段对指定种子两臂逐条重执行。两侧都正常终局且可核对的种子才进入估计，不能把缺项当作零支付。

## 跨提交的规则回归

[郭嘉与董卓的两个反例](../experiments/results/trace_cases/dead_source/README.md)给出从干净提交生成两套输入的完整命令。用 `uv run python -m experiments.archive_rule_regression before/summary.json after/summary.json output` 在新目录归档。两批都须使用显式策略清单，轨迹使用各摘要旁的相对路径。工具检查配对内的相同初态、身份和策略配置，只允许引擎或规则实现指纹改变。它拒绝内容、牌堆、目标 manifest、策略包、协议或场景混杂，逐份应用状态差分再比较原始记录。

索引中的 `first_different_seq` 是最早不同的记录位置，事件的最终状态也可能使较早开启的记录发生差异。分歧后不能假定同序号仍指向同一动作。索引同时保存所有种子两侧的状态及未压缩哈希。只为记录、终态或结果发生变化的配对附带两份完整轨迹。它不计算强弱，不改变 `compare` 或正式实验的兼容性约束。
