# 谁承担了代付成本？

[观弈操作指南](../../../docs/replay.md)中的开发局示例。固定三名原创与五名参考武将、策略和预算，按生产流程分配身份。两局均正常决胜。开发种子此前用于发现问题，本次仅验证记录、解释和跨版本定位，不进入独立评估。

| 八人轨迹 | 原始记录 | 决定 | 解压后 JSON 的 SHA-256 |
| --- | ---: | ---: | --- |
| [1227905](1227905.trace.json.gz) | 1,930 | 167 | `ae0c4f31a8bb8bb2ca6513b4d82551c74d1f3c8452e6cf71a7b4248f66d39476` |
| [1227906](1227906.trace.json.gz) | 2,698 | 205 | `d0dcb8701762788bce1f505be44f2d95e7e753cd9758ac63390862344895a60f` |

```sh
d=experiments/results/replay_workflow
uv run sgs-replay "$d/1227905.trace.json.gz" --index "$d/supervision.json.gz" \
  --report "$d/analysis.json.gz" --seq 332 -o /tmp/support.html
```

第 332 条查看合法供选的雷杀 139、实际拒绝和所存策略解释 `avoid_funding_self_attack`。主公已声明的攻击目标是代付者本人。#333 由 3 号关羽选择提供，#336 和 #339 查实际材料 80 及使用主体，#343 与 #346 查 2 号诸葛亮选择和支付的闪 157。2 号仍在同一次发动内响应，但闪没有来自激将的转化来源。

用[此前同名同种子开发局](../trace_cases/declared_targets/README.md)单独打开 #332 对照。当时 2 号选择代付雷杀。将此前文件与本目录索引一起打开会被拒绝。两条轨迹横跨不同实现，用于复现问题与核验关联。控制其他变量后的留出比较见[代付对照](../declared_assistance/README.md)。

## 再现路径

[监督索引](supervision.json.gz)保存种子、完整 worker 参数、策略详情和摘要。[同档分析](analysis.json.gz)含 `first_play` 追加指标。按 `cbb55f2` 的实现核对两局确定性重演和 provenance，重新分析所得 JSON 与归档逐字节一致。超时由宿主实际调度决定。在该版本仓库根目录使用新的输出目录。后续示例策略的[独立加载迁移](../../../docs/authoring.md#让规则和策略包可以分别搬运)会改变包指纹。离线阅读上面的原始档案无需切换版本。

```sh
out=/tmp/sgs-support-example
uv run python -m sgs.simulation.development_cli run \
  --seed 1227905 --seed 1227906 --timeout-seconds 45 --trace-dir "$out" \
  --policy structured --max-phases 384 --max-actions 1000 --max-effects 50000 \
  --extension generals --extension experiments/original_designs/cao_cao.py \
  --extension experiments/original_designs/dong_zhuo.py \
  --extension experiments/original_designs/guo_jia.py \
  --strategy experiments/original_designs/cao_cao_strategy.py \
  --strategy experiments/original_designs/dong_zhuo_strategy.py \
  --strategy experiments/original_designs/guo_jia_strategy.py --strategy-policy belief \
  --general 刘备 --general 诸葛亮 --general 关羽 --general diy.user_design.guo_jia \
  --general diy.user_design.cao_cao --general 华佗 --general diy.user_design.dong_zhuo --general 大乔
uv run sgs-dev analyze "$out" --metric experiments/metrics/first_play.py \
  --json-out "$out/analysis.json"
```
