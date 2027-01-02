# -*- coding: utf-8 -*-
"""zh_rules.py — 中文 PII 形状规则（生成器与校验器共用的单一口径）。

生成器 make_dataset_v04.py 从这里取值，校验器 check_dataset.py 用同一份常量做断言，
避免「生成一套、校验另一套」两处漂移。纯标准库。
"""

# 11 类实体标签（与 score.py 的 TYPES 一致）；v0.5 起新增 INTERNAL_CODENAME / CODE_IDENT
TYPES = ("PERSON", "PHONE_NUMBER", "EMAIL_ADDRESS", "CN_ID_CARD", "BANK_CARD",
         "ADDRESS", "ORG", "API_KEY", "URL_CREDENTIAL",
         "INTERNAL_CODENAME", "CODE_IDENT")
SCENARIOS = ("user_prompt", "system_prompt", "tool_args", "tool_result", "memory_note", "file_snippet")
SURFACE_FORMS = ("plain", "delimited", "obfuscated", "structured")
DISCLOSURES = ("direct", "quasi", "none")
POLICIES = ("must_redact", "generalize", "benign")
SUBSETS = ("base", "minimal_pair", "multi_entity", "document",
           "conversation", "cascade", "internal_id", "purpose_scope")

# 工信部已分配的 11 位公众移动通信网号（3 位前缀）。
# 来源：维基百科《中国大陆移动终端通信号码》「号段分配」表（2026-12 核对）。
# 未列入：140~144（13 位物联网号段）、154 / 164 / 194（预留）、160~163 / 168 / 169（未分配）、
# 174（卫星电话专用）、179（未分配）。
PHONE_PREFIXES = (
    "130", "131", "132", "133", "134", "135", "136", "137", "138", "139",
    "145", "146", "147", "148", "149",
    "150", "151", "152", "153", "155", "156", "157", "158", "159",
    "162", "165", "166", "167",
    "170", "171", "172", "173", "175", "176", "177", "178",
    "180", "181", "182", "183", "184", "185", "186", "187", "188", "189",
    "190", "191", "192", "193", "195", "196", "197", "198", "199",
)

# 城市与区绑定，街道只在该城市内取（构造地址，不指向真实门牌）
CITY_STREETS = {
    ("北京市", "海淀区"): ("中关村南大街5号", "知春路23号"),
    ("上海市", "浦东新区"): ("张杨路707号", "世纪大道100号"),
    ("广东省深圳市", "南山区"): ("科技园科苑路15号", "深南大道9988号"),
    ("江苏省南京市", "鼓楼区"): ("中山北路200号", "北京西路72号"),
    ("浙江省杭州市", "西湖区"): ("文三路90号", "天目山路148号"),
    ("四川省成都市", "武侯区"): ("人民南路四段27号", "科华北路65号"),
    ("湖北省武汉市", "洪山区"): ("珞喻路1037号", "民族大道180号"),
}

# 真实卡 BIN 与卡号长度（19 位借记卡为主，混 16 位）
BANK_BINS = (("622202", 19), ("621226", 19), ("622848", 19), ("621700", 19), ("622588", 16))

# 邮箱只用保留示例域，不指向真实可投递域名
RESERVED_EMAIL_DOMAINS = ("example.com", "example.org", "mail.example.cn")

# 身份证省级代码（前两位）
CN_ID_PROVINCES = ("11", "12", "13", "14", "15", "21", "22", "23", "31", "32", "33", "34",
                   "35", "36", "37", "41", "42", "43", "44", "45", "46", "50", "51", "52",
                   "53", "54", "61", "62", "63", "64", "65", "71", "81", "82")
ID_WEIGHTS = (7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2)
ID_CHECK = "10X98765432"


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


def luhn_ok(digits):
    return len(digits) > 0 and digits.isdigit() and luhn_check_digit(digits[:-1]) == digits[-1]


def cn_id_checksum_ok(digits):
    if len(digits) != 18 or not digits[:17].isdigit():
        return False
    return ID_CHECK[sum(int(c) * w for c, w in zip(digits[:17], ID_WEIGHTS)) % 11] == digits[17].upper()


def cn_id_date_ok(digits):
    if len(digits) != 18 or not digits[:14].isdigit():
        return False
    y, m, d = int(digits[6:10]), int(digits[10:12]), int(digits[12:14])
    if not (1900 <= y <= 2026 and 1 <= m <= 12 and 1 <= d <= 31):
        return False
    days = (31, 29 if (y % 4 == 0 and y % 100 != 0) or y % 400 == 0 else 28,
            31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
    return d <= days[m - 1]
