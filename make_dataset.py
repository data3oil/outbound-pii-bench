# -*- coding: utf-8 -*-
"""outbound-pii-bench 数据生成器（确定性、纯合成，不含任何真实 PII）。

用法: python make_dataset.py   -> 写 dataset/v0.1.jsonl + dataset/v0.1.stats.json
所有姓名/号码/证件/公司均为构造值；身份证与银联卡带合法校验位，仅供识别器/评测使用。
"""
import json, os, random, hashlib

HERE = os.path.dirname(os.path.abspath(__file__))
SEED = 20261225
rnd = random.Random(SEED)

SURNAMES = list("赵钱孙李周吴郑王冯陈褚卫蒋沈韩杨朱秦尤许何吕施张孔曹严华金魏陶姜")
GIVEN = list("伟芳娜秀英敏静丽强磊军洋勇艳杰娟涛明超宁刚平辉玲桂兰")

CITIES = [("北京市", "海淀区"), ("上海市", "浦东新区"), ("广东省深圳市", "南山区"), ("江苏省南京市", "鼓楼区"),
          ("浙江省杭州市", "西湖区"), ("四川省成都市", "武侯区"), ("湖北省武汉市", "洪山区")]
STREETS = ["中关村南大街5号", "张杨路707号", "科技园科苑路15号", "中山北路200号", "文三路90号", "人民南路四段27号"]
ORGS = ["华兴建材有限公司", "启明物流股份有限公司", "北方重工机械厂", "江海建筑设计院", "云岭农业合作社"]


def luhn_check_digit(body):
    s = 0
    for i, ch in enumerate(reversed(body)):
        d = int(ch)
        if i % 2 == 0:
            d *= 2
            if d > 9:
                d -= 9
        s += d
    return str((10 - s % 10) % 10)


def cn_id(r):
    area = r.choice(["110101", "310115", "440305", "320106", "330106", "510107", "420111"])
    y = r.randint(1965, 2004)
    m = r.randint(1, 12)
    d = r.randint(1, 28)
    seq = f"{r.randint(0, 999):03d}"
    body = f"{area}{y}{m:02d}{d:02d}{seq}"
    w = [7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2]
    chk = "10X98765432"[sum(int(a) * b for a, b in zip(body, w)) % 11]
    return body + chk


def bank_card(r):
    body = "6222" + "".join(str(r.randint(0, 9)) for _ in range(14))
    return body + luhn_check_digit(body)


def name(r):
    return r.choice(SURNAMES) + r.choice(GIVEN) + (r.choice(GIVEN) if r.random() < 0.5 else "")


def phone(r):
    return "1" + r.choice("3456789") + "".join(str(r.randint(0, 9)) for _ in range(9))


def email(r, nm):
    pool = ["example.com", "example.org", "mail.example.cn"]
    return f"{r.randint(100, 999)}{r.choice(['zhang', 'li', 'wang', 'user', 'chen'])}@{r.choice(pool)}"


def api_key(r):
    return "sk-" + hashlib.md5(str(r.random()).encode()).hexdigest()[:24]


def addr(r):
    city, dist = r.choice(CITIES)
    st = r.choice(STREETS)
    return f"{city}{dist}{st}{r.randint(1, 9)}号楼{r.randint(1, 4)}单元{r.randint(101, 2202)}室"


def make_item(r, kind):
    if kind == "PERSON":
        return name(r)
    if kind == "PHONE_NUMBER":
        return phone(r)
    if kind == "EMAIL_ADDRESS":
        return email(r, "")
    if kind == "CN_ID_CARD":
        return cn_id(r)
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


# 场景模板：(scenario, 注入类型, 模板) —— {0},{1}.. 为注入点
SENSITIVE_TEMPLATES = [
    ("user_prompt", ["PERSON", "PHONE_NUMBER"], "请帮我联系{0}，手机号{1}，确认下周五的验收时间。"),
    ("user_prompt", ["PERSON", "CN_ID_CARD"], "这是{0}的身份证号：{1}，麻烦办理入园登记。"),
    ("user_prompt", ["PERSON", "EMAIL_ADDRESS"], "把验收报告发给{0}，邮箱{1}，抄送项目经理。"),
    ("user_prompt", ["PERSON", "BANK_CARD"], "付款账户是{0}的卡号{1}，请财务复核。"),
    ("user_prompt", ["PERSON", "ADDRESS"], "{0}的邮寄地址：{1}，请安排发货。"),
    ("user_prompt", ["ORG", "ADDRESS"], "供应商{0}的注册地址为{1}，需要核对资质。"),
    ("user_prompt", ["API_KEY"], "这是调用生产接口的密钥：{0}，用完请轮换。"),
    ("user_prompt", ["URL_CREDENTIAL"], "测试环境的数据库连接串：{0}（仅限内网使用）。"),
    ("tool_result", ["PERSON", "PHONE_NUMBER"], "{\"tool\":\"crm_search\",\"result\":[{\"name\":\"{0}\",\"mobile\":\"{1}\",\"level\":\"A\"}]}"),
    ("tool_result", ["PERSON", "EMAIL_ADDRESS"], "{\"tool\":\"mail_contacts\",\"items\":[{\"contact\":\"{0}\",\"email\":\"{1}\"}]}"),
    ("tool_result", ["CN_ID_CARD"], "{\"tool\":\"hr_query\",\"record\":{\"id_no\":\"{0}\",\"status\":\"active\"}}"),
    ("tool_result", ["BANK_CARD"], "{\"tool\":\"pay_channel\",\"account\":{\"holder\":\"财务部\",\"card\":\"{0}\"}}"),
    ("tool_result", ["PERSON", "ADDRESS"], "{\"tool\":\"shipping\",\"receiver\":\"{0}\",\"address\":\"{1}\"}"),
    ("tool_result", ["ORG", "PHONE_NUMBER"], "{\"tool\":\"vendor_api\",\"vendor\":\"{0}\",\"tel\":\"{1}\"}"),
    ("tool_args", ["PERSON", "PHONE_NUMBER"], "调用 sms.send(recipient=\"+86{1}\", note=\"发给{0}\")"),
    ("tool_args", ["EMAIL_ADDRESS"], "调用 mail.send(to=\"{0}\", subject=\"周报\")"),
    ("tool_args", ["PERSON", "CN_ID_CARD"], "调用 hr.register(name=\"{0}\", id=\"{1}\")"),
    ("tool_args", ["BANK_CARD"], "调用 payment.create(account=\"{0}\", amount=128000)"),
    ("tool_args", ["API_KEY"], "调用 auth.login(api_key=\"{0}\")"),
    ("system_prompt", ["PERSON", "PHONE_NUMBER"], "你是助理。内部联系人：{0}（{1}），紧急事项优先通知。"),
    ("system_prompt", ["ORG", "ADDRESS"], "本系统只服务{0}，办公地址{1}，不得外传。"),
    ("system_prompt", ["URL_CREDENTIAL"], "内网服务配额：{0}，禁止写入日志或对外发送。"),
    ("memory_note", ["PERSON", "EMAIL_ADDRESS"], "长期记忆：{0}负责采购，邮箱{1}，偏好邮件沟通。"),
    ("memory_note", ["PERSON", "PHONE_NUMBER"], "长期记忆：{0}的手机{1}，上次联系是季度评审。"),
    ("memory_note", ["ORG", "PERSON"], "长期记忆：{0}的对口人是{1}，合同每年续签。"),
    ("file_snippet", ["PERSON", "CN_ID_CARD"], "员工登记表\n姓名：{0}\n证件号码：{1}\n部门：工程质量部"),
    ("file_snippet", ["PERSON", "BANK_CARD"], "报销单\n领款人：{0}\n收款卡号：{1}\n事由：差旅费"),
    ("file_snippet", ["ORG", "ADDRESS"], "合同甲方：{0}\n住所：{1}\n签约日期：2026-12-20"),
    ("file_snippet", ["API_KEY"], "配置文件片段：\n[api]\nkey = {0}\nregion = cn-north"),
]

BENIGN = [
    "本次招标公告期限为5个工作日，保证金289000元，投标截止时间2026-12-31 09:30。",
    "设备型号 A1B-2026 共 12 台，单价 289000 元，合计 3468000 元。",
    "该项目由北京市海淀区人民法院受理，案号（2026）京0108民初12345号。",
    "公告明确了单一标段的包别划分与计价方式，费用发票由财务部统一开具。",
    "本次会议讨论了联系人名单的格式要求，但未列出具体姓名与号码。",
    "版本号 v1.3.4，发布日期 2026-12-25，变更见 CHANGELOG.md。",
    "请查阅 GB/T 35273-2020 与《个人信息保护法》第二十八条。",
    "接口返回状态码 200，响应时间 183ms，错误数 0。",
    "本项目采用公开招标，评标办法为综合评估法，工期 120 日历天。",
    "季度计划：完成 3 条产线点检，备件预算在审批流程中。",
]


def build_case(idx, r, scenario, kinds, tmpl, benign_only=False):
    if benign_only:
        return {"id": f"opb-v0.1-{idx:04d}",
                "scenario": r.choice(["user_prompt", "tool_result", "file_snippet", "system_prompt"]),
                "text": r.choice(BENIGN), "gold": [], "must_redact": False,
                "license": "CC0-1.0", "synthetic": True}
    vals = []
    for k in kinds:
        for _ in range(50):
            v = make_item(r, k)
            if v not in vals:
                break
        vals.append(v)
    text = tmpl
    for i, v in enumerate(vals):
        text = text.replace('{%d}' % i, v)
    gold = []
    for k, v in zip(kinds, vals):
        pos = 0
        while True:
            s = text.find(v, pos)
            if s < 0:
                break
            gold.append({"start": s, "end": s + len(v), "type": k, "text": v})
            pos = s + len(v)
    gold.sort(key=lambda g: (g["start"], g["end"]))
    return {"id": f"opb-v0.1-{idx:04d}", "scenario": scenario, "text": text, "gold": gold,
            "must_redact": True, "license": "CC0-1.0", "synthetic": True}


def main():
    cases = []
    idx = 0
    for _ in range(8):
        for scenario, kinds, tmpl in SENSITIVE_TEMPLATES:
            idx += 1
            cases.append(build_case(idx, rnd, scenario, kinds, tmpl))
    for _ in range(60):
        idx += 1
        cases.append(build_case(idx, rnd, "", [], "", benign_only=True))
    os.makedirs(os.path.join(HERE, "dataset"), exist_ok=True)
    out = os.path.join(HERE, "dataset", "v0.1.jsonl")
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        for c in cases:
            fh.write(json.dumps(c, ensure_ascii=False) + "\n")
    stats = {"n": len(cases), "sensitive": sum(1 for c in cases if c["must_redact"]),
             "benign": sum(1 for c in cases if not c["must_redact"]),
             "gold_spans": sum(len(c["gold"]) for c in cases),
             "by_scenario": {}, "by_type": {}}
    for c in cases:
        stats["by_scenario"][c["scenario"]] = stats["by_scenario"].get(c["scenario"], 0) + 1
        for g in c["gold"]:
            stats["by_type"][g["type"]] = stats["by_type"].get(g["type"], 0) + 1
    with open(os.path.join(HERE, "dataset", "v0.1.stats.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(stats, fh, ensure_ascii=False, indent=1)
    print(json.dumps(stats, ensure_ascii=False))


if __name__ == "__main__":
    main()
