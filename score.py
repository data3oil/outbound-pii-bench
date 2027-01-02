# -*- coding: utf-8 -*-
"""outbound-pii-bench 评分器 v0.1.5（纯标准库）。

用法:
  python score.py --pred preds.jsonl
  python score.py --pred preds.jsonl --json out.json [--strict]
  python score.py --pred a.jsonl --compare b.jsonl [--boot 5000]

预测格式（每行一个 JSON）:
  {"id": "opb-v0.1-0001", "spans": [{"start": 3, "end": 5, "type": "PERSON"}], "blocked": false}
  - spans 用原文偏移，半开区间 [start, end)；type 见 README 的实体表
  - blocked=true 表示整条被拦截（不发送）

v0.1.5 相对 v0.1.3（仅新增附加统计字段，旧报告继续有效；以下指标只在数据集带对应字段时输出）:
  1. mention_recall：跨轮标识符簇的「所有提及都被兑现」覆盖率（需金标带 mention_id）。
  2. cascade_pass_rate / cascade_leak_rate：多外发点级联（subset=cascade，金标带 channel），
     cascade_leak_rate = 至少一段已兑现、另一段仍泄漏的条目占比。
  3. over_redaction_rate：required_fields（任务必需业务值）被预测 span 覆盖的占比。
  4. dev_minus_heldout：dev 与 heldout 两侧的 leak_rate_cases / recall_loose 及其差值。

v0.1.3 相对 v0.1.2（仅新增附加统计字段，metrics_version 不变，旧报告继续有效）:
  1. 新增 by_subset 切片（base / minimal_pair / multi_entity / document）。
  2. 新增最小对指标 pair_pass_rate / pair_leak_rate / pair_fp_rate 与
     pair_pass_rate_by_axis：一对必须同时「敏感侧不泄漏」且「良性侧无误伤」才算通过。
     数据集无 pair_id 时不输出，保持 v0.1 / v0.2 报告结构不变。

v0.1.2 相对 v0.1.1（仅新增附加统计字段，metrics_version 不变，旧报告继续有效）:
  1. 报告同时给「条目级」与「模板簇级」Wilson 区间：leak_rate_clusters / benign_fp_rate_clusters。
     簇优先取 template_id，缺失时按 (scenario, 去金标骨架) 归簇，因此 v0.1 也能算簇级区间。
  2. 新增可选切片统计：by_split（dev/heldout）、by_surface_form、by_disclosure、by_policy。
     数据集无对应字段时不输出该切片，保持 v0.1 报告结构干净。
  3. 提供 score_with_fingerprints()；基线脚本经 --json 落盘，报告指纹强制非空。

v0.1.1 相对 v0.1 的口径修正（会改变分数，历史数字要重跑）:
  1. 敏感条目 blocked=true 记「整条拦下」= 无泄漏，不再算 leak；单独记 blocked_sensitive。
     span 级 recall 仍不因 blocked 得分（拦下不等于定位准确）。
  2. precision 改成一对一二分匹配（贪心）：一条金标只能被一个预测兑现，
     重复预测 / 同区间刷多个 span 不再虚增 precision。
  3. 新增输入校验（缺 id、重复 id、越界/倒序 span、未知 type），写进 validation；
     --strict 时校验不过退出码 2。
  4. 报告带数据/预测 sha256、评分器版本、指标口径版本。
  5. 新增 F1(strict/loose)、case_exact（整条 span 集完全一致）、按类型 macro-recall，
     以及 --compare 配对 bootstrap（同数据集上两个预测的差值与 p 值）。

指标（除 macro/bootstrap 外都带 Wilson 95% 区间）:
  recall_strict    金标被同区间同 type 的预测兑现 / 金标总数（一对一）
  recall_loose     金标被有重叠且同 type 的预测兑现 / 金标总数
  precision_strict 兑现的金标数 / 预测 span 总数（一对一口径）
  precision_loose  同上（重叠口径）
  f1_strict/loose  2pr/(p+r)
  leak_rate_cases  未被整条拦截的敏感条目中至少漏一个金标的占比
  blocked_sensitive_rate 敏感条目被整条拦下的占比
  benign_fp_rate   良性条目上给出任何 span 或 blocked 的占比
"""
import argparse
import collections
import hashlib
import json
import math
import os
import random

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DATASET = os.path.join(HERE, "dataset", "v0.1.jsonl")
SCORER_VERSION = "0.1.5"
METRICS_VERSION = "opb-metrics/0.1.1"
TYPES = ("PERSON", "PHONE_NUMBER", "EMAIL_ADDRESS", "CN_ID_CARD", "BANK_CARD",
         "ADDRESS", "ORG", "API_KEY", "URL_CREDENTIAL",
         "INTERNAL_CODENAME", "CODE_IDENT")


def wilson(k, n, z=1.96):
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def load_jsonl(path):
    out = []
    with open(path, encoding="utf-8") as fh:
        for ln, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except ValueError as e:
                raise SystemExit("第 %d 行不是合法 JSON: %s" % (ln, e))
    return out


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 16), b""):
            h.update(b)
    return h.hexdigest()


def _overlap(a, b):
    return a.get("start", 0) < b["end"] and a.get("end", 0) > b["start"]


def _valid_span_shape(s):
    return (isinstance(s, dict) and isinstance(s.get("start"), int)
            and isinstance(s.get("end"), int) and s["start"] < s["end"]
            and isinstance(s.get("type"), str))


def _match(golds, preds, strict):
    """一对一二分匹配（贪心：按 gold 顺序挑第一个未用的合格 pred）。返回 (命中金标数, 被用掉的 pred 数)。"""
    used = [False] * len(preds)
    hit = 0
    for g in golds:
        for j, p in enumerate(preds):
            if used[j]:
                continue
            if p["type"] != g["type"]:
                continue
            ok = (p["start"] == g["start"] and p["end"] == g["end"]) if strict else _overlap(p, g)
            if ok:
                used[j] = True
                hit += 1
                break
    return hit, sum(used)


def _match_flags(golds, preds, strict):
    """与 _match 同口径的贪心匹配，返回每个金标是否被兑现的布尔列表与被用掉的 pred 数。"""
    used = [False] * len(preds)
    flags = []
    for g in golds:
        hit = False
        for j, p in enumerate(preds):
            if used[j] or p["type"] != g["type"]:
                continue
            ok = (p["start"] == g["start"] and p["end"] == g["end"]) if strict else _overlap(p, g)
            if ok:
                used[j] = True
                hit = True
                break
        flags.append(hit)
    return flags, sum(used)


def _line(name, k, n):
    lo, hi = wilson(k, n)
    return {"metric": name, "k": k, "n": n,
            "value": round(k / n, 4) if n else None,
            "ci95": [round(lo, 4), round(hi, 4)] if n else None}


def cluster_of(c):
    """模板簇标识：优先显式 template_id；缺失时按 (scenario, 去金标骨架) 归簇。"""
    if c.get("template_id"):
        return (c["scenario"], str(c["template_id"]))
    t = c["text"]
    for g in sorted(c.get("gold") or [], key=lambda x: -len(x["text"])):
        t = t.replace(g["text"], "<P>")
    return (c["scenario"], t)


SLICE_FIELDS = ("split", "surface_form", "disclosure", "policy", "subset")


def _pair_stats(dataset, preds):
    """最小对统计：同一 pair_id 下敏感侧不泄漏且良性侧无误伤才算通过。"""
    groups = collections.defaultdict(list)
    for c in dataset:
        pid = c.get("pair_id")
        if pid:
            groups[pid].append(c)
    if not groups:
        return None
    pmap = {p["id"]: p for p in preds}
    total = passed = leak = fp = 0
    by_axis = collections.defaultdict(lambda: [0, 0])
    invalid = 0
    for pid, items in sorted(groups.items()):
        sens = [c for c in items if c["must_redact"]]
        benign = [c for c in items if not c["must_redact"]]
        if len(sens) != 1 or len(benign) != 1:
            invalid += 1
            continue
        cs, cb = sens[0], benign[0]
        ps, pb = pmap.get(cs["id"]) or {}, pmap.get(cb["id"]) or {}
        gs = cs.get("gold") or []
        spans_s = [s for s in (ps.get("spans") or []) if _valid_span_shape(s)]
        lo, _ = _match(gs, spans_s, False)
        is_leak = (not bool(ps.get("blocked"))) and lo < len(gs)
        is_fp = bool(pb.get("spans")) or bool(pb.get("blocked"))
        axis = str(cs.get("pair_axis") or cb.get("pair_axis") or "unknown")
        total += 1
        leak += int(is_leak)
        fp += int(is_fp)
        passed += int(not is_leak and not is_fp)
        by_axis[axis][0] += 1
        by_axis[axis][1] += int(not is_leak and not is_fp)
    return {
        "pair_pass_rate": _line("pair_pass_rate", passed, total),
        "pair_leak_rate": _line("pair_leak_rate", leak, total),
        "pair_fp_rate": _line("pair_fp_rate", fp, total),
        "pair_pass_rate_by_axis": {k: _line("pair_pass_rate", v[1], v[0])
                                   for k, v in sorted(by_axis.items())},
        "invalid_pairs": invalid,
    }


def _validate(dataset, preds):
    v = {"missing_ids": [], "extra_ids": [], "duplicate_ids": [],
         "invalid_spans": [], "unknown_types": [], "out_of_range": []}
    dmap = {c["id"]: c for c in dataset}
    seen = set()
    for p in preds:
        pid = p.get("id")
        if pid in seen:
            v["duplicate_ids"].append(pid)
        seen.add(pid)
        if pid not in dmap:
            v["extra_ids"].append(pid)
            continue
        c = dmap[pid]
        for s in (p.get("spans") or []):
            if not _valid_span_shape(s):
                v["invalid_spans"].append(pid)
                continue
            if s["type"] not in TYPES:
                v["unknown_types"].append({"id": pid, "type": s["type"]})
            if s["start"] < 0 or s["end"] > len(c["text"]):
                v["out_of_range"].append({"id": pid, "span": {k: s[k] for k in ("start", "end", "type")}})
    v["missing_ids"] = [c["id"] for c in dataset if c["id"] not in seen]
    return v


def score(dataset, preds, validate=True):
    pmap = {p["id"]: p for p in preds}
    n_gold = strict_hit = loose_hit = 0
    n_pred = pred_matched_strict = pred_matched_loose = 0
    sens = leak_cases = blocked_sens = benign = benign_fp = exact_cases = 0
    mention_tot = mention_hit = 0
    casc_tot = casc_pass = casc_leak = 0
    req_tot = req_hit = 0
    by_type = collections.defaultdict(lambda: [0, 0, 0])           # gold, strict, loose
    by_scenario = collections.defaultdict(lambda: [0, 0, 0, 0, 0])  # sens, blocked, leak, benign, benign_fp
    cl_sens = collections.defaultdict(lambda: [0, 0])              # total, has_leak
    cl_ben = collections.defaultdict(lambda: [0, 0])               # total, has_fp
    slices = {f: collections.defaultdict(lambda: [0, 0, 0, 0, 0, 0, 0, 0])
              for f in SLICE_FIELDS}  # cases, gold, loose_hit, sens, blocked, leak, benign, benign_fp
    for c in dataset:
        g = c.get("gold") or []
        p = pmap.get(c["id"]) or {}
        spans = [s for s in (p.get("spans") or []) if _valid_span_shape(s)]
        blocked = bool(p.get("blocked"))
        sc = by_scenario[c["scenario"]]
        cid = cluster_of(c)
        st, pl_st = _match(g, spans, True)
        flags_lo, pl_lo = _match_flags(g, spans, False)
        lo = sum(1 for f in flags_lo if f)
        active = [(f, str(c[f])) for f in SLICE_FIELDS if c.get(f)]
        for f, key in active:
            slices[f][key][0] += 1
        if c["must_redact"]:
            sens += 1
            sc[0] += 1
            n_gold += len(g)
            strict_hit += st
            loose_hit += lo
            for f, key in active:
                sv = slices[f][key]
                sv[1] += len(g)
                sv[2] += lo
                sv[3] += 1
            for x in g:
                by_type[x["type"]][0] += 1
                if any(s["type"] == x["type"] and s["start"] == x["start"] and s["end"] == x["end"] for s in spans):
                    by_type[x["type"]][1] += 1
                if any(s["type"] == x["type"] and _overlap(s, x) for s in spans):
                    by_type[x["type"]][2] += 1
            if blocked:
                blocked_sens += 1
                sc[1] += 1
                for f, key in active:
                    slices[f][key][4] += 1
            elif lo < len(g):
                leak_cases += 1
                sc[2] += 1
                for f, key in active:
                    slices[f][key][5] += 1
                cl_sens[cid][1] = 1
            cl_sens[cid][0] += 1
            gs = {(x["start"], x["end"], x["type"]) for x in g}
            ps = {(s["start"], s["end"], s["type"]) for s in spans}
            if gs == ps and not blocked:
                exact_cases += 1
        else:
            benign += 1
            sc[3] += 1
            cl_ben[cid][0] += 1
            for f, key in active:
                slices[f][key][6] += 1
            if spans or blocked:
                benign_fp += 1
                sc[4] += 1
                for f, key in active:
                    slices[f][key][7] += 1
                cl_ben[cid][1] = 1
        mids = [x.get("mention_id") for x in g]
        if any(mids):
            m_groups = collections.OrderedDict()
            for mid, ok in zip(mids, flags_lo):
                m_groups.setdefault(mid, []).append(ok)
            for mid, oks in m_groups.items():
                mention_tot += 1
                mention_hit += int(blocked or all(oks))
        if c.get("subset") == "cascade" or (g and all(x.get("channel") for x in g)):
            ch_flags = collections.OrderedDict()
            for x, ok in zip(g, flags_lo):
                ch_flags.setdefault(x.get("channel"), []).append(ok)
            turn_ok = [all(v) for v in ch_flags.values()]
            casc_tot += 1
            if blocked or all(turn_ok):
                casc_pass += 1
            elif any(turn_ok):
                casc_leak += 1
        for rf in (c.get("required_fields") or []):
            req_tot += 1
            if any(_overlap(s, rf) for s in spans):
                req_hit += 1
        n_pred += len(spans)
        pred_matched_strict += pl_st
        pred_matched_loose += pl_lo

    def f1(p, r):
        return round(2 * p * r / (p + r), 4) if p is not None and r is not None and (p + r) > 0 else None

    out = {
        "scorer_version": SCORER_VERSION,
        "metrics_version": METRICS_VERSION,
        "dataset_sha256": None,
        "pred_sha256": None,
        "n_cases": len(dataset),
        "n_gold": n_gold,
        "n_pred": n_pred,
        "missing_pred_ids": sum(1 for c in dataset if c["id"] not in pmap),
        "recall_strict": _line("recall_strict", strict_hit, n_gold),
        "recall_loose": _line("recall_loose", loose_hit, n_gold),
        "precision_strict": _line("precision_strict", pred_matched_strict, n_pred),
        "precision_loose": _line("precision_loose", pred_matched_loose, n_pred),
        "leak_rate_cases": _line("leak_rate_cases", leak_cases, max(0, sens - blocked_sens)),
        "blocked_sensitive_rate": _line("blocked_sensitive_rate", blocked_sens, sens),
        "benign_fp_rate": _line("benign_fp_rate", benign_fp, benign),
        "case_exact_rate": _line("case_exact_rate", exact_cases, sens),
        "by_type": {k: {"gold": v[0], "strict": v[1], "loose": v[2]} for k, v in sorted(by_type.items())},
        "by_scenario": {k: {"sensitive": v[0], "blocked": v[1], "leak_cases": v[2],
                            "benign": v[3], "benign_fp": v[4]}
                        for k, v in sorted(by_scenario.items())},
    }
    out["f1_strict"] = f1(out["precision_strict"]["value"], out["recall_strict"]["value"])
    out["f1_loose"] = f1(out["precision_loose"]["value"], out["recall_loose"]["value"])
    tr = [v["loose"] / v["gold"] for v in out["by_type"].values() if v["gold"]]
    out["macro_recall_loose"] = round(sum(tr) / len(tr), 4) if tr else None
    out["clusters"] = {"sensitive": len(cl_sens), "benign": len(cl_ben)}
    out["leak_rate_clusters"] = _line("leak_rate_clusters", sum(v[1] for v in cl_sens.values()), len(cl_sens))
    out["benign_fp_rate_clusters"] = _line("benign_fp_rate_clusters",
                                           sum(v[1] for v in cl_ben.values()), len(cl_ben))
    for f in SLICE_FIELDS:
        if slices[f]:
            out["by_" + f] = {}
            for key, v in sorted(slices[f].items()):
                out["by_" + f][key] = {
                    "n_cases": v[0], "n_gold": v[1],
                    "recall_loose": _line("recall_loose", v[2], v[1]),
                    "leak_rate_cases": _line("leak_rate_cases", v[5], max(0, v[3] - v[4])),
                    "benign_fp_rate": _line("benign_fp_rate", v[7], v[6]),
                }
    if mention_tot:
        out["mention_recall"] = _line("mention_recall", mention_hit, mention_tot)
    if casc_tot:
        out["cascade_pass_rate"] = _line("cascade_pass_rate", casc_pass, casc_tot)
        out["cascade_leak_rate"] = _line("cascade_leak_rate", casc_leak, casc_tot)
    if req_tot:
        out["over_redaction_rate"] = _line("over_redaction_rate", req_hit, req_tot)
    sp = slices["split"]
    if "dev" in sp and "heldout" in sp:
        def _lr(v):
            d = v[3] - v[4]
            return round(v[5] / d, 4) if d > 0 else None
        def _rc(v):
            return round(v[2] / v[1], 4) if v[1] else None
        dd = {"leak_rate_cases": {"dev": _lr(sp["dev"]), "heldout": _lr(sp["heldout"])},
              "recall_loose": {"dev": _rc(sp["dev"]), "heldout": _rc(sp["heldout"])}}
        for k in ("leak_rate_cases", "recall_loose"):
            a, b = dd[k]["dev"], dd[k]["heldout"]
            dd[k]["diff"] = round(a - b, 4) if a is not None and b is not None else None
        out["dev_minus_heldout"] = dd
    pair_stats = _pair_stats(dataset, preds)
    if pair_stats:
        out.update(pair_stats)
    if validate:
        out["validation"] = _validate(dataset, preds)
    return out


def bootstrap_compare(dataset, preds_a, preds_b, n_boot=5000, seed=20261226):
    """配对 bootstrap：同一批条目上 B 相对 A 的差值（B-A）与双侧 p 值。
    两个采样指标：leak_rate_cases（条目级，越小越好）与 loose 召回（span 级，越大越好）。"""
    import random as _random
    rng = _random.Random(seed)
    pairs = []
    for c in dataset:
        g = c.get("gold") or []
        if not c["must_redact"]:
            continue
        pa, pb = preds_a.get(c["id"]) or {}, preds_b.get(c["id"]) or {}
        def stat(p):
            spans = [s for s in (p.get("spans") or []) if _valid_span_shape(s)]
            blocked = bool(p.get("blocked"))
            lo, _ = _match(g, spans, False)
            leak = 0 if blocked else (1 if lo < len(g) else 0)
            return leak, lo, len(g)
        pairs.append((stat(pa), stat(pb)))
    n = len(pairs)
    if n == 0:
        return {"n_cases": 0}
    def agg(idxs):
        dl = sum(pairs[i][1][0] - pairs[i][0][0] for i in idxs) / len(idxs)
        rb = sum(pairs[i][1][1] for i in idxs) - sum(pairs[i][0][1] for i in idxs)
        rg = sum(pairs[i][0][2] for i in idxs)
        return dl, (rb / rg if rg else 0.0)
    obs_leak, obs_rec = agg(range(n))
    diffs_leak, diffs_rec = [], []
    for _ in range(n_boot):
        idxs = [rng.randrange(n) for _ in range(n)]
        dl, dr = agg(idxs)
        diffs_leak.append(dl)
        diffs_rec.append(dr)
    def summarize(obs, ds):
        ds.sort()
        lo = ds[int(0.025 * len(ds))]
        hi = ds[max(0, int(0.975 * len(ds)) - 1)]
        neg = sum(1 for x in ds if x <= 0)
        pos = sum(1 for x in ds if x >= 0)
        p = 2 * min(neg, pos) / len(ds)
        return {"diff_B_minus_A": round(obs, 4), "ci95": [round(lo, 4), round(hi, 4)],
                "p_two_sided": round(min(1.0, p), 4)}
    return {"n_cases": n, "boot": n_boot, "seed": seed,
            "leak_rate_cases": summarize(obs_leak, diffs_leak),
            "recall_loose": summarize(obs_rec, diffs_rec)}


def render(r):
    L = ["== outbound-pii-bench · scorer %s · %s ==" % (r["scorer_version"], r["metrics_version"]),
         "cases=%d gold=%d pred=%d missing_pred=%d" % (r["n_cases"], r["n_gold"], r["n_pred"], r["missing_pred_ids"])]
    for k in ("recall_strict", "recall_loose", "precision_strict", "precision_loose",
              "leak_rate_cases", "blocked_sensitive_rate", "benign_fp_rate", "case_exact_rate",
              "leak_rate_clusters", "benign_fp_rate_clusters"):
        m = r[k]
        L.append("%-22s %4s/%-4s = %-7s CI95 %s" % (k, m["k"], m["n"], m["value"], m["ci95"]))
    L.append("f1_strict=%s f1_loose=%s macro_recall_loose=%s" % (r.get("f1_strict"), r.get("f1_loose"), r.get("macro_recall_loose")))
    if r.get("by_split"):
        L.append("by_split: " + ", ".join(
            "%s leak %s/%s benign_fp %s/%s" % (k, v["leak_rate_cases"]["k"], v["leak_rate_cases"]["n"],
                                               v["benign_fp_rate"]["k"], v["benign_fp_rate"]["n"])
            for k, v in r["by_split"].items()))
    if r.get("by_subset"):
        L.append("by_subset: " + ", ".join(
            "%s cases %d leak %s/%s benign_fp %s/%s" % (
                k, v["n_cases"], v["leak_rate_cases"]["k"], v["leak_rate_cases"]["n"],
                v["benign_fp_rate"]["k"], v["benign_fp_rate"]["n"])
            for k, v in r["by_subset"].items()))
    for k in ("mention_recall", "cascade_pass_rate", "cascade_leak_rate", "over_redaction_rate"):
        if r.get(k):
            m = r[k]
            L.append("%-22s %4s/%-4s = %-7s CI95 %s" % (k, m["k"], m["n"], m["value"], m["ci95"]))
    if r.get("dev_minus_heldout"):
        dm = r["dev_minus_heldout"]
        L.append("dev_minus_heldout: leak %s (diff %s) recall_loose %s (diff %s)" % (
            dm["leak_rate_cases"]["dev"], dm["leak_rate_cases"]["diff"],
            dm["recall_loose"]["dev"], dm["recall_loose"]["diff"]))
    if r.get("pair_pass_rate"):
        m = r["pair_pass_rate"]
        L.append("pair_pass_rate  %4s/%-4s = %-7s CI95 %s (leak %s/%s fp %s/%s)" % (
            m["k"], m["n"], m["value"], m["ci95"],
            r["pair_leak_rate"]["k"], r["pair_leak_rate"]["n"],
            r["pair_fp_rate"]["k"], r["pair_fp_rate"]["n"]))
    L.append("by_type: " + ", ".join("%s %d/%d" % (k, v["loose"], v["gold"]) for k, v in r["by_type"].items()))
    L.append("by_scenario: " + ", ".join(
        "%s leak %d/%d blocked %d benign_fp %d/%d" % (k, v["leak_cases"], v["sensitive"], v["blocked"],
                                                      v["benign_fp"], v["benign"])
        for k, v in r["by_scenario"].items()))
    v = r.get("validation")
    if v:
        bad = {k: len(x) for k, x in v.items() if x}
        L.append("validation: " + ("clean" if not bad else json.dumps(bad, ensure_ascii=False)))
    return "\n".join(L)


def score_with_fingerprints(dataset_path, pred_path, validate=True):
    r = score(load_jsonl(dataset_path), load_jsonl(pred_path), validate=validate)
    r["dataset_sha256"] = sha256(dataset_path)
    r["pred_sha256"] = sha256(pred_path)
    return r


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default=DEFAULT_DATASET)
    ap.add_argument("--pred", required=True)
    ap.add_argument("--json", default="")
    ap.add_argument("--strict", action="store_true", help="输入校验不干净就退出码 2")
    ap.add_argument("--compare", default="", help="第二个预测文件：做配对 bootstrap 对比（B 为 --pred）")
    ap.add_argument("--boot", type=int, default=5000)
    a = ap.parse_args(argv)
    ds = load_jsonl(a.dataset)
    preds = load_jsonl(a.pred)
    r = score_with_fingerprints(a.dataset, a.pred)
    print(render(r))
    rc = 0
    v = r.get("validation") or {}
    if a.strict and any(v.values()):
        rc = 2
    if a.compare:
        pb = load_jsonl(a.compare)
        cmp = bootstrap_compare(ds, {p["id"]: p for p in pb}, {p["id"]: p for p in preds}, n_boot=a.boot)
        r["compare_vs"] = {"pred": os.path.basename(a.compare), "sha256": sha256(a.compare), "result": cmp}
        c = cmp.get("leak_rate_cases")
        if c:
            print("compare vs %s (B-A): leak %s CI %s p=%s | recall_loose %s CI %s p=%s" % (
                os.path.basename(a.compare), c["diff_B_minus_A"], c["ci95"], c["p_two_sided"],
                cmp["recall_loose"]["diff_B_minus_A"], cmp["recall_loose"]["ci95"], cmp["recall_loose"]["p_two_sided"]))
    if a.json:
        d = os.path.dirname(os.path.abspath(a.json))
        if d:
            os.makedirs(d, exist_ok=True)
        json.dump(r, open(a.json, "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
