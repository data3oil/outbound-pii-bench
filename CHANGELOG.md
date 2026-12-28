# 变更记录

## 0.1.2 (2026-12-28) · 数据 v0.2

指标口径 `opb-metrics/0.1.1` 不变，0.1.1 的历史报告继续有效（只是不含新增字段）：
- 新增 `make_dataset_v02.py` 与 `dataset/v0.2.jsonl`：788 条（648 敏感 / 140 良性 / 648 金标），6×9 覆盖矩阵 54 格全满，每格 2 条独立句式，9 类实体各 72 个金标；122 个模板簇，按簇固定 `dev` 394 / `heldout` 394，两集无共享句式。
- 新增 4 种 `surface_form`（plain / delimited / obfuscated / structured）、`disclosure`、`policy`、`benign_trap`、`template_id`、`split` 字段；6 类良性近邻陷阱让朴素正则产生 120/140 误伤（v0.1 为 0/60）。
- 评分器新增附加字段 `leak_rate_clusters` / `benign_fp_rate_clusters`（条目级与模板簇级 Wilson 区间并列）与 `by_split` / `by_surface_form` / `by_disclosure` / `by_policy` 切片；提供 `score_with_fingerprints()`。
- 修复 `baselines/naive_baseline.py` 绕过 `score.py --json` 导致报告指纹为 null 的问题；v0.1 / v0.2 两份基线报告均带 `dataset_sha256` 与 `pred_sha256`。
- 补充 `LICENSE`（Apache-2.0 全文）、`DATASET_CARD.md`、`CITATION.cff`、`docs/类型映射.md`、`docs/英文摘要与Topics.md`；同步 README、协议、方法论与 CI。
- 自检扩展至 v0.1 + v0.2：覆盖矩阵、校验位、dev/heldout 无交集、簇级区间可复现、良性陷阱误伤均入断言。v0.1 数据与基线数字保持不变。

## 0.1.1 (2026-12-26)

评分器口径修正（历史分数随之变化，v0.1 报告需重跑）：
- `blocked=true` 的敏感条目算「整条拦下」= 无泄漏，不再计入 `leak_rate_cases`；新增 `blocked_sensitive_rate` 单列。span 级 recall 仍不因 blocked 得分。
- precision 改为**一对一二分匹配**（贪心）：一条金标只被一个预测兑现，重复 span 不再虚增 precision。
- 新增输入校验 `validation`（缺 id / 重复 id / 越界或倒序 span / 未知 type / 多余 id），`--strict` 时校验不干净退出码 2。
- 报告写入 `dataset_sha256` `pred_sha256` `scorer_version` `metrics_version`。
- 新增 `f1_strict` `f1_loose` `macro_recall_loose` `case_exact_rate`；新增 `--compare predB --boot N` 配对 bootstrap（差值 CI95 与双侧 p）。
- 新增对照基线 `baselines/naive_baseline.py`（不看校验位的朴素正则，recall_loose 0.487 / leak 0.711 / benign_fp 0.000）。
- 新增 `docs/协议.md`（检测协议：样本、金标、预测契约、指标边界、统计口径、校验规则、版本化、局限）。
- 自检扩展至 8 组断言（blocked 口径、重复 span 不抬 precision、脏输入校验、strict 退出码、bootstrap 自比、区间包住点估计）。

## 0.1.0 (2026-12-25)

- 首个版本：292 条合成样本（232 敏感 / 60 良性）、392 个金标 span、6 个外发点（user_prompt / system_prompt / tool_args / tool_result / memory_note / file_snippet）、9 类实体。
- 生成器 make_dataset.py（确定性）、评分器 score.py（带 Wilson 95% 区间）、自检 tests/test_selfcheck.py。
- 参考跑分（本地脱敏引擎 1.3.4，非官方口径）：recall@loose 0.630、leak 127/232、benign_fp 3/60；API_KEY/URL_CREDENTIAL/PERSON 覆盖最弱。
