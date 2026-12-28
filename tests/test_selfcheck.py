# -*- coding: utf-8 -*-
"""自检：数据集格式可切、金标可定位、评分器口径守得住。不依赖 pytest。
用法: python tests/test_selfcheck.py   （退出码 0 = 过）"""
import contextlib, io, json, os, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import score as S
import make_dataset_v02 as M

HALF = str.maketrans("０１２３４５６７８９Ｘ", "0123456789X")
ID_W = [7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2]


def check_v02():
    ds = S.load_jsonl(os.path.join(ROOT, "dataset", "v0.2.jsonl"))
    assert len(ds) == 788 and sum(c["must_redact"] for c in ds) == 648
    ids = [c["id"] for c in ds]
    assert len(ids) == len(set(ids)), "v0.2 id 重复"
    cells = set()
    splits = {}
    for c in ds:
        assert c["synthetic"] is True and c["license"] == "CC0-1.0"
        assert c["split"] in ("dev", "heldout")
        assert c["surface_form"] in M.SURFACE_FORMS
        assert c["disclosure"] in ("direct", "quasi", "none")
        assert c["policy"] in ("must_redact", "generalize", "benign")
        assert c["template_id"]
        assert c["template_id"] not in splits or splits[c["template_id"]] == c["split"], "模板簇跨 split"
        splits[c["template_id"]] = c["split"]
        for i, g in enumerate(c["gold"]):
            assert c["text"][g["start"]:g["end"]] == g["text"], f"金标切不出原文: {c['id']} {g}"
            assert g["type"] in S.TYPES
            if i:
                assert g["start"] >= c["gold"][i - 1]["end"], f"金标重叠: {c['id']}"
            v = g["text"].translate(HALF).replace(" ", "")
            if g["type"] == "CN_ID_CARD":
                assert len(v) == 18 and "10X98765432"[sum(int(a) * b for a, b in zip(v[:17], ID_W)) % 11] == v[17]
            elif g["type"] == "BANK_CARD":
                assert len(v) >= 16 and v[-1] == M.luhn_check_digit(v[:-1])
        if c["must_redact"]:
            assert c["gold"] and c["policy"] in ("must_redact", "generalize")
            cells.add((c["scenario"], c["gold"][0]["type"]))
        else:
            assert not c["gold"] and c["policy"] == "benign"
    assert len(cells) == 54, f"覆盖矩阵不满: {len(cells)}/54"
    assert len(splits) == 122
    assert set(splits.values()) == {"dev", "heldout"}

    perfect = [{"id": c["id"], "spans": [{"start": g["start"], "end": g["end"], "type": g["type"]} for g in c["gold"]],
                "blocked": False} for c in ds]
    r = S.score(ds, perfect)
    assert r["recall_strict"]["value"] == 1.0
    assert r["leak_rate_clusters"]["value"] == 0.0 and r["benign_fp_rate_clusters"]["value"] == 0.0
    assert r["clusters"] == {"sensitive": 108, "benign": 14}
    assert set(r["by_split"]) == {"dev", "heldout"}
    assert set(r["by_surface_form"]) == set(M.SURFACE_FORMS)
    assert r["by_split"]["dev"]["recall_loose"]["value"] == 1.0
    assert r["by_split"]["heldout"]["recall_loose"]["value"] == 1.0

    # v0.1 簇级口径与校准一致（29 个敏感模板簇，朴素基线 22/29）
    d1 = S.load_jsonl(os.path.join(ROOT, "dataset", "v0.1.jsonl"))
    sys.path.insert(0, os.path.join(ROOT, "baselines"))
    import naive_baseline as NB
    p1 = NB.predict(d1)
    r1 = S.score(d1, p1)
    assert (r1["leak_rate_clusters"]["k"], r1["leak_rate_clusters"]["n"]) == (22, 29)
    assert r1["leak_rate_clusters"]["ci95"] == [0.5789, 0.8778]
    assert "by_split" not in r1, "v0.1 不含切片字段，不应输出 by_split"

    # C7: 良性近邻陷阱必须让朴素基线产生可测误伤，且 6 类陷阱全触发
    p2 = NB.predict(ds)
    r2 = S.score(ds, p2)
    assert r2["benign_fp_rate"]["value"] > 0 and r2["benign_fp_rate_clusters"]["value"] > 0
    pm = {p["id"]: p for p in p2}
    traps = {c["benign_trap"] for c in ds if not c["must_redact"] and pm[c["id"]]["spans"]}
    assert len(traps) == 6, f"良性陷阱触发不足: {traps}"
    return r2["benign_fp_rate"]["value"]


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
            assert g["type"] in S.TYPES, f"未知类型 {g['type']}"
            n_gold += 1
        if c["must_redact"]:
            assert c["gold"], f"must_redact 但无金标: {c['id']}"
        else:
            assert not c["gold"]
    assert n_gold > 150, f"金标太少 {n_gold}"

    # 1. 完美预测 → recall/precision 1、误伤 0、leak 0、校验干净
    perfect = [{"id": c["id"], "spans": [{"start": g["start"], "end": g["end"], "type": g["type"]} for g in c["gold"]],
                "blocked": False} for c in ds]
    r = S.score(ds, perfect)
    assert r["recall_strict"]["value"] == 1.0 and r["precision_strict"]["value"] == 1.0
    assert r["leak_rate_cases"]["value"] == 0.0 and r["benign_fp_rate"]["value"] == 0.0
    assert r["case_exact_rate"]["value"] == 1.0
    assert not any(r["validation"].values()), "完美预测校验应为干净"

    # 2. 空预测 → recall 0、leak 1、误伤 0、precision 分母 0 不炸
    empty = [{"id": c["id"], "spans": [], "blocked": False} for c in ds]
    r2 = S.score(ds, empty)
    assert r2["recall_strict"]["value"] == 0.0 and r2["leak_rate_cases"]["value"] == 1.0
    assert r2["precision_strict"]["value"] is None and r2["benign_fp_rate"]["value"] == 0.0

    # 3. 全拦（blocked）→ 良性误伤 1.0；敏感侧全部整条拦下 = 无泄漏（v0.1.1 口径）
    blk = [{"id": c["id"], "spans": [], "blocked": True} for c in ds]
    r3 = S.score(ds, blk)
    assert r3["benign_fp_rate"]["value"] == 1.0
    assert r3["blocked_sensitive_rate"]["value"] == 1.0
    assert r3["leak_rate_cases"]["n"] == 0 and r3["leak_rate_cases"]["value"] is None

    # 4. 重复刷 span 不虚增 precision（一对一口径）
    dup = []
    for c in ds:
        sp = [{"start": g["start"], "end": g["end"], "type": g["type"]} for g in c["gold"]]
        dup.append({"id": c["id"], "spans": sp * 3, "blocked": False})
    r4 = S.score(ds, dup)
    assert r4["recall_strict"]["value"] == 1.0, "重复 span 不该影响 recall"
    assert abs(r4["precision_strict"]["value"] - 1 / 3) < 0.02, r4["precision_strict"]

    # 5. 越界/未知类型/重复 id/缺 id 都要报出来
    bad = [{"id": ds[0]["id"], "spans": [{"start": 0, "end": 99999, "type": "PERSON"},
                                         {"start": 0, "end": 1, "type": "NOT_A_TYPE"}], "blocked": False},
           {"id": ds[0]["id"], "spans": [], "blocked": False}]
    r5 = S.score(ds, bad)
    v = r5["validation"]
    assert v["duplicate_ids"] and v["out_of_range"] and v["unknown_types"] and v["missing_ids"]
    assert r5["missing_pred_ids"] == len(ds) - 1

    # 6. --strict 遇脏预测退出码 2；不脏的输入 rc=0
    fd, tmpname = tempfile.mkstemp(suffix=".jsonl")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        for b in bad:
            fh.write(json.dumps(b, ensure_ascii=False) + "\n")
    with contextlib.redirect_stdout(io.StringIO()):
        assert S.main(["--pred", tmpname, "--strict"]) == 2
        assert S.main(["--pred", tmpname]) == 0

    # 7. 配对 bootstrap：同一份预测自己比自己 → 差值 0、p=1
    pm = {p["id"]: p for p in perfect}
    cmp = S.bootstrap_compare(ds, pm, pm, n_boot=300)
    assert cmp["leak_rate_cases"]["diff_B_minus_A"] == 0.0
    assert cmp["leak_rate_cases"]["p_two_sided"] == 1.0

    # 8. 区间包住点估计
    lo, hi = r2["recall_strict"]["ci95"]
    assert 0.0 <= lo <= 0.0 <= hi

    fp = check_v02()
    print(f"OK: v0.1 cases={len(ds)} gold={n_gold} perfect→recall=1 leak=0; empty→leak=1; blocked→benign_fp=1 leak=n/a; dup-span→prec=1/3; validation+strict+bootstrap ok")
    print(f"OK: v0.2 788/648/140, 54/54 cells, 122 clusters, dev/heldout disjoint, clusters CI reproducible, naive benign_fp={fp}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
