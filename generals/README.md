# 武将类目录

这个目录在 `src/sgs` 模拟器包之外。一名武将在自己的模块里就是一个继承 `sgs.rules.sdk.General` 的类：元数据、技能触发、视为牌、修正和主动技都写在同一个类里。不要把技能拆回平行函数表。

作者入口在 `sgs.rules.authoring`：主要写法是在类体内声明命名的 `Skill`，再以它绑定方法。也可用独立装饰器声明单能力简写；两者编译到同一不可变 `SkillDef`。处理器首参注解为 `BoundPlayer`，不再接收显式 `SkillContext`、`RuleContext`、`ViewContext`、`PlayerId` 或 `instance`：

```python
from sgs.rules.authoring import (
    BoundPlayer,
    CardZone,
    General,
    OncePerTurn,
    SelectedCards,
    SelectOwnCards,
    Skill,
)


class Example(General):
    id = "example.active"
    name = "示例武将"
    faction = "群"
    max_health = 4

    use_skill = Skill("示例技能", id="example.skill")

    @use_skill.active(
        offer="示例技能：弃置一张手牌，然后摸一张牌",
        when=lambda self: self.is_play_phase(),
        parameters=SelectOwnCards(
            prompt="请选择一张手牌",
            zones=frozenset({CardZone.HAND}),
            key="discard",
        ),
        limit=OncePerTurn(),
    )
    async def use(self: BoundPlayer, selected: SelectedCards) -> None: ...
```

这是接口示意，`example.*` 不是内置内容。`Skill(name, *, id=None, description="", tags=())` 的显示名必填，稳定 `id` 可选（缺省编译为 `<武将id>.<属性名>`）；`description` 是作者技能描述，`tags` 只接受 `SkillTag` 值。标签只是冻结的规则分类元数据，`LOCKED` 并不会让框架自动选择、提交或扣次；强制发动、次数与决定能否取消是分开的规则维度。编译输出 `SkillDef(id, display_name, description, tags, capabilities)`（`name` 是 `display_name` 的读写别名属性），其中 `capabilities` 按声明顺序保存触发/修正/视为/主动各项，旧的分类查询属性从同一元组派生。一个 `Skill` 只能绑定一个类属性，不能跨类/别名复用或在类创建后追加方法；同 `id` 的冲突显示名或两个 `Skill` 声明会在编译时拒绝。

单能力文件可使用下表的独立装饰器简写。同 `id` 的简写与一个 `Skill` 对象可在迁移期合并，元数据取 `Skill`。二十三名内置武将现均以 `Skill` 对象 + 对应 `@*_skill.trigger()/view_as()/modifier()/active()/target_rule()` 声明，稳定 ID 与夹具行为不变。各类能力各有固定契约：

| 能力（独立简写） | 作者方法 | 运行时授予 |
| --- | --- | --- |
| `@trigger(skill, name, timing, *, priority=0, limit=None)` | `async def handler(self: BoundPlayer, event: ...)` | 真实 Invocation 权限；`self` 可读取实际角色、组合行动并在关闭后失效；`limit=OncePerTurn()` 在机会前检查计数，显式提交时扣次 |
| `@view_as(skill, name)` | 同步 `def provider(self: BoundPlayer, use: str) -> Iterable[VirtualCard]` | 只读 grant 绑定；返回 `VirtualCard(name=..., materials=..., use=...)`，运行时统一附加有效技能来源与实例 |
| `@modifier(skill, name)` | 同步零参数 `def modifier() -> ModifierSpec \| Iterable[ModifierSpec]` | 编译时求值一次并冻结，无对局或角色 `self` |
| `@active(skill, name, *, offer, when, parameters=None, limit=None)` | 单个 async handler：无参数为 `(self: BoundPlayer)`，有 `parameters` 为 `(self: BoundPlayer, selected: SelectedCards)` | 框架以只读绑定检查拥有者/grant/次数/`when`/可选项；参数在提交前选择 |

旧的 `@active_offers`/`@active_execute` 双方法和接收显式上下文或 `(self, offer)` 的签名已从公开作者接口移除，编译器要求上述注解与参数个数。只读 `BoundPlayer` 尝试 `draw`/`confirm` 等行动或决策会抛 `InvocationClosedError`；只有真实触发或已提交的主动 handler 能修改状态。低层 `RuleContext`/`SkillContext` 仅保留在 `sgs.rules.domain`，不再是作者入口。

新增一名武将：新建一个模块写一个类，在 `generals/__init__.py` 导入并将类加入 `ExtensionPackage.from_generals(...)` 的清单。装载器只通过包的 `SGS_EXTENSION` 取得编译结果，摘要覆盖本目录全部 `.py`；改类源码就会产生新内容锁。类方法不应把对局数据存进方法 `self`：次数用绑定角色的 grant 作用域计数器/`OncePerTurn`，持续规则用静态修正，临时信息用事件与局部标记。技能应读取实际技能拥有者，而不是假定仍是原始武将。

当前二十五名武将是**开发夹具与参考池类**，只实现下列范围；不是正式规则包或已冻结的完整标准版参考池：

| 类／模块 | 真实武将技能 | 夹具内已实现 | 明确未实现或边界 |
| --- | --- | --- | --- |
| `CaoCao`／`cao_cao.py` | 曹操「奸雄」「护驾」（完整参考类） | 「奸雄」以 `@trigger(DAMAGE_AFTER.where(...))` 在活体伤害后可选取得此伤害管道牌对应的全部实体牌：经只读 `damage_channel_cards` 取得当前处理区多材料或判定区具体牌，再以受信 `obtain_damage_channel_cards` 复验当前伤害事实与实时牌区并移入手中，共享用牌收尾只弃置仍在处理区的剩余材料；「护驾」以 `@response_assist` 在需要 `USE`/`PLAY` 【闪】时令其他魏势力角色按行动座序决定是否提供实体或依法转化【闪】，材料与转化仍归提供者、逻辑使用/打出归曹操，拒绝继续下一名、不递归协助，无提供者不伪造牌并可回退自有【闪】 | 标准/標〖奸雄〗、〖护驾〗与完整曹操定义均已有 `ready_for_freeze` 证据；界限突破的摸牌分支与护驾其他版本不合并，仍非正式覆盖 |
| `GuanYu`／`guan_yu.py` | 关羽「武圣」 | `@view_as` 同步 `(self: BoundPlayer, use)`：普通主动提案限于出牌阶段，把手牌或装备区红色非【杀】实体牌视为【杀】使用；正式响应或其他牌强制的回合外使用结合 `view_as_context` 处理，运行时附加来源技能与授予实例 | 官方完整牌名/版本范围；仅只读 provider，不自行行动 |
| `ZhangFei`／`zhang_fei.py` | 张飞「咆哮」 | `SkillTag.LOCKED` 静态 `@modifier` 返回冻结 `ModifierSpec`，令拥有者使用【杀】无次数限制，不改变【酒】或其他牌的限制 | 其他版本与未来非锁定技失效交互 |
| `SunQuan`／`sun_quan.py` | 孙权「制衡」「救援」 | 「制衡」为 `@active`：出牌阶段限一次（`OncePerPhase()`，按具体阶段实例），提交前从手牌/装备区选至少一张，接受后扣次数并记 `committed`，handler 以 `discard_selected` 弃置、摸等量并自动归因；「救援」以 `@recovery_rule` 对另一吴势力角色用【桃】救援主公的回复量 +1，真实身份初始化仅主公保留该印制主公技 | 其他版本与正式覆盖 |
| `XiahouDun`／`xia_hou_dun.py` | 夏侯惇「刚烈」 | `@trigger` 接收 `DAMAGE_AFTER.where(...)`：仍存活、为本次伤害目标且实际伤害大于0的拥有者获得机会（无来源伤害仍可判定）；进入后 `(self: BoundPlayer, event: Damage)` 以 `await self.invoke(...)` 显式询问并提交/拒绝，惰性判定；非红桃时由存活来源在弃两张手牌或受1点伤害中择优，无来源跳过该步，来源不足两张手牌时只能承受伤害 | 标准/標武将定义与〖刚烈〗已有 `ready_for_freeze` 证据；其他版本与正式覆盖未冻结 |
| `HuangGai`／`huang_gai.py` | 黄盖「苦肉」 | 单一无参数 `@active`：出牌阶段可反复选择，无次数限制；框架写 `committed`→`started` 后失去 1 点体力（非伤害），濒死获救后在同次发动继续摸两张，确认死亡则停止 | 标准/標条款与生产正反例已建立 `ready_for_freeze` 证据；其他修订版本不合并 |
| `ZhouYu`／`zhou_yu.py` | 周瑜「英姿」「反间」 | 「英姿」在摸牌阶段主体（`DRAW_PHASE_BODY`，实际摸牌前）可选应用仅本阶段有效的临时 `draw_count +1` 数值 RuleEffect，阶段末撤销，仍服从改为 0；「反间」出牌阶段限一次，目标选花色及周瑜的一张隐藏手牌，展示后由目标获得，进入其手牌后花色不同则周瑜造成 1 点普通伤害，支持拒绝不扣次与阶段实例重置 | 外部花色改写〖红颜〗等未来修正；其他版本及正式覆盖 |
| `ZhenJi`／`zhen_ji.py` | 甄姬「倾国」「洛神」 | 「倾国」以 `@view_as` 对正式使用或打出【闪】的请求，把标准/標版本限定的黑色手牌视为【闪】，经共享 `CardRequest` 进入生产响应窗口，装备区黑牌不参与该版本转化；「洛神」在自己准备阶段开始可选发动，判定黑色时取得判定牌并可继续，红色时弃置并结束，判定牌保留在公开处理区直至实际归属决定 | 其他版本与正式覆盖 |
| `HuaTuo`／`hua_tuo.py` | 华佗「急救」「青囊」 | 「急救」以 `@view_as` 在拥有者回合外（`BoundPlayer.in_own_turn()` 为假）把手牌或装备区红色且非【桃】的实体牌视为【桃】用于 `USE`，经共享 `CardRequest` 参与生产濒死救援；「青囊」以 `@active` 在出牌阶段限一次，经 `SelectOwnCards` 预选一张手牌、`discard_selected` 支付弃牌后从 `BoundPlayer.players` 枚举存活受伤角色，并以绑定恢复行动择一回复 1 点体力（单目标自动执行） | 界限突破等其他版本另审，见[回合边界实测](../tests/test_s0_turn_scope_evidence.py) |
| `HuangYueYing`／`huang_yue_ying.py` | 黄月英「集智」「奇才」 | 「集智」经共享只读 `CARD_USE_OPENED` / `CardUseOpened` 在拥有者正式使用非延时锦囊牌时可选摸一张，覆盖实体、生成及无懈嵌套使用；「奇才」为锁定静态修正，以 `TRICK_DISTANCE_LIMIT_KEY` 令拥有者使用【顺手牵羊】【兵粮寸断】时无距离限制，经只读 `RuleQuery` 同时约束提案与提交复验 | 仅 standard/標；其他版本、未实现锦囊、他人作用域与正式覆盖 |
| `DiaoChan`／`diao_chan.py` | 貂蝉「离间」「闭月」 | 「离间」为出牌阶段限一次主动技：从手牌或装备区弃置一张牌，经共享目标合法性查询选择两名不同且合法的男性角色 A、B，由 A 经统一生成牌请求对 B 使用无实体牌的【决斗】；该使用沿用共享 `UseCardRequest`、解释器与 `CardUse` 台账，不消耗实体【决斗】。「闭月」仅在拥有者自己的结束阶段开始触发，显式询问并提交/拒绝，接受后摸一张牌 | 标准/標〖闭月〗、〖离间〗与貂蝉武将定义均已有 `ready_for_freeze` 证据；测试以本地纯目标规则按 `sn=125`【空城】条件验证 A/B 过滤与提交复验，标准诸葛亮完整武将（含观星）仍属独立未完成义务 |
| `LvBu`／`lv_bu.py` | 吕布「无双」 | 单一锁定技 `@modifier` 返回两个 `ModifierOp.SET 2` 的冻结修正：`slash_evade_count` 将抵消【杀】的方式改为依次使用两张【闪】，`duel_slash_count` 将【决斗】循环改为固定两张【杀】序列；两个独立同名授予都应用替换而不累加为三。共享查询计算后，【杀】为各存活目标冻结要求，【决斗】在无懈窗口前冻结双方要求，中途失去授予不重写已生效要求 | 〖无双③〗在 becoming 目标后窗口与同窗授予／撤销的精确排序仍待来源裁定；其他技能、转化响应与正式规则文本未冻结 |
| `MaChao`／`ma_chao.py` | 马超「马术」「铁骑」 | 「马术」以锁定静态 `@modifier` 提供拥有者至其他角色 -1 的有向距离修正，与候选距离/装备修正相加后下限 1；「铁骑」在拥有者使用的【杀】指定目标后按目标可选判定，红判经类型化 `ResponseRuleModifier` 仅禁止本次对该目标结算中使用【闪】（包括【八卦阵】虚拟响应），随该目标 Slash 效果结算撤销；黑判、拒绝、撤销或同席另一目标条目不会误封 | 仅 standard/標 可选判定条款；界/1V1 等版本分离，不扩张完整官方修正器键表 |
| `SiMaYi`／`si_ma_yi.py` | 司马懿「反馈」「鬼才」 | 「反馈」以 `DAMAGE_AFTER.where(...)` 在每次实际受到伤害后可选发动，从伤害来源的手牌、装备区或判定区取得一张牌；隐藏手牌只显示不透明位置选项，装备/判定区使用公开面标签，拒绝、无来源或无牌不移动。 「鬼才」以 `JUDGMENT_BEFORE_RESULT.where(...)` 在任意角色的判定结果确定前可选发动，仅从自己的手牌选择与当前判定牌同名的实体牌，经 `replace_judgment_card(...)` 受信动作复验后将替换牌送入处理区、原判定牌送入弃牌堆；最终结果及八卦阵等后续牌效读取最终牌面 | 仅 standard/標 文本：反馈不含“1点伤害”限制，鬼才限手牌且同名；界/1V1/國-標等允许其他牌的版本不合并。标准/標司马懿及两技能均有 `ready_for_freeze` 证据，仍非正式覆盖 |
| `ZhangLiao`／`zhang_liao.py` | 张辽「突袭」 | `@trigger(DRAW_PHASE_START_SECOND.where(...))` 仅在拥有者自己的摸牌阶段开始时❷且至少一名其他存活角色有手牌时可选发动；接受后以临时数值 `RuleEffect` 将本阶段额定摸牌数改为 0，按当前回合行动顺序选择至多两名有手牌的其他角色（至少一名），逐一以不透明暗置手牌选项取得各一张并记录真实移牌归因；拒绝不扣次不设修正，阶段结束撤销修正 | 仅 standard/標 摸牌开始时可选的「改为0、至多两名各一张」条款；界/3V3 的 X 数版本、1V1 版本与未标（標）旧条目的其他时机不合并 |
| `GanNing`／`gan_ning.py` | 甘宁「奇袭」 | `@view_as` 在主动出牌上下文中把手牌或装备区的黑色非【过河拆桥】实体牌视为【过河拆桥】；共享区域锦囊提案、提交复验、目标选择和普通结算路径复用统一解释器 | 仅标准/標「一张黑色牌当【过河拆桥】使用」条款；不转化其他锦囊或牌名，其他版本未合并 |
| `SunShangXiang`／`sun_shang_xiang.py` | 孙尚香「结姻」「枭姬」 | 「结姻」为 `@active`：出牌阶段限一次，实际弃置两张手牌并选择一名存活已受伤男性角色，该角色与自己各回复 1 点体力（满体力一方不产生实际回复）。「枭姬」以 `@trigger(CARDS_MOVED.up_to(...))` 按本次原子移牌事件中从拥有者装备区移出的实体牌数提供可选机会，每次接受摸两张，拒绝即停止该事件的后续机会；同一批失去两张装备可发动至多两次，真实制衡整批弃牌与白银狮子替换均走统一路径 | 仅 standard/標 文本；界、1V1 的回复分支、國-標及其他版本分离；已有 `ready_for_freeze` 证据，尚非正式覆盖 |
| `LuXun`／`lu_xun.py` | 陆逊「谦逊」「连营」 | 「谦逊」以锁定 `@target_rule` 提供纯目标禁止，只排除【顺手牵羊】【乐不思蜀】的合法目标；「连营」以 `@trigger(CARDS_MOVED.where(...))` 在拥有者一次原子移牌后失去最后手牌时提供可选机会，接受摸一张，拒绝不摸，无阶段/回合限次 | 仅标准/標 静态谦逊与失去最后手牌摸一张的连营；其他版本与完整目标改写机制不在内；已有 `ready_for_freeze` 证据，尚非正式覆盖 |
| `LvMeng`／`lv_meng.py` | 吕蒙「克己」 | `@trigger(PHASE_BEFORE_START.where(...))` 仅在拥有者弃牌阶段开始前，且本回合出牌阶段未使用或打出逻辑【杀】（含火杀、雷杀与转化杀）时可选发动；接受后在当前已开启的开始前窗口调用 `skip_current_phase` 跳过弃牌阶段，不生成弃牌阶段起止边界，手牌保留并在之后正常进入结束阶段、收束回合；拒绝照常弃牌 | 仅标准/標「弃牌阶段开始前」可选跳过条款；其他版本与正式覆盖仍分离 |
| `LiuBei`／`liu_bei.py` | 刘备「仁德」「激将」（完整参考类） | 「仁德」在拥有者出牌阶段且存在其他存活角色时可重复发动：预选至少一张手牌，提交后选择一名其他存活角色，用 `give_cards` 原子交出；按具体阶段累计给其他角色的牌数，首次从 `<2` 跨到 `>1` 时回复 1 点体力，满体力不储存，新具体阶段重置。「激将」在并非因回应激将/勤王而需要“使用”或“打出”【杀】时发动：出牌阶段主动选取合法目标，按当前回合行动座序询问其他存活蜀势力角色是否打出一张实体或依法转化的【杀】；拒绝继续下一名，接受后用 `complete_assisted_use` 走共享 `SlashCardRule`，材料/转化归帮助者、逻辑使用与次数限制归刘备，无人提供不伪造用牌；两个入口共享具象阶段【杀】次数且终局后不移动 | 标准/標〖仁德〗、〖激将〗与完整刘备定义已就绪；其他版本差额与正式覆盖仍分离 |
| `XuChu`／`xu_chu.py` | 许褚「裸衣」 | `@trigger(DRAW_PHASE_BODY.where(...))` 仅在拥有者自己的摸牌阶段主体（实际摸牌前）可选发动；接受后先应用本阶段额定摸牌数 -1，再应用至 `TURN_BEFORE_END` 槽位 7 前的 `DamageRuleModifier(+1)`，仅对使用者为拥有者且来源效果为【杀】（普/火/雷三面）或【决斗】的伤害生效；拒绝不应用任何修正 | 仅标准/標 可选 -1 摸牌与杀/决斗本回合 +1 伤害条款；界/3V3 跳摸牌亮三牌、1V1 与國-標版本及未标（標）旧裸衣时机不合并 |
| `GuoJia`／`guo_jia.py` | 郭嘉「天妒」「遗计」 | 「天妒」以 `@trigger(JUDGMENT_RESULT.where(...))` 在拥有者自己的判定结果确定后可选获得最终判定牌；「遗计」以 `DAMAGE_AFTER.where(...).up_to(...)` 按伤害点数提供可选机会，接受后经 `view_deck_top` 私有查看并移入处理区，再以 `select` 选择分配方案并经 `give_viewed_cards` 把两牌真实交给角色，拒绝或牌堆不足不伪造移动 | 标准/標天妒、遗计与完整郭嘉定义已有 `ready_for_freeze` 证据；其他版本和正式覆盖仍分离 |
| `ZhugeLiang`／`zhuge_liang.py` | 诸葛亮「观星」「空城」 | 「观星」在拥有者准备阶段开始可选发动，按存活角色数上限 5 经 `view_deck_top` 私有查看牌堆顶，再以 `select_cards` 选择顶牌及底牌顺序并经 `place_viewed_cards` 实际排列；「空城」为锁定 `@target_rule`，经共享 `TargetQuery` 禁止空手拥有者成为逻辑【杀】（三实体面）或【决斗】目标 | 标准/標观星、空城与完整诸葛亮定义已有 `ready_for_freeze` 证据；其他版本和正式覆盖仍分离 |
| `DaQiao`／`da_qiao.py` | 大乔「国色」「流离」（完整参考类） | `@view_as` 把拥有者手牌或装备区的一张方块牌（非实体【乐不思蜀】）视为逻辑【乐不思蜀】；共享延时锦囊提案/提交与判定阶段通过持久逻辑牌名保留【乐不思蜀】身份，用于判定区验证、重复目标检查与后续判定。「流离」以 `CARD_TARGET_BECOMING` 窗口在成为【杀】目标时可选发动：选自己攻击范围内的合法目标并以受信 `transfer_card_target` 一次弃牌、替换当前目标条目并按当前回合起点稳定重排；非距离目标限制（如〖空城〗）实时复验，新条目取得自己的 becoming 机会，重复目标保留独立条目并各自结算 | 标准/標〖国色〗、〖流离〗与完整大乔定义已有 `ready_for_freeze` 证据；其他版本、其余目标增删/同时机排序与正式覆盖仍分离 |
| `ZhaoYun`／`zhao_yun.py` | 赵云「龙胆」 | `@view_as` 在主动或受限请求上下文中把【闪】视为普通【杀】使用，并把实体【杀】/【火杀】/【雷杀】视为【闪】打出；复用共享 `SlashCardRule`、`CardRequest` 与 `CommitCard` 归因 | 其他技能、跨版本措辞与正式规则文本 |

已实现的行为只依赖 `sgs.rules.sdk`、`sgs.rules.domain` 与公共 contracts，不直接访问 `GameRuntime`、牌区或事件 payload。编译后的触发与主动 handler 在运行时收到 `BoundPlayer`（实际角色身份 + 当前 `SkillContext` 权限），作者不接收或转发 `SkillContext`。触发与只读绑定可读 `id/name/hp/max_hp/alive/hand/equipment/counter/card/skill`、`is_play_phase()`／`is_current_player()`／`in_own_turn()` 与按座次排列的全部角色只读代理 `players`；`used_or_played_in_phase(names, phase=...)` 读取该回合具体阶段已记录的正式使用/打出历史（不写状态），触发谓词可使用类型化 `DAMAGE_BEFORE`／`DAMAGE_AFTER`／`PHASE_BEFORE_START`／`PHASE_START`／`PHASE_END`／`DRAW_PHASE_START_SECOND`／`DRAW_PHASE_BODY`／`TURN_AFTER_START`／`TURN_BEFORE_END`／`TURN_END` 事件模式，行动包括 `damage/recover/draw/discard_hand/discard_selected/judge/confirm/choose_one` 等，且只有 `PHASE_BEFORE_START` 窗口中的拥有者可通过 `skip_current_phase` 跳过当前阶段；`PlayerRef` 是稳定引用，代理不能重绑，Invocation 关闭后读与行动均抛 `InvocationClosedError`。`@view_as` 与 `when` 收到的绑定没有行动权限，只用于同步读查询。

主动技统一由 `@active` 声明入口、只读可用条件和参数。有 `parameters=SelectOwnCards(...)` 时，运行时先在无 Invocation 权限的阶段询问并验证参数，接受后扣声明次数、写 `committed`，再进入 handler；`discard_selected` 只执行已选牌，不重新询问。可选参数的显式空选择写 `declined`，不计次。无参数主动技被选中即声明发动，直接写 `committed` 后进入 handler。`started/completed` 仍仅表示处理器进入/返回；提交后失败不回滚次数。`confirm` 仍是普通是非询问，不提交发动。真实触发 handler 可用 `await self.invoke(prompt, accept_label=..., decline_label=..., key=...)` 在已启动的同一 Invocation 上记录决定：声明了次数时 `True` 先扣对应计数再写 `committed`，`False` 只写 `declined`、不扣次；也可确定发动时直接同步 `self.commit_skill()`。决定只能记录一次；grant 失效、Invocation 结束、重复决定或已提交主动 handler 再决定被 `RuleViolation` 拒绝。触发还可声明 `limit=OncePerTurn()`：框架在写机会前跳过已耗尽该 grant 计数的触发；`invoke` 接受或 `commit_skill` 时先写 `used_this_turn` 状态（归因同一 Invocation）再写 `committed`，拒绝、普通 `confirm`、只观察返回或无决定均不扣，提交后失败保留计数。该计数与同名主动 `OncePerTurn` 共用；运行时在 `set_phase_context` 进入新回合 id 时自动清除所有玩家上一回合的计数（不要求新回合角色是技能拥有者），夹具 `reset_turn_state` 仍可显式清零。它不是正式全量次数规则。触发 handler 不经这些原语时不会伪造 `committed`/`declined`，提交后抛错保留提交并写 `failed`。低层 `SkillContext` 另有 `decline_skill()`。「刚烈」的机会前资格由 `@trigger` 第三个参数 `DAMAGE_AFTER.where(...)` 声明，谓词只读且看到不可变 `Damage`；非目标、无来源、零伤害或已死亡不作为机会，其他玩家或刚烈自身造成的伤害不会凭空记录第二次机会。刚烈的已接受分支按 `opportunity→started→committed→completed` 记录，拒绝分支为 `opportunity→started→declined→completed`，决策位于 `started` 与对应决定之间；这是夹具行为，不冻结官方次数或时效。当前 `OncePerTurn` 的计数由引擎按回合标记自动过期，夹具循环也传入唯一 turn id；这仍不是完整次数规则引擎。

规则侧选择可使用已落地的统一 `SelectionSpec[T]`，不必为每种技能再手拼 `ChoiceOption`/`Subset`。它仍是只读通用值／己方牌首段：数量 `Exactly(1)`、`Between(1, 2)`、`AtLeast(1)`、`AtMost(2)`；`.where(predicate)` 在策略看到选项前过滤元素；`.where_group(predicate)` 或 `.where_group(SameBy(key))` 对完整已选元组做规则侧关系校验，多个关系按 AND；`optional=True` 的 `None` 是显式取消，与选到空元组不同。在已进入的 handler 中：

需要私有查看、排列或分配牌堆顶牌时，在活动 handler 中 `await self.view_deck_top(count, message=...)` 会将当前牌堆顶 `count` 张扣置入处理区并仅向该拥有者显示牌面；随后可用 `await self.place_viewed_cards(top=..., bottom=..., message=...)` 按给定顺序置于牌堆顶/底，或用 `await self.give_viewed_cards(((card, recipient), ...), message=...)` 将指定牌交给存活角色。三者经统一解释器与共享牌堆不足规则执行；牌离开处理区后清除私有视野，跨发动复用或不属于本次私有观看的牌在移动前拒绝。标准/標〖观星〗与〖遗计〗是公开示例。

```python
from sgs.rules.authoring import Between, select_cards

cards = await self.select(
    select_cards(self.hand, count=Between(1, 2), prompt="选择至多两张手牌", key="pick")
)
if cards is not None:
    await self.draw(len(cards), message="按选择数量摸牌")
```

`self.select` 仍要求真实 Invocation，决定归当前技能与本次发动；它只返回规则侧解出的 `tuple[CardId, ...]`（或可选 `None`），不自动弃牌/摸牌/提交。`select_cards` 只以公开牌面文字和不透明句柄呈现选项。普通可信值用 `select(values, prompt=..., label=..., detail=...)`。同一空间可作主动提交前参数：`@skill.active(..., parameters=select_cards(lambda owner: owner.hand, count=Exactly(1), prompt=...), limit=OncePerTurn())`，handler 第二参写 `selected: tuple[CardId, ...]`；预检只读 grant、不足最小候选不生成 offer，策略取消记 `declined` 不扣次，接受后才按原路径扣次和进入 handler。旧 `SelectOwnCards`/`SelectedCards` 保留。

关系约束目前只由引擎解码时校验，不剪枝选项、不向策略公开结构化关系解释；忽略关系的采样会被可记录地拒绝。还没有依赖选择、完整 `self.hand.red`/`self.others.alive` 集合或 Cost；不要把这些提案写成现有语法。`tests/test_newer_generals.py` 已加入真实一将成名2012 荀攸原版「智愚」非官方单技能探针，它使用 `Skill`、typed trigger、显式提交和另一玩家的嵌套决定，但未实现奇策或界修订；[较新武将夹具清单](../docs/proposals/newer-general-fixtures.md)列明已验证与待实现部分。

完整设计、未实现项与边界见 [可语义组合 DSL 提案](../docs/proposals/semantic-composability-dsl.md)（后续选择、费用、转化、规则查询与账本方向，均非现有语法）与[第一版作者 DSL 方向草案](../docs/proposals/authoring-dsl-draft.md)、[ADR-0002](../docs/adr/0002-general-as-a-class.md)、[ADR-0004](../docs/adr/0004-skill-context-invocation-and-authoring-direction.md) 和 [无名杀参考记录](../docs/references/noname.md)。进程内导入只适用于可信代码，不是沙箱；这些夹具不计正式覆盖。
