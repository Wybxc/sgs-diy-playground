# 胜论抵消延时效果时，究竟付了几张牌？

[旧版 v16](before.trace.json.gz)和[新版 v17](after.trace.json.gz)保存八人开发局 1227618 的完整全知记录。两局的决策、状态和胜方相同。旧版结算摘要漏了第二张材料，单看摘要会低估使用技能的代价。新版把每次无懈与原使用、结算帧和被抵消效果相连。决策上下文的来源技能为空，因为询问由判定流程提出。选项和实际承诺才能说明回应者用了哪项技能。

| 原始记录序号 | 证据 |
| --- | --- |
| #529–531 | 3 号郭嘉发动遗计，向 1 号曹操授予胜论，实例 18。 |
| #4829–4830 | 判定区实体 59 的乐不思蜀进入无使用者效果 141，原置入使用 139。1 号在决定 334 选择两张手牌。 |
| #4832–4835 | 梅花 4 杀 89 和梅花 A 诸葛连弩 83 一起进入处理区。实例 18 形成一次无懈可击，使用 140。 |
| #4836–4843 | 效果 142 在帧 363 内抵消 141。两张材料进入弃牌堆，乐不思蜀未翻判定牌。旧版 `card=89` 只指首张。 |

```sh
d=experiments/results/trace_cases/multimaterial_nullification
uv run sgs-dev decision "$d/after.trace.json.gz" 334
uv run pytest tests/test_archived_multimaterial.py tests/test_delayed_special_use.py
```

[存档测试](../../../../tests/test_archived_multimaterial.py)固定两份解压后原文的 SHA-256，逐步重建状态，核对 5120 条记录。仅把 #4843 的新增无懈字段投影回旧格式，其他记录原样比较。另有生产路径构造局验证双材料回应再被实体牌反制的结算顺序。

## 取样和复核

沿用授予清理测试的连续种子 1227609–1227632。两侧各 24 局自然结束，原 60892 条记录除摘要新增字段外逐条相同，含 4314 次决策。104 次延时锦囊结算中共记录 6 次无懈使用，其中 1 次多材料。按该现象选留这一对完整轨迹。种子用于回归，不能用来推断胜论的平均价值或普遍使用率。

旧版本可用 [63039d9](https://github.com/Wybxc/sgs-diy-playground/commit/63039d9) 的生产源码复核，新版本使用首次提交此目录的版本。各自在仓库根目录用 CPython 3.12 按以下参数运行，若要复跑整批可重复传入 `--seed`。变更实现后读档仍保留原记录，执行重放需匹配当时的 provenance。

```sh
out=$(mktemp -d)
uv run sgs-dev run --seed 1227618 --max-phases 384 --max-actions 1000 --policy structured \
  --extension generals --extension experiments/original_designs/cao_cao.py \
  --extension experiments/original_designs/dong_zhuo.py --extension experiments/original_designs/guo_jia.py \
  --strategy experiments/original_designs/cao_cao_strategy.py \
  --strategy experiments/original_designs/dong_zhuo_strategy.py \
  --strategy experiments/original_designs/guo_jia_strategy.py --strategy-policy belief \
  --general diy.user_design.cao_cao --general diy.user_design.dong_zhuo --general diy.user_design.guo_jia \
  --general 刘备 --general 马超 --general 大乔 --general 黄月英 --general 华佗 \
  --trace-dir "$out" --summary "$out/summary.json"
```
