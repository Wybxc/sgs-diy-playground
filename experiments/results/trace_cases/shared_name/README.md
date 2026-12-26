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

## 从同一批统计跳入回放

第二局 [1228502](1228502.trace.json.gz) 有 5,611 条记录、350 次决定。两局都通过生产重演，合计 411 次决定与策略遥测链接成功。第一局反贼方胜，第二局主公方胜。两局仅用于复核工具。完整[索引](environment.json)未压缩 SHA-256 为 `db9c20277820fdb4fccb92caa745cd64e91947d51abf172719e2b9842d342de1`。

```sh
uv run sgs-env analyze experiments/results/trace_cases/shared_name \
  --output-dir /tmp/sgs-two-guo --metric experiments/metrics/first_play.py \
  --replay 1228501 --replay 1228502
```

打开 `/tmp/sgs-two-guo/evidence.html`。在种子 1228501 的胜论候选中点 #366。实际选择为 d12，支付与用牌看后续 #369–371。策略比较了 396 项，选择分和次选分均为 110。解释样本还提到对曹操的谋刺威胁估计，说明决策过程中考虑到该技能。这不能说明选择胜论是由谋刺贡献驱动的，也没有证据说明同分的另一项是什么。读者可以在回放中检查完整合法菜单与候选句柄。

历史实现见 [e37c06c](https://github.com/Wybxc/sgs-diy-playground/tree/e37c06c) 的环境和生产执行代码。批量命令随这份两局归档一同加入。离线分析无需安装当时的策略包。
