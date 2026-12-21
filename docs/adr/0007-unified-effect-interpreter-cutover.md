# ADR-0007: 统一领域效果解释器与受控终局

## 状态

已决定并完成生产校验/模拟主路径切换（M0–M2）。取代「普通领域 coroutine
直接调用 Runtime，再由各规则实现重复检查终局」的临时做法；保留既有规则
审阅、测试和类型化结果。作者侧的计数、技能决定、持续规则效果和终局入口
已迁为类型化 Effect；预提交的一次性授权与局内归属复验也已落地，正式规则
准入仍因规则集未冻结保持阻塞。

## 决策

规则程序以 `async def` 编写并通过 `await` 请求类型化 Effect。只有一个
one-shot `Driver`，它拥有父程序和解释器委派的子程序帧栈：

- 解释器返回显式的 `Immediate`、`Delegate` 或 `Stop`，不允许返回任意
  coroutine 让驱动层猜测。
- 全局步骤预算在每个 Effect 请求处累计，不因进入子解释帧而重置。
- 普通异常失败时关闭所有帧并原样传播；真实故障不会被伪装成规则结果。
- `Stop`/`StopExecution` 是正常、吸收性的终局控制结果。驱动层关闭全部
  剩余帧，不恢复任何父帧，也不再解释任何 Effect；`run_outcome()` 把
  `Completed` 与 `Terminated` 分开交给组合根。
- 触发 handler 的进入不是效果授权。可选触发必须在 `invoke` 或显式
  `commit` 形成真实语义状态转移后，才可请求会改变游戏语义的 Effect；
  只读查询、合法选择/询问与提交/拒绝决定仍可在准备阶段发生。共享解释器
  在实际执行边界拒绝未提交或已拒绝 invocation 的正式效果，避免调用点
  遗忘提交导致状态变化、次数绕过或统计漏报；不自动替作者提交，也不
  把提交后的失败倒回为未发动。
- Python `finally` 仍会收束资源与台账，但终局后的游戏操作由运行时权限
  边界拒绝；驱动层不会解释关闭期间尝试产生的 Effect。
- coroutine 关闭进入显式 unwind 权限：预算耗尽、取消、故障与终局闭合期间，
  结构性资源释放和诚实记录仍可完成，但新的游戏语义写入或 Effect 请求被
  统一拒绝；原始异常保留，真实 finalizer 异常不会被伪装成终局。
- 死亡不是终局。参与者离场、材料转移、目标或资格变化由相应操作的
  类型化前提和集中复验处理，不引入无区别的 `is_valid`。

## 效果与权限

公开领域操作收敛为可由规则程序 `await` 的 Effect；现有
`Action`/`BoundAction` 保留声明、描述和可用性语法，实际执行变成一次
受解释器复验的请求。解释器可以在同一 `Driver` 中委派可信领域子程序，
这些子程序可递归产生 Effect，并持有仅在其帧恢复期间有效的可信内核
能力。计数、技能提交/拒绝、持续规则效果和终局提交都经同一请求路径；
作者直接调用内核写方法或规则效果台账会被 `RuntimeAuthority` 拒绝。
`SkillContext` 暴露的 `card_uses` / `resolutions` 也是只读视图，可变台账
只由私有领域访问器提供。纯查询继续通过只读作用域视图同步完成。

`Action` 是解释器内部受信原语的实现基类，不属于公开作者扩展点；它不再从
领域或 authoring 门面导出，解释器按精确类型清单授权，普通作者通过公开
领域 Effect、绑定玩家方法或普通 async helper 组合能力。`BoundPlayer.use_card`
生成携带具体技能授予来源的 `UseCardEffect`，由显式安装在 `RuleSession`
profile 中的选定规则包 resolver 执行完整生产 `use_card`；会话未配置
resolver 时失败关闭，不回退到夹具。类型化 `UsePermission`/`UseWaiver`
只由规则内容声明，策略不能注入；`SkillContext.use_card` 与解释器在提交
前复验调用归属、活动授予和具体用牌实例。

`@view_as` 提供者也在同一提交边界内复验：`CardRequest` 与
`UseCardRequest` 将操作、正式用途、强制上下文及因果标识封装为不可变
`ViewAsContext`，经只读 `BoundPlayer.view_as_context` 暴露给同步提供者，
并由 `CommitCard` 使用同一上下文重新查询规则来源。普通出牌提案只传递
主动上下文；明确豁免出牌阶段的外部请求传递强制上下文，因而不会靠删除
阶段检查把普通出牌一并放开。缺少上下文的旧只读查询保留原语义，伪造或
陈旧的提供结果仍在解释器授权下拒绝。

响应资格与数值次数分离：`RuleQuery.can_respond` 只读组合静态技能、启用
装备与临时 `ResponseRuleModifier` 的带来源贡献，返回类型化
`FORBID`/`PERMIT` 结果。否定优先于肯定，贡献排序只提供稳定归因；被禁
回应者不产生决定机会，也不取消同一窗口中其他合格回应者。动态
`grant_skill`/`revoke_skill` 与 `apply_rule_effect` 使用同一解释器路径和
具体授予/效果身份，来源失去不回溯取消已产生的独立效果。

未完成的 `CardEffect` 不再以 pending 冒充可继续参与结算：
`CardEffectStatus` 区分 `PENDING`、正常 `SETTLED`（含领域抵消）、终局
`TERMINATED` 与故障/取消 `ABORTED`；`ResolutionRecord.outcome` 同样保留
正常、终局与中断，schema v9 显式记录。已发生事实不回滚，未完成效果不会
再匹配为待结算目标，收束过程不触发新的规则事件或牌移动。

每局只有一个显式 `RuleSession`，持有选定规则配置、运行时内核和领域
台账。生产组合根创建它；测试只能显式选择自己的配置。禁止基于运行时
隐式属性或随机构造上下文切换 resolver。

可信解释器在 `CommitCard` 执行成功后，为该局登记一个一次性提交实例；
`CommittedCard` 只携带不参与相等性、表示也不暴露的私有实例引用，事实记录
本身仍可复制比较。`use_card` / `open_committed_use` 在打开后续结算前复验
所属局、操作者、逻辑牌与材料动作实例、提交钩子状态及是否已被消费，拒绝
跨局句柄、错误操作者、篡改或手工重建记录、已消费句柄和已执行提交钩子的
预提交牌。材料在嵌套后能否继续使用仍由对应操作的类型化前提复验，授权
成立不替代那些规则前提。无实体材料的生成牌经 `open_virtual_use` 在局内
登记可追溯的授权记录；这些权限属于运行中的一局，不进入持久轨迹。

## 迁移边界

先落地通用机器及原型测试，再整体切换生产入口、模拟/夹具和重放；
不长期保留并行生产解释器或兼容开关。现有必须保留的局部规则前提
(例如死亡角色不能继续响应、提交材料仍须在 `processing`) 不因统一终局
机制而删除；只删除仅用于传播全局终局的重复 guard。

## 证据与未决边界

- `review.draw-refill` 已连到独立约束检查和反事实变异见证，正式门禁仍
  因规则集未冻结保持 `blocked`（130 项必需、0 项正式覆盖）。
- `review.response-permission-conflict`（`modifier:composition-and-conflict`）
  与 `review.dynamic-grant-phase-lifecycle`（`timing:dynamic-skill-membership`）
  已连到独立约束检查、反事实变异见证、生产正反例和自然开发对局重放；
  它们仅证明所列窄约束，不冻结 manifest，也不改变 130/0 门禁事实。
- 预提交 `CommittedCard` 的局内一次性授权已通过生产 `use_card` 与
  `open_committed_use` 回归验证（`tests/test_precommit_authorization.py`）；
  虚拟生成牌记录局内授权。它是共享机制证据，不冒充正式规则覆盖，也不把
  尚未整合的牌面/多材料扩展计入覆盖。
- 引擎的可信内核边界不是 Python 沙箱；它约束正常规则作者路径，并用
  `RuntimeAuthority`、来源 token 和解释器帧权限阻止绕过共享入口的写入。

## 迁移前后基准（2026-12-19，CPython 3.12.9）

- 固定 `seed=1..16`、`max_phases=48`、`policy="structured"` 的生产开发批次，
  三次中位数：`fe80e1a` 0.8433s，当前 0.9411s（约 +11.6%）；两边 16 局均为
  `capped`。这是统一递归帧与权限校验的实测开销，未做专门优化。
- 50,000 次立即返回的纯 Effect 微观请求（单 handler）：`fe80e1a` 7.67ms
  （0.15µs/请求），当前 21.74ms（0.43µs/请求）。
- 真实 16 局「灯契师」开发实验含报告和 92MB 轨迹写出共 6.60s；当前环境未安装
  PyPy，只验证了 CPython 3.12.9。先保证单一解释语义与可重放正确性，不据
  此基准擅自优化。
