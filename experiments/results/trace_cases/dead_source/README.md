# 同一局的两种错误迹象

从 48 个八人开发种子中找到了两个规则回归样本。一个样本中途异常，另一个样本正常决出胜负，但错误地把伤害归到了已经离场的人身上。两局都由策略自然选择，未注入动作、牌序或角色状态。

[完整索引](index.json)记录所有配对的状态、首处分歧、终态比较及每份原始 JSON 的 SHA-256。另有[修复前批次](before/summary.json.gz)和[修复后批次](after/summary.json.gz)，含每个决策的覆盖统计与可用的评分样本。以下序号以文件内 `seq` 为准。判断是否同一份记录请核对未压缩内容的 SHA-256 和 provenance。两个版本有相同的 `game_id`。

## 1227093 · 郭嘉能否承担这次胜论的风险？

[异常原件](before/traces/1227093.trace.json.gz)共 968 条记录，[修复后原件](after/traces/1227093.trace.json.gz)共 1,155 条。两侧前 911 条记录完全一致。

| 位置 | 可复核的事实 |
| --- | --- |
| #852，决策 51 | 三号位原创郭嘉选择了 `d51:r:28`。194 个候选，选项分与次高分均为 133。分数来自配套摘要的 `policy_telemetry.decision_rationale_samples`。 |
| #856–857 | 同花色的两张闪（实体 26、119）经胜论转为万箭齐发。用牌 21，目标依次为 4、5、6、7、8、1、2。 |
| #874–903 | 首目标夏侯惇受伤，发动刚烈，#886 判定，#891 对郭嘉造成伤害。#902 确认郭嘉是忠臣，#903 死亡。 |
| #912 | 目标效果 31 结算。修复前仍把三号位写成来源。修复后无来源，用牌及材料仍可追溯。 |
| #955 之后 | 八号位反贼进入濒死。旧局因尝试给已死亡的三号位发奖励而中断。新局 #965 正确记录无击杀者、无奖励，继续处理其他目标，最终反贼获胜。 |

异常局没有胜方，不能把修复后的结果回填。选项得分相同也没有解释策略是否预见了刚烈。下一项策略假设是，己方濒危时，对首个目标公开的反伤能力和所付防御材料估值不足。需在可见信息下区分留牌、单目标和群体用牌，预先固定全新评估种子与不同阵容。单例不支持修改胜论数值。

## 1227094 · 不变的终态会漏掉什么？

[修复前](before/traces/1227094.trace.json.gz)和[修复后](after/traces/1227094.trace.json.gz)都是 2,398 条记录、165 个决策、主忠方获胜。#2150 董卓用火攻，#2200 自己在传导过程中死亡。#2202 首次出现差异。#2205 实体 159 对五号位许褚的后续伤害仍然执行，来源为空。两份记录只有 #2202、#2205、#2210、#2212、#2213、#2215、#2216、#2218 不同，终态相同。只比较胜方、血量或最终哈希都会遗漏归因错误。

## 范围与复核

- 1227061–1227108 固定八席。三份原创内容和策略、参考包、身份分配、每局初态、牌堆、策略运行时及预算相同。仅引擎与标准规则实现指纹不同。**这是已看过样本的规则回归**。不作为独立策略评估、正式报告或事故发生率估计。
- 旧版 44 局正常、1 局规则异常，修复后 45 局正常。两侧均有 3 局在预算内未完成（1227079、1227080、1227088）。其余 46 对记录、结果、终态完全相同，含这 3 对截断。修复后合计 114,165 条记录、7,802 个决策，包含截断局。
- [来源核对](../../../../docs/references/bahamut-rules.md#伤害途中失去来源)与[最小生产反例](../../../../tests/test_rule_damage_dead_participants.py)另列。执行重放要求相同实现。旧版异常局只能复核保存的记录，不能用完整正常对局的重放命令验证它。两份修复后样本及旧版 1227094 在各自的版本下均逐条重放一致。

从仓库根目录只读检查，无需重跑。

```sh
d=experiments/results/trace_cases/dead_source
uv run sgs-dev decision "$d/after/traces/1227093.trace.json.gz" 51
uv run sgs-dev analyze "$d/before/traces/1227093.trace.json.gz" --markdown-out /tmp/sgs-failed.md
uv run pytest tests/test_archived_rule_regression.py
```

重新生成全部输入和归档可按以下命令在独立临时目录中执行。归档时使用 CPython 3.12.9。旧提交的非零退出码来自真实规则异常，需核对汇总和最终索引。

```bash
set -eu
work=$(mktemp -d)
py=$(uv run python -c 'import sys; print(sys.executable)')
seeds=()
for id in {1227061..1227108}; do seeds+=(--seed "$id"); done
for side in before after; do
  case "$side" in
    before) rev=57dc7bb9ac99373d91cf628c1ed85d5c7c14993b ;;
    after)  rev=2c19588723ff91ed99cfb1c3717049b2d9201bd3 ;;
  esac
  mkdir "$work/$side"
  git archive "$rev" | tar -xf - -C "$work/$side"
  (
    cd "$work/$side"
    code=0
    PYTHONPATH=src:. "$py" -m sgs.simulation.development_cli run "${seeds[@]}" \
      --policy structured --max-phases 384 --max-actions 1000 \
      --extension generals --extension experiments/original_designs/cao_cao.py \
      --extension experiments/original_designs/dong_zhuo.py --extension experiments/original_designs/guo_jia.py \
      --strategy experiments/original_designs/cao_cao_strategy.py \
      --strategy experiments/original_designs/dong_zhuo_strategy.py \
      --strategy experiments/original_designs/guo_jia_strategy.py --strategy-policy belief \
      --general diy.user_design.cao_cao --general diy.user_design.dong_zhuo --general diy.user_design.guo_jia \
      --general 夏侯惇 --general 许褚 --general 大乔 --general 司马懿 --general 华佗 \
      --trace-dir traces --summary summary.json || code=$?
    if [ "$side" = before ]; then test "$code" = 1; else test "$code" = 0; fi
  )
done
uv run python -m experiments.archive_rule_regression \
  "$work/before/summary.json" "$work/after/summary.json" "$work/archive"
cmp "$work/archive/index.json" experiments/results/trace_cases/dead_source/index.json
```
