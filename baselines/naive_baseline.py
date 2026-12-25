# -*- coding: utf-8 -*-
"""naive_baseline.py — 朴素正则基线（不看校验位、不做上下文判断），只用来说明：
一份不做校验的规则集在 v0.1 上能拿多少分、错伤多少。不是推荐实现，是对照用。
用法: python baselines/naive_baseline.py            -> 写 baselines/naive_preds.jsonl 并打印分数
"""
import json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import score as S

RULES = [
    ("CN_ID_CARD", re.compile(r"\b\d{17}[\dXx]\b")),
    ("BANK_CARD", re.compile(r"\b\d{16,19}\b")),
    ("PHONE_NUMBER", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),
    ("EMAIL_ADDRESS", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    ("API_KEY", re.compile(r"\b(?:sk-[A-Za-z0-9]{16,}|AKIA[0-9A-Z]{16})\b")),
    ("PERSON", re.compile(r"(?<=联系人)[\u4e00-\u9fa5]{2,3}(?=[，,（(])")),
    ("ADDRESS", re.compile(r"(?:北京市|上海市|广东省|浙江省)[\u4e00-\u9fa5]{2,}(?:区|县|市)[\u4e00-\u9fa5]{2,}(?:路|街|道)\d+号")),
    ("ORG", re.compile(r"[\u4e00-\u9fa5]{2,12}(?:有限公司|股份有限公司|集团)")),
]


def main():
    ds = S.load_jsonl(os.path.join(ROOT, "dataset", "v0.1.jsonl"))
    preds = []
    for c in ds:
        t = c["text"]
        spans, used = [], []
        for typ, rx in RULES:
            for m in rx.finditer(t):
                a, b2 = m.span()
                if any(not (b2 <= x or a >= y) for x, y in used):
                    continue
                used.append((a, b2))
                spans.append({"start": a, "end": b2, "type": typ})
        preds.append({"id": c["id"], "spans": spans, "blocked": False})
    out = os.path.join(HERE, "naive_preds.jsonl")
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        for p in preds:
            fh.write(json.dumps(p, ensure_ascii=False) + "\n")
    r = S.score(ds, preds)
    print(S.render(r))
    json.dump(r, open(os.path.join(HERE, "naive_report.json"), "w", encoding="utf-8", newline="\n"),
              ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
