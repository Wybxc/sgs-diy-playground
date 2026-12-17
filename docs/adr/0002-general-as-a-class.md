# ADR-0002：一名武将就是一个类，武将内容位于模拟器之外

- 状态：接受，首个纵向切片已迁移；正式参考池未完成
- 日期：2026-12-17
- 关联：[ADR-0001](0001-complete-mvp-goal.md)、[ADR-0003](0003-domain-operations-and-typed-settlement.md)、[架构说明](../architecture.md)、[无名杀参考记录](../references/noname.md)

## 背景

最初的夹具把武将拆在多个地方：`fixture/generals.py` 只有姓名、势力和技能 ID，`fixture/skills.py` 的函数表另有全部技能代码，`fixture/package.py` 再手工把两部分拼起来。它可运行，也通过了扩展装载测试，但对新增一名武将并不内聚：作者要在多个表之间核对 ID、显示名和实现，改动一个技能还要理解不属于该武将的文件。这种拆分是测试夹具的组织方式，不应成为正式武将的作者接口。

## 决定

### 1. 一名武将在仓库中占一个类

正式作者接口是 `sgs.rules.sdk.General` 的子类。一个类同时声明武将自己和**它拥有的全部已实现技能**：

```python
class ZhangFei(General):
    id = "standard.zhang_fei"
    name = "张飞"
    faction = "蜀"
    max_health = 4

    @modifier(PAOXIAO, "咆哮")
    def paoxiao(self) -> ModifierSpec:
        return ModifierSpec(...)
```

技能的各种能力都是这个类上的具名方法，用装饰器说明其角色：

| 装饰器 | 方法职责 | 编译后的规则值 |
| --- | --- | --- |
| `@trigger(id, name, timing, priority=...)` | `async`：响应一个规则时机 | `TriggerSpec` |
| `@view_as(id, name)` | 返回可把哪些实体牌视为哪张逻辑牌 | `ViewAsProvider` |
| `@modifier(id, name)` | 同步零参数，编译时求值一次并返回一个或多个修正说明 | `ModifierSpec`（冻结） |
| `@active(id, name, *, offer, when, parameters=None, limit=None)` | 唯一 `async` handler；声明可用条件/提示与可选参数、次数 | `ActiveSpec` |

同一技能 ID 的声明归为一个技能；显示名冲突、错误的首参注解、错误的同步/异步形式、参数与第二参注解不符、非 callable `when`、无行为的技能、重复的视为或主动能力会在编译时失败。原先的 `@active_offers`/`@active_execute` 双方法及显式上下文参数已移除（2026-12-17，详见 ADR-0004 §10）；运行时 handler 的 `self` 是 `BoundPlayer`，不是编译期类实例。编译由 `General.compile()` 一次完成，输出不可变 `CompiledGeneral`（`GeneralDef` 与 `SkillDef`）。运行时的规则簿仍只消费这些值，不导入或实例化武将类。

`ExtensionPackage.from_generals(...)` 是内容包的简洁入口：作者只交类，编译器派生技能表、武将表及其引用关系，不再维护平行的 `SKILLS`、`GENERALS` 登记表。

### 2. 所有武将放在 `generals/`，它不属于模拟器包

顶层 `generals/` 位于 `src/sgs` 之外，每个非 `__init__` 模块一个顶层 `General` 子类：

```text
generals/
  __init__.py        # 声明并导出本内容包的 SGS_EXTENSION
  guan_yu.py         # GuanYu：武圣
  zhang_fei.py       # ZhangFei：咆哮
  sun_quan.py        # SunQuan：制衡
  xia_hou_dun.py     # XiahouDun：刚烈
  README.md          # 作者约定与当前实现口径
```

模拟器的 `engine`、策略、轨迹与武将 SDK 都不知道这些具体类名。夹具组合代码只提供可信内容目录的位置；通用装载器计算该目录全部 Python 源码的摘要，在摘要作用域模块名下导入并读取 `SGS_EXTENSION`。新增、替换或删除一个武将类不需要改引擎、规则簿或模拟运行器。

同一份源码重复装载时复用摘要命名模块，因此类编译出的绑定方法与内容包保持结构可比较，`ContentRegistry` 的幂等规则继续成立；源码字节变化会得到不同模块名和不同锁，旧快照不被污染。

### 3. 类只描述内容，不在实例属性里保存对局状态

每个类在编译时实例化一次，仅用于把技能方法绑定到 `self`。类实例不是本局武将：体力、次数、标记、装备、身份、临时技能仍由 `GameRuntime`/`GameState` 按授予实例保存。技能方法不得把可变的跨决策数据放进 `self`，否则会破坏同内容多局隔离。持续修正由编译时冻结的 `modifier` 结果表达，回合内次数使用运行时计数器。

这不是安全沙箱。武将扩展仍是可信 Python 源码；隔离不可信生成策略与 Worker 属于后续 S1。

## 本次没有宣称完成的事

- 当前六个类是**非官方双人夹具**的消费者，只覆盖已测试的简化情形。例如孙权的君主技救援不在该夹具范围内；不能把这些类当作标准版完整技能实现或正式参考池。
- 本条决定落地时，技能方法仍直接使用运行时对象与夹具规则操作。后续 [ADR-0003](0003-domain-operations-and-typed-settlement.md) 先迁移到领域操作，去除了对引擎运行时及 fixture 模块的直接依赖。随后 ADR-0004 的新作者接口与本次六将完整迁移取代了早期 `RuleContext`/`ViewContext` 注入签名；领域语义仍是非官方夹具配置，不等于正式 SDK 已冻结。
- 顶层目录当前服务于仓库内可信内容及测试装载；wheel 的正式内容打包、外部插件发现和签名分发尚未定案。
- 选择本结构不等于对无名杀数据结构的逐行移植。无名杀是重要机制参考，见 [参考记录](../references/noname.md)。

## 未采用的方案

- **继续维护若干平行登记表**：每加一名武将需要多处同步，正是本次要消除的问题。
- **每个技能单独注册，再以装饰器向全局表追加**：导入顺序影响内容，且一名武将仍散在马赛克式注册块中。
- **让运行时扫描 `General.__subclasses__()`**：结果依赖进程内已导入了哪些模块，不满足内容快照可复现；因此由显式内容包导出。
- **把类实例当对局中的武将对象**：会给规则带来未记录的隐式可变状态，也让同一内容无法安全用于多局和重放。

## 后果

作者新增武将只需增加一个类并加入内容包的显式清单；引擎保持通用，装载器保持通用。代价是作者 API 必须承担自动绑定的签名约定、错误信息与文档责任；当正式规则需要动态授予、技能组合、继承或可撤销修正时，应扩充 SDK 语义并加测试，而不是让武将类回写运行时内部集合。
