# 武将类目录

这个目录在 `src/sgs` 模拟器包之外。一名武将在自己的模块里就是一个继承 `sgs.rules.sdk.General` 的类：元数据、技能触发、主动技、视为牌和修正都写在同一个类里。不要把技能拆回平行函数表。

下面是执行方法局部示意，省略了同一技能必需的 offer 声明与真实效果：

```python
from sgs.rules.authoring import (
    BoundPlayer,
    CardZone,
    General,
    SelectedCards,
    SelectOwnCards,
    active_execute,
)


class Example(General):
    id = "example.active"
    name = "示例武将"
    faction = "群"
    max_health = 4

    @active_execute(
        "example.skill",
        "示例技能",
        parameters=SelectOwnCards(prompt="请选择一张手牌", zones=frozenset({CardZone.HAND})),
    )
    async def use(self: BoundPlayer, selected: SelectedCards) -> None: ...
```

新增一名武将：新建一个模块写一个类，在 `generals/__init__.py` 导入并将类加入 `ExtensionPackage.from_generals(...)` 的清单。装载器只通过包的 `SGS_EXTENSION` 取得编译结果，摘要覆盖本目录全部 `.py`；改类源码就会产生新内容锁。类方法不应把对局数据存进 `self`：次数用 grant 作用域计数器，持续规则用编译时冻结的修正，临时信息用事件与标记。技能应读取实际技能拥有者，而不是假定仍是原始武将。

当前六个武将是**非官方双人夹具**的类，只实现下列范围；不是正式规则包或标准版完整参考池：

| 类／模块 | 真实武将技能 | 夹具内已实现 | 明确未实现或边界 |
| --- | --- | --- | --- |
| `GuanYu`／`guan_yu.py` | 关羽「武圣」 | 红色非杀手牌在允许时机当【杀】使用或打出；仍用只读 `ViewContext/PlayerId` 提供虚拟牌 | 装备区材料、绑定 self 迁移及完整时机 |
| `ZhangFei`／`zhang_fei.py` | 张飞「咆哮」 | 静态 `ModifierSpec` 修正拥有者的【杀】次数上限 | 正式规则完整次数与卡牌交互 |
| `SunQuan`／`sun_quan.py` | 孙权「制衡」「救援」 | 「制衡」：出牌阶段限一次；提交前从手牌/装备区选至少一张，提交并计次后用 `discard_selected` 弃置、摸等量 | 「救援」；offer 枚举仍用只读 `RuleContext`，不是完整官方交互冻结 |
| `XiahouDun`／`xia_hou_dun.py` | 夏侯惇「刚烈」 | `(self: BoundPlayer, event)`：显式确认、惰性判定、非红桃来源在弃两张手牌或受1点伤害中择优；仅手牌≥2时可弃牌 | 装备区弃牌、正式时机与收益 |
| `HuangGai`／`huang_gai.py` | 黄盖「苦肉」 | `(self: BoundPlayer, offer)`：可重复失去1点体力，非伤害；濒死获救后继续摸两张，死亡则停止 | 仍走旧主动入口，无提交前参数或 `committed` 记录；结果只作夹具语义 |
| `ZhouYu`／`zhou_yu.py` | 周瑜「英姿」 | 静态 `ModifierSpec` 为摸牌阶段贡献通用 `draw_count` 修正 +1，夹具摸牌阶段查询后摸三张；桃园等另计 | 正式摸牌阶段/完整技能交互；自身不是 `BoundPlayer` 主动方法 |

已实现的行为只依赖 `sgs.rules.sdk`、`sgs.rules.domain` 与公共 contracts，不直接访问 `GameRuntime`、牌区或事件 payload。编译后的新签名方法在运行时收到 `BoundPlayer`（实际角色身份 + 当前 `SkillContext` 权限），作者不接收或转发 `SkillContext`。可读 `id/name/hp/max_hp/alive/hand/equipment`，行动包括 `damage/draw/discard_hand/discard_selected/judge/confirm/choose_one`；`PlayerRef` 是稳定引用，绑定代理在 Invocation 关闭后读与行动均抛 `InvocationClosedError`，不能重绑到别的作用域。

`active_execute(parameters=SelectOwnCards(...), limit=OncePerTurn())` 时，运行时先在无 Invocation 权限的阶段询问并验证参数，接受后扣声明次数、记 `committed`，再进入 handler；`discard_selected` 只执行已选牌，不重新询问。可选参数的显式空选择记 `declined`，不计次。`started/completed` 仍仅表示处理器进入/返回；提交后失败不回滚次数。`confirm` 仍是普通是非询问，不提交发动。黄盖的旧路径、触发等并未获得这些记录。

旧签名仍可在迁移期接收显式 `SkillContext` 或 `RuleContext`，这属于兼容入口，不表示所有能力统一声明化。完整设计、未实现项与边界见 [作者 DSL 方向草案](../docs/proposals/authoring-dsl-draft.md)、[ADR-0002](../docs/adr/0002-general-as-a-class.md)、[ADR-0004](../docs/adr/0004-skill-context-invocation-and-authoring-direction.md) 和 [无名杀参考记录](../docs/references/noname.md)。进程内导入只适用于可信代码，不是沙箱；这些夹具不计正式覆盖。
