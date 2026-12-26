# 过早的无懈询问会改变原创技能的代价吗？

这组八人开发局把同一个种子分别交给 [aa60012](https://github.com/Wybxc/sgs-diy-playground/commit/aa60012) 和 [bcaee60](https://github.com/Wybxc/sgs-diy-playground/commit/bcaee60)。[时序复核](../../../../docs/references/bahamut-rules.md#延时锦囊置入和生效)发现原实现曾在延时锦囊置入时多开一次生效前响应。新实现直到判定阶段才开放这次响应，待结算效果无当前使用者，材料已从判定区移到处理区。

两侧各 24 局都自然结束。八人座次固定为原创曹操、董卓、郭嘉与夏侯惇、许褚、大乔、司马懿、华佗，固定策略和版本，使用连续种子 1227301–1227324。没有强制发牌、指定行动或干预局内决定。旧版 14 局出现过提前询问。仅 1227309 的胜方改变。实际分支从早期决定起可能分离，不能把整局差异归于某一次花牌。

| 延时牌对应的无懈决策 | 旧版出牌阶段 | 新版出牌阶段 | 旧版判定阶段 | 新版判定阶段 |
| --- | ---: | ---: | ---: | ---: |
| 已接受的询问 | 35 | 0 | 10 | 19 |
| 选择支付 | 9 | 0 | 1 | 3 |
| 主动放弃 | 26 | 0 | 9 | 16 |

分母只计轨迹中的选择。无材料时可能根本没有询问。直接响应按 `response_to` 识别，反无懈另计。选中两张材料也只算一次决定。两版还改变了判定阶段的使用者归属和牌区，策略看到的信息也随之变化。本批次在发现旧问题后复用种子，四对轨迹按现象选留，用于回归与诊断。没有独立评估集，不能外推胜率或据此修改武将强度。

## 从技能使用追到下一次付款

下表的 # 是原始记录序号。全知轨迹含私人信息。对局 ID 在两版复用，定位时同时绑定版本、原始 SHA-256 和记录序号。

| 种子与完整轨迹 | 可以核验的事实 |
| --- | --- |
| 1227322 [旧](before/traces/1227322.trace.json.gz) · [新](after/traces/1227322.trace.json.gz) | 两版 #334 都把胜论实例 16 授予 1 号位。旧版 #991 选择实体 50 抵消置入，#1352 再选胜论，#1355 实际支付 151、67 转化无懈。新版 #1338 才打开乐不思蜀的生效前窗口，#1339 选 50，#1354 记录抵消。#1457 用同一实例将 67 和 61 转成无中生有。两局均主公方胜。 |
| 1227324 [旧](before/traces/1227324.trace.json.gz) · [新](after/traces/1227324.trace.json.gz) | 2 号位董卓将 121 存入木牛流马。旧版 #691 选它抵消自己的闪电，#693 从仓廪移出。新版 #687 闪电正常置入，#933 用 121 回应南蛮入侵，#935 从仓廪移出。 |
| 1227315 [旧](before/traces/1227315.trace.json.gz) · [新](after/traces/1227315.trace.json.gz) | 6 号位同样选择 121 回应 7 号位的兵粮寸断。旧版在出牌阶段 #1148，新版在判定阶段 #1167。新版 #1180 记录没有翻判定牌。 |
| 1227309 [旧](before/traces/1227309.trace.json.gz) · [新](after/traces/1227309.trace.json.gz) | 新版 #1647 闪电 25 在 7 号位生效前，#1648 由 4 号位选择无懈，#1661 记录闪电转入 1 号位。此种子胜方从主公方变为反贼方。 |

## 数据与复核

[索引](index.json)的 `pairs[].nullify_decisions` 包含两侧各次无懈的阶段、询问对象、目标效果的逻辑牌、受影响角色、选中材料、原区域和可用的技能实例。缺少当前使用者时 `source_player` 为空，拒绝时 `selected_materials` 为空。每个选择的 `decision_id` 用于 CLI，`seq` 用于逐步回放。`first_different_seq` 记录首个序列化差异，可能只是字段或帧变化。选中材料与实际移动分别查证。其余 20 对保留两侧摘要、完整原始轨迹散列和决策索引。

普通成对实验及默认归档拒绝跨协议。专用的 `--judge-witness` 只接受 v15 到 v16、相同观察 v4、初始判定区及处理区为空且初始快照只多空的 `judge_placements`。逐份验证配置、内容、策略、序列、摘要绑定和差分重建。读档不补造旧数据。执行重放仍须使用各自实现。

```sh
d=experiments/results/trace_cases/delayed_placement
uv run sgs-dev decision "$d/before/traces/1227322.trace.json.gz" 100
uv run sgs-dev decision "$d/after/traces/1227322.trace.json.gz" 111
uv run pytest tests/test_archived_judge_transition.py
```

从仓库根目录使用 Bash 和 CPython 3.12.9 复核两个提交，先保留独立源码树。

```bash
set -eu
work=$(mktemp -d)
py=$(uv run python -c 'import sys; print(sys.executable)')
seeds=()
for id in {1227301..1227324}; do seeds+=(--seed "$id"); done
for side in before after; do
  case "$side" in
    before) rev=aa6001284f1aa051510d0a48bc58854de2c707ec ;;
    after)  rev=bcaee60f5ae6f2ebdbd0484e818e05a8e2c5579d ;;
  esac
  mkdir "$work/$side"
  git archive "$rev" | tar -xf - -C "$work/$side"
  (
    cd "$work/$side"
    PYTHONPATH=src:. "$py" -m sgs.simulation.development_cli run "${seeds[@]}" \
      --policy structured --max-phases 384 --max-actions 1000 \
      --extension generals --extension experiments/original_designs/cao_cao.py \
      --extension experiments/original_designs/dong_zhuo.py --extension experiments/original_designs/guo_jia.py \
      --strategy experiments/original_designs/cao_cao_strategy.py \
      --strategy experiments/original_designs/dong_zhuo_strategy.py \
      --strategy experiments/original_designs/guo_jia_strategy.py --strategy-policy belief \
      --general diy.user_design.cao_cao --general diy.user_design.dong_zhuo --general diy.user_design.guo_jia \
      --general 夏侯惇 --general 许褚 --general 大乔 --general 司马懿 --general 华佗 \
      --trace-dir traces --summary summary.json
  )
done
uv run python -m experiments.archive_rule_regression \
  "$work/before/summary.json" "$work/after/summary.json" "$work/archive" \
  --judge-witness 1227309 --judge-witness 1227315 --judge-witness 1227322 --judge-witness 1227324
cmp "$work/archive/index.json" experiments/results/trace_cases/delayed_placement/index.json
```
