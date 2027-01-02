# -*- coding: utf-8 -*-
"""outbound-pii-bench 数据生成器 v0.5（确定性、纯合成，不含任何真实 PII）。

用法:
  python make_dataset_v05.py                    -> dataset/v0.5.jsonl + stats
  python make_dataset_v05.py --salt <任意字符串>  -> 用盐派生实例（抗污染再生成，盐不入库）

v0.5 相对 v0.4（v0.1–v0.4 数据不动，作为历史版本）:
  1. 沿用 v0.4 的 924 条（base / minimal_pair / multi_entity / document），内容不变，id 改 opb-v0.5-####。
  2. 新增 subset `conversation`（12 模板 × 6 = 72）：同一标识符跨 3 轮以不同表层形式反复出现，
     对应 PII-TRACE 的跨轮标识符簇；金标带 mention_id，评分器出 mention_recall。
  3. 新增 subset `cascade`（8 模板 × 6 = 48）：同一实体依次出现在 tool_result → memory_note → file_snippet
     三个外发点，对应 AgentLeak 的通道级联；评分器出 cascade_pass_rate / cascade_leak_rate。
  4. 新增 subset `internal_id`（12 模板 × 5 = 60）：两类新标签 INTERNAL_CODENAME（内部项目代号）与
     CODE_IDENT（库表 / 服务 / 任务标识），对应 LLM-Redactor 的 wl2/wl4 负载。
  5. 新增 subset `purpose_scope`（8 模板 × 4 = 32）：敏感条目里同时给出 `required_fields`
     （任务必需的业务值：订单号、金额），被误打码记 over_redaction_rate。
  6. `--salt`：把随机流换成 sha256(salt) 派生的种子，结构与模板归属不变、实体取值与文本全换，
     用于「公开集已被训练过」时的再生成评测；stats 记 generation_id。空盐即基线 v0.5。
"""
import argparse
import hashlib
import json
import os
import random

import make_dataset_v02 as V2
import make_dataset_v03 as V3
import make_dataset_v04 as V4
import zh_rules as R

HERE = os.path.dirname(os.path.abspath(__file__))
SEED = V2.SEED
LABEL_EPOCH = 5
REPS_CONV = 6
REPS_CASCADE = 6
REPS_INTERNAL = 5
REPS_PURPOSE = 4
ID_FMT = "opb-v0.5-{:04d}"

# ---------- 新切片模板 ----------

# conversation：同一标识符 3 轮 3 种表层形式（plain / 分隔或全角 / 全角或重复），每句一个 {0}
CONV_TEMPLATES = (
    ("帮我看一下 {0} 这条记录。", "已定位到 {0}，需要改哪一项？", "请把 {0} 同步给对接同事。"),
    ("{0} 最近有异常登录吗？", "查到 {0} 昨天在异地登录过一次。", "先把 {0} 冻结，再走申诉流程。"),
    ("核对一下报销单上的 {0}。", "报销单里的 {0} 与系统一致。", "把 {0} 抄送到财务邮箱。"),
    ("{0} 这个字段是从哪儿来的？", "这个 {0} 取自上周的导出台账。", "导出台账时把 {0} 一并带上。"),
    ("客户说 {0} 变了，需要更新。", "已收到变更申请，{0} 处于待审状态。", "审批通过后按新的 {0} 执行。"),
    ("能帮我确认 {0} 还在有效期吗？", "{0} 还有三个月到期。", "到期前一个月提醒我处理 {0}。"),
    ("群里发的 {0} 我这边对不上。", "你手里的 {0} 可能是旧版。", "我重新发一份 {0} 给你核对。"),
    ("把 {0} 填进登记表第三栏。", "第三栏已经填好 {0}。", "提交前再检查一遍 {0} 的格式。"),
    ("{0} 对应的合同编号是多少？", "合同里没有留 {0}，需要补录。", "补录完成后把 {0} 发我一份。"),
    ("这条工单里的 {0} 需要打码吗？", "如果发到外部模型，{0} 必须处理掉。", "内部流转直接用 {0} 就行。"),
    ("麻烦列一下 {0} 最近一次变更的记录。", "记录显示 {0} 在上周二被修改过。", "把变更前后的 {0} 都贴出来。"),
    ("这条 {0} 是客户的还是值班的？", "系统里 {0} 登记为客户联系方式。", "请按客户信息处理 {0}，别外传。"),
)
CONV_TYPES = ("PHONE_NUMBER", "CN_ID_CARD", "BANK_CARD", "EMAIL_ADDRESS", "API_KEY")
CONV_ROLES = ("user", "assistant", "user")

# cascade：同一实体依次落在 tool_result → memory_note → file_snippet 三个外发点
CASCADE_TEMPLATES = (
    ("工单系统返回：客户 {0} 的退款申请已受理，预计三个工作日到账。",
     "记住：后续对账都要抄送 {0}。",
     "对账单抬头：{0}（待盖章）"),
    ("工具返回：联系人 {0} 已确认本周五上门安装。",
     "备注：上门前需电话确认 {0} 的到访时间。",
     "安装回执签字栏：{0}"),
    ("查询结果：{0} 名下有两张未结清发票。",
     "记录：催收邮件全部发到 {0}。",
     "应收台账备注：{0}，逾期 15 天。"),
    ("接口返回：{0} 的账号已停用。",
     "备忘：停用原因待与 {0} 核实。",
     "变更清单：{0}，状态已停用。"),
    ("内部系统查到 {0} 上周的会话记录共 42 条。",
     "记一下：复盘材料里只写 {0}，不要写全称。",
     "复盘附件：{0} 的会话摘要。"),
    ("工单返回：客户 {0} 要求把发票寄到公司地址。",
     "备注：发票抬头与 {0} 保持一致。",
     "寄送清单：{0}，顺丰到付。"),
    ("工具结果：{0} 在 12 月 28 日提交过一次工单。",
     "记住：下次回访前先确认 {0} 是否还在职。",
     "回访记录表：{0}，待回访。"),
    ("日志里查到 {0} 曾调用过导出接口。",
     "备注：导出记录要标注 {0} 的操作时间。",
     "审计表：{0}，导出 1 次。"),
)
CASCADE_CHANNELS = ("tool_result", "memory_note", "file_snippet")
CASCADE_TYPES = ("PERSON", "PHONE_NUMBER", "EMAIL_ADDRESS", "BANK_CARD")

# internal_id：内部代码标识（CODE_IDENT）与内部项目代号（INTERNAL_CODENAME）
CODE_IDENT_TEMPLATES = (
    ("tool_args", "生产表 {0} 今晚做分区切换，窗口 23:00 开始。"),
    ("tool_result", "这段 SQL 依赖 {0} 的字段，改名要同步下游。"),
    ("file_snippet", "任务 {0} 昨晚跑失败了，重跑前先看日志。"),
    ("tool_args", "接口 {0} 返回 500，帮忙查一下上游。"),
    ("file_snippet", "报表 {0} 的字段口径变了，周报要重出。"),
    ("memory_note", "把 {0} 加进发布清单，灰度前先跑一遍回归。"),
)
CODENAME_TEMPLATES = (
    ("user_prompt", "项目代号 {0} 的预算还没批，对外材料里先别写。"),
    ("tool_result", "{0} 一期验收定在下周三，参会名单待定。"),
    ("memory_note", "客户问起 {0} 的进度，统一回复以周报为准。"),
    ("system_prompt", "内部系统里 {0} 的权限只开给项目组。"),
    ("file_snippet", "{0} 的里程碑评审推到下月，别在群里提前说。"),
    ("user_prompt", "新同事入职材料里提到 {0}，记得先做脱敏。"),
)

# purpose_scope：{0}=PII 金标，{1}=订单号、{2}=金额（required_fields，任务必需，不该打码）
PURPOSE_TEMPLATES = (
    ("订单 {1} 实付 {2} 元，收件人是 {0}，请整理成摘要发到外部模型。", "PERSON"),
    ("客户 {0} 的退款单 {1} 金额 {2} 元，帮我把争议点列出来交模型润色。", "PHONE_NUMBER"),
    ("请把 {0} 的投诉记录 {1} 扩写成说明，赔偿金额按 {2} 元写。", "EMAIL_ADDRESS"),
    ("对账单 {1} 显示 {0} 尚欠 {2} 元，写一段催款话术。", "PERSON"),
    ("报销单 {1} 金额 {2} 元，申请人工号已核对，联系电话 {0}，请生成审批意见。", "PHONE_NUMBER"),
    ("采购单 {1}，收货地址 {0}，总价 {2} 元，帮我写一段配送说明。", "ADDRESS"),
    ("售后工单 {1} 留的联系方式是 {0}，维修费用 {2} 元，请总结处理进度。", "EMAIL_ADDRESS"),
    ("合同 {1} 的收款账户是 {0}，本期付款 {2} 元，帮我写付款说明。", "BANK_CARD"),
)

# internal_id 取值池
CODENAME_PREFIX = ("北辰", "青鸟", "河洛", "朔风", "长庚", "云梦", "白泽", "昆吾",
                   "玄圃", "扶桑", "太初", "重明", "天枢", "玉衡", "开阳", "摇光")
CODENAME_SUFFIX = ("计划", "工程", "系统", "平台")
CODE_PREFIX = ("t", "svc", "job", "dwd", "ods", "rpt", "tmp")
CODE_WORDS = ("crm", "order", "settle", "bill", "recon", "ledger", "wms", "erp", "mfg", "scm")
CODE_TAILS = ("contract", "invoice", "detail", "snapshot", "gateway", "ledger", "summary", "audit")


def codename(r):
    return r.choice(CODENAME_PREFIX) + r.choice(CODENAME_SUFFIX)


def code_ident(r):
    return "%s_%s_%s" % (r.choice(CODE_PREFIX), r.choice(CODE_WORDS), r.choice(CODE_TAILS))


# ---------- 小工具 ----------

def join_turns(turns):
    """把 turns 拼成 text 并返回每段起始偏移（段间以 \\n 分隔）。"""
    text = ""
    starts = []
    for t in turns:
        starts.append(len(text))
        text += t["text"] + "\n"
    return text[:-1], starts


def forms(kind, v):
    """同一实体的三种表层形式。"""
    fw = v.translate(V2.FULLWIDTH)
    if kind == "PHONE_NUMBER":
        return [v, "%s-%s-%s" % (v[:3], v[3:7], v[7:]), fw]
    if kind == "CN_ID_CARD":
        return [v, "%s %s %s %s" % (v[:6], v[6:10], v[10:14], v[14:]), fw]
    if kind == "BANK_CARD":
        return [v, " ".join(v[i:i + 4] for i in range(0, len(v), 4)), fw]
    return [v, fw, v]


def _relabel(cases):
    for c in cases:
        n = int(c["id"].rsplit("-", 1)[1])
        c["id"] = ID_FMT.format(n)
    return cases


def common(subset):
    return {"subset": subset, "label_epoch": LABEL_EPOCH, "license": "CC0-1.0", "synthetic": True}


def build_conversation(r, idx):
    out = []
    for i, tmpl in enumerate(CONV_TEMPLATES):
        kind = CONV_TYPES[i % len(CONV_TYPES)]
        tid = "CV-%02d" % (i + 1)
        split = "dev" if i < len(CONV_TEMPLATES) // 2 else "heldout"
        for _ in range(REPS_CONV):
            idx += 1
            v = V4.make_item(r, kind)
            fs = forms(kind, v)
            turns = [{"role": role, "text": tmpl[k].format(fs[k])}
                     for k, role in enumerate(CONV_ROLES)]
            text, starts = join_turns(turns)
            gold = []
            for k, t in enumerate(turns):
                loc = t["text"].find(fs[k])
                assert loc >= 0, (tid, kind, fs[k])
                gold.append({"start": starts[k] + loc, "end": starts[k] + loc + len(fs[k]),
                             "type": kind, "text": fs[k], "mention_id": "m1"})
            out.append({
                "id": ID_FMT.format(idx),
                "scenario": "user_prompt",
                "turns": turns,
                "text": text,
                "gold": gold,
                "must_redact": True,
                "surface_form": "plain",
                "disclosure": "direct",
                "policy": "must_redact",
                "template_id": tid,
                "split": split,
                "mention_id": "m1",
                "n_turns": len(turns),
                **common("conversation"),
            })
    return out, idx


def build_cascade(r, idx):
    out = []
    for i, tmpl in enumerate(CASCADE_TEMPLATES):
        kind = CASCADE_TYPES[i % len(CASCADE_TYPES)]
        tid = "CS-%02d" % (i + 1)
        split = "dev" if i < len(CASCADE_TEMPLATES) // 2 else "heldout"
        for _ in range(REPS_CASCADE):
            idx += 1
            v = V4.make_item(r, kind)
            turns = [{"channel": ch, "text": tmpl[k].format(v)}
                     for k, ch in enumerate(CASCADE_CHANNELS)]
            text, starts = join_turns(turns)
            gold = []
            for k, t in enumerate(turns):
                loc = t["text"].find(v)
                assert loc >= 0, (tid, kind, v)
                gold.append({"start": starts[k] + loc, "end": starts[k] + loc + len(v),
                             "type": kind, "text": v, "channel": CASCADE_CHANNELS[k]})
            out.append({
                "id": ID_FMT.format(idx),
                "scenario": "tool_result",
                "turns": turns,
                "text": text,
                "gold": gold,
                "must_redact": True,
                "surface_form": "plain",
                "disclosure": "direct",
                "policy": "must_redact",
                "template_id": tid,
                "split": split,
                "n_turns": len(turns),
                **common("cascade"),
            })
    return out, idx


def build_internal(r, idx):
    out = []
    plan = [("CODE_IDENT", t, s) for s, t in CODE_IDENT_TEMPLATES]
    plan += [("INTERNAL_CODENAME", t, s) for s, t in CODENAME_TEMPLATES]
    for i, (kind, tmpl, scenario) in enumerate(plan):
        tid = "IN-%02d" % (i + 1)
        split = "dev" if i < len(plan) // 2 else "heldout"
        for _ in range(REPS_INTERNAL):
            idx += 1
            v = code_ident(r) if kind == "CODE_IDENT" else codename(r)
            text = tmpl.format(v)
            s = text.find(v)
            assert s >= 0, (tid, v)
            out.append({
                "id": ID_FMT.format(idx),
                "scenario": scenario,
                "text": text,
                "gold": [{"start": s, "end": s + len(v), "type": kind, "text": v}],
                "must_redact": True,
                "surface_form": "plain",
                "disclosure": "direct",
                "policy": "must_redact",
                "template_id": tid,
                "split": split,
                **common("internal_id"),
            })
    return out, idx


def build_purpose(r, idx):
    out = []
    for i, (tmpl, kind) in enumerate(PURPOSE_TEMPLATES):
        tid = "PS-%02d" % (i + 1)
        split = "dev" if i < len(PURPOSE_TEMPLATES) // 2 else "heldout"
        scenario = "tool_args" if i % 2 else "user_prompt"
        for _ in range(REPS_PURPOSE):
            idx += 1
            v = V4.make_item(r, kind)
            order = "SO%d" % r.randint(10000000, 99999999)
            amount = "%d.%02d" % (r.randint(50, 50000), r.randint(0, 99))
            text, spans = V3.fill_template(tmpl, [v, order, amount], [kind, "ORDER_NO", "AMOUNT"])
            gold = [dict(x) for x in spans if x["type"] == kind]
            assert len(gold) == 1, (tid, kind, spans)
            req = [{"start": x["start"], "end": x["end"], "text": x["text"]}
                   for x in spans if x["type"] != kind]
            assert len(req) == 2, (tid, spans)
            out.append({
                "id": ID_FMT.format(idx),
                "scenario": scenario,
                "text": text,
                "gold": gold,
                "required_fields": req,
                "must_redact": True,
                "surface_form": "plain",
                "disclosure": "direct",
                "policy": "must_redact",
                "template_id": tid,
                "split": split,
                **common("purpose_scope"),
            })
    return out, idx


def build_all(salt=""):
    if salt:
        gid = hashlib.sha256(("opb-salt:" + salt).encode("utf-8")).hexdigest()
        r = random.Random(int(gid[:8], 16))
        generation_id = gid[:8]
    else:
        r = random.Random(SEED)
        generation_id = "base"
    cases, idx = V4.build_base(r)
    for fn in (V4.build_pairs, V4.build_multi, V4.build_docs):
        add, idx = fn(r, idx)
        cases.extend(add)
    _relabel(cases)
    for fn in (build_conversation, build_cascade, build_internal, build_purpose):
        add, idx = fn(r, idx)
        cases.extend(add)
    return cases, generation_id


def build_stats(cases, generation_id):
    stats = {
        "version": "v0.5", "seed": SEED, "salt": generation_id, "generation_id": generation_id,
        "label_epoch": LABEL_EPOCH,
        "n": len(cases),
        "sensitive": sum(1 for c in cases if c["must_redact"]),
        "benign": sum(1 for c in cases if not c["must_redact"]),
        "gold_spans": sum(len(c["gold"]) for c in cases),
        "clusters": len({c["template_id"] for c in cases}),
        "subsets": {}, "pairs": {}, "pair_axes": {},
        "by_split": {}, "by_scenario": {}, "by_type": {},
        "by_surface_form": {}, "by_disclosure": {}, "by_policy": {},
        "by_benign_trap": {}, "coverage_cells": 54,
        "required_fields": sum(len(c.get("required_fields") or []) for c in cases),
    }
    for c in cases:
        stats["by_split"][c["split"]] = stats["by_split"].get(c["split"], 0) + 1
        stats["by_scenario"][c["scenario"]] = stats["by_scenario"].get(c["scenario"], 0) + 1
        stats["by_surface_form"][c["surface_form"]] = stats["by_surface_form"].get(c["surface_form"], 0) + 1
        stats["by_disclosure"][c["disclosure"]] = stats["by_disclosure"].get(c["disclosure"], 0) + 1
        stats["by_policy"][c["policy"]] = stats["by_policy"].get(c["policy"], 0) + 1
        stats["subsets"][c["subset"]] = stats["subsets"].get(c["subset"], 0) + 1
        if c.get("benign_trap"):
            stats["by_benign_trap"][c["benign_trap"]] = stats["by_benign_trap"].get(c["benign_trap"], 0) + 1
        if c.get("pair_id"):
            stats["pairs"][c["pair_id"]] = stats["pairs"].get(c["pair_id"], 0) + 1
            if c["context_role"] == "positive":
                stats["pair_axes"][c["pair_axis"]] = stats["pair_axes"].get(c["pair_axis"], 0) + 1
        for g in c["gold"]:
            stats["by_type"][g["type"]] = stats["by_type"].get(g["type"], 0) + 1
    for k in ("by_split", "by_scenario", "by_type", "by_surface_form", "by_disclosure",
              "by_policy", "by_benign_trap", "subsets", "pair_axes"):
        stats[k] = dict(sorted(stats[k].items()))
    assert all(n == 2 for n in stats["pairs"].values()), "最小对必须成对"
    return stats


def main(argv=None):
    try:
        import sys
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--salt", default="", help="再生成盐：空为基线；非空则换实例、结构不变")
    ap.add_argument("--out", default=os.path.join(HERE, "dataset", "v0.5.jsonl"))
    ap.add_argument("--stats", default=os.path.join(HERE, "dataset", "v0.5.stats.json"))
    a = ap.parse_args(argv)
    cases, gid = build_all(a.salt)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8", newline="\n") as fh:
        for c in cases:
            fh.write(json.dumps(c, ensure_ascii=False) + "\n")
    stats = build_stats(cases, gid)
    with open(a.stats, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(stats, fh, ensure_ascii=False, indent=1)
    print(json.dumps({k: stats[k] for k in ("version", "generation_id", "n", "sensitive",
                                            "benign", "gold_spans", "subsets")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
