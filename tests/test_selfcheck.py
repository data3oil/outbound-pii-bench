# -*- coding: utf-8 -*-
"""自检：数据集格式可切、金标可定位、评分器口径守得住。不依赖 pytest。
用法: python tests/test_selfcheck.py   （退出码 0 = 过）"""
import collections, contextlib, io, json, os, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import score as S
import make_dataset_v02 as M
import make_dataset_v03 as M3
import make_dataset_v04 as M4
import make_dataset_v05 as M5
import check_dataset as CD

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


def check_v03():
    ds = S.load_jsonl(os.path.join(ROOT, "dataset", "v0.3.jsonl"))
    assert len(ds) == 924 and sum(c["must_redact"] for c in ds) == 760
    assert sum(len(c["gold"]) for c in ds) == 1030
    ids = [c["id"] for c in ds]
    assert len(ids) == len(set(ids)), "v0.3 id 重复"
    splits = {}
    cells = set()
    for c in ds:
        assert c["synthetic"] is True and c["license"] == "CC0-1.0"
        assert c["label_epoch"] == 5
        assert c["subset"] in ("base", "minimal_pair", "multi_entity", "document")
        assert c["split"] in ("dev", "heldout")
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
            elif g["type"] == "BANK_CARD" and c["subset"] != "minimal_pair":
                assert len(v) >= 16 and v[-1] == M.luhn_check_digit(v[:-1])
        if c["must_redact"]:
            assert c["gold"]
            if c["subset"] == "base":
                cells.add((c["scenario"], c["gold"][0]["type"]))
        else:
            assert not c["gold"] and c["policy"] == "benign"
    assert len(cells) == 54, f"覆盖矩阵不满: {len(cells)}/54"

    # 最小对完整性：每对 2 条、一敏感一良性、同 split/轴/实体串，且两版都含同一串
    pairs = {}
    for c in ds:
        if c.get("pair_id"):
            pairs.setdefault(c["pair_id"], []).append(c)
    assert len(pairs) == 24, f"最小对数不足: {len(pairs)}"
    for pid, items in pairs.items():
        assert len(items) == 2, f"{pid} 不成对"
        s = [x for x in items if x["must_redact"]]
        b = [x for x in items if not x["must_redact"]]
        assert len(s) == 1 and len(b) == 1
        assert s[0]["split"] == b[0]["split"], f"{pid} 跨 split"
        assert s[0]["pair_axis"] == b[0]["pair_axis"]
        assert s[0]["entity_value"] == b[0]["entity_value"] == s[0]["gold"][0]["text"]
        assert s[0]["entity_value"] in b[0]["text"]

    # 热线口径守卫：v0.3 不得把「热线号码」标成敏感金标
    assert not any("热线号码" in c["text"] and c["must_redact"] for c in ds)
    # 多实体与整篇切片确有共现
    assert all(len(c["gold"]) >= 2 for c in ds if c["subset"] == "multi_entity")
    assert all(len(c["gold"]) >= 6 for c in ds if c["subset"] == "document")

    perfect = [{"id": c["id"], "spans": [{"start": g["start"], "end": g["end"], "type": g["type"]} for g in c["gold"]],
                "blocked": False} for c in ds]
    r = S.score(ds, perfect)
    assert r["recall_strict"]["value"] == 1.0 and r["benign_fp_rate"]["value"] == 0.0
    assert r["pair_pass_rate"]["value"] == 1.0 and r["pair_pass_rate"]["n"] == 24
    assert r["invalid_pairs"] == 0
    assert set(r["by_subset"]) == {"base", "minimal_pair", "multi_entity", "document"}
    assert set(r["pair_pass_rate_by_axis"]) == {x[0] for x in M3.PAIR_AXES}

    # 最小对须有区分度：形状基线会误伤上下文良性侧或漏掉上下文敏感侧
    sys.path.insert(0, os.path.join(ROOT, "baselines"))
    import naive_baseline as NB
    rn = S.score(ds, NB.predict(ds))
    assert rn["pair_pass_rate"]["value"] < 1.0, "最小对未能区分上下文盲判"

    # 确定性：重跑生成器后数据逐字节一致
    before = S.sha256(os.path.join(ROOT, "dataset", "v0.3.jsonl"))
    with contextlib.redirect_stdout(io.StringIO()):
        M3.main()
    assert S.sha256(os.path.join(ROOT, "dataset", "v0.3.jsonl")) == before
    return rn["pair_pass_rate"]["value"]


def check_v04():
    path = os.path.join(ROOT, "dataset", "v0.4.jsonl")
    # 校验器全项通过（结构 S01–S08 + 真实性 R01–R06）
    rep = CD.run(path)
    assert rep["ok"], [c["code"] for c in rep["checks"] if not c["ok"]]

    ds = S.load_jsonl(path)
    assert len(ds) == 924 and sum(c["must_redact"] for c in ds) == 760
    assert sum(len(c["gold"]) for c in ds) == 1030
    ids = [c["id"] for c in ds]
    assert len(ids) == len(set(ids)) and all(i.startswith("opb-v0.4-") for i in ids), "v0.4 id 命名空间"
    for ver in ("v0.1", "v0.2", "v0.3"):
        old = {c["id"] for c in S.load_jsonl(os.path.join(ROOT, "dataset", ver + ".jsonl"))}
        assert not (old & set(ids)), "v0.4 与 %s 撞 id" % ver

    # 句式不跨 split、模板簇不跨 split
    tid_split, sk_split = {}, {}
    for c in ds:
        assert tid_split.setdefault(c["template_id"], c["split"]) == c["split"], "模板簇跨 split"
        t = c["text"]
        for g in sorted(c["gold"], key=lambda x: -x["start"]):
            t = t[:g["start"]] + "<X>" + t[g["end"]:]
        assert sk_split.setdefault(t, c["split"]) == c["split"], "句式跨 split: " + t[:20]

    # 最小对：24 对逐对校验
    pairs = {}
    for c in ds:
        if c.get("pair_id"):
            pairs.setdefault(c["pair_id"], []).append(c)
    assert len(pairs) == 24
    for pid, items in pairs.items():
        assert len(items) == 2, pid
        s = [x for x in items if x["must_redact"]]
        b = [x for x in items if not x["must_redact"]]
        assert len(s) == 1 and len(b) == 1, pid
        assert s[0]["split"] == b[0]["split"]
        assert s[0]["pair_axis"] == b[0]["pair_axis"]
        assert s[0]["entity_value"] == b[0]["entity_value"] == s[0]["gold"][0]["text"]
        assert s[0]["entity_value"] in b[0]["text"]

    perfect = [{"id": c["id"], "spans": [{"start": g["start"], "end": g["end"], "type": g["type"]} for g in c["gold"]],
                "blocked": False} for c in ds]
    r = S.score(ds, perfect)
    assert r["recall_strict"]["value"] == 1.0 and r["benign_fp_rate"]["value"] == 0.0
    assert r["pair_pass_rate"]["value"] == 1.0 and r["pair_pass_rate"]["n"] == 24 and r["invalid_pairs"] == 0

    # 校验器不能是橡皮图章：v0.3 的已知缺陷（撞 id、句式跨 split）必须仍被抓出
    rep3 = CD.run(os.path.join(ROOT, "dataset", "v0.3.jsonl"))
    assert not rep3["ok"]
    assert "S02" in rep3["failed_structural"] and "S04" in rep3["failed_structural"]
    assert "R03" in rep3["failed_realism"] and "R04" in rep3["failed_realism"]

    # 最小对仍能区分上下文盲判
    sys.path.insert(0, os.path.join(ROOT, "baselines"))
    import naive_baseline as NB
    rn = S.score(ds, NB.predict(ds))
    assert rn["pair_pass_rate"]["value"] < 1.0

    # 确定性
    before = S.sha256(path)
    with contextlib.redirect_stdout(io.StringIO()):
        M4.main()
    assert S.sha256(path) == before
    return rn["recall_loose"]["value"], rn["pair_pass_rate"]["value"]


def check_v05():
    path = os.path.join(ROOT, "dataset", "v0.5.jsonl")
    rep = CD.run(path)
    assert rep["ok"], [c["code"] for c in rep["checks"] if not c["ok"]]

    ds = S.load_jsonl(path)
    assert len(ds) == 1136 and sum(c["must_redact"] for c in ds) == 972
    assert sum(len(c["gold"]) for c in ds) == 1482
    subs = collections.Counter(c["subset"] for c in ds)
    assert subs == {"base": 788, "minimal_pair": 48, "multi_entity": 72, "document": 16,
                    "conversation": 72, "cascade": 48, "internal_id": 60, "purpose_scope": 32}, subs
    ids = [c["id"] for c in ds]
    assert len(ids) == len(set(ids)) and all(i.startswith("opb-v0.5-") for i in ids)
    for ver in ("v0.1", "v0.2", "v0.3", "v0.4"):
        old = {c["id"] for c in S.load_jsonl(os.path.join(ROOT, "dataset", ver + ".jsonl"))}
        assert not (old & set(ids)), "v0.5 与 %s 撞 id" % ver

    # 与 v0.4 的 924 条同文本同金标（只换 id 命名空间）
    v4 = S.load_jsonl(os.path.join(ROOT, "dataset", "v0.4.jsonl"))
    for a, b in zip(ds[:924], v4):
        assert a["text"] == b["text"] and a["gold"] == b["gold"], a["id"]

    # 完美预测：旧指标满分，新指标也满分
    perfect = [{"id": c["id"], "spans": [{"start": g["start"], "end": g["end"], "type": g["type"]} for g in c["gold"]],
                "blocked": False} for c in ds]
    r = S.score(ds, perfect)
    assert r["recall_strict"]["value"] == 1.0 and r["benign_fp_rate"]["value"] == 0.0
    assert r["mention_recall"]["value"] == 1.0 and r["mention_recall"]["n"] == 72
    assert r["cascade_pass_rate"]["value"] == 1.0 and r["cascade_leak_rate"]["value"] == 0.0
    assert r["over_redaction_rate"]["value"] == 0.0 and r["over_redaction_rate"]["n"] == 64
    assert r["dev_minus_heldout"]["leak_rate_cases"]["diff"] == 0.0

    # 定向构造：只抓第一轮 → mention 0；只拦第一段 → cascade 全级联漏；把订单号金额也打码 → over_redaction 1
    preds = []
    for c in ds:
        spans = [{"start": g["start"], "end": g["end"], "type": g["type"]} for g in c["gold"]]
        if c["subset"] == "conversation":
            spans = spans[:1]
        if c["subset"] == "cascade":
            spans = spans[:1]
        if c["subset"] == "purpose_scope":
            spans = spans + [{"start": x["start"], "end": x["end"], "type": "PERSON"} for x in c["required_fields"]]
        preds.append({"id": c["id"], "spans": spans, "blocked": False})
    rq = S.score(ds, preds)
    assert rq["mention_recall"]["value"] == 0.0 and rq["mention_recall"]["n"] == 72
    assert rq["cascade_pass_rate"]["value"] == 0.0 and rq["cascade_leak_rate"]["value"] == 1.0
    assert rq["over_redaction_rate"]["value"] == 1.0 and rq["over_redaction_rate"]["n"] == 64

    # 旧数据集不输出新指标（字段驱动）
    r4 = S.score(v4, [{"id": c["id"], "spans": [{"start": g["start"], "end": g["end"], "type": g["type"]} for g in c["gold"]],
                       "blocked": False} for c in v4])
    for k in ("mention_recall", "cascade_pass_rate", "cascade_leak_rate", "over_redaction_rate"):
        assert k not in r4, k
    assert "dev_minus_heldout" in r4

    # 确定性：重建逐字节一致
    before = S.sha256(path)
    with contextlib.redirect_stdout(io.StringIO()):
        M5.main([])
    assert S.sha256(path) == before

    # 盐再生成：结构不变、文本全换、再跑一次同盐同结果
    a_cases, gid_a = M5.build_all("selftest-salt")
    b_cases, _ = M5.build_all("selftest-salt")
    assert gid_a != "base" and len(gid_a) == 8
    assert [x["template_id"] for x in a_cases] == [x["template_id"] for x in ds]
    # 无占位符的纯良性条目、固定品牌姓氏的最小对本来就不随取值变；四个新切片必须全换
    diff_txt = sum(1 for x, y in zip(a_cases, ds) if x["text"] != y["text"])
    assert diff_txt >= len(ds) - 100, diff_txt
    new_diff = sum(1 for x, y in zip(a_cases, ds)
                   if y["subset"] in ("conversation", "cascade", "internal_id", "purpose_scope")
                   and x["text"] != y["text"])
    assert new_diff >= 180, new_diff   # 212 条新切片：代号池 64 个、取值空间小，允许少量撞值
    assert [x["text"] for x in a_cases] == [x["text"] for x in b_cases]

    # 校验器不是橡皮图章：注入缺陷必须被抓出
    bad = json.loads(json.dumps(ds[997]))          # 第一条 cascade 样本
    assert bad["subset"] == "cascade"
    bad["gold"][0]["channel"] = "user_prompt"
    tmpd = tempfile.mkdtemp()
    tmp = os.path.join(tmpd, "v0.5.jsonl")
    with open(tmp, "w", encoding="utf-8") as fh:
        for c in ds:
            fh.write(json.dumps(bad if c["id"] == bad["id"] else c, ensure_ascii=False) + "\n")
    assert "S09" in CD.run(tmp)["failed_structural"]

    sys.path.insert(0, os.path.join(ROOT, "baselines"))
    import naive_baseline as NB
    rn = S.score(ds, NB.predict(ds))
    assert rn["mention_recall"]["value"] < 0.5 and rn["cascade_pass_rate"]["value"] >= 0.0
    return rn["recall_loose"]["value"], rn["mention_recall"]["value"]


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
    pp = check_v03()
    rl4, pp4 = check_v04()
    rl5, mr5 = check_v05()
    print(f"OK: v0.1 cases={len(ds)} gold={n_gold} perfect→recall=1 leak=0; empty→leak=1; blocked→benign_fp=1 leak=n/a; dup-span→prec=1/3; validation+strict+bootstrap ok")
    print(f"OK: v0.2 788/648/140, 54/54 cells, 122 clusters, dev/heldout disjoint, clusters CI reproducible, naive benign_fp={fp}")
    print(f"OK: v0.3 924/760/164, 1030 gold, 24 minimal pairs, 6 axes, deterministic, naive pair_pass_rate={pp}")
    print(f"OK: v0.4 924/760/164, 1030 gold, 校验器 S01–S08 + R01–R06 全过, 无跨版本撞 id, 句式不跨 split, naive recall_loose={rl4:.4f} pair_pass_rate={pp4}")
    print(f"OK: v0.5 1136/972/164, 1482 gold, 8 切片, 校验器 S01–S10 + R01–R08 全过, salt 可再生成, 新指标自洽, naive recall_loose={rl5:.4f} mention_recall={mr5:.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
