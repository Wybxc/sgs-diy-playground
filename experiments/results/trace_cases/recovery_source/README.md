# 谁使体力回复了

这是 24 对八人自然开发局的归因回归。两侧各 48,351 条记录、3,283 次决策，全部正常终局。固定阵容、策略、种子、初始状态和每条选择。引擎与规则从 `992b3f1` 更新到 `8517244`。两侧逐条相比，699 条体力变化与 164 条回复的来源字段有变动；其余事实、决策、状态、胜方相同。未准入，不能把这些局用于强度估计。

## 直接打开见证

| 种子和两侧原件 | 可验证的因果关系 |
| --- | --- |
| 1227301 [旧](before/traces/1227301.trace.json.gz) · [新](after/traces/1227301.trace.json.gz) | #783–790，刚烈导致的濒死中，四号位以实体 5 救三号位。新记录连接到用牌 17、目标效果 23，外层调用仍在，实体桃不记作刚烈治疗。 |
| 1227307 [旧](before/traces/1227307.trace.json.gz) · [新](after/traces/1227307.trace.json.gz) | #771，装备 122 离场产生回复。 |
| 1227309 [旧](before/traces/1227309.trace.json.gz) · [新](after/traces/1227309.trace.json.gz) | #470 由急救转化救人。#398–400 郭嘉遗计给曹操胜论实例 16，#668 郭嘉离场。#1764 曹操用此实例将实体 57、160 转为桃园结义。#1782、#1789 属同一次用牌 56，目标效果 63、64 分别给二号和四号位回复。需分别报告授予人、使用者与受益人。 |
| 1227310 [旧](before/traces/1227310.trace.json.gz) · [新](after/traces/1227310.trace.json.gz) | #329–336 曹操发动献刀选自己并产生回复效果 4，暴袭在 #359 扣血。#361 消耗效果 4，#364 和 #365 是同一次回复。旧记录把体力增加归给暴袭。 |

24 局中 28 条 `healed` 的直接技能归属改变。四次原记刚烈、两次原记暴袭的实体救援改为无技能来源，20 次转化计入急救，另两次计入胜论。体力变动与实际回复不能重复相加。

## 可检验的策略问题

献刀给出的 68 份一次性回复效果中，67 份在有效期内没有对应目标的实际受伤记录，仅上表 1227310 的一份产生回复。它同时授予的奸雄须单独评价。完整批次的 68 次目标选择均回退到 `no_cognitive_contribution`，无评分，选择第一项。在这个固定阵容中第一项总是自己，候选只有标签和句柄。该分布不足以区分时机错失、主动自保、策略次序偏差和对手反制。先为合法候选增加公开结构，再用新种子、座次置换和交叉策略检验。不能据此调整原创设计。

## 数据范围与复核

[索引](index.json)列出两侧所有种子、原始 SHA-256、变更计数和来源技能差异的位置。[旧摘要](before/summary.json.gz)和[新摘要](after/summary.json.gz)保留策略分组及抽样解释。完整归档选取上表四对覆盖不同机制，其他 20 对可按下方命令重新生成。归档程序对所有输入检查来源、初始状态、全量状态差分和终态，并逐条拒绝来源字段以外的差异。任何新增来源 ID 都必须为正整数。哈希和差异清单不代替具体来源语义的查验。

```sh
d=experiments/results/trace_cases/recovery_source
uv run sgs-dev decision "$d/after/traces/1227310.trace.json.gz" 13
uv run sgs-dev analyze "$d/after/traces/1227309.trace.json.gz" --markdown-out /tmp/sgs-recovery.md
uv run pytest tests/test_archived_recovery_sources.py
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
    before) rev=992b3f188cc4172d1b21e4f477dcfd8bbee93f32 ;;
    after)  rev=8517244fcf59055c79b3e7263a96c1fc8593ab3b ;;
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
  --source-witness 1227301 --source-witness 1227307 --source-witness 1227309 --source-witness 1227310
cmp "$work/archive/index.json" experiments/results/trace_cases/recovery_source/index.json
```
