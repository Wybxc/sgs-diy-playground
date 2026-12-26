# 两个郭嘉能否在诊断中区分

[1228501.trace.json.gz](1228501.trace.json.gz) 是 [mixed](../../../environments/mixed.toml) 的第一局，固定 5 号为原创曹操，其他七席从 27 名候选中无放回抽取。身份随机发放，出牌与响应由策略自行决定。记录了 879 条记录、61 次决策。开发用受控分配，不进入正式参考池。

```sh
uv run sgs-replay experiments/results/trace_cases/shared_name/1228501.trace.json.gz \
  --seq 371 -o /tmp/two-guo.html
```

- 到 #371 查看用牌 u6。4 号 `diy.user_design.guo_jia` 使用实例 5 的胜论，材料为实体 138 和 37。6 号 `standard.guo_jia` 同名，不是这次用牌的发起者。分别点座位可核查稳定 ID。
- 点击报告检查 `controlled-allocation` 与焦点席。焦点指实验分配的候选，和当前记录的行动者可以不同。
- [锁定及重演](../../../../docs/experiment-environments.md#运行第一个锁定环境)须匹配原提交实现。浏览器离线检查只需要文件本身。

原始 JSON SHA-256 为 `40202673c489222970781900b47d4541e408b7e678b93520ca6b48b064ffb504`。环境摘要为 `b61ee72e89b48823f798ddc5473384d78e546de0390a83c08bb6170108c269f7`。
