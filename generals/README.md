# 武将类目录

这个目录在 `src/sgs` 模拟器包之外。一名武将在自己的模块里就是一个继承 `sgs.rules.sdk.General` 的类：元数据、技能触发、主动技两半、视为牌和修正都写在同一个类里。不要把技能拆回平行函数表。

```python
from sgs.rules.sdk import General, modifier, ModifierSpec


class ZhangFei(General):
    id = "standard.zhang_fei"
    name = "张飞"
    faction = "蜀"
    max_health = 4

    @modifier(PAOXIAO, "咆哮")
    def paoxiao(self) -> ModifierSpec: ...
```

新增一名武将：新建一个模块写一个类，在 `generals/__init__.py` 导入并将类加入 `ExtensionPackage.from_generals(...)` 的清单。装载器只通过包的 `SGS_EXTENSION` 取得编译结果，摘要覆盖本目录全部 `.py`；改类源码就会产生新内容锁。类方法不应把对局数据存进 `self`，次数用 runtime 计数器、持续规则用编译时冻结的修正、临时信息用事件与标记。

当前四名武将是**非官方双人夹具**的类，只实现下列范围；不是正式规则包或标准版完整参考池：

| 类／模块 | 真实武将技能 | 夹具内已实现 | 明确未实现 |
| --- | --- | --- | --- |
| `GuanYu`／`guan_yu.py` | 关羽「武圣」 | 红色非杀手牌在允许时机当【杀】使用或打出 | 装备区材料等完整区域情形 |
| `ZhangFei`／`zhang_fei.py` | 张飞「咆哮」 | 修正拥有者的【杀】使用次数上限 | 正式规则的完整次数与卡牌交互 |
| `SunQuan`／`sun_quan.py` | 孙权「制衡」「救援」 | 仅「制衡」：出牌阶段限一次，弃置任意张手牌再摸等量 | 「救援」及装备区制衡不在夹具内 |
| `XiahouDun`／`xia_hou_dun.py` | 夏侯惇「刚烈」 | 受伤后可选发动、判定、非红桃来源二选一；仅手牌≥2时可弃牌 | 装备区弃牌等完整情形 |

这些类的方法只导入 `sgs.rules.sdk`、`sgs.rules.domain` 与公共 `contracts`，不直接访问 `GameRuntime`、牌区或事件 payload。编译后的触发方法收到绑定本次发动的 `SkillContext` 与类型化 `Damage`/`DamageEditor`，主动执行收到 `SkillContext` 与 `ActiveOffer`；`ctx.owner/instance/invocation` 自动绑定，领域操作默认归因到当前技能，作者不再手填 `source_skill` 或手工发布技能使用事件。发动结束后保留的上下文不能继续操作。当前仍传 `PlayerId`，`PlayerRef`、绑定 `self`、Action 等只是 [作者 DSL 方向草案](../docs/proposals/authoring-dsl-draft.md)，不是现有语法。弃牌、判定、摸回牌与伤害由领域操作统一校验和结算；语义仍是夹具配置，完整受控 SDK、动态技能组合与正式规则实现仍待 S1–S3。进程内导入只适用于可信代码，不是沙箱。

设计理由、未采用方案与参考边界见 [ADR-0002](../docs/adr/0002-general-as-a-class.md) 和 [无名杀参考记录](../docs/references/noname.md)。
