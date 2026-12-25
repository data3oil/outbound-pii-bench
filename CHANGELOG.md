# 变更记录

## 0.1.1 (2026-12-26)

评分器口径修正（会改变历史分数，v0.1 的报告需要重跑）：
- `blocked=true` 的敏感条目算「整条拦下」= 无泄漏，不再计入 `leak_rate_cases`；新增 `blocked_sensitive_rate` 单列。span 级 recall 仍不因 blocked 得分。
- precision 改为**一对一二分匹配**（贪心）：一条金标只被一个预测兑现，重复刷 span 不再虚增 precision。
- 新增输入校验 `validation`（缺 id / 重复 id / 越界或倒序 span / 未知 type / 多余 id），`--strict` 时校验不干净退出码 2。
- 报告写入 `dataset_sha256` `pred_sha256` `scorer_version` `metrics_version`。
- 新增 `f1_strict` `f1_loose` `macro_recall_loose` `case_exact_rate`；新增 `--compare predB --boot N` 配对 bootstrap（差值 CI95 与双侧 p）。
- 新增对照基线 `baselines/naive_baseline.py`（不看校验位的朴素正则，recall_loose 0.487 / leak 0.711 / benign_fp 0.000）。
- 新增 `docs/协议.md`（检测协议：样本、金标、预测契约、指标边界、统计口径、校验规则、版本化、局限）。
- 自检扩到 8 组断言（blocked 口径、重复 span 不抬 precision、脏输入校验、strict 退出码、bootstrap 自比、区间包住点估计）。

## 0.1.0 (2026-12-25)

- 首个版本：292 条合成样本（232 敏感 / 60 良性）、392 个金标 span、6 个外发点（user_prompt / system_prompt / tool_args / tool_result / memory_note / file_snippet）、9 类实体。
- 生成器 make_dataset.py（确定性）、评分器 score.py（带 Wilson 95% 区间）、自检 tests/test_selfcheck.py。
- 参考跑分（本地脱敏引擎 1.3.4，非官方口径）：recall@loose 0.630、leak 127/232、benign_fp 3/60；API_KEY/URL_CREDENTIAL/PERSON 覆盖最弱。
