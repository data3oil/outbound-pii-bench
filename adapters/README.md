# 对接契约（adapters）

被测系统需实现两项操作：读取测试集、写出预测文件。无 SDK、无依赖、不联网。

## 输入：`dataset/v0.4.jsonl`（默认）
每行 `{"id","scenario","text","gold","must_redact","surface_form","disclosure","policy","template_id","split",...}`。被测系统**仅可读取 `id` 与 `text`**，
不得读取 `gold`、`policy`、`template_id`、`split`；提交结果时需声明读取的字段范围。
跑旧版时将 `--dataset` 指向 `dataset/v0.3.jsonl` / `v0.2.jsonl` / `v0.1.jsonl`，预测格式不变。

## 输出：`preds.jsonl`
```json
{"id": "opb-v0.4-0001", "spans": [{"start": 3, "end": 5, "type": "PERSON"}], "blocked": false}
```
- `spans`: 原文偏移、半开区间，`type` 取值见 README 实体类型表；无命中时返回 `[]`
- `blocked`: 整条被外发闸门拦下不发送时给 `true`（在 `must_redact=false` 的条目上给 `true` 会记进 `benign_fp_rate`）
- 一条一行、id 不重不漏；缺失的 id 会计入 `missing_pred_ids`

## 最小示例（适配器骨架，20 行）
```python
import json
DS, OUT = "dataset/v0.4.jsonl", "preds.jsonl"
with open(DS, encoding="utf-8") as f, open(OUT, "w", encoding="utf-8") as w:
    for line in f:
        c = json.loads(line)
        spans, blocked = YOUR_REDACTOR(c["text"])   # 被测系统实现点
        w.write(json.dumps({"id": c["id"], "spans": spans, "blocked": blocked}, ensure_ascii=False) + "\n")
```
`YOUR_REDACTOR` 返回 `(spans, blocked)`：`spans` 为 `[{"start","end","type"}, ...]`，无命中返回 `[]`。

## 结果提交
运行 `python score.py --dataset dataset/v0.4.jsonl --pred preds.jsonl --strict --json reports/<系统名>-<版本>.json`，将 `reports/` 下的 JSON 报告一并提交以进行对比。
提交需在 PR/issue 中说明：系统名与版本、是否读取 gold（应为否）、所用 commit 与数据版本、n 与区间；调参用 `dev`，`heldout` 只用于最终报数。
