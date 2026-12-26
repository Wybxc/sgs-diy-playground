# 八人 MVP 的可复核证据

按[目标 §9](goals.md#9-mvp-边界与验收)逐项核对。验收针对固定规则环境下可运行、可追溯的实验流程。策略仍是带偏好的启发式，未经独立准入的 DIY 对局保留开发标记。报告中的角色身份、手牌、决策与策略解释只供离线分析。

## 先跑一遍

在对应源代码仓库运行。使用尚不存在的输出目录。第一组检查当前工作区的已审发布和覆盖回执，第二组生成一份新数据并追加分析。

```sh
uv sync --locked --all-groups
uv run python -m experiments.verify_rule_evidence --check
uv run sgs-rules-audit --check
uv run sgs-gate

uv run sgs-study run --seed 1228201 --draft-policy first --output-dir /tmp/sgs-check
uv run sgs-study replay /tmp/sgs-check/1228201.trace.json
uv run sgs-study analyze /tmp/sgs-check --output-dir /tmp/sgs-metrics --metric experiments/metrics/first_play.py
uv run python -m experiments.verify_reference_archive evaluation
```

已有数据的归档检查与离线分析均不需要重走规则。重演使用原始随机结果与选择，必须切回对应提交。复跑策略则从独立新实例重新做决定，两者验证的问题不同。请记录实际 Git 提交，不要用最新代码覆盖历史报告。

## 六项验收

| 检查项 | 证据 | 如何发现退化 |
| --- | --- | --- |
| 固定规则与范围 | [历史版本裁决](adr/0005-bahamut-2018-historical-baseline.md)、[冻结目录和逐项依据](coverage-gate.md) | 当前快照是 `bahamut-2018.3-16.identity8.s0.1`，161 张实体、44 个牌名、25 名武将、40 项技能。修改目标、实现、来源或缺失执行回执须阻断 |
| 统一执行与可见性 | [统一解释器](adr/0007-unified-effect-interpreter-cutover.md)、[运行时测试](../tests/test_unified_effect_production.py)、[隐藏信息置换](../tests/test_public_observation.py)、[选将隔离](../tests/test_simulation_draft.py) | 逐人观察只暴露可见字段和本人的合法选择。换隐藏手牌、牌堆与身份后，等价观察应保持不变。不得从全知记录生成当时策略理由 |
| 完整生产结算 | [正式门禁](../src/sgs/experiment/admission.py)、[真实准入正反例](../experiments/verify_reference_smoke.py)、[失去伤害来源的实战复核](../experiments/results/trace_cases/dead_source/README.md) | 131/131 的执行回执绑定 782 项全责测试函数、138 项额外审阅函数，覆盖 1,124 个实际通过的用例。分支发现偏差应重开相应义务，历史候选与版本外玩法不能补计 |
| 基础通用及作者策略 | [Policy 协议](../src/sgs/strategy/sdk/policy.py)、[策略包与推荐组合](../src/sgs/strategy/content.py)、[身份信念](../tests/test_identity_belief.py)、[来源与作用域](../tests/test_author_strategy_scopes.py)、[威胁](../tests/test_public_threat_model.py)、[资源估值](../tests/test_public_resource_valuation.py) | 各席每局独立实例，版本绑定来源和参数。比较合法选项、实际选择、估计依据和未知动作。用相同规则、阵容与种子逐项消融，避免把某个策略的失误算成设计缺陷 |
| 自然对局、分析与配对 | [选将位置对照](../experiments/results/reference_draft/README.md#观测结果)、[主动资源支付](../experiments/results/voluntary_loss/README.md)、[代付与声明目标](../experiments/results/declared_assistance/README.md)、[原创规则测试](../tests/test_original_designs_mechanisms.py) | 逐局索引与摘要、首个分歧前的规则状态、私选与材料原始记录、独立留出及按种子区间。相同记录可追加新指标。比较条件和失败数必须与分析分母一致 |
| 正常失败语义 | [非法应答](../tests/test_simulation_production.py)、[解释步限制](../tests/test_production_effect_budget.py)、[记录异常](../tests/test_runtime.py)、[逐局超时与写入失败](../tests/test_supervised_batch.py) | 正常身份胜负、规则平局、触顶、非法策略、规则异常、其他运行异常各自分类。未产生可核对文件的任务单列，失败、无胜负及删失不能产生赢输样本 |

## 一份数据回答多个问题

固定 [f8d5eb5](https://github.com/Wybxc/sgs-diy-playground/tree/f8d5eb5) 的参考环境，留出 64 对。128 局均重演一致，109 局决胜，19 局触及阶段上限。主公第四或第五项的选择从 0/64 变为 27/64。只有 47 对两侧都决胜，不能把全体的胜率差解释成择优效果。

[保存的均匀臂分析](../experiments/results/reference_draft/evaluation/uniform/analysis.json.gz)可以直接回答下列问题。

- `win_rates` 按身份、座次和稳定武将 ID 分组，给出决胜分母和删失。描述性边际基线没有控制同局相关性。
- `skills` 分开统计实际机会、决策菜单和提交等阶段。没有记录或不适用不等于零发动。`resources` 追到摸牌、移牌、体力及归因，避免把“选择发动”当作受益。
- `survival` 与 `targeting_and_responses` 分开观察死亡、终点存活和被选目标。目标份额受距离和可选对象影响。`complexity` 给出实际询问、记录量及结算深度，不能等同于人的思考时长。
- [追加 first_play](../experiments/metrics/first_play.py) 在 1228358 发现 7 号至死没有主动出牌菜单，却收到 19 个其他询问。[原轨迹](../experiments/results/reference_draft/evaluation/uniform/1228358.trace.json.gz) #989、#992 是选择和支付无懈，#1350 跳过出牌，#1747 打出闪，#1862 死亡。只看主动频次会错过响应参与。

## 适用范围和后续

- 规则史料和跨版本判断按[来源与局限](references/bahamut-rules.md)复核。没有声称实现其他年份、文件外变体或全部商业规则。规则准入不会替代内容、策略和实验设计的独立验证。
- 由外部作者或 Agent 编写并版本化的 Python 策略共用公开观察和选择接口。当前没有通用的自动训练或最优策略证明。只让受信模块进入执行进程。逐局超时不能限制不可信程序的文件、网络和系统能力。
- [公开资源模型](../src/sgs/strategy/valuation.py)用本人的可见牌面、他人的公开手牌数等估计响应能力。尚未标定真实牌型概率，其他人的牌序、身份和选择不确定。仓储与协助邀请等动作存在未识别的估值，缺少个体估值的选将只提供抽样基线。单一胜率无法代表真人强度或普适强度。
- [作者指南](authoring.md)和[实验入口](experiments.md)包含扩展加载、验证、回放、对照和诊断。正式参考局禁用额外包。下一步优先把决策、支付和收益接入[离线图形回放](design-diagnostics.md)，再验证[不同内容环境](experiment-environments.md)和[规则与 AI 作者任务](proposals/author-workflow.md)。
