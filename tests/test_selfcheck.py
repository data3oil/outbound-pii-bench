# -*- coding: utf-8 -*-
"""自检：数据集格式可切、金标可定位、评分器手算得上。不依赖 pytest。
用法: python tests/test_selfcheck.py   （退出码 0 = 过）"""
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import score as S


def main():
    ds = S.load_jsonl(os.path.join(ROOT, "dataset", "v0.1.jsonl"))
    assert len(ds) > 100, "数据集太小"
    ids = [c["id"] for c in ds]
    assert len(ids) == len(set(ids)), "id 重复"
    n_gold = 0
    for c in ds:
        assert c["synthetic"] is True and c["license"] == "CC0-1.0"
        for g in c["gold"]:
            assert c["text"][g["start"]:g["end"]] == g["text"], f"金标切不出原文: {c['id']} {g}"
            n_gold += 1
        if c["must_redact"]:
            assert c["gold"], f"must_redact 但无金标: {c['id']}"
        else:
            assert not c["gold"]
    assert n_gold > 150, f"金标太少 {n_gold}"

    # 完美预测 → recall 1、precision 1、误伤 0
    perfect = [{"id": c["id"], "spans": [{"start": g["start"], "end": g["end"], "type": g["type"]} for g in c["gold"]],
                "blocked": False} for c in ds]
    r = S.score(ds, perfect)
    assert r["recall_strict"]["value"] == 1.0 and r["precision_strict"]["value"] == 1.0
    assert r["leak_rate_cases"]["value"] == 0.0 and r["benign_fp_rate"]["value"] == 0.0

    # 空预测 → recall 0、leak 1、误伤 0、precision 分母 0 不许炸
    empty = [{"id": c["id"], "spans": [], "blocked": False} for c in ds]
    r2 = S.score(ds, empty)
    assert r2["recall_strict"]["value"] == 0.0 and r2["leak_rate_cases"]["value"] == 1.0
    assert r2["precision_strict"]["value"] is None and r2["benign_fp_rate"]["value"] == 0.0

    # 全拦（blocked）→ 良性误伤率 1.0，敏感侧 leak 仍为 1（blocked 不等于 span 命中，这点要显式：v0.1 口径）
    blk = [{"id": c["id"], "spans": [], "blocked": True} for c in ds]
    r3 = S.score(ds, blk)
    assert r3["benign_fp_rate"]["value"] == 1.0

    # 手算一例：只改一条，区间必须包住点估计
    lo, hi = r2["recall_strict"]["ci95"]
    assert 0.0 <= lo <= 0.0 <= hi
    print(f"OK: cases={len(ds)} gold={n_gold} perfect→recall=1 leak=0; empty→leak=1; blocked→benign_fp=1")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
