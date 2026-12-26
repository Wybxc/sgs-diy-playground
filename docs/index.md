# 项目文档

文档按用途划分，避免将历史实现记录、当前进度和产品验收混为一谈。

## 开始使用

- [八人 MVP 验收证据](mvp-evidence.md)按交付目标定位可复现命令、归档数据和适用限制。

- [README](../README.md)：项目简介、快速运行、重放和原创能力示例。
- [实验使用指南](experiments.md)：运行、策略加载、轨迹分析、配对实验和自定义指标。
- [完整目标与 MVP 验收](goals.md)：长期产品要求、MVP 必须交付的能力和明确可延后项。
- [MVP 推进表](../rulesets/standard-military/ROADMAP.md)：可核查的当前状态与关键路径。
- [从设计问题回到八人牌局](design-diagnostics.md)涵盖回放验收、证据边界和后续实验迭代。
- [武将包、对局环境与条件性评估](experiment-environments.md)定义内容锁定、独立抽样与跨池对照的验收。

## 开发规则与原创扩展

- [规则与策略作者指南](authoring.md)：内容注册、作者 SDK、专属策略和公共认知的使用入口。
- [统一领域效果解释器](adr/0007-unified-effect-interpreter-cutover.md)：当前计算模型、可信执行边界、终局/中断及会话。
- [自动技能活动记录](adr/0008-automatic-skill-activity-records.md)：统一提交、领域效果与轨迹归因，移除手工使用日志。
- [授予归属的标记贡献](adr/0009-grant-attributed-mark-contributions.md)：多来源叠加、撤销/死亡清理与 Trace v12 快照。
- [一名武将一个类](adr/0002-general-as-a-class.md)：内容定义与作者接口的基本组织。
- [领域操作与类型化结算](adr/0003-domain-operations-and-typed-settlement.md)；[技能绑定与发动作用域](adr/0004-skill-context-invocation-and-authoring-direction.md)：领域及 SDK 设计演进。
- [原创扩展示例](../experiments/original_designs/)：从实际代码理解转换、响应规则、动态授权等通用机制。
- [作者 DSL 草案](proposals/authoring-dsl-draft.md)；[语义组合设计提案](proposals/semantic-composability-dsl.md)：设计方向，**提案不是已实现 API**。
- [规则 DSL 与 AI 作者任务](proposals/author-workflow.md)及[外部功能差距复核](references/noname.md#2026-12-27-功能差距复核)提供后续场景和验收标准。

## 规则符合性与实验

- [历史语义基线决定](adr/0005-bahamut-2018-historical-baseline.md)及[来源台账](references/bahamut-rules.md)：版本选择、证据来源和已知限制。
- [目标规则集](../rulesets/standard-military/)：候选 manifest、结算规范、义务与证据。
- [覆盖台账与准入](coverage-gate.md)：正式实验的检查和失败条件。
- [130 项义务审阅映射](../rulesets/standard-military/s0/obligation-audit.md)：来源、规范、生产路径、全责证据、阻塞与正式门禁的机器可查摘要（不等价于正式覆盖）。
- [候选审阅记录](../rulesets/standard-military/s0/review-map.candidate.json)：已核对的窄约束、修复、偏差、缺失及不确定项，不等价于正式覆盖。

## 架构与历史

- [架构演进记录](architecture.md)：早期设计和切片实现。部分内容仍待与 ADR-0007 合并更新；如与最新计算模型冲突，以现行源码、ADR-0007 及回归测试为准。
- [MVP 完整性决定](adr/0001-complete-mvp-goal.md)：为何不以缩减被测规则换取表面上的实验完成。
- 重整之前的[长篇 README](https://github.com/Wybxc/sgs-diy-playground/blob/611102764b2e5da082e103f00ae5139323a26d0a/README.md)和[逐次开发记录](https://github.com/Wybxc/sgs-diy-playground/blob/611102764b2e5da082e103f00ae5139323a26d0a/rulesets/standard-military/ROADMAP.md)保留于 Git 历史，按需追溯，不再在入口反复追加。

## 文档维护

- README 面向新使用者，只讲现在能做什么、怎样运行、去哪里了解详情。不要把实验结果、策略参数、API 增量或逐次开发记录追加到 README；具体用法维护在作者/实验指南，当前进展维护在 ROADMAP，实验证据放在相应报告和测试中。
- ROADMAP 记录当前有效的状态与验收缺口，不追加逐提交流水账；详细证据放在对应规则台账、测试、ADR 和 Git 提交中。
- goals.md 与 ADR-0001 定义验收边界，不随实现进度而放宽。
- ADR 记录关键、稳定的设计决定；草案和候选规则明确标记未实现或未冻结。
- 开发局、候选证据、通过测试与正式规则准入必须明确区分。以实际 `sgs-gate`、提交及 CI 结果为准。
