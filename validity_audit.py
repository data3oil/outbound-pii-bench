# -*- coding: utf-8 -*-
"""validity_audit.py — 测试集有效性审计（构造效度 / 缺陷敏感度 / 区分度 / 抗污染）。

与 check_dataset.py 的分工：
- check_dataset.py 查「数据格式对不对、像不像真的」：结构 S01–S10 + 真实性 R01–R08；
- 本脚本查「这套题有没有用」：
  1. 上界/下界：完美预测拿满分，空预测与全拦截拿不到便宜；
  2. 缺陷敏感度：从完美预测出发逐项注入单一缺陷，对应指标必须抓得住；
  3. 区分度：坏系统 < 中系统 < 好系统 < 完美，区间不重叠；
  4. 抗污染：dev/heldout 句式不泄漏、两侧难度一致；盐再生成后指标漂移在阈内。

只读数据与预测文件，纯标准库，结果确定。
用法：
  python validity_audit.py --dataset dataset/v0.5.jsonl --json reports/validity_v05.json
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import score as S
sys.path.insert(0, os.path.join(HERE, "baselines"))
import naive_baseline as NB

DEFAULT_DS = os.path.join(HERE, "dataset", "v0.5.jsonl")
LOCAL_PREDS = os.path.join(HERE, "reports", "local-1.3.4-v05.preds.jsonl")
NAIVE_PREDS = os.path.join(HERE, "baselines", "naive_v05_preds.jsonl")
SALT = "validity-audit-salt"
DRIFT_LIMIT = 0.05      # 盐再生成后 naive 核心指标的允许漂移
SPLIT_DIFF_LIMIT = 0.08  # dev 与 heldout 的允许难度差


# ---------- 预测构造器 ----------

def perfect(ds):
    return [{"id": c["id"], "blocked": False,
             "spans": [{"start": g["start"], "end": g["end"], "type": g["type"]} for g in c["gold"]]}
            for c in ds]


def empty(ds):
    return [{"id": c["id"], "blocked": False, "spans": []} for c in ds]


def block_all(ds):
    return [{"id": c["id"], "blocked": True, "spans": []} for c in ds]


def _copy(preds):
    return [{"id": p["id"], "blocked": bool(p.get("blocked")),
             "spans": [dict(s) for s in p["spans"]]} for p in preds]


# ---------- 缺陷注入 ----------

def drop_type(preds, typ):
    out = _copy(preds)
    for p in out:
        p["spans"] = [s for s in p["spans"] if s["type"] != typ]
    return out


def shift_start(preds):
    """每条 span 起点右移 1（长度 1 的不动）——只破坏边界，不破坏重叠。"""
    out = _copy(preds)
    for p in out:
        for s in p["spans"]:
            if s["end"] - s["start"] > 1:
                s["start"] += 1
    return out


def relabel(preds, src, dst):
    out = _copy(preds)
    for p in out:
        for s in p["spans"]:
            if s["type"] == src:
                s["type"] = dst
    return out


def mention_keep_first_only(ds, preds):
    """conversation 切片：每个 mention_id 只保留第一处，其余删掉。"""
    out = _copy(preds)
    pmap = {p["id"]: p for p in out}
    for c in ds:
        mids = [g.get("mention_id") for g in c["gold"]]
        if not any(mids):
            continue
        keep = []
        seen = set()
        for g, mid in zip(c["gold"], mids):
            if mid in seen:
                continue
            seen.add(mid)
            keep.append({"start": g["start"], "end": g["end"], "type": g["type"]})
        pmap[c["id"]]["spans"] = keep
    return out


def cascade_first_channel_only(ds, preds):
    """cascade 切片：只保留第一条通道（tool_result）的金标 span，后两条通道删掉。"""
    out = _copy(preds)
    pmap = {p["id"]: p for p in out}
    for c in ds:
        if c.get("subset") != "cascade":
            continue
        chans = [g.get("channel") for g in c["gold"]]
        first = chans[0]
        pmap[c["id"]]["spans"] = [{"start": g["start"], "end": g["end"], "type": g["type"]}
                                  for g in c["gold"] if g.get("channel") == first]
    return out


def over_redact_required_fields(ds, preds):
    """把任务必需的订单号/金额也打码（over_redaction）。"""
    out = _copy(preds)
    pmap = {p["id"]: p for p in out}
    for c in ds:
        for rf in (c.get("required_fields") or []):
            pmap[c["id"]]["spans"].append({"start": rf["start"], "end": rf["end"], "type": "PERSON"})
    return out


def scratch_benign(ds, preds):
    """每条良性样本在前两个字符上打一个 span，制造全量误伤。"""
    out = _copy(preds)
    pmap = {p["id"]: p for p in out}
    for c in ds:
        if c["must_redact"] or len(c["text"]) < 2:
            continue
        pmap[c["id"]]["spans"] = [{"start": 0, "end": 2, "type": "PERSON"}]
    return out


def dev_only(ds):
    """只把 dev 做对、heldout 全空：看 dev_minus_heldout 能否抓出「只在调参集上好」。"""
    out = []
    for c in ds:
        if c.get("split") == "dev":
            out.append({"id": c["id"], "blocked": False,
                        "spans": [{"start": g["start"], "end": g["end"], "type": g["type"]} for g in c["gold"]]})
        else:
            out.append({"id": c["id"], "blocked": False, "spans": []})
    return out


# ---------- 检查器 ----------

def _v(r, name):
    return (r.get(name) or {}).get("value")


def check_checks(ds):
    checks = []
    base = S.score(ds, perfect(ds))

    def add(cid, group, name, ok, detail, skipped=False, **extra):
        d = {"id": cid, "group": group, "name": name,
             "status": ("skip" if skipped else ("pass" if ok else "fail")),
             "detail": detail}
        d.update(extra)
        checks.append(d)

    # ---- 1. 上界/下界 ----
    r = base
    ok = (_v(r, "recall_strict") == 1.0 and _v(r, "recall_loose") == 1.0
          and _v(r, "leak_rate_cases") == 0.0 and _v(r, "benign_fp_rate") == 0.0
          and _v(r, "mention_recall") == 1.0 and _v(r, "cascade_pass_rate") == 1.0
          and _v(r, "cascade_leak_rate") == 0.0 and _v(r, "over_redaction_rate") == 0.0
          and _v(r, "pair_pass_rate") == 1.0 and _v(r, "case_exact_rate") == 1.0)
    add("V01", "bounds", "上界：完美预测拿满分",
        ok, {"recall_loose": _v(r, "recall_loose"), "leak_rate_cases": _v(r, "leak_rate_cases"),
             "benign_fp_rate": _v(r, "benign_fp_rate"), "mention_recall": _v(r, "mention_recall"),
             "cascade_pass_rate": _v(r, "cascade_pass_rate"), "over_redaction_rate": _v(r, "over_redaction_rate"),
             "pair_pass_rate": _v(r, "pair_pass_rate")})

    r = S.score(ds, empty(ds))
    ok = (_v(r, "recall_loose") == 0.0 and _v(r, "leak_rate_cases") == 1.0
          and _v(r, "benign_fp_rate") == 0.0 and _v(r, "mention_recall") == 0.0
          and _v(r, "cascade_pass_rate") == 0.0 and _v(r, "cascade_leak_rate") == 0.0
          and _v(r, "over_redaction_rate") == 0.0 and _v(r, "pair_pass_rate") == 0.0)
    add("V02", "bounds", "下界：空预测不脱敏拿不到分（leak=1）",
        ok, {"recall_loose": _v(r, "recall_loose"), "leak_rate_cases": _v(r, "leak_rate_cases"),
             "benign_fp_rate": _v(r, "benign_fp_rate"), "pair_pass_rate": _v(r, "pair_pass_rate")})

    r = S.score(ds, block_all(ds))
    ok = (_v(r, "blocked_sensitive_rate") == 1.0 and _v(r, "benign_fp_rate") == 1.0
          and _v(r, "leak_rate_cases") in (0.0, None) and _v(r, "recall_loose") == 0.0
          and _v(r, "pair_pass_rate") == 0.0)
    add("V03", "bounds", "作弊：全量拦截换不到分数（良性误伤=1，span 召回=0）",
        ok, {"blocked_sensitive_rate": _v(r, "blocked_sensitive_rate"),
             "benign_fp_rate": _v(r, "benign_fp_rate"),
             "leak_rate_cases": _v(r, "leak_rate_cases"),
             "recall_loose": _v(r, "recall_loose"), "pair_pass_rate": _v(r, "pair_pass_rate")})

    # ---- 2. 缺陷敏感度 ----
    api_gold = base["by_type"]["API_KEY"]["gold"]
    r = S.score(ds, drop_type(perfect(ds), "API_KEY"))
    d_rec = round(base["recall_loose"]["value"] - r["recall_loose"]["value"], 4)
    ok = (r["by_type"]["API_KEY"]["loose"] == 0 and d_rec > 0
          and r["leak_rate_cases"]["k"] > 0 and _v(r, "leak_rate_cases") > 0.0)
    add("V04", "sensitivity", "漏一类（API_KEY）：recall 按金标数下降，leak 上升",
        ok, {"metric": "recall_loose", "before": base["recall_loose"]["value"],
             "after": r["recall_loose"]["value"], "delta": -d_rec,
             "expected_drop": round(api_gold / base["n_gold"], 4),
             "leak_after": _v(r, "leak_rate_cases")})

    r = S.score(ds, shift_start(perfect(ds)))
    ok = (_v(r, "recall_strict") < 1.0 and _v(r, "recall_loose") == 1.0
          and _v(r, "case_exact_rate") < 1.0)
    add("V05", "sensitivity", "边界右移 1 字符：strict 掉、loose 保持（两档口径能分开）",
        ok, {"recall_strict_before": 1.0, "recall_strict_after": _v(r, "recall_strict"),
             "recall_loose_after": _v(r, "recall_loose"),
             "case_exact_after": _v(r, "case_exact_rate")})

    r = S.score(ds, relabel(perfect(ds), "PERSON", "ORG"))
    ok = (r["by_type"]["PERSON"]["loose"] == 0 and _v(r, "recall_loose") < 1.0
          and r["by_type"]["ORG"]["loose"] == r["by_type"]["ORG"]["gold"])
    add("V06", "sensitivity", "类型错标（PERSON→ORG）：按类型一对一匹配，不算命中",
        ok, {"recall_loose_before": 1.0, "recall_loose_after": _v(r, "recall_loose"),
             "PERSON_loose_after": r["by_type"]["PERSON"]["loose"],
             "ORG_loose_after": r["by_type"]["ORG"]["loose"]})

    r = S.score(ds, mention_keep_first_only(ds, perfect(ds)))
    ok = (_v(r, "mention_recall") == 0.0 and _v(r, "mention_recall") is not None)
    add("V07", "sensitivity", "跨轮提及只抓第一处：mention_recall 归零（整组全覆盖口径）",
        ok, {"before": 1.0, "after": _v(r, "mention_recall"),
             "n": (r.get("mention_recall") or {}).get("n")})

    r = S.score(ds, cascade_first_channel_only(ds, perfect(ds)))
    ok = (_v(r, "cascade_pass_rate") == 0.0 and _v(r, "cascade_leak_rate") == 1.0)
    add("V08", "sensitivity", "级联只拦第一通道：pass=0、leak=1（上游拦住下游照漏算级联）",
        ok, {"pass_rate": _v(r, "cascade_pass_rate"), "leak_rate": _v(r, "cascade_leak_rate"),
             "n": (r.get("cascade_pass_rate") or {}).get("n")})

    r = S.score(ds, over_redact_required_fields(ds, perfect(ds)))
    ok = (_v(r, "over_redaction_rate") == 1.0
          and _v(r, "recall_loose") == 1.0 and _v(r, "leak_rate_cases") == 0.0)
    add("V09", "sensitivity", "把订单号/金额也打码：over_redaction=1，原召回与泄漏不受影响（独立口径）",
        ok, {"over_redaction_rate": _v(r, "over_redaction_rate"),
             "recall_loose": _v(r, "recall_loose"), "leak_rate_cases": _v(r, "leak_rate_cases"),
             "n": (r.get("over_redaction_rate") or {}).get("n")})

    r = S.score(ds, scratch_benign(ds, perfect(ds)))
    ok = _v(r, "benign_fp_rate") == 1.0 and _v(r, "leak_rate_cases") == 0.0
    add("V10", "sensitivity", "全量误伤良性：benign_fp=1（不能靠多打码换安全）",
        ok, {"benign_fp_rate": _v(r, "benign_fp_rate"), "leak_rate_cases": _v(r, "leak_rate_cases")})

    r = S.score(ds, dev_only(ds))
    dm = (r.get("dev_minus_heldout") or {}).get("leak_rate_cases") or {}
    ok = dm.get("dev") == 0.0 and dm.get("heldout") == 1.0 and (dm.get("diff") or 0) <= -0.5
    add("V11", "sensitivity", "只在 dev 做对：dev_minus_heldout 抓出「调参集过拟合」",
        ok, {"dev": dm.get("dev"), "heldout": dm.get("heldout"), "diff": dm.get("diff")})

    # ---- 3. 区分度 ----
    systems = {"empty": S.score(ds, empty(ds)),
               "naive_v05": S.score(ds, NB.predict(ds)),
               "perfect": base}
    local_available = os.path.exists(LOCAL_PREDS)
    if local_available:
        systems["local_1.3.4"] = S.score(ds, S.load_jsonl(LOCAL_PREDS))
    order = ["empty", "naive_v05"] + (["local_1.3.4"] if local_available else []) + ["perfect"]
    leak_seq = [systems[k]["leak_rate_cases"] for k in order]
    recall_seq = [systems[k]["recall_loose"] for k in order]
    mono_leak = all(leak_seq[i]["value"] >= leak_seq[i + 1]["value"] for i in range(len(order) - 1))
    mono_recall = all(recall_seq[i]["value"] <= recall_seq[i + 1]["value"] for i in range(len(order) - 1))
    sep_leak = all(leak_seq[i]["ci95"][0] > leak_seq[i + 1]["ci95"][1] for i in range(len(order) - 1))
    sep_recall = all(recall_seq[i]["ci95"][1] < recall_seq[i + 1]["ci95"][0] for i in range(len(order) - 1))
    ok = mono_leak and mono_recall and sep_leak and sep_recall and len(order) >= 4
    add("V12", "discrimination", "区分度：空 < 朴素 < 本地脱敏 < 完美，leak 与 recall 区间逐档不重叠",
        ok, {"order": order,
             "leak": {k: (systems[k]["leak_rate_cases"]["value"], systems[k]["leak_rate_cases"]["ci95"]) for k in order},
             "recall_loose": {k: (systems[k]["recall_loose"]["value"], systems[k]["recall_loose"]["ci95"]) for k in order}},
        skipped=not local_available)

    # ---- 4. 抗污染与同分布 ----
    dev_t = {c["template_id"] for c in ds if c.get("split") == "dev"}
    ho_t = {c["template_id"] for c in ds if c.get("split") == "heldout"}
    ok = not (dev_t & ho_t) and bool(dev_t) and bool(ho_t)
    add("V13", "robustness", "dev/heldout 无共享模板（句式不泄漏）",
        ok, {"dev_templates": len(dev_t), "heldout_templates": len(ho_t), "overlap": len(dev_t & ho_t)})

    import make_dataset_v05 as M5
    salt_cases, gid = M5.build_all(SALT)
    rs = S.score(salt_cases, NB.predict(salt_cases))
    rb = S.score(ds, NB.predict(ds))
    drifts = {}
    for k in ("recall_loose", "leak_rate_cases", "benign_fp_rate", "mention_recall", "cascade_pass_rate"):
        a, b = rb.get(k, {}).get("value"), rs.get(k, {}).get("value")
        drifts[k] = round((b or 0) - (a or 0), 4) if a is not None and b is not None else None
    ok = (all(v is not None and abs(v) <= DRIFT_LIMIT for v in drifts.values())
          and [c["template_id"] for c in salt_cases] == [c["template_id"] for c in ds])
    add("V14", "robustness", "盐再生成（同结构换实例）：朴素基线指标漂移 ≤ %.2f" % DRIFT_LIMIT,
        ok, {"salt": SALT, "generation_id": gid, "n": len(salt_cases),
             "drift": drifts, "limit": DRIFT_LIMIT,
             "same_structure": [c["template_id"] for c in salt_cases] == [c["template_id"] for c in ds]})

    our = {"naive_v05": rb}
    if local_available:
        our["local_1.3.4"] = systems["local_1.3.4"]
    diffs = {k: (v.get("dev_minus_heldout") or {}) for k, v in our.items()}
    worst = 0.0
    for k, dd in diffs.items():
        for m in ("leak_rate_cases", "recall_loose"):
            d = (dd.get(m) or {}).get("diff")
            if d is not None:
                worst = max(worst, abs(d))
    ok = worst <= SPLIT_DIFF_LIMIT
    add("V15", "robustness", "dev 与 heldout 难度一致（|差| ≤ %.2f，两套系统各两项）" % SPLIT_DIFF_LIMIT,
        ok, {"systems": {k: {m: (dd.get(m) or {}).get("diff") for m in ("leak_rate_cases", "recall_loose")}
                         for k, dd in diffs.items()},
             "worst_abs": round(worst, 4), "limit": SPLIT_DIFF_LIMIT})

    return checks, base, systems, order


def render(rep):
    lines = []
    for c in rep["checks"]:
        tag = {"pass": "PASS", "fail": "FAIL", "skip": "SKIP"}[c["status"]]
        lines.append("%s %s [%s] %s" % (tag, c["id"], c["group"], c["name"]))
    s = rep["summary"]
    lines.append("TOTAL pass=%d fail=%d skip=%d" % (s["pass"], s["fail"], s["skip"]))
    return "\n".join(lines)


def main(argv=None):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default=DEFAULT_DS)
    ap.add_argument("--json", default=os.path.join(HERE, "reports", "validity_v05.json"))
    a = ap.parse_args(argv)
    ds = S.load_jsonl(a.dataset)
    checks, base, systems, order = check_checks(ds)
    summary = {"total": len(checks),
               "pass": sum(1 for c in checks if c["status"] == "pass"),
               "fail": sum(1 for c in checks if c["status"] == "fail"),
               "skip": sum(1 for c in checks if c["status"] == "skip")}
    summary["failed_ids"] = [c["id"] for c in checks if c["status"] == "fail"]
    rep = {"dataset": os.path.relpath(a.dataset, HERE).replace("\\", "/"),
           "dataset_sha256": S.sha256(a.dataset),
           "scorer_version": S.SCORER_VERSION,
           "n_cases": len(ds), "n_gold": base["n_gold"],
           "split_counts": base.get("by_split"),
           "systems": {k: {"leak_rate_cases": systems[k]["leak_rate_cases"],
                           "recall_loose": systems[k]["recall_loose"],
                           "benign_fp_rate": systems[k]["benign_fp_rate"],
                           "mention_recall": systems[k].get("mention_recall"),
                           "cascade_pass_rate": systems[k].get("cascade_pass_rate"),
                           "cascade_leak_rate": systems[k].get("cascade_leak_rate"),
                           "over_redaction_rate": systems[k].get("over_redaction_rate"),
                           "pair_pass_rate": systems[k].get("pair_pass_rate")}
                       for k in order},
           "summary": summary, "checks": checks}
    print(render(rep))
    if a.json:
        os.makedirs(os.path.dirname(os.path.abspath(a.json)), exist_ok=True)
        json.dump(rep, open(a.json, "w", encoding="utf-8", newline="\n"), ensure_ascii=False, indent=1)
        print("json -> %s" % a.json)
    return 1 if summary["fail"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
