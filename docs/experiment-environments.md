# 武将包、对局环境与条件性评估

## 交付顺序

1. 保留[目标规则与参考池的完整验收](goals.md#9-mvp-边界与验收)。正式准入前可以用已有原创内容验证工具，开发局不得升级为正式样本。
2. [离线回放](design-diagnostics.md)优先打通从结论回到对局的路径。环境清单和版本摘要沿用同一份轨迹定位，不让界面维护第二套武将注册表。
3. 在已有内容上验证包组合、可配置抽样、策略交叉、相对基准和重放。先回答环境变化对原有设计的影响，再按缺失机制选取下一批内容。
4. 目标参考池实际准入后扩展可模拟武将包。优先覆盖现有样本缺少的角色定位、资源交换、反制和交互机制。使用用户原创设计、已有授权内容与独立合成样本。每个包独立声明适用范围，补齐生产路径、公开认知、策略适配与回放证据，未完成的组合单独隔离。

## 内容与抽样分离

- **内容包**回答能加载什么。沿用稳定的武将与技能 ID，锁定包名、版本、来源摘要、依赖、冲突和准入状态。支持独立注册、启停、按需组合与校验。同一锁定定义可被多个环境引用，重复引用不增加抽样权重。同名不同 ID 可共存，同一 ID 的冲突定义或版本须显式互斥，不由导入顺序决定。引用公共技能须保留唯一来源与依赖。
- **实验环境**回答谁有资格参战、如何入局和如何决策。锁定规则及适用版本、牌堆、模式、内容包、武将子集、选将与权重、身份和座次分布、阵容约束、策略及其版本、预算和随机流。校验合法分配与样本空间。保留已有默认运行方式，通用配置不硬编码具体扩展。
- **实际对局**记录规范化环境 manifest 与摘要、种子、实际分配、双方策略来源、实现版本、终局分类和原始记录定位。报告保留相同锁定信息。旧轨迹缺少环境时标明缺失，不用当前默认配置回填。已归档的输入可在匹配版本重放，版本漂移必须可检测。

## 运行第一个锁定环境

从仓库根目录按 [mixed.toml](../experiments/environments/mixed.toml) 的座次条件运行一局。换成 [private.toml](../experiments/environments/private.toml) 可以让八席在真实私选窗口用独立的随机流选择。两者同时改变了分配流程和候选条件，只能验证工作流。

```python
from pathlib import Path

from sgs.experiment.environment import Environment
from sgs.experiment.packs import PackCatalog, read_table
from sgs.trace.serde import document_from_json, document_to_json

root = Path("experiments/environments")
catalog = PackCatalog.read(root / "catalog.toml")
env = Environment.resolve(catalog, read_table(root / "mixed.toml"))
run, agents = env.play(env.plan.seeds[0])
document = document_from_json(document_to_json(run.trace))
assert Environment.from_lock(catalog, env.lock()).replay(document) == document
print(env.fingerprint, run.status, len(document.records))
```

[本地目录](../experiments/environments/catalog.toml)指向**受信的 Python 代码**。只加载显式启用的包、传递依赖及策略来源。锁和轨迹中没有加载路径。使用别人的目录、规则和策略前先审查代码。离线观弈只读取数据。

### 批量运行和复核

一次只用一个明确的本地目录。以下实验会保存原始记录。用新的工作目录，避免把旧批次的文件当成本次结果。

```sh
base=$(mktemp -d)
catalog=experiments/environments/catalog.toml
uv run sgs-env lock "$catalog" experiments/environments/mixed.toml -o "$base/lock.json"
uv run sgs-env run "$catalog" "$base/lock.json" --verify-replay --output-dir "$base/batch"
uv run sgs-env replay "$catalog" "$base/lock.json" "$base/batch/1228501.trace.json.gz"
uv run sgs-env analyze "$base/batch" --output-dir "$base/report" \
  --metric experiments/metrics/first_play.py --replay 1228501
echo "$base/report/evidence.html"
```

- `lock` 把 TOML 或 JSON 规范化，封存完整种子列表。`run` 和 `replay` 从显式的本地目录重新解析并比对环境。版本漂移须使用原实现或另起一个实验。碰到作者代码可能不归还控制时，先用[限时开发流程](experiments.md#不再交还控制的作者代码)排查。当前 `sgs-env` 只在单进程中运行可信内容。
- `run` 保存每局 `SEED.trace.json.gz`，索引 `environment.json` 最后写出。它列出未压缩 SHA-256、实际抽签、身份与武将、私选证据、分席策略、估值样本及终局类别。全局正常结束返回 0，存在触顶或失败返回 1。命令或完整性错误返回 2。无完整索引的目录不能充作完整结果。
- `--verify-replay` 在运行时用已保存的随机结果和决定重演正常终局与预算前缀，验证规则执行。它不重新向策略询问，也不证明当时的评分正确。失败局保留失败记录，跳过这种重演。
- `analyze` 不读本地包目录。按锁还原抽签并对照记录，核对原始字节、实际分配、抽样解释对应的决定和已分类结果的状态差分。身份或私选尚未完成的轨迹缺项会保留。读取时不会重新判定历史规则、鉴定来源或证明未保存的估值。`--metric` 只运行用户明确指定且受信的分析模块。
- `analysis.json` 内的 `environment.index_sha256` 绑定原始索引，`dataset.declared_environments` 给出锁和涉及的对局。`analysis.md` 为统计报告。重复指定 `--replay 种子` 可额外生成一份 `evidence.html`，点击技能、资源等记录序号打开相邻的单局 HTML。这里的 `--replay` 只导出观弈，已核对的记录不会被重新模拟。每份单局页面含整批索引和报告，**包括隐藏信息**，只供离线研究。

[已保存的两局样本](../experiments/results/trace_cases/shared_name/README.md)可直接传给 `analyze`。用它可以检验是否把同名人物归错、把菜单出现当成技能支付，或把参与比较的其他候选估值误作所选动作的原因。

### 向目录登记内容

- `[extensions]` 和 `[strategies]` 的值相对目录文件定位。`[packs.名称]` 声明字符串 `version` 和 `sources`，可用 `members` 列出其中允许参选的稳定 ID。多个包共享同一来源别名。示例 `defense` 与 `equipment` 都包含大乔，两包一起选仍只有一份大乔。
- `requires` 引入依赖定义。示例 `cao` 需要参考包提供技能，但只启用 `cao` 不会让参考武将自动参选。`conflicts` 在执行扩展前检查。依赖循环、跨来源 ID 冲突、版本不匹配或未知引用均拒绝。两个要分别评估的同 ID 版本应分别锁定。不同 ID 可以[同名同场](../experiments/results/trace_cases/shared_name/README.md)。
- 环境用 `packs` 枚举启用包，`policy.packages` 独立枚举策略来源。移除最后一条引用即可停用来源。加载来源时解析整个扩展的技能及依赖，限制参选范围不会删除可能被授予的技能。

### 设定抽样与对手

| 字段 | 约定 |
| --- | --- |
| `target` | 当前仅支持示例所列历史八人模式与目标牌堆。规则代码和运行实现另以来源摘要锁定。拒绝未知模式、版本或牌堆 |
| `seeds`、`budget` | 有序、不重复的整数列表。逐局限制阶段、动作和 Effect。缺省值见规范化后的锁 |
| `selection.method = "draft"` | 可用 `pool` 选取武将子集。保留生产选将与容量校验。`policy.draft` 可选 `uniform` 或 `first`，后续对局使用信念策略 |
| `selection.method = "sample"` | 可设 `focus` 和 `seat`，后者为座位号或 `"cycle"`。`fixed` 以座位字符串映射其他指定人选。剩余席位从 `pool` 加 `weights` 抽取，或用下述多个组 |
| `selection.roles` | `"dealt"` 随机发身份，`"rotating"` 轮换身份层，或显式给出合法的八个身份。焦点轮换时先走完可用席再换层。起始位固定主公 |
| `policy.field`、`policy.focus` | 全场默认和可选焦点覆盖。`kind` 为 `belief`、`cognitive`、`structured`、`uniform` 或 `recommended`。推荐策略未匹配时回退到带同一认知包的信念策略。只有 `belief` 可显式改 `identity_weight`。`policy.ablate` 按贡献 ID 消融 |

例如在 `mixed.toml` 中保留一个焦点，另设两个互不重叠的组。组内按 ID 排序，按正整数权重逐次无放回抽取，未指定权重为一。

```toml
[selection.groups.background]
count = 6
members = ["standard.liu_bei", "standard.guan_yu", "standard.hua_tuo",
           "standard.da_qiao", "standard.ma_chao", "standard.huang_gai",
           "diy.user_design.dong_zhuo"]

[selection.groups.probe]
count = 1
members = ["standard.zhen_ji", "standard.zhao_yun"]
weights = { "standard.zhen_ji" = 2 }
```

`selection.stream`、局种子、组名和组内抽次共同确定每次抽签。位置另取随机流。只改变一个组的成员和权重、维持组名和人数，可保持其他组抽签和分配。实际角色、初牌和策略版本仍须逐局核对。锁的 `manifest` 包含规范化设置、包与技能来源、策略及实现版本和分配协议。`scenario.environment` 另含实际抽签，私选看决策与最终分配。`analyze_traces` 按锁区分 `dataset.declared_environments`。摘要用于检测漂移，不是来源签名。

只有随机发身份加私选记作 `natural-private-draft`。其他配置包括先抽将再由策略自然打完的局都标为 `controlled-allocation`。所有此类环境均是 `development-not-admitted`。正式参考池实验仍走 [sgs-study](experiments.md#受检参考池)。

## 第一项验收实验

对照范围、参数搜索与预留种子见[观察池实验计划](../experiments/plans/equipment_pools.md)。扩展加载会注册 Python 模块。对一组配置在同一进程顺序解析，再启动独立进程运行，避免多个线程同时初始化同一模块。

以已有原创曹操为固定焦点，检验「不同对局环境下，装备转化能否被实际用出，机会、反制与相对基准表现是否一同变化」。预声明至少两个有区别的武将池和一个对照武将，固定候选版本、牌堆、公共认知、策略、身份与座次块、种子和预算。尽量复用抽样分位，记录每块实现的队友、对手与同场机制。将固定焦点的环境比较与各环境内相同一席的候选替换分开，比较相对基准的变化。配对只在声明的唯一处理因素和可比条件经核对后成立。

- 逐环境报告身份、队友、对手、同场机制及策略分层的样本量、技能机会、选择、材料去向、存活、胜负和不确定性。区分条件描述与受控比较，稀疏分层展示分母和不足，允许结果无明显差异。
- 按独立抽样块估计差值与区间，呈现平局、截断、失败及敏感性。保留固定策略主分析，将等预算重新优化后的适应性列为另一个问题，调参集和评估集分离。合成压力、强制干预与自然局独立报告。
- 从每项发现能回到对局和关键记录，对照策略实际可见信息与全知轨迹。只有新包确实补足了机制、对手或反制覆盖才据此扩大样本。避免无条件汇总为唯一强度榜。
