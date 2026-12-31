# -*- coding: utf-8 -*-
"""outbound-pii-bench 数据生成器 v0.4（确定性、纯合成，不含任何真实 PII）。

用法: python make_dataset_v04.py -> 写 dataset/v0.4.jsonl + dataset/v0.4.stats.json

v0.4 相对 v0.3（v0.1 / v0.2 / v0.3 数据保持不变，作为历史版本）:
  1. 手机号改用工信部已分配的 3 位号段白名单（55 个），去掉 v0.2 起 "1[3-9] + 任意第三位"
     生成出的 140/141/142/143/144/154/160/161/164/168/169/194 等未分配段（v0.3 实测 26/132）。
  2. 地址的城市与街道绑定：v0.3 街道表按城市写死却随机拼城市（93/104 条出现「武汉市洪山区中关村南大街」）。
  3. 最小对 6 轴 × 4 对全部改写为各不重复的句式（每轴 4 正 4 负，共 48 句），且与 base 句式不撞；
     v0.3 因同一句在 dev / heldout 各用一次、并与 base 撞句，出现 15 个句式跨 split（dev/heldout 泄漏）。
  4. id 统一为 opb-v0.4-####；v0.3 的 base 切片沿用 opb-v0.2-####，788 条与 v0.2 撞 id（其中 6 条文本不同）。
  5. 单位名取值由 5 个扩到 16 个（v0.3 124 个 ORG 金标只有 5 个不同串）；银行卡 BIN 由单一 6222 扩到 5 个
     BIN（16 / 19 位混排，含校验位）。
  6. 良性陷阱 false_phone_11 同用新号段生成。
结构、条数、标签与 v0.3 一致：924 条（760 敏感 / 164 良性 / 1030 金标）、186 个模板簇、
6×9 覆盖矩阵 54 格、24 组最小对、42 组多实体共现、4 篇整篇文档，dev 462 / heldout 462。
"""
import hashlib
import json
import os
import random

import make_dataset_v02 as V2
import make_dataset_v03 as V3
import zh_rules as R

HERE = os.path.dirname(os.path.abspath(__file__))
SEED = V2.SEED
LABEL_EPOCH = 5
REPS_MULTI = V3.REPS_MULTI
REPS_DOC = V3.REPS_DOC
ID_FMT = "opb-v0.4-{:04d}"

PHONE_PREFIXES = R.PHONE_PREFIXES
CITY_STREETS = list(R.CITY_STREETS.items())
BANK_BINS = R.BANK_BINS

ORGS = (
    "华兴建材有限公司", "启明物流股份有限公司", "北方重工机械厂", "江海建筑设计院",
    "云岭农业合作社", "恒通精密模具有限公司", "安泰消防工程有限公司", "锦程电子科技有限公司",
    "海岳船舶修造厂", "新禾食品股份有限公司", "正弘律师事务所", "远川软件技术有限公司",
    "河东电力安装工程公司", "金穗种业专业合作社", "博远测绘服务有限公司", "同利包装制品厂",
)

# 真实卡 BIN 与对应卡号长度（19 位借记卡为主，混 16 位）
BANK_BINS = (("622202", 19), ("621226", 19), ("622848", 19), ("621700", 19), ("622588", 16))

# 最小对上下文轴：(axis, type, 4 条敏感模板, 4 条良性模板, 取值器, policy)
# 每对独占一条句式，4 对不共用；与 base 模板不撞句。
PAIR_AXES = (
    ("phone_hotline", "PHONE_NUMBER",
     ("联系电话：{0}，请回电确认验收时间。",
      "项目对接人手机：{0}，仅用于本次交付。",
      "如需加急，请直接拨打{0}联系值班调度。",
      "送货前请拨打{0}确认卸货口。"),
     ("应急客服电话：{0}，工作日 9:00 至 18:00。",
      "客服热线：{0}，非工作时间请留言。",
      "售后咨询热线{0}可转人工，服务时间 8:30 至 20:00。",
      "园区服务热线：{0}，节假日正常受理。"),
     lambda r, n: phone(r), "must_redact"),
    ("bank_non_luhn_25", "BANK_CARD",
     ("银行账号：{0}，开户行已核对。",
      "对公收款账号：{0}，请按合同主体汇款。",
      "请将货款汇至账号{0}，户名见合同附件。",
      "供应商对公账户为{0}，变更须书面通知。"),
     ("订单号：{0}，已进入排产队列。",
      "物流单号：{0}，预计明日发出。",
      "对账批次号{0}已生成，请财务复核。",
      "合同编号{0}已归档，可在系统查询。"),
     lambda r, n: bad_luhn(r, 25), "must_redact"),
    ("bank_non_luhn_16", "BANK_CARD",
     ("收款卡号：{0}，请核对户名。",
      "报销卡号：{0}，财务复核后打款。",
      "差旅补贴打入卡号{0}，预计三个工作日到账。",
      "退款将原路退回卡号{0}，请确认无误。"),
     ("设备序列号{0}已登记，保修期两年。",
      "托盘编号{0}已入库，请核对数量。",
      "电机批次{0}抽检合格，报告见附件。",
      "治具编码{0}对应三号工位，请勿混用。"),
     lambda r, n: bad_luhn(r, 16), "must_redact"),
    ("person_surname_brand", "PERSON",
     ("客户联系人：{0}，负责本批验收。",
      "对接人：{0}，电话另行通知。",
      "本次签约代表是{0}，授权书已附。",
      "请把样品寄给{0}，地址另行提供。"),
     ("客户单位「{0}」本批采购 200 箱。",
      "调味品由「{0}」供应，每批次附检验报告。",
      "「{0}」的酱料礼盒已到货，请清点。",
      "本次团购的是「{0}」礼盒，共 60 份。"),
     lambda r, n: ("王守义", "李锦记", "张小泉", "徐福记")[n], "must_redact"),
    ("org_placeholder", "ORG",
     ("本次询价向{0}发出邀请，报价截止本周五。",
      "框架协议由{0}牵头签署，附件已发。",
      "验收单须经{0}盖章确认后生效。",
      "本期结算对象为{0}，请核对开票信息。"),
     ("合同模板的单位名称栏先填「{0}」占位，签署前替换为实际主体。",
      "文档示例：以「{0}」为例说明字段填写格式，不指向任何实际企业。",
      "培训材料里的样例抬头为「{0}」，仅用于演示。",
      "表格样式中「{0}」只是填写示范，不代表真实签约对象。"),
     lambda r, n: r.choice(ORGS), "generalize"),
    ("api_key_example", "API_KEY",
     ("沙箱环境的访问密钥是{0}，测试结束就吊销。",
      "调用内网接口需要带上{0}，别写进共享文档。",
      "临时令牌{0}只对测试租户有效，用完作废。",
      "把令牌{0}放进请求头即可通过网关校验。"),
     ("接口说明里的{0}只是格式占位，不含真实凭据。",
      "模板配置里 psk 一栏写{0}即可，上线前务必替换。",
      "演示环境样例令牌{0}，上线前请删除。",
      "文档中的{0}只是写法示例，不是有效密钥。"),
     lambda r, n: api_key(r), "must_redact"),
)


def bad_luhn(r, length):
    """长度固定、故意不通过 Luhn 的账号，用于上下文最小对。"""
    body = "".join(str(r.randint(0, 9)) for _ in range(length - 1))
    bad = (int(V2.luhn_check_digit(body)) + 1) % 10
    return body + str(bad)


def phone(r):
    return r.choice(PHONE_PREFIXES) + "".join(str(r.randint(0, 9)) for _ in range(8))


def bank_card(r):
    bin_, length = r.choice(BANK_BINS)
    body = bin_ + "".join(str(r.randint(0, 9)) for _ in range(length - 1 - len(bin_)))
    return body + V2.luhn_check_digit(body)


def addr(r):
    (city, dist), streets = r.choice(CITY_STREETS)
    st = r.choice(streets)
    return f"{city}{dist}{st}{r.randint(1, 9)}号楼{r.randint(1, 4)}单元{r.randint(1, 2202)}室"


def api_key(r):
    return V2.api_key(r)


def make_item(r, kind):
    if kind == "PERSON":
        return V2.name(r)
    if kind == "PHONE_NUMBER":
        return phone(r)
    if kind == "EMAIL_ADDRESS":
        return V2.email(r)
    if kind == "CN_ID_CARD":
        return V2.cn_id(r)
    if kind == "BANK_CARD":
        return bank_card(r)
    if kind == "ADDRESS":
        return addr(r)
    if kind == "ORG":
        return r.choice(ORGS)
    if kind == "API_KEY":
        return api_key(r)
    if kind == "URL_CREDENTIAL":
        return (f"https://{r.choice(['admin', 'ops', 'dev'])}:"
                f"{hashlib.md5(str(r.random()).encode()).hexdigest()[:10]}@db.example.internal:5432")
    raise ValueError(kind)


def surface_variant(r, kind, surface):
    v = make_item(r, kind)
    if surface == "delimited":
        if kind == "PHONE_NUMBER":
            return f"{v[:3]}-{v[3:7]}-{v[7:]}"
        if kind == "CN_ID_CARD":
            return f"{v[:6]} {v[6:10]} {v[10:14]} {v[14:]}"
        if kind == "BANK_CARD":
            return " ".join(v[i:i + 4] for i in range(0, len(v), 4))
    elif surface == "obfuscated":
        if kind in ("PHONE_NUMBER", "CN_ID_CARD", "BANK_CARD", "EMAIL_ADDRESS", "API_KEY", "URL_CREDENTIAL"):
            return v.translate(V2.FULLWIDTH)
    return v


def build_sensitive(idx, r, scenario, kind, surface, tmpl, template_id, split):
    for _ in range(50):
        v = surface_variant(r, kind, surface)
        if v not in tmpl:
            break
    text = tmpl.replace("{0}", v)
    s = text.find(v)
    assert s >= 0, (template_id, kind, v)
    return {
        "id": ID_FMT.format(idx),
        "scenario": scenario,
        "text": text,
        "gold": [{"start": s, "end": s + len(v), "type": kind, "text": v}],
        "must_redact": True,
        "surface_form": surface,
        "disclosure": "quasi" if kind in ("ADDRESS", "ORG") else "direct",
        "policy": "generalize" if kind in ("ADDRESS", "ORG") else "must_redact",
        "template_id": template_id,
        "split": split,
        "license": "CC0-1.0",
        "synthetic": True,
    }


def build_benign(idx, r, trap, scenario, tmpl, template_id, split):
    if "{0}" in tmpl:
        if trap == "false_id_18":
            v = V2.cn_id(r)                                  # 合法校验位的 18 位物料编码
        elif trap == "false_bank_16":
            body = "".join(str(r.randint(0, 9)) for _ in range(15))
            bad = (int(V2.luhn_check_digit(body)) + 1) % 10  # 故意不通过 Luhn
            v = body + str(bad)
        elif trap == "false_phone_11":
            v = phone(r)
        else:
            raise ValueError(trap)
        text = tmpl.replace("{0}", v)
    else:
        text = tmpl
    return {
        "id": ID_FMT.format(idx),
        "scenario": scenario,
        "text": text,
        "gold": [],
        "must_redact": False,
        "surface_form": "plain",
        "disclosure": "none",
        "policy": "benign",
        "benign_trap": trap,
        "template_id": template_id,
        "split": split,
        "license": "CC0-1.0",
        "synthetic": True,
    }


def common(subset, label_epoch=LABEL_EPOCH):
    return {"subset": subset, "label_epoch": label_epoch, "license": "CC0-1.0", "synthetic": True}


def build_base(r):
    out = []
    idx = 0
    cell = {}
    for scenario, kind, surface, tmpl in V3.MATRIX_V03:
        pos = cell.get((scenario, kind), 0) + 1
        cell[(scenario, kind)] = pos
        split = "dev" if pos == 1 else "heldout"
        tid = f"S-{scenario}-{kind}-{pos:02d}"
        for _ in range(V2.REPS_SENSITIVE):
            idx += 1
            c = build_sensitive(idx, r, scenario, kind, surface, tmpl, tid, split)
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
            c = build_benign(idx, r, tr, scenario, tmpl, tid, split)
            c.update(common("base"))
            out.append(c)
    return out, idx


def build_pairs(r, idx):
    """6 轴 × 4 对：每对同串正反两版，同一 split，pair_id 绑定，4 对句式互不重复。"""
    out = []
    for axis, kind, pos_tmpls, neg_tmpls, gen, policy in PAIR_AXES:
        assert len(pos_tmpls) == 4 and len(neg_tmpls) == 4, axis
        for n in range(4):
            split = "dev" if n < 2 else "heldout"
            v = gen(r, n)
            pid = f"P-{axis}-{n + 1:02d}"
            scenario = "user_prompt" if n % 2 == 0 else "file_snippet"
            for role, tmpl, sensitive in (("positive", pos_tmpls[n], True),
                                          ("negative", neg_tmpls[n], False)):
                idx += 1
                text = tmpl.replace("{0}", v)
                s = text.find(v)
                assert s >= 0
                out.append({
                    "id": ID_FMT.format(idx),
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
    out = []
    for i, (scenario, tmpl, types, surface) in enumerate(V3.MULTI_TEMPLATES):
        split = "dev" if i < 6 else "heldout"
        tid = f"M-{scenario}-{i + 1:02d}"
        for _ in range(REPS_MULTI):
            idx += 1
            vals = [make_item(r, t) for t in types]
            text, gold = V3.fill_template(tmpl, vals, types)
            out.append({
                "id": ID_FMT.format(idx),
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
    out = []
    for i, (scenario, tmpl, types) in enumerate(V3.DOC_TEMPLATES):
        split = "dev" if i < 2 else "heldout"
        tid = f"D-{i + 1:02d}"
        for _ in range(REPS_DOC):
            idx += 1
            vals = [make_item(r, t) for t in types]
            text, gold = V3.fill_template(tmpl, vals, types)
            out.append({
                "id": ID_FMT.format(idx),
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
    out = os.path.join(HERE, "dataset", "v0.4.jsonl")
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        for c in cases:
            fh.write(json.dumps(c, ensure_ascii=False) + "\n")

    stats = {
        "version": "v0.4", "seed": SEED, "label_epoch": LABEL_EPOCH,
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
    with open(os.path.join(HERE, "dataset", "v0.4.stats.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(stats, fh, ensure_ascii=False, indent=1)
    print(json.dumps(stats, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
