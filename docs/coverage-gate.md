# S0.6 覆盖台账与正式实验准入门禁

实现：`src/sgs/experiment/admission.py`；CLI：`uv run sgs-gate`；测试：`tests/test_admission.py`。

## 当前事实

- 从候选 manifest 派生 **130 条义务**：43 个按牌名归并的卡牌规则（其来源仍列出全部 160 张实体牌 ID）、25 名武将、40 个技能、6 条八人身份局模式义务，以及 16 条结算／修正器／计数义务（12 timing、2 modifier、2 counter）。状态是 `candidate-not-locked`，不是冻结规则。
- 候选台账 `rulesets/standard-military/s0/coverage.candidate.json` 有 0 条覆盖声明。夹具中的四个真实武将类、57 张真实牌面副本和可重放对局都不计入正式覆盖。
- `uv run sgs-gate` 当前输出 `status: blocked`、退出码 1：130 个 `MISSING_COVERAGE` 与 `RULESET_NOT_FROZEN`。`mode`、`timing`、`modifier`、`counter` 的**候选义务清单**已经存在，所以不再报告类别缺失；但候选文本与当前切片机制没有正式运行时实现证据，仍全部未覆盖。
- 因此 S0.6 是“门禁机制已落地、真实规则尚未通过”，不是 S0.6 或 MVP 完成。
- 2026-12-19 的 `review.draw-refill` 候选证据试点（独立约束检查、反事实变异见证与真实摸牌路径测试）只记录为可复核候选证据，仍不加入台账；门禁保持 `blocked`、`required=130`、`covered=0`。
- 2026-12-20 在 `review.draw-refill` 之外已有十六项新增候选证据：`review.response-permission-conflict`（`modifier:composition-and-conflict`）、`review.dynamic-grant-phase-lifecycle`（`timing:dynamic-skill-membership`）、`review.nullification-chain-evidence`（`timing:nullification-and-invalidity`）、`review.terminal-absorption-evidence`（`timing:death-and-terminal`）、`review.damage-finalization-evidence`（`timing:damage-windows`）、`review.dying-window-evidence`（`timing:dying-interruption`）、`review.trigger-order-evidence`（`timing:trigger-order`）、`review.card-use-window-evidence`（`timing:card-use-windows`）、`review.multi-target-insertion-evidence`（`timing:inserted-and-multi-target`）、`review.chain-evidence`（`timing:attribute-and-linked-chain`）、`review.modifier-scope-evidence`（`modifier:official-keys-and-scope`）、`review.identity-setup-evidence`（`mode:eight-player:initial-setup`）、`review.identity-death-terminal-evidence`（`mode:eight-player:terminal-victory`）、`review.delayed-judge-membership-evidence`（`timing:delayed-trick-judgment`）、`review.turn-round-boundary-evidence`（`counter:turn-phase-lifecycle`）与 `review.counter-grant-scope`（`counter:grant-instance-scope`）。它们均含独立约束检查、反事实见证和真实生产路径测试并由 CI 运行；终局证据区分终局吸收、真实规则故障与非终局参与者死亡，伤害最终化证据区分前窗顺序、防止、`damage.finalized` 禁用边界、体力零下界与连环实际扣减，连环证据进一步区分扣体力时点读取资格、主伤害结算后才启动、当前回合锚点参与者捕获、实际扣减传播、来源/性质/牌/技能保持、逐目标重置不递归及后加连环保留，修正器作用域证据区分活座环距离、来源进攻坐骑/目标防御坐骑方向性与最低为一、全部印刷武器范围/攻击距离比较和诸葛连弩仅解除拥有者【杀】上限，濒死窗口证据区分首窗座序、回应者续窗不回绕、桃与自救酒资格及救援牌因果弃置，触发顺序证据区分当前回合角色锚点、离场角色后继锚点、死者排除与每名存活角色一次机会（不裁定角色内官方类别顺序），用牌窗口证据区分目标子集规范顺序、效果帧父子与目标顺序、材料从手牌到处理区再到弃牌堆的因果时点及逆序提交无副作用拒绝（不涵盖无懈／响应／动态目标变化），多目标插入证据区分嵌套死亡先于外层后续目标、死亡目标跳过而存活目标继续、提交清单保持及材料结算，八人身份开局证据区分角色算术、主公体力、四张发牌守恒与公开/私有投影，身份死亡证据区分即时终局先于清理奖惩、独存内奸例外、反贼奖励、主公杀忠臣弃牌与白银狮子恢复，判定阶段成员证据区分起始集合按最后置入优先、嵌套移除跳过与过程中新增留待下回合，轮次边界证据区分初始轮 0、座次最小额定回合跨轮加一、同轮保持与额外回合不移动额定游标，同名授予实例证据区分同角色同名触发技能独立提交、独立限次与作者计数、单实例撤销不释放他实例、重新获得新身份和跨回合独立过期（不涵盖标记归属清理）。候选审阅台账共 61 条记录（含未通过/证据不足状态），仍不修改 manifest 或候选台账；门禁仍为 `blocked`、`required=130`、`covered=0`。
- 本轮同时纠正了候选审阅台账中两条仍指向旧模拟原型同名测试的无懈证据引用，改绑到生产 `TrickCardRules` 测试并新增独立生产证据；原型输出仍不计入规则符合性覆盖。
- `review.draw-refill` 已补上此前缺失的生产分支：两堆合计不足时发布一次 `game.draw` 并通过统一解释器进入吸收性 `GameDraw`，不移动或重洗牌、不虚构胜者、不继续外层结算；真实八人开发对局和确定性重放均通过，Trace-first 报告将平局与决胜终局、capped 分开。该候选证据仍不改变冻结状态或正式门禁。

## 判定规则

`evaluate_admission(catalog, ledger)` 汇总全部问题，不因发现第一个缺口而提前返回。只有没有任何问题时报告才是 `admitted`：

1. 规则集状态必须为 `frozen`；候选状态明确阻止正式准入。
2. 必须存在 `REQUIRED_FACETS` 的全部义务类别：`card`、`general`、`skill`、`mode`、`timing`、`modifier`、`counter`。候选清单已提供各类别的候选义务（身份模式是 S0.3 纯契约候选，结算等是 S0.5 待决清单）；有类别不等于有已冻结、已实现语义。
3. 台账的 `ruleset` 必须匹配目录名。
4. 台账的 `catalog_digest` 必须匹配当前义务清单的规范化 JSON SHA-256。义务 ID、类别、标题、来源或目录版本变化都会使旧台账失效，必须重新评审，不能复用旧证据。
5. 每个义务 ID 至多一条声明；未知 ID、空实现引用、缺失或空白的测试引用均被拒绝。
6. 每项义务必须由有效声明覆盖。缺失、无测试引用或实现为空的条目都出现在 `missing` 中。报告统计探明的声明数量，但只要有任一问题，状态仍是 `blocked`。

调用 `report.require()` 会在未准入时抛出 `ExperimentNotAdmitted`，携带完整报告；准入时正常返回。这对调用者是不可覆盖的条件。当前尚无正式规则运行入口，夹具 `sgs-demo` 不是正式实验，故意不调用该门禁；以后新增正式运行、批量模拟或 MCP 运行接口时必须先调用它。

## 台账格式

```json
{
  "schema": "sgs.coverage-ledger/1",
  "ruleset": "standard-military",
  "catalog_digest": "<规范化义务清单的 SHA-256>",
  "entries": [
    {
      "requirement": "这是一个格式示例，不是现有覆盖声明",
      "implementation": "实现符号或源码位置",
      "tests": ["pytest 测试节点 ID"]
    }
  ]
}
```

候选台账没有虚构任何条目。`Catalog digest` 校验的是规则义务版本，不校验实现文件内容；未来冻结版本还应把实现包摘要与测试运行报告绑定进来。当前门禁是**静态完整性检查**：它校验证据声明是否齐备、对应哪一版义务，不执行测试，也不证明声明真实或规则语义正确。CI 必须实际运行所列测试；人工评审仍对技能文本、交互和规则正确性负责。不能把这个门禁当作形式化验证或安全性证明。

## 下一步

1. S0.1–S0.5 锁定来源、卡牌效果文本、身份局模式、参考技能与结算契约，把候选义务变成真正 `frozen` 清单；候选 loader 到时扩展或替换为严格冻结清单 loader。
2. 每实现一项正式规则，在对应测试通过的 PR 中填写实现与测试证据；仅当 CI 有通过记录才可合并。
3. S2–S4 的正式模拟和分析入口统一调用 `report.require()`；夹具与干预实验走独立标记，绝不混入正式数据。
