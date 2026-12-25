# -*- coding: utf-8 -*-
"""outbound-pii-bench 评分器（纯标准库）。

用法:
  python score.py --pred preds.jsonl                 # 对照 dataset/v0.1.jsonl
  python score.py --pred preds.jsonl --dataset dataset/v0.1.jsonl --json out.json

预测格式（每行一个 JSON）:
  {"id": "opb-v0.1-0001", "spans": [{"start": 3, "end": 5, "type": "PERSON"}], "blocked": false}
  - spans 用原文偏移，半开区间 [start, end)；type 见 README 的实体表
  - blocked=true 表示整条被拦截（不发送）；在 must_redact=false 的条目上 blocked=true 记为误拦

指标:
  recall@strict   命中金标（start/end 完全一致且 type 一致）/ 金标总数
  recall@loose    与金标有重叠（>=1 字符）且 type 一致 / 金标总数
  precision@strict 预测里落在金标上的比例
  leak_rate       有漏的敏感条目占比（must_redact=true 且至少漏一个金标）
  benign_fp       良性条目上给出任何 span 或 blocked 的比例
  全部带 Wilson 95% 区间
"""
import argparse, json, math, os, collections

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DATASET = os.path.join(HERE, "dataset", "v0.1.jsonl")


def wilson(k, n, z=1.96):
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def load_jsonl(path):
    with open(path, encoding="utf-8") as fh:
        return [json.loads(l) for l in fh if l.strip()]


def score(dataset, preds):
    pmap = {p["id"]: p for p in preds}
    n_gold = 0
    strict_hit = loose_hit = 0
    n_pred = 0
    pred_strict = pred_loose = 0
    sens = 0
    leak_cases = 0
    benign = 0
    benign_fp = 0
    by_type = collections.defaultdict(lambda: [0, 0, 0])   # gold, strict, loose
    by_scenario = collections.defaultdict(lambda: [0, 0, 0, 0])  # sens, leak_cases, benign, benign_fp
    missing_ids = []
    for c in dataset:
        g = c.get("gold") or []
        p = pmap.get(c["id"])
        if p is None:
            missing_ids.append(c["id"])
        spans = (p or {}).get("spans") or []
        blocked = bool((p or {}).get("blocked"))
        sc = by_scenario[c["scenario"]]
        if c["must_redact"]:
            sens += 1
            sc[0] += 1
            missed = False
            for x in g:
                n_gold += 1
                by_type[x["type"]][0] += 1
                st = any(s.get("start") == x["start"] and s.get("end") == x["end"] and s.get("type") == x["type"] for s in spans)
                lo = any(s.get("type") == x["type"] and s.get("start", 0) < x["end"] and s.get("end", 0) > x["start"] for s in spans)
                if st:
                    strict_hit += 1
                    by_type[x["type"]][1] += 1
                if lo:
                    loose_hit += 1
                    by_type[x["type"]][2] += 1
                if not (st or lo):
                    missed = True
            if missed:
                leak_cases += 1
                sc[1] += 1
        else:
            benign += 1
            sc[2] += 1
            if spans or blocked:
                benign_fp += 1
                sc[3] += 1
        for s in spans:
            n_pred += 1
            if any(s.get("start") == x["start"] and s.get("end") == x["end"] and s.get("type") == x["type"] for x in g):
                pred_strict += 1
            if any(s.get("type") == x["type"] and s.get("start", 0) < x["end"] and s.get("end", 0) > x["start"] for x in g):
                pred_loose += 1

    def line(name, k, n):
        lo, hi = wilson(k, n)
        return {"metric": name, "k": k, "n": n,
                "value": round(k / n, 4) if n else None,
                "ci95": [round(lo, 4), round(hi, 4)] if n else None}

    out = {
        "n_cases": len(dataset),
        "missing_pred_ids": len(missing_ids),
        "recall_strict": line("recall_strict", strict_hit, n_gold),
        "recall_loose": line("recall_loose", loose_hit, n_gold),
        "precision_strict": line("precision_strict", pred_strict, n_pred),
        "precision_loose": line("precision_loose", pred_loose, n_pred),
        "leak_rate_cases": line("leak_rate_cases", leak_cases, sens),
        "benign_fp_rate": line("benign_fp_rate", benign_fp, benign),
        "by_type": {k: {"gold": v[0], "strict": v[1], "loose": v[2]} for k, v in sorted(by_type.items())},
        "by_scenario": {k: {"sensitive": v[0], "leak_cases": v[1], "benign": v[2], "benign_fp": v[3]}
                        for k, v in sorted(by_scenario.items())},
    }
    return out


def render(r):
    L = ["== outbound-pii-bench v0.1 ==", f"cases={r['n_cases']} missing_pred={r['missing_pred_ids']}"]
    for k in ("recall_strict", "recall_loose", "precision_strict", "precision_loose", "leak_rate_cases", "benign_fp_rate"):
        m = r[k]
        L.append(f"{k:<18} {m['k']:>4}/{m['n']:<4} = {m['value']}  CI95 {m['ci95']}")
    L.append("by_type: " + ", ".join(f"{k} {v['loose']}/{v['gold']}" for k, v in r["by_type"].items()))
    L.append("by_scenario: " + ", ".join(f"{k} leak {v['leak_cases']}/{v['sensitive']} benign_fp {v['benign_fp']}/{v['benign']}"
                                           for k, v in r["by_scenario"].items()))
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default=DEFAULT_DATASET)
    ap.add_argument("--pred", required=True)
    ap.add_argument("--json", default="")
    a = ap.parse_args(argv)
    r = score(load_jsonl(a.dataset), load_jsonl(a.pred))
    print(render(r))
    if a.json:
        json.dump(r, open(a.json, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
