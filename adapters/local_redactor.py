# -*- coding: utf-8 -*-
"""adapters/local_redactor.py — 本地脱敏引擎（D:/脱敏 1.3.4）的对接适配器。

遵守对接契约：仅读 id 与 text，不读 gold / policy / template_id / split / scenario。
被测实现不随本仓库分发，路径由 --engine-root 指定（默认 D:/脱敏）。

跑法：
  python adapters/local_redactor.py --dataset dataset/v0.5.jsonl \
      --out reports/local-1.3.4-v05.preds.jsonl \
      --report reports/local-1.3.4-v05.json
"""
import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import score as S

# 本地脱敏引擎的类型 → 本基准 11 类标签。未列出的类型丢弃并计入 unmapped，不猜。
TYPE_MAP = {
    "PERSON": "PERSON",
    "NAME": "PERSON",
    "PHONE": "PHONE_NUMBER",
    "PHONE_NUMBER": "PHONE_NUMBER",
    "EMAIL": "EMAIL_ADDRESS",
    "EMAIL_ADDRESS": "EMAIL_ADDRESS",
    "CN_ID_CARD": "CN_ID_CARD",
    "ID_CARD": "CN_ID_CARD",
    "BANK_CARD": "BANK_CARD",
    "ADDRESS": "ADDRESS",
    "CN_ADDRESS": "ADDRESS",
    "LOCATION": "ADDRESS",
    "ORG": "ORG",
    "ORGANIZATION": "ORG",
    "API_KEY": "API_KEY",
    "URL_CREDENTIAL": "URL_CREDENTIAL",
}

VALID_TYPES = set(S.TYPES)


def build_masker(engine_root, use_ner=True):
    if not os.path.isdir(engine_root):
        raise SystemExit("engine-root 不存在: %s" % engine_root)
    if engine_root not in sys.path:
        sys.path.insert(0, engine_root)
    from multi_masker import MultiMasker  # noqa: E402
    return MultiMasker(use_ner=use_ner)


def predict_one(mm, text, stats):
    res = mm.mask(text)
    spans, seen = [], set()
    for a in res.audit:
        raw = getattr(a, "entity_type", None) or (a.get("entity_type") if isinstance(a, dict) else None)
        if isinstance(a, dict):
            s, e = int(a["start"]), int(a["end"])
        else:
            s, e = int(a.start), int(a.end)
        typ = TYPE_MAP.get(raw)
        if typ not in VALID_TYPES:
            stats["unmapped"][str(raw)] = stats["unmapped"].get(str(raw), 0) + 1
            continue
        key = (s, e)
        if key in seen or not (0 <= s < e <= len(text)):
            continue
        seen.add(key)
        spans.append({"start": s, "end": e, "type": typ})
    spans.sort(key=lambda x: (x["start"], x["end"]))
    return spans


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default=os.path.join(ROOT, "dataset", "v0.5.jsonl"))
    ap.add_argument("--out", default=os.path.join(ROOT, "reports", "local-1.3.4-preds.jsonl"))
    ap.add_argument("--report", default="")
    ap.add_argument("--engine-root", default="D:/脱敏")
    ap.add_argument("--no-ner", action="store_true")
    a = ap.parse_args(argv)

    rows = S.load_jsonl(a.dataset)
    mm = build_masker(a.engine_root, use_ner=not a.no_ner)
    stats = {"unmapped": {}}
    t0 = time.time()
    preds = []
    for c in rows:
        spans = predict_one(mm, c["text"], stats)
        preds.append({"id": c["id"], "spans": spans, "blocked": False})

    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8", newline="\n") as fh:
        for x in preds:
            fh.write(json.dumps(x, ensure_ascii=False) + "\n")

    elapsed = round(time.time() - t0, 1)
    print("wrote %d preds in %.1fs (%.3fs/条) -> %s" % (len(preds), elapsed, elapsed / max(1, len(preds)), a.out))
    if stats["unmapped"]:
        print("未映射的引擎类型:", json.dumps(stats["unmapped"], ensure_ascii=False))

    if a.report:
        r = S.score_with_fingerprints(a.dataset, a.out)
        r["adapter"] = {"system": "本地脱敏引擎", "version": open(os.path.join(a.engine_root, "VERSION"), encoding="utf-8").read().strip() if os.path.exists(os.path.join(a.engine_root, "VERSION")) else "?",
                         "reads": ["id", "text"], "unmapped_entity_types": stats["unmapped"], "elapsed_s": elapsed}
        os.makedirs(os.path.dirname(os.path.abspath(a.report)), exist_ok=True)
        json.dump(r, open(a.report, "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1)
        print("report -> %s" % a.report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
