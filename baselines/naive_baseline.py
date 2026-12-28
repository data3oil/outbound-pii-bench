# -*- coding: utf-8 -*-
"""naive_baseline.py — 朴素正则基线（不看校验位、不做上下文判断），只用来说明：
一份不做校验的规则集在测试集上能拿多少分、错伤多少。不是推荐实现，是对照用。

用法:
  python baselines/naive_baseline.py
  python baselines/naive_baseline.py --dataset dataset/v0.2.jsonl --out baselines/naive_v02_preds.jsonl --report baselines/naive_v02_report.json

报告通过 score.py --json 落盘，确保 dataset_sha256 / pred_sha256 与指标口径一致。
"""
import argparse
import json
import os
import re
import sys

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


def predict(ds):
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
    return preds


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default=os.path.join(ROOT, "dataset", "v0.1.jsonl"))
    ap.add_argument("--out", default=os.path.join(HERE, "naive_preds.jsonl"))
    ap.add_argument("--report", default=os.path.join(HERE, "naive_report.json"))
    a = ap.parse_args(argv)
    ds = S.load_jsonl(a.dataset)
    preds = predict(ds)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8", newline="\n") as fh:
        for x in preds:
            fh.write(json.dumps(x, ensure_ascii=False) + "\n")
    return S.main(["--dataset", a.dataset, "--pred", a.out, "--json", a.report, "--strict"])


if __name__ == "__main__":
    raise SystemExit(main())
