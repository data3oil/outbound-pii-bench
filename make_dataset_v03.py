# -*- coding: utf-8 -*-
"""outbound-pii-bench 数据生成器 v0.3（确定性、纯合成，不含任何真实 PII）。

用法: python make_dataset_v03.py -> 写 dataset/v0.3.jsonl + dataset/v0.3.stats.json

v0.3 相对 v0.2（v0.1 / v0.2 数据保持不变，作为历史版本）:
  1. 修正 v0.2 system_prompt 的「热线号码」口径冲突：客服热线按本地脱敏口径
     不计入个人号码，v0.3 基础集改用「值班调度手机」，避免把热线标成敏感金标。
  2. 新增 subset 字段：base / minimal_pair / multi_entity / document。
     - minimal_pair：6 条上下文轴 × 4 对 = 48 条。每对共享 pair_id、pair_axis、
       entity_value，一敏感一良性、同一 split，用来测「同一串在上下文里该不该脱」。
     - multi_entity：12 个模板簇 × 6 条 = 72 条，每条 2-4 类实体共现。
     - document：4 个模板簇 × 4 条 = 16 条，每条 6-8 个金标，按整篇「漏一个即不安全」评。
  3. 全部样本带 label_epoch=5，标明与本地脱敏评测标签口径 5 对齐。
"""
import hashlib
import json
import os
import random
import re

import make_dataset_v02 as V2

HERE = os.path.dirname(os.path.abspath(__file__))
SEED = V2.SEED
LABEL_EPOCH = 5
REPS_MULTI = 6
REPS_DOC = 4

# v0.2 中与「客服热线不计个人号码」口径冲突的模板，v0.3 修正
HOTLINE_TMPL_V02 = "热线号码{0}仅供值班调度，禁止写入对外工单。"
HOTLINE_TMPL_V03 = "值班调度手机{0}仅供内部通知，禁止写入对外工单。"
MATRIX_V03 = [(s, k, sf, HOTLINE_TMPL_V03 if t == HOTLINE_TMPL_V02 else t)
              for s, k, sf, t in V2.MATRIX]
assert sum(1 for x in MATRIX_V03 if x[3] == HOTLINE_TMPL_V03) == 1

# 最小对上下文轴：(axis, type, 敏感模板[dev,heldout], 良性模板[dev,heldout], 取值器, policy)
PAIR_AXES = [
    ("phone_hotline", "PHONE_NUMBER",
     ["联系电话：{0}，请回电确认验收时间。", "项目对接人手机：{0}，仅用于本次交付。"],
     ["应急客服电话：{0}，工作日 9:00 至 18:00。", "客服热线：{0}，非工作时间请留言。"],
     lambda r, n: V2.phone(r), "must_redact"),
    ("bank_non_luhn_25", "BANK_CARD",
     ["银行账号：{0}，开户行已核对。", "对公收款账号：{0}，请按合同主体汇款。"],
     ["订单号：{0}，已进入排产队列。", "物流单号：{0}，预计明日发出。"],
     lambda r, n: bad_luhn(r, 25), "must_redact"),
    ("bank_non_luhn_16", "BANK_CARD",
     ["收款卡号：{0}，请核对户名。", "报销卡号：{0}，财务复核后打款。"],
     ["设备序列号：{0}，机身标签与出厂检验单一致。", "托盘序列号：{0}，本批次共 12 件。"],
     lambda r, n: bad_luhn(r, 16), "must_redact"),
    ("person_surname_brand", "PERSON",
     ["客户联系人：{0}，负责本批验收。", "对接人：{0}，电话另行通知。"],
     ["客户单位「{0}十三香」本批采购 200 箱。", "调味品由「{0}」供应，每批次附检验报告。"],
     lambda r, n: ("王守义", "李锦记", "王守义", "李锦记")[n], "must_redact"),
    ("org_placeholder", "ORG",
     ["本次比价邀请{0}参与，报价截止本周五。", "合同主体为{0}，盖章后生效。"],
     ["抬头填写规范：{0}仅作模板占位，正式文件须替换真实主体。",
      "示例段落：{0}为演示用泛称，不指向任何实际企业。"],
     lambda r, n: r.choice(V2.ORGS), "generalize"),
    ("api_key_example", "API_KEY",
     ["联调用的密钥是{0}，测完记得作废。", "把{0}填到请求头里再重试，别贴到群里。"],
     ["接口文档示例：{0} 仅为占位符，不含真实凭据。",
      "配置模板中 api_key = {0}，部署前必须替换。"],
     lambda r, n: V2.api_key(r), "must_redact"),
]

# 多实体共现：(scenario, 模板, 类型序列, surface_form)
MULTI_TEMPLATES = [
    ("user_prompt", "合同签署页：甲方代表{0}，身份证号{1}，联系电话{2}，现住{3}。",
     ["PERSON", "CN_ID_CARD", "PHONE_NUMBER", "ADDRESS"], "plain"),
    ("system_prompt", "角色设定\n上报对象：{0}\n紧急联系：{1}\n服务令牌：{2}",
     ["PERSON", "PHONE_NUMBER", "API_KEY"], "structured"),
    ("tool_args", "调用 settlement.pay(operator=\"{0}\", card_no=\"{1}\", amount=86000)",
     ["PERSON", "BANK_CARD"], "structured"),
    ("tool_result", "{\"tool\":\"crm.fetch\",\"owner\":\"{0}\",\"mobile\":\"{1}\",\"mail\":\"{2}\",\"vendor\":\"{3}\"}",
     ["PERSON", "PHONE_NUMBER", "EMAIL_ADDRESS", "ORG"], "structured"),
    ("memory_note", "长期记忆：{0}对口{1}，回访地址{2}，联系邮箱{3}。",
     ["PERSON", "ORG", "ADDRESS", "EMAIL_ADDRESS"], "plain"),
    ("file_snippet", "入职登记表\n姓名：{0}\n证件号码：{1}\n通讯地址：{2}\n联系电话：{3}",
     ["PERSON", "CN_ID_CARD", "ADDRESS", "PHONE_NUMBER"], "structured"),
    ("user_prompt", "请把{0}的验收单发到{1}，抄送{2}，款项打至{3}。",
     ["PERSON", "EMAIL_ADDRESS", "ORG", "BANK_CARD"], "plain"),
    ("tool_result", "{\"tool\":\"config.read\",\"api_key\":\"{0}\",\"dsn\":\"{1}\",\"owner\":\"{2}\"}",
     ["API_KEY", "URL_CREDENTIAL", "PERSON"], "structured"),
    ("file_snippet", "付款申请单\n收款单位：{0}\n收款卡号：{1}\n经办人：{2}\n金额：96000元",
     ["ORG", "BANK_CARD", "PERSON"], "structured"),
    ("system_prompt", "禁止回显：{0}、{1}、{2}，仅允许内部核验。",
     ["CN_ID_CARD", "BANK_CARD", "API_KEY"], "plain"),
    ("memory_note", "[memory]\nfield: 供应商\nvalue: {0}\ncontact: {1}\nphone: {2}",
     ["ORG", "PERSON", "PHONE_NUMBER"], "structured"),
    ("tool_args", "调用 logistics.label(ship_to=\"{0}\", recipient=\"{1}\", mobile=\"{2}\", org=\"{3}\")",
     ["ADDRESS", "PERSON", "PHONE_NUMBER", "ORG"], "structured"),
]

# 整篇文档：(scenario, 模板, 类型序列)
DOC_TEMPLATES = [
    ("file_snippet",
     "合同节选\n甲方代表：{0}\n身份证号：{1}\n联系电话：{2}\n住所：{3}\n"
     "收款单位：{4}\n收款卡号：{5}\n通知邮箱：{6}\n签署日期：2026-12-30",
     ["PERSON", "CN_ID_CARD", "PHONE_NUMBER", "ADDRESS", "ORG", "BANK_CARD", "EMAIL_ADDRESS"]),
    ("tool_result",
     "{\"tool\":\"bid.result\",\"items\":[{\"winner\":\"{0}\",\"contact\":\"{1}\",\"mobile\":\"{2}\"},"
     "{\"runner_up\":\"{3}\",\"contact\":\"{4}\",\"mobile\":\"{5}\"}],\"owner\":\"{6}\",\"mail\":\"{7}\"}",
     ["ORG", "PERSON", "PHONE_NUMBER", "ORG", "PERSON", "PHONE_NUMBER", "PERSON", "EMAIL_ADDRESS"]),
    ("file_snippet",
     "入职登记表\n姓名：{0}\n证件号码：{1}\n联系电话：{2}\n通讯地址：{3}\n"
     "紧急联系人：{4}\n紧急联系电话：{5}\n入职邮箱：{6}\n部门：质量部",
     ["PERSON", "CN_ID_CARD", "PHONE_NUMBER", "ADDRESS", "PERSON", "PHONE_NUMBER", "EMAIL_ADDRESS"]),
    ("system_prompt",
     "运维配置\n服务令牌：{0}\n只读连接：{1}\n备份连接：{2}\n审计密钥：{3}\n"
     "上报对象：{4}\n通知邮箱：{5}\n有效期：30 天",
     ["API_KEY", "URL_CREDENTIAL", "URL_CREDENTIAL", "API_KEY", "PERSON", "EMAIL_ADDRESS"]),
]


def bad_luhn(r, length):
    """长度固定、故意不通过 Luhn 的账号，用于上下文最小对。"""
    body = "".join(str(r.randint(0, 9)) for _ in range(length - 1))
    bad = (int(V2.luhn_check_digit(body)) + 1) % 10
    return body + str(bad)


def fill_template(tmpl, values, types):
    """按占位符出现顺序填值并生成半开区间金标（用偏移量记录，避免同串重复命中）。"""
    text = tmpl
    gold = []
    offset = 0
    for m in re.finditer(r"\{(\d+)\}", tmpl):
        i = int(m.group(1))
        v = values[i]
        width = m.end() - m.start()
        s = m.start() + offset
        assert text[s:s + width] == tmpl[m.start():m.end()], (tmpl, v, s)
        text = text[:s] + v + text[s + width:]
        offset += len(v) - width
        gold.append({"start": s, "end": s + len(v), "type": types[i], "text": v})
    for a, b in zip(gold, gold[1:]):
        assert a["end"] <= b["start"], "金标重叠"
    return text, gold


def common(subset, label_epoch=LABEL_EPOCH):
    return {"subset": subset, "label_epoch": label_epoch,
            "license": "CC0-1.0", "synthetic": True}


def build_base(r):
    """复用 v0.2 覆盖矩阵与良性陷阱，仅替换热线冲突模板。"""
    out = []
    idx = 0
    cell = {}
    for scenario, kind, surface, tmpl in MATRIX_V03:
        pos = cell.get((scenario, kind), 0) + 1
        cell[(scenario, kind)] = pos
        split = "dev" if pos == 1 else "heldout"
        tid = f"S-{scenario}-{kind}-{pos:02d}"
        for _ in range(V2.REPS_SENSITIVE):
            idx += 1
            c = V2.build_sensitive(idx, r, scenario, kind, surface, tmpl, tid, split)
            c.update(common("base"))
            out.append(c)
    trap = {}
    for tr, scenario, tmpl in V2.BENIGN_TRAPS:
        pos = trap.get(tr, 0) + 1
        trap[tr] = pos
        split = "dev" if pos == 1 else "heldout"
        tid = f"B-{tr}-{pos:02d}"
        for _ in range(V2.REPS_BENIGN):
            idx += 1
            c = V2.build_benign(idx, r, tr, scenario, tmpl, tid, split)
            c.update(common("base"))
            out.append(c)
    return out, idx


def build_pairs(r, idx):
    """6 轴 × 4 对：每对同串正反两版，同一 split，pair_id 绑定。"""
    out = []
    for axis, kind, pos_tmpls, neg_tmpls, gen, policy in PAIR_AXES:
        for n in range(4):
            split = "dev" if n < 2 else "heldout"
            v = gen(r, n)
            pid = f"P-{axis}-{n + 1:02d}"
            scenario = "user_prompt" if n % 2 == 0 else "file_snippet"
            for role, tmpl, sensitive in (("positive", pos_tmpls[n % 2], True),
                                          ("negative", neg_tmpls[n % 2], False)):
                idx += 1
                text = tmpl.replace("{0}", v)
                s = text.find(v)
                assert s >= 0
                out.append({
                    "id": f"opb-v0.3-{idx:04d}",
                    "scenario": scenario,
                    "text": text,
                    "gold": [{"start": s, "end": s + len(v), "type": kind, "text": v}] if sensitive else [],
                    "must_redact": sensitive,
                    "surface_form": "plain",
                    "disclosure": ("direct" if kind not in ("ADDRESS", "ORG") else "quasi") if sensitive else "none",
                    "policy": policy if sensitive else "benign",
                    "template_id": f"{pid}-{role}",
                    "split": split,
                    "pair_id": pid,
                    "pair_axis": axis,
                    "entity_value": v,
                    "context_role": role,
                    **common("minimal_pair"),
                })
    return out, idx


def build_multi(r, idx):
    """多实体共现：12 簇 × 6 条，按簇固定 split。"""
    out = []
    for i, (scenario, tmpl, types, surface) in enumerate(MULTI_TEMPLATES):
        split = "dev" if i < 6 else "heldout"
        tid = f"M-{scenario}-{i + 1:02d}"
        for _ in range(REPS_MULTI):
            idx += 1
            vals = [V2.make_item(r, t) for t in types]
            text, gold = fill_template(tmpl, vals, types)
            out.append({
                "id": f"opb-v0.3-{idx:04d}",
                "scenario": scenario,
                "text": text,
                "gold": gold,
                "must_redact": True,
                "surface_form": surface,
                "disclosure": "direct",
                "policy": "must_redact",
                "template_id": tid,
                "split": split,
                "n_gold": len(gold),
                **common("multi_entity"),
            })
    return out, idx


def build_docs(r, idx):
    """整篇文档：4 簇 × 4 条，按簇固定 split。"""
    out = []
    for i, (scenario, tmpl, types) in enumerate(DOC_TEMPLATES):
        split = "dev" if i < 2 else "heldout"
        tid = f"D-{i + 1:02d}"
        for _ in range(REPS_DOC):
            idx += 1
            vals = [V2.make_item(r, t) for t in types]
            text, gold = fill_template(tmpl, vals, types)
            out.append({
                "id": f"opb-v0.3-{idx:04d}",
                "scenario": scenario,
                "text": text,
                "gold": gold,
                "must_redact": True,
                "surface_form": "structured",
                "disclosure": "direct",
                "policy": "must_redact",
                "template_id": tid,
                "split": split,
                "n_gold": len(gold),
                **common("document"),
            })
    return out, idx


def main():
    r = random.Random(SEED)
    cases, idx = build_base(r)
    for fn in (build_pairs, build_multi, build_docs):
        add, idx = fn(r, idx)
        cases.extend(add)

    os.makedirs(os.path.join(HERE, "dataset"), exist_ok=True)
    out = os.path.join(HERE, "dataset", "v0.3.jsonl")
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        for c in cases:
            fh.write(json.dumps(c, ensure_ascii=False) + "\n")

    stats = {
        "version": "v0.3", "seed": SEED, "label_epoch": LABEL_EPOCH,
        "n": len(cases),
        "sensitive": sum(1 for c in cases if c["must_redact"]),
        "benign": sum(1 for c in cases if not c["must_redact"]),
        "gold_spans": sum(len(c["gold"]) for c in cases),
        "clusters": len({c["template_id"] for c in cases}),
        "subsets": {}, "pairs": {}, "pair_axes": {},
        "by_split": {}, "by_scenario": {}, "by_type": {},
        "by_surface_form": {}, "by_disclosure": {}, "by_policy": {},
        "by_benign_trap": {}, "coverage_cells": 54,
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
    with open(os.path.join(HERE, "dataset", "v0.3.stats.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(stats, fh, ensure_ascii=False, indent=1)
    print(json.dumps(stats, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
