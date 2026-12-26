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
