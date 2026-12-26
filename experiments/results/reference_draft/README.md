# 选将位置会把哪些武将排除在主公样本之外？

## 从开发段发现问题

用 [25 人参考包](../../../generals/__init__.py)运行 1228201–1228232。固定每局 384 阶段、1,000 动作、50,000 解释步。每席独立构造公开认知策略 `belief`，没有加装作者认知。选将本身不带技能偏好，现有策略遇到同分默认选首项。

- 32 局共 102,828 条记录、7,233 次决定。28 局正常结束，4 局达到阶段上限，无异常。已核对 256 份个人候选，均选首项。25 人都曾上场，但主公只可能落在先给的三个候选中。孙权 12 局，刘备和曹操各 10 局。不能从“25 人都上过场”推断每个身份都得到了验证。
- [逐局索引](first/index.json)含原始字节摘要、策略和内容版本、每席候选 ID 顺序以及私选和公开分配的位置。`selected_index` 从零开始。[首局](first/standard-military-development-1228201.trace.json.gz)的主公在 #21 选刘备，#22 公开。其他七席最后一位在 #50 选完，此前仅能看见主公的选择。#51–57 依次写入其余武将，#58 移除非主公所选孙权的主公技。
- 统计 100 次已选但缺少策略动作语义的记录，含 64 次 `assist_response`、18 次 `store_card`、18 次 `transfer_equipment`。18 次转移询问都有 1–7 名合法接收者，但全选首项保留。例如 [1228203](first/standard-military-development-1228203.trace.json.gz) 的 #2785 决定将实体 3 入仓，#2787 完成移牌，#2788 有四名合法接收者，7 号仍保留宝物。64 次协助入口均有放弃选项，后续还要看别人是否真能支付。这些信号揭示了策略理解的缺口，不能计作 100 次错误。
- 主公为孙权时出现全部四局截断。预算末尾仍有交互，不能认定死循环或据此扣减某一方胜率。保存了四局原始轨迹供查验，以下为最后交互记录号，胜率分母排除四局。

| 种子和原始轨迹 | 记录号 | 在场的非主公角色 |
| --- | ---: | --- |
| [1228207](first/standard-military-development-1228207.trace.json.gz) | 6121 | 吕布反贼、郭嘉忠臣 |
| [1228213](first/standard-military-development-1228213.trace.json.gz) | 6456 | 马超内奸 |
| [1228224](first/standard-military-development-1228224.trace.json.gz) | 6046 | 诸葛亮内奸 |
| [1228231](first/standard-military-development-1228231.trace.json.gz) | 5749 | 陆逊内奸、夏侯惇忠臣 |

同一版本对归档的六局分别做了决定流重演。索引保留其余 26 局的摘要和可复现配置。从 `4caf1a1` 重现开发样本。命令使用 Bash 或 Zsh。

```sh
seeds=()
for n in {1228201..1228232}; do seeds+=(--seed "$n"); done
uv run sgs-dev run --extension generals --draft --policy belief "${seeds[@]}" \
  --max-phases 384 --max-actions 1000 --trace-dir /tmp/draft-first --summary /tmp/draft-first/summary.json
uv run sgs-dev analyze /tmp/draft-first --json-out /tmp/draft-report.json --markdown-out /tmp/draft-report.md
uv run sgs-dev replay /tmp/draft-first/standard-military-development-1228201.trace.json --extension generals
```

## 在受检发布下改变同分处理

[预先约定](../../plans/reference_draft.md)只改变未估值的选将基线。两臂都是八人自然对局，各自完整执行主公先选、其他七人后选、开局发牌及后续游戏。预先设定的预算用尽时记录前缀。若首个分歧不在同一席同一菜单上的实际选择、初始牌或身份不一致、选将不完整、策略决定关联缺失或发生异常，[对照程序](../../reference_draft.py)拒绝输出可解释的配对差值。

下列命令分别完成两臂采集、另一份配对检查、逐臂离线分析和一局重演。工作目录、输出文件须不存在。第二条读取已有证据，不重复运行游戏。

```sh
uv run python -m experiments.reference_draft development /tmp/sgs-position --run --output /tmp/result.json
uv run python -m experiments.reference_draft development /tmp/sgs-position --output /tmp/checked.json
cmp /tmp/result.json /tmp/checked.json
for arm in first uniform; do
  uv run sgs-study analyze "/tmp/sgs-position/$arm" --output-dir "/tmp/sgs-position/$arm-report" --metric experiments/metrics/first_play.py
done
uv run sgs-study replay /tmp/sgs-position/uniform/1228201.trace.json
```

核对时在 `identity.setup` 的位置还原两臂的 8 个身份、8 份各 4 张有序起手牌、余下的 129 张牌。比较采用完整实体 ID 序列的摘要。主公没有选中的武将可能回池，因此主公改选后其他席的菜单变化属于实验路径的一部分。每个种子是一对，不能把同一局的多个位置作为独立样本。


## 观测结果

两段均使用 [f8d5eb5](https://github.com/Wybxc/sgs-diy-playground/tree/f8d5eb5)。以该提交重演文件或复跑实验。留出段把上述 `development` 换为 `evaluation`，换用新的输出路径。批次和报告内含全知信息，勿作为策略输入。附存的 `study.json.gz` 对应全部种子，原始轨迹保留文中举例的子集，其余按固定提交与参数产生。

| 检查 | [开发段](development/pairs.json) | [留出段](evaluation/pairs.json) |
| --- | ---: | ---: |
| 按种子配对 | 32 | 64 |
| 主公选择第 4 或 5 项，首项臂 → 均匀臂 | 0 → 11 | 0 → 27 |
| 配对差，百分点，95% 区间 | +34.4 [18.8, 50.0] | +42.2 [29.7, 54.7] |
| 主公实际选择变化 | 24 | 52 |
| 其余七席的有序候选变化 | 118/224 | 279/448 |
| 首项臂决胜 / 触顶 | 28 / 4 | 54 / 10 |
| 均匀臂决胜 / 触顶 | 26 / 6 | 55 / 9 |
| 两侧均决胜的对数 | 22 | 47 |

全部配对均已完成选将，开局身份和全副牌的位置一致。留出段 128 局全部按记录的决策和随机流重新执行，464,678 条记录及终态与原存档一致。开发段首项臂与上文 `4caf1a1` 的全部 102,828 条记录、初态、终态和可比结果逐条相同。两个阶段均无平局、非法策略或运行异常，留出段 19 次触顶均为 384 阶段上限。区间按预先约定的 10,000 次配对百分位重采样。它描述固定策略抽样种子及此环境下的局间差异，不涵盖换版本或重新训练。

### 选将位置与适用范围

留出段的首项臂 512 人次均取第一项。均匀臂中主公的五项次数依次为 12、12、13、18、9。2–8 号的三项次数依次为 (22,21,21)、(29,18,17)、(21,27,16)、(21,18,25)、(19,26,19)、(20,18,26)、(30,20,14)。两臂各有 64 套不同的无序阵容。首项臂的主公仅 3 种，均匀臂 19 种。位置基线决定了哪些武将有机会以主公身份进入样本。这能检验抽样覆盖，不能判断谁更强或证明均匀选将是合理的择优策略。

1228304 在 #21 分歧。[首项臂](evaluation/first/1228304.trace.json.gz)选刘备，[均匀臂](evaluation/uniform/1228304.trace.json.gz)选第四项郭嘉。2、5、6、7 号的候选跟着变化。4 号同为内奸，分别选黄月英、张辽，均未获得主动出牌菜单，在 #805、#753 死亡。这一对同时改变了多人选择，不能单独归因于主公。开发例 [1228201 首项](development/first/1228201.trace.json.gz)和[同种子均匀](development/uniform/1228201.trace.json.gz)也在 #21 分歧。[1228205 均匀](development/uniform/1228205.trace.json.gz)则给出了已完成选将但没有胜负的例子。

### 在同一批留出轨迹上追加分析

[首项逐局索引](evaluation/first/study.json.gz)与[均匀逐局索引](evaluation/uniform/study.json.gz)保存策略版本、八席选将、决定关联与解释样本。以下直接取自[首项报告](evaluation/first/analysis.json.gz)和[均匀报告](evaluation/uniform/analysis.json.gz)。均由已保存文件读取，期间没有调用模拟器。过程统计包含删失前缀。胜负与首次出牌仅用决胜局。

| 指标 | 首项 | 均匀 |
| --- | ---: | ---: |
| 记录 / 关联决定 | 232,633 / 16,541 | 232,045 / 16,481 |
| 主公方胜局，Wilson 95% | 11/54 [11.8%, 32.9%] | 12/55 [12.9%, 34.4%] |
| 激将被列入主动菜单的决定 / 技能提交 | 144 / 59 | 99 / 35 |
| 单张移牌 / 他选目标计次 | 31,829 / 4,584 | 32,369 / 4,596 |
| 嵌套结算最大深度的中位数 / 最大值 | 7 / 9 | 7 / 9 |
| 曾有结束以外的出牌选项 | 420/432 | 425/440 |
| 出现上述选项前死亡 / 活到终局仍未出现 | 7 / 5 | 9 / 6 |
| 选择了未识别的协助 / 入仓 / 转移类动作 | 101 / 80 / 80 | 70 / 83 / 83 |

主公方胜负的分母并不相同，只列出描述性边际比例。技能提交后可能无人提供，不能视为成功开用。询问、材料和目标次数有同局相关性，均不得视为独立样本。转移类也包含选择保留，不能把它读成设备实际转手数。策略未识别动作仍会合法执行，表现只适用于这一版本的策略。

[1228358 均匀臂](evaluation/uniform/1228358.trace.json.gz) 的 7 号华佗在 #1350 因判定跳过出牌，#1862 死亡，未获得出牌菜单。但他在选将后仍收到 19 个其他询问。#989 选择无懈，#992 承诺实体 109，#1744 选择闪，#1747 承诺实体 117。两臂未获主动选项即死亡的 16 人次中有 14 人次遇到过其他询问。设计诊断需要保留两类机会，且询问本身不等于有价值的选择。

### 离线复核

在包含本归档的提交运行。验证器按种子核对两段逐局索引、报告关联、样本分母、统计及所附原始文件。对留存的两臂原始配对，复查全副牌、第一次真实分歧和单席首次出牌轨迹。未留存的原始字节需在上面的实验提交重建后与逐局 SHA-256 比较。

```sh
uv run python -m experiments.verify_reference_archive development
uv run python -m experiments.verify_reference_archive evaluation
```
