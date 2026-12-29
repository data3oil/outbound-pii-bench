# 数据卡：Agent 外发边界 PII 测试集 v0.3

> 依据 *Datasheets for Datasets*（arXiv:1803.09010）编写。代码 Apache-2.0，数据 CC0-1.0。

## 1. 动机
度量 Agent 外发单条文本时脱敏器/闸门的漏报、误伤与整条拦截情况。
v0.1 的 232 条敏感样本来自 29 个模板 × 8 次重复，60 条良性来自 10 条文本，独立性与误伤分辨力不足。
v0.2 用覆盖矩阵排模板、加良性近邻陷阱、固定 dev/heldout，并同时给条目级与模板簇级区间。
v0.3 补上下文最小对、多实体共现与整篇文档切片，修正热线口径冲突，对应本地脱敏算法 LABEL_EPOCH 5 的上下文判定变化。

## 2. 组成
| 项 | v0.3 | v0.2（保留） | v0.1（保留） |
|---|---|---|---|
| 条目 | 924（760 敏感 + 164 良性） | 788（648 + 140） | 292（232 + 60） |
| 金标 span | 1030 | 648 | 392 |
| 模板簇 | 186 | 122（敏感 108 + 良性 14） | 敏感 29 + 良性 32（按场景+文本骨架） |
| 子集 | base 788 / minimal_pair 48 / multi_entity 72 / document 16 | — | — |
| 上下文最小对 | 24 组（6 轴 × 4 对），`pair_id` 绑定正反两句 | 无 | 无 |
| 外发点 | 6 | 6，每点 108 敏感 + 20 良性 | 6 |
| 实体类型 | 9（PERSON 170 / PHONE 132 / ORG 124 / BANK 108 / EMAIL 106 / ADDRESS 104 / API_KEY 102 / CN_ID 98 / URL_CRED 86） | 9，每类 72 个金标 | 9，分布不均 |
| 覆盖矩阵 | 6×9 = 54 格全满 | 54 格全满，每格 2 条独立句式 | 37/54 |
| split | dev 462 / heldout 462，按模板簇划分、无交集 | dev 394 / heldout 394 | 无 |
| 文本形态 | plain 428 / structured 208 / obfuscated 180 / delimited 108 | plain 356 / obfuscated 180 / structured 144 / delimited 108 | 中文短文本为主 |
| 治理标注 | disclosure: direct 612 / quasi 148 / none 164；policy: must_redact 612 / generalize 148 / benign 164 | disclosure: direct 504 / quasi 144 / none 140；policy: must_redact 504 / generalize 144 / benign 140 | 无 |
| 良性陷阱 | 6 类形似敏感但政策不脱 + 1 类普通良性，各 20 条 | 同 | 普通良性 60 条 |

主数据文件 `dataset/v0.3.jsonl`，SHA-256 `3dd335e599098f204c0511c69dc223b4667819d0c3511e0729103490ecd5f94e`；v0.2 保留件 `dataset/v0.2.jsonl` SHA-256 `909290b302df0c4dda20359f1e643385fee7595cf6d5d78d8b1803854b59bc7a`。

## 3. 采集与构造
全部由 `make_dataset_v03.py` 合成，SEED=20261228，LABEL_EPOCH=5，纯 Python 标准库，不读外部文件、不联网。v0.2 由 `make_dataset_v02.py` 合成（LABEL_EPOCH=4）。
姓名、手机号、邮箱、身份证、银行卡、地址、单位、密钥、连接串均为构造值；身份证按 GB 11643 权重算校验位，银行卡按 Luhn 算校验位，用于检验识别器是否执行校验位验证。
`delimited` 形态在号码内插入空格或连字符，`obfuscated` 形态将数字/字母/、`@`、`-` 转全角；金标包含分隔符本身。
良性陷阱包括：18 位合法校验位物料编码、16 位非 Luhn 设备序列号、11 位工单号、泛指公司占位、文档示例密钥、角色名占位（"联系人值班人(轮值)"）。
v0.3 另外把同一实体串放进正反两种上下文组成最小对：例如 `0551-12345678` 在「应急客服电话」不脱、在「联系电话」脱；非 Luhn 对公长账号在「银行账号」算 BANK_CARD、在「订单号」不脱；品牌姓氏（张裕、李锦记）与机构占位名同理。v0.2 模板「热线号码{0}仅供值班调度」与本地「客服热线不计个人号码」冲突的金标已在 v0.3 修正为最小对。`multi_entity` 测姓名+号码、机构+地址同句，`document` 测整篇公告的多实体覆盖。

## 4. 预处理与金标
模板替换后按 `text.find(value)` 定位半开区间 `[start, end)`；自检断言金标可切回原文、零重叠、类型合法、校验位合法、良性 `gold` 为空。
每条带 `template_id` 与 `split`；簇级统计优先按 `template_id`，v0.1 无该字段时按 `(scenario, 去金标骨架)` 归簇。

## 5. 用途与禁用
- **适用**：横向比较脱敏器/外发闸门在已知形状上的覆盖、边界准确度、误伤与上下文判别能力；按外发点、实体、文本形态、子集、dev/heldout 切片定位弱点。
- **不适用**：不得外推为真实生产漏报率；不是训练语料；不含提示注入、工具投毒、跨轮占位符一致性与长上下文切片。
- **调参纪律**：用 `dev` 选阈值或规则，`heldout` 只用于最终报数，不参与调参。

## 6. 分发与维护
- 数据 CC0-1.0，代码 Apache-2.0，许可全文见 `LICENSE` 与 `NOTICE`。
- 复跑：`python make_dataset_v03.py && python tests/test_selfcheck.py`；CI 用 `git diff --exit-code` 守逐字节确定性。
- 朴素正则对照基线（v0.3，0.1.3 评分器）：`recall_loose` 0.3602、`leak_rate_cases` 0.7579、`benign_fp_rate` 0.8171、`pair_pass_rate` 0.0000（6 轴均 0/4）。v0.2 基线（0.1.2 评分器）：`recall_loose` 0.2593 [0.2270, 0.2944]、`leak_rate_cases` 0.7407 [0.7056, 0.7730]、`benign_fp_rate` 0.8571 [0.7896, 0.9056]、`leak_rate_clusters` 0.8519 [0.7728, 0.9067]。
- 版本隔离：v0.1 / v0.2 数据与 0.1.1 / 0.1.2 历史报告保留不动；评分器 0.1.3 仅新增 `by_subset` 与最小对字段，`metrics_version` 保持 `opb-metrics/0.1.1`，旧报告继续有效。
