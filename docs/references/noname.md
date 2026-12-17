# 参考记录：无名杀（libnoname/noname）

- 上游：<https://github.com/libnoname/noname>
- 核对日期：2026-12-17
- 核对提交：`b43bf309442cef2a75db2fa88076c5369f7cb999`（`main`；GitHub API 显示提交时间 2026-12-16T13:06:45Z）
- 上游说明：JavaScript／TypeScript、pnpm monorepo；仓库 API 标注 GPL-3.0。README 还提出保留出处、不要商用及遵守 GPL 3.0。这里仅记录阅读所得与设计取舍，**不复制无名杀源码**；若未来引入或改写其代码，必须先单独核对许可证与署名义务。
- 本仓库不依赖 Node、无名杀或其运行环境；它只是设计参考，不是规则权威文本来源。

## 实际核对到的结构

在上述提交中，内容集中在 `apps/core/character/`，按包分目录，例如 `standard/` 下有 `character.js`、`skill.js`、翻译、语音、插画索引等。快速检查可见：

- `character.js` 以数据条目描述武将身份：标识、姓名称谓、势力、体力、所持技能 ID 等。
- `skill.js` 以配置对象表描述技能，而不是一武将一类的继承体系。其官方文档 `docs/lib-skill-format.md` 将技能字段分成触发、主动、视为、规则修改等能力，例如 `trigger`／`filter`／`content`、`enable`／`filterCard`／`viewAs`、`mod`、`group`。

因此，我们的“一名武将就是一个 `General` 子类”是面向 Python 作者体验的独立设计，**不是**声称无名杀已采用同样的类结构。可借鉴的是它对能力边界的划分以及完整的事件机制。

## 值得持续参考的实现经验

1. **技能是按能力组合的声明单元。** 触发、主动、视为、持续修正可以同时属于同一技能，并有各自的适用条件与执行体。这与本仓库把一个类的多个装饰方法归并到同一 `SkillDef` 相契合；也提醒我们正式 SDK 需要支持同一技能的多种能力及组合，而非一种技能一个回调。
2. **发动条件、代价、效果、策略建议是不同层。** `docs/lib-skill-format.md` 将 `filter`、`check`、`cost`、`content` 区分，并给出 `cost_data` 传递结果；还列出 `ai`、语音、提示等表现字段。我们的 SDK 应只承载规则事实与选择，不把策略评分、语音或 UI 元数据塞进规则对象。
3. **触发窗口需要明确排序与动态成员规则。** `docs/game-event/trigger.md` 描述了收集常规、附加、临时技能与全局 hook，`firstDo`／`lastDo`／普通队列及优先级，`arrangeTrigger` 的待办／已完成队列，相关时机动态解析，以及对已创建触发队列的 `addTrigger`／`removeTrigger`。我们的切片已有快照收集、优先级及失去技能跳过，但正式 S1 仍需按 S0 冻结语义核对动态加入、插入结算、取消传播等边界；不能仅因无名杀这样做就当作官方规则。
4. **事件是有因果链的对象。** 同名文档说明技能触发事件与被触发事件、父链、`_trigger`、打断和取消之间的关系；`docs/game-event/` 另有生命周期、缓存、交互、关系等专题。这可作为我们后续检查“记录的是实际结算关系，而不只是日志文本”以及事件节点设计的对照材料，但不必复制其对象模型。
5. **内容高度可扩展也带来边界。** 无名杀允许内容与运行行为深度交互，历史上接口面很大。我们的正式方向是带版本和摘要的不可变内容快照、清晰规则与策略权限、可重放证据；不会因为参考其灵活扩展方式而放弃这些不变量。

## 后续查阅入口（上游仓库相对路径）

- `docs/lib-skill-format.md`：标准包 `lib.skill` 字段与示例，主动／触发／视为／`mod` 的说明。
- `docs/game-event/trigger.md`：触发收集、队列、动态增删、取消和因果链。
- `docs/game-event/content.md`、`eventHandlers.md`、`lifecycle.md`、`relationships.md`：结算内容和事件关系继续阅读的入口。
- `apps/core/character/standard/character.js` 与 `skill.js`：真实内容组织样例，仅用于理解机制与作者体验，不是本项目规则文本的替代证据。

当需要引用具体结论时，记录上游提交、文件路径与行号；上游演进后重新核对，不把本文件的概述当成永久不变的 API 承诺。
