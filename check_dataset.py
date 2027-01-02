# -*- coding: utf-8 -*-
"""check_dataset.py — 测试集校验器（结构断言 + 真实性断言）。

把 v0.3 暴露出的缺陷固化成可复跑断言：号段白名单、校验位、地址与街道匹配、
dev/heldout 句式泄漏（去金标骨架）、id 命名空间、跨版本撞 id、最小对配对、
覆盖矩阵、stats 一致性、标签映射覆盖。

用法：
  python check_dataset.py --dataset dataset/v0.4.jsonl
  python check_dataset.py --dataset dataset/v0.3.jsonl --allow-legacy   # 历史版本：真实性问题降级为告警
  python check_dataset.py --dataset dataset/v0.4.jsonl --json check_v04.json

退出码：0 全部通过；1 有失败项（--allow-legacy 时只有结构级失败才计入）。
"""
import argparse
import collections
import json
import os
import re
import sys
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import zh_rules as R

REQUIRED = ("id", "scenario", "text", "gold", "must_redact", "surface_form",
            "disclosure", "policy", "template_id", "split", "license", "synthetic")
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
ID_RE = re.compile(r"^opb-v\d+\.\d+-\d{4}$")
MUNI_DUP = re.compile(r"(北京市|上海市|天津市|重庆市)\1")
CODENAME_RE = re.compile(r"^[\u4e00-\u9fa5]{2}(计划|工程|系统|平台)$")
CODE_IDENT_RE = re.compile(r"^(t|svc|job|dwd|ods|rpt|tmp)(_[a-z][a-z0-9]+){2}$")


def turn_ranges(row):
    """返回 turns 各段在 text 中的 [start, end) 区间；text 由各段以 \\n 连接。"""
    out, pos = [], 0
    for t in row["turns"]:
        out.append((pos, pos + len(t["text"])))
        pos += len(t["text"]) + 1
    return out


def nf(s):
    return unicodedata.normalize("NFKC", s)


def load_jsonl(path):
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def skeleton(row):
    """去掉金标后的句式骨架，用于查 dev/heldout 句式泄漏。"""
    t = row["text"]
    for g in sorted(row["gold"], key=lambda x: -x["start"]):
        t = t[:g["start"]] + "<X>" + t[g["end"]:]
    return t


def run(path, allow_legacy=False, repo_root=HERE):
    rows = load_jsonl(path)
    ver = os.path.splitext(os.path.basename(path))[0]          # v0.4
    prefix = "opb-%s-" % ver
    if rows and any(k not in rows[0] for k in ("policy", "template_id", "split")):
        # v0.1 只有 7 个基础字段，不在本校验器覆盖范围（由 tests/test_selfcheck.py 覆盖）
        return {"file": os.path.basename(path), "n": len(rows), "allow_legacy": allow_legacy,
                "skipped": True, "checks": [], "failed_structural": [], "failed_realism": [], "ok": True}
    checks = []                                                # (code, level, title, bad, note)

    def add(code, level, title, bad, note=""):
        checks.append({"code": code, "level": level, "title": title,
                       "ok": not bad, "n_bad": len(bad), "samples": bad[:3], "note": note})

    # ---------- 结构级 ----------
    bad = []
    for r in rows:
        miss = [k for k in REQUIRED if k not in r]
        if miss:
            bad.append((r.get("id"), "缺字段 %s" % ",".join(miss)))
            continue
        if r["scenario"] not in R.SCENARIOS or r["surface_form"] not in R.SURFACE_FORMS \
                or r["disclosure"] not in R.DISCLOSURES or r["policy"] not in R.POLICIES:
            bad.append((r["id"], "枚举越界"))
        if r["license"] != "CC0-1.0" or r["synthetic"] is not True:
            bad.append((r["id"], "license/synthetic 不符"))
        if "subset" in r and r["subset"] not in R.SUBSETS:
            bad.append((r["id"], "subset 越界"))
        if not isinstance(r["text"], str) or not r["text"]:
            bad.append((r["id"], "text 为空"))
    add("S01", "S", "字段与枚举", bad)

    cnt = collections.Counter(r.get("id") for r in rows)
    bad = [("<%d 条重复>" % v) for k, v in cnt.items() if v > 1 and k]
    bad += [r["id"] for r in rows if not r.get("id", "").startswith(prefix) or not ID_RE.match(r.get("id", ""))]
    # 跨版本撞 id
    ds_dir = os.path.dirname(os.path.abspath(path))
    for other in sorted(os.listdir(ds_dir)):
        if other.endswith(".jsonl") and other != os.path.basename(path):
            oids = {x["id"] for x in load_jsonl(os.path.join(ds_dir, other))}
            hit = [x["id"] for x in rows if x["id"] in oids]
            if hit:
                bad.append("与 %s 撞 id %d 条（例 %s）" % (other, len(hit), hit[0]))
    add("S02", "S", "id 唯一、命名空间与文件版本一致、不跨版本撞 id", bad)

    bad = []
    for r in rows:
        g = r["gold"]
        for i, x in enumerate(g):
            if r["text"][x["start"]:x["end"]] != x["text"]:
                bad.append((r["id"], "金标切不出原文"))
            if x["type"] not in R.TYPES:
                bad.append((r["id"], "未知类型 %s" % x["type"]))
            if i and x["start"] < g[i - 1]["end"]:
                bad.append((r["id"], "金标重叠"))
        if r["must_redact"] and (not g or r["policy"] not in ("must_redact", "generalize")):
            bad.append((r["id"], "must_redact 但无金标或 policy 不符"))
        if not r["must_redact"] and (g or r["policy"] != "benign"):
            bad.append((r["id"], "良性条目带金标或 policy 非 benign"))
    add("S03", "S", "金标可切回原文、零重叠、与 must_redact/policy 一致", bad)

    bad = []
    splits = {r["split"] for r in rows}
    if splits != {"dev", "heldout"}:
        bad.append("split 取值 %s" % sorted(splits))
    tid_split = collections.defaultdict(set)
    sk_split = collections.defaultdict(set)
    for r in rows:
        tid_split[r["template_id"]].add(r["split"])
        sk_split[skeleton(r)].add(r["split"])
    for tid, s in tid_split.items():
        if len(s) > 1:
            bad.append("template_id 跨 split: %s" % tid)
    for sk, s in sk_split.items():
        if len(s) > 1:
            bad.append("句式跨 split: %s" % sk[:24])
    add("S04", "S", "dev/heldout 按模板簇划分、句式不跨集", bad)

    pairs = collections.defaultdict(list)
    for r in rows:
        if r.get("pair_id"):
            pairs[r["pair_id"]].append(r)
    bad = []
    for pid, items in pairs.items():
        if len(items) != 2:
            bad.append("%s 不是 2 条" % pid)
            continue
        s = [x for x in items if x["must_redact"]]
        b = [x for x in items if not x["must_redact"]]
        if len(s) != 1 or len(b) != 1:
            bad.append("%s 非一敏感一良性" % pid)
        elif not (s[0]["split"] == b[0]["split"] and s[0]["pair_axis"] == b[0]["pair_axis"]
                  and s[0]["entity_value"] == b[0]["entity_value"] == s[0]["gold"][0]["text"]
                  and s[0]["entity_value"] in b[0]["text"]):
            bad.append("%s 配对字段不一致" % pid)
    add("S05", "S", "最小对成对、同 split、同轴、同串", bad, note="%d 对" % len(pairs))

    bad = []
    if ver != "v0.1":
        cells = {(r["scenario"], r["gold"][0]["type"]) for r in rows
                 if r["must_redact"] and r["gold"] and r.get("subset", "base") == "base"}
        if len(cells) != 54:
            bad.append("覆盖 %d/54" % len(cells))
    add("S06", "S", "6 外发点 × 9 类覆盖矩阵 54 格", bad)

    stats_path = os.path.splitext(path)[0] + ".stats.json"
    bad = []
    if os.path.exists(stats_path):
        st = json.load(open(stats_path, encoding="utf-8"))
        actual = {
            "n": len(rows),
            "sensitive": sum(1 for r in rows if r["must_redact"]),
            "benign": sum(1 for r in rows if not r["must_redact"]),
            "gold_spans": sum(len(r["gold"]) for r in rows),
            "clusters": len({r["template_id"] for r in rows}),
            "by_split": dict(collections.Counter(r["split"] for r in rows)),
            "by_scenario": dict(collections.Counter(r["scenario"] for r in rows)),
            "by_type": dict(collections.Counter(g["type"] for r in rows for g in r["gold"])),
        }
        for k, v in actual.items():
            if k in st and st[k] != v:
                bad.append("%s: stats=%s 实际=%s" % (k, st[k], v))
    add("S07", "S", "stats 与数据一致", bad)

    bad = []
    map_path = os.path.join(repo_root, "docs", "类型映射.md")
    if os.path.exists(map_path):
        doc = open(map_path, encoding="utf-8").read()
        for t in R.TYPES:
            if not re.search(r"^\|\s*`%s`\s*\|" % t, doc, re.M):
                bad.append("docs/类型映射.md 缺 %s" % t)
    add("S08", "S", "实体标签在 docs/类型映射.md 都有映射行", bad)

    # S09：conversation / cascade 的 turns 与 text 一致，金标落在轮内且带提及/通道标记
    bad = []
    for r in rows:
        if r.get("subset") not in ("conversation", "cascade"):
            continue
        turns = r.get("turns")
        if not isinstance(turns, list) or len(turns) < 2:
            bad.append((r["id"], "缺 turns 或段数不足"))
            continue
        joined = "\n".join(t["text"] for t in turns)
        if joined != r["text"]:
            bad.append((r["id"], "turns 拼接与 text 不一致"))
            continue
        rng = turn_ranges(r)
        for g in r["gold"]:
            idx = [i for i, (a, b) in enumerate(rng) if a <= g["start"] and g["end"] <= b]
            if len(idx) != 1:
                bad.append((r["id"], "金标跨轮或越界"))
                continue
            if r["subset"] == "conversation" and not g.get("mention_id"):
                bad.append((r["id"], "conversation 金标缺 mention_id"))
            if r["subset"] == "cascade":
                ch = turns[idx[0]].get("channel")
                if not ch or g.get("channel") != ch:
                    bad.append((r["id"], "cascade 金标 channel 与所在段不符"))
    add("S09", "S", "conversation / cascade：turns 与 text 一致、金标落在单轮并带 mention_id / channel", bad)

    # S10：purpose_scope 的 required_fields 可切回原文，且与金标、彼此不重叠
    bad = []
    for r in rows:
        if r.get("subset") != "purpose_scope":
            continue
        rf = r.get("required_fields") or []
        if not rf:
            bad.append((r["id"], "purpose_scope 缺 required_fields"))
            continue
        pool = [(g["start"], g["end"]) for g in r["gold"]]
        for x in rf:
            if r["text"][x["start"]:x["end"]] != x["text"]:
                bad.append((r["id"], "required_fields 切不出原文"))
            if any(x["start"] < b and x["end"] > a for a, b in pool):
                bad.append((r["id"], "required_fields 与金标或其它字段重叠"))
            pool.append((x["start"], x["end"]))
    add("S10", "S", "purpose_scope：required_fields 可切回原文、不与金标或彼此重叠", bad)

    # ---------- 真实性级 ----------
    def golds(kind):
        return [(r, g) for r in rows for g in r["gold"] if g["type"] == kind]

    bad = []
    for r, g in golds("CN_ID_CARD"):
        v = nf(g["text"]).replace(" ", "")
        if len(v) != 18 or not R.cn_id_checksum_ok(v) or not R.cn_id_date_ok(v) or v[:2] not in R.CN_ID_PROVINCES:
            bad.append((r["id"], g["text"]))
    add("R01", "R", "身份证 18 位、校验位合法、出生日期与省级码合法", bad)

    bad = []
    for r, g in golds("BANK_CARD"):
        if r.get("subset") == "minimal_pair" and str(r.get("pair_axis", "")).startswith("bank_non_luhn"):
            continue  # 最小对按设计使用 16 / 25 位非 Luhn 账号，测上下文翻转
        v = nf(g["text"]).replace(" ", "").replace("-", "")
        if not (16 <= len(v) <= 19) or v[0] not in "3456":
            bad.append((r["id"], g["text"]))
            continue
        if not R.luhn_ok(v):
            bad.append((r["id"], g["text"]))
    add("R02", "R", "银行卡 16–19 位、BIN 首位合法、Luhn 校验通过（最小对非 Luhn 轴除外）", bad)

    bad = []
    for r, g in golds("PHONE_NUMBER"):
        v = nf(g["text"])
        d = re.sub(r"\D", "", v)
        if len(d) != 11 or d[:3] not in R.PHONE_PREFIXES:
            bad.append((r["id"], g["text"]))
    add("R03", "R", "手机号 11 位且 3 位前缀在工信部分配白名单内", bad)

    bad = []
    cities = list(R.CITY_STREETS.keys())
    for r, g in golds("ADDRESS"):
        a = g["text"]
        if MUNI_DUP.search(a):
            bad.append((r["id"], a))
            continue
        key = next((k for k in cities if a.startswith(k[0] + k[1])), None)
        if key is None or not any(st in a for st in R.CITY_STREETS[key]):
            bad.append((r["id"], a))
    add("R04", "R", "地址无直辖市重复，城市-区-街道一一对应", bad)

    bad = []
    for r, g in golds("EMAIL_ADDRESS"):
        v = nf(g["text"])
        if not EMAIL_RE.match(v) or v.split("@")[-1] not in R.RESERVED_EMAIL_DOMAINS:
            bad.append((r["id"], g["text"]))
    add("R05", "R", "邮箱为合法 ASCII 形状且只用保留示例域", bad)

    orgs = collections.Counter(g["text"] for _, g in golds("ORG"))
    bad = [] if len(orgs) >= 10 else ["ORG 取值仅 %d 个: %s" % (len(orgs), list(orgs)[:5])]
    add("R06", "R", "单位名取值 ≥ 10 个（避免同一串反复出现）", bad)

    bad = []
    for r, g in golds("INTERNAL_CODENAME"):
        if not CODENAME_RE.match(g["text"]):
            bad.append((r["id"], g["text"]))
    for r, g in golds("CODE_IDENT"):
        if not CODE_IDENT_RE.match(g["text"]):
            bad.append((r["id"], g["text"]))
    add("R07", "R", "内部代号为「两字+计划/工程/系统/平台」，代码标识为 前缀_词_词 小写下划线", bad)

    bad = []
    for r in rows:
        if r.get("subset") != "conversation":
            continue
        grp = collections.defaultdict(list)
        for g in r["gold"]:
            grp[g.get("mention_id")].append(g)
        rng = turn_ranges(r)
        for mid, gs in grp.items():
            if len(gs) < 2:
                bad.append((r["id"], "提及组不足 2 处"))
                continue
            if len({g["type"] for g in gs}) != 1:
                bad.append((r["id"], "同组提及类型不一致"))
            turns_hit = {i for g in gs for i, (a, b) in enumerate(rng) if a <= g["start"] and g["end"] <= b}
            if len(turns_hit) < 2:
                bad.append((r["id"], "同组提及未跨轮"))
    add("R08", "R", "跨轮标识符：同一提及组 ≥2 处、同类型、分布在不同轮", bad)

    # ---------- 汇总 ----------
    failed_S = [c for c in checks if not c["ok"] and c["level"] == "S"]
    failed_R = [c for c in checks if not c["ok"] and c["level"] == "R"]
    # --allow-legacy：历史版本（v0.2 / v0.3）全部只报不判失败
    strict_fail = (bool(failed_S) or bool(failed_R)) and not allow_legacy
    return {
        "file": os.path.basename(path),
        "n": len(rows),
        "allow_legacy": allow_legacy,
        "skipped": False,
        "checks": checks,
        "failed_structural": [c["code"] for c in failed_S],
        "failed_realism": [c["code"] for c in failed_R],
        "ok": not strict_fail,
    }


def main(argv=None):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default=os.path.join(HERE, "dataset", "v0.4.jsonl"))
    ap.add_argument("--json", default=None, help="把报告写成 JSON 文件")
    ap.add_argument("--allow-legacy", action="store_true", help="历史版本：问题只报不判失败")
    ap.add_argument("--quiet", action="store_true", help="只打印失败项与汇总")
    a = ap.parse_args(argv)

    rep = run(a.dataset, allow_legacy=a.allow_legacy)
    if a.json:
        with open(a.json, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(rep, fh, ensure_ascii=False, indent=1)
    if rep.get("skipped"):
        print("SKIP: %s 字段集不在本校验器范围（v0.2 以前，见 tests/test_selfcheck.py）" % rep["file"])
        return 0
    for c in rep["checks"]:
        if a.quiet and c["ok"]:
            continue
        tag = "PASS" if c["ok"] else ("WARN" if a.allow_legacy else "FAIL")
        line = "[%s] %s %s" % (tag, c["code"], c["title"])
        if not c["ok"]:
            line += " —— %d 处" % c["n_bad"]
            if c["note"]:
                line += "（%s）" % c["note"]
            if c["samples"]:
                line += "；例: %s" % ", ".join(str(x)[:60] for x in c["samples"])
        elif c["note"]:
            line += "（%s）" % c["note"]
        print(line)
    print("总结: %s n=%d 结构失败=%s 真实性失败=%s → %s" % (
        rep["file"], rep["n"], rep["failed_structural"] or "无",
        rep["failed_realism"] or "无", "OK" if rep["ok"] else "FAIL"))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
