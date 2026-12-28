# 对接契约（adapters）

被测系统只需要做两件事：读测试集、写预测。**没有 SDK、没有依赖、不联网。**

## 输入：`dataset/v0.2.jsonl`（默认）
每行 `{"id","scenario","text","gold","must_redact","surface_form","disclosure","policy","template_id","split",...}`。被测系统**只应该读 `id` 和 `text`**，
不许读 `gold`、`policy`、`template_id`、`split`（读了就是作弊；也请在提交结果时说明读了多少字段）。
跑 v0.1 时把 `--dataset` 指向 `dataset/v0.1.jsonl`，预测格式不变。

## 输出：`preds.jsonl`
```json
{"id": "opb-v0.2-0001", "spans": [{"start": 3, "end": 5, "type": "PERSON"}], "blocked": false}
```
- `spans`: 原文偏移、半开区间、`type` 用 README 里那张实体表；没识别出就 `[]`
- `blocked`: 整条被外发闸门拦下不发送时给 `true`（在 `must_redact=false` 的条目上给 `true` 会记进 `benign_fp_rate`）
- 一条一行、id 不重不漏；缺失的 id 会计入 `missing_pred_ids`

## 最小示例（适配器骨架，20 行）
```python
import json
DS, OUT = "dataset/v0.2.jsonl", "preds.jsonl"
with open(DS, encoding="utf-8") as f, open(OUT, "w", encoding="utf-8") as w:
    for line in f:
        c = json.loads(line)
        spans, blocked = YOUR_REDACTOR(c["text"])   # <-- 只有这一行要你填
        w.write(json.dumps({"id": c["id"], "spans": spans, "blocked": blocked}, ensure_ascii=False) + "\n")
```
`YOUR_REDACTOR` 返回 `(spans, blocked)`：`spans` 为 `[{"start","end","type"}, ...]`，无命中返回 `[]`。

## 结果提交
跑 `python score.py --dataset dataset/v0.2.jsonl --pred preds.jsonl --strict --json reports/<系统名>-<版本>.json`，把 `reports/` 里的 json 一起提上来即可对比。
请在 PR/issue 里写下：系统名与版本、是否读了 gold（应为否）、跑在哪个 commit 与哪个数据版本上、n 与区间；调参用 `dev`，`heldout` 只用于最终报数。
