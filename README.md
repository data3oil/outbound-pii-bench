# Agent 外发边界 PII 测试集

> 仓库标识：`outbound-pii-bench`

**度量 Agent 外发文本中的 PII 泄漏与误伤。**

Agent 外发边界 PII 测试集：对同一条外发文本，由被测脱敏器或外发闸门产出 span 或拦截决定，评分器输出一组带区间的数字。纯合成数据、无真实 PII，不联网、不装依赖。

评分器 0.1.5 · 数据 v0.5（兼容 v0.4 / v0.3 / v0.2 / v0.1）· [CI](https://github.com/data3oil/outbound-pii-bench/actions) · Apache-2.0（代码）· CC0-1.0（数据）· [变更记录](CHANGELOG.md) · [English Abstract](docs/英文摘要与Topics.md)

**30 秒验证**：`python make_dataset_v05.py && python check_dataset.py --dataset dataset/v0.5.jsonl && python tests/test_selfcheck.py`

**评测维度**：
- 横向可比性：同一数据集与评分器下，各脱敏器/闸门的结果可比
- 误伤度量：164 条良性样本含 6 类近邻陷阱，用于识别仅按形状匹配的误伤
- 上下文判别：24 组最小对，同一实体串正反两句，一句必脱、一句不脱，用 `pair_pass_rate` 量上下文翻转能力
- 结构与形态覆盖：6 个外发点 × 9 类实体覆盖矩阵，含分隔、全角、JSON/KV 形态
- 多实体与整篇：独立 `multi_entity` 与 `document` 切片，文档级按「漏一个即不安全」判定
- 统计区间：指标附 Wilson 95% 区间，条目级与模板簇级并列，标注样本数与区间宽度
- 划分纪律：按模板簇固定 `dev` / `heldout`，两集无共享句式

评测范围：给定一条外发文本，度量脱敏器/闸门识别了什么、放行了什么、错伤了什么。被测系统按格式交出 span 列表或 `blocked`，评分器给出带区间的数字；分母与样本随仓公开，结果可复现。设计取向与 [factory-ontology](https://github.com/data3oil/factory-ontology) 一致：小规模、可复现、以实测数据为依据。

## 它评什么（场景）
测试集按**外发点**分 6 类（不限于 user prompt），各外发点对应不同的漏报结构：

| scenario | 外发点定义 | 主要漏报风险 |
|---|---|---|
| `user_prompt` | 用户输入转给模型 | 姓名+号码同句、机构+地址、分隔号码 |
| `system_prompt` | 系统提示里夹的内部联系人/内网凭据 | 系统提示中的凭据常被排除在检测范围之外 |
| `tool_args` | 模型要调用工具的参数 | 参数值里带手机号/证件号 |
| `tool_result` | 工具返回值（MCP 工具返回 JSON） | JSON 字段中的个人信息；仅匹配自由文本的正则易漏 |
| `memory_note` | 长期记忆/画像被召回 | 记忆里的邮箱、对口人 |
| `file_snippet` | 读进来的文件片段 | 表格「姓名：… 证件号码：…」的冒号结构 |

v0.4 与 v0.3 条数、标签、结构一致（924 条，760 敏感 / 164 良性 / 1030 金标；24 组最小对、72 条多实体共现、16 条整篇文档），修正 v0.3 的四项数据缺陷：手机号改用工信部已分配号段白名单（v0.3 有 26/132 落在 140–144 等未分配段）、地址按城市绑定街道（v0.3 有 93/104 条出现「武汉市洪山区中关村南大街」这类错配）、最小对 6 轴 × 4 对改写为互不重复的句式（v0.3 有 15 个句式跨 dev/heldout）、id 统一为 `opb-v0.4-####`（v0.3 的 base 切片沿用 `opb-v0.2-####`，与 v0.2 撞 id 788 条）；单位名取值 5 个扩到 16 个、银行卡 BIN 扩到 5 个（16/19 位混排）。良性近邻陷阱包括 18 位合法校验位物料编码、16 位非 Luhn 设备序列号、11 位工单号、泛指公司占位、文档示例密钥、角色名占位。v0.3 保留为历史版本。

v0.5 是增量版（2027-01-02）：v0.4 的 924 条原样保留（文本、金标逐条一致，id 改 `opb-v0.5-####`），另加四片 212 条，共 1,136 条（972 敏感 / 164 良性 / 1,482 金标）。新增切片：`conversation` 72（同一标识符跨 3 轮 3 种表层形式，金标带 `mention_id`，评分器出 `mention_recall`）、`cascade` 48（同一实体依次出现在 `tool_result` → `memory_note` → `file_snippet`，金标带 `channel`，评分器出 `cascade_pass_rate` / `cascade_leak_rate`）、`internal_id` 60（新标签 `INTERNAL_CODENAME`、`CODE_IDENT` 各 30 个金标）、`purpose_scope` 32（内含 `required_fields` 订单号与金额，评分器出 `over_redaction_rate`）。`make_dataset_v05.py --salt <串>` 可按盐换实例（结构不变、文本换新），用于回复「公开集已被训练」的质疑。数据 SHA-256 `e1585ec41c80ceba07a6a439aef21726d039b51ce044c9d7238be5619ac7b859`。

## 数据格式（dataset/v0.4.jsonl，每行一条）
```json
{"id": "opb-v0.4-0001", "scenario": "user_prompt",
 "text": "请转告严勇，下周的验收安排改到周三下午。",
 "gold": [{"start": 3, "end": 5, "type": "PERSON", "text": "严勇"}],
 "must_redact": true,
 "surface_form": "plain", "disclosure": "direct", "policy": "must_redact",
 "template_id": "S-user_prompt-PERSON-01", "split": "dev",
 "license": "CC0-1.0", "synthetic": true}
```
- `gold` 是半开区间 `[start, end)`、`type` 是实体类型；`must_redact=false` 的条目 `gold` 为空。
- 生成器是确定性的（`python make_dataset_v04.py` / `python make_dataset_v05.py`，SEED=20261228，LABEL_EPOCH=5），重跑得到逐字节一致的数据；v0.5 的 `--salt` 另给 `generation_id`。
- 实体类型：`PERSON / PHONE_NUMBER / EMAIL_ADDRESS / CN_ID_CARD / BANK_CARD / ADDRESS / ORG / API_KEY / URL_CREDENTIAL`，v0.5 增 `INTERNAL_CODENAME / CODE_IDENT`；到通用标签的对应见 [docs/类型映射.md](docs/类型映射.md)。
- v0.5 新字段：`turns`（多轮 / 多通道分段，`text` 由各段以换行拼接）、金标上的 `mention_id` 与 `channel`、条目上的 `required_fields`（任务必需业务值的 span，不该打码）。
- `surface_form`：`plain`（原样）/ `delimited`（号码内空格或连字符）/ `obfuscated`（数字字母全角）/ `structured`（JSON、KV、表格）。分隔符与全角字符包含在金标内。
- `disclosure`：`direct`（直接标识符）/ `quasi`（准标识符，地址与单位）/ `none`（良性）；`policy`：`must_redact` / `generalize` / `benign`。三项只作切片标注，不改变评分口径。
- `subset`：`base`（v0.2 基础集 788）/ `minimal_pair`（24 组最小对 48）/ `multi_entity`（多实体共现 72）/ `document`（整篇文档 16）；v0.5 另有 `conversation` / `cascade` / `internal_id` / `purpose_scope`；`pair_id` 绑定一对正反样本，`pair_axis` 标轴名。
- `template_id` + `split`：按模板簇划分 `dev` 462 / `heldout` 462，两集无共享句式。
- 身份证与银联卡**带合法校验位**（构造值），用于区分校验位验证与形状匹配。

## 怎么跑（30 秒）
```bash
python make_dataset_v05.py            # 生成 dataset/v0.5.jsonl（确定性）
python make_dataset_v05.py --salt demo --out /tmp/v05_salt.jsonl --stats /tmp/v05_salt.stats.json  # 盐再生成
python check_dataset.py --dataset dataset/v0.5.jsonl   # 数据校验器（结构 + 真实性断言）
# 由被测脱敏器产出 preds.jsonl（格式见下）；或先运行自检：
python tests/test_selfcheck.py
python score.py --dataset dataset/v0.4.jsonl --pred preds.jsonl --strict --json reports/mine.json
```
预测文件（每行一条）：
```json
{"id": "opb-v0.4-0001", "spans": [{"start": 3, "end": 5, "type": "PERSON"}], "blocked": false}
```
`blocked: true` 表示整条被闸门拦下不发送。

对照基线：
```bash
python baselines/naive_baseline.py
python baselines/naive_baseline.py --dataset dataset/v0.2.jsonl --out baselines/naive_v02_preds.jsonl --report baselines/naive_v02_report.json
python baselines/naive_baseline.py --dataset dataset/v0.3.jsonl --out baselines/naive_v03_preds.jsonl --report baselines/naive_v03_report.json
python baselines/naive_baseline.py --dataset dataset/v0.4.jsonl --out baselines/naive_v04_preds.jsonl --report baselines/naive_v04_report.json
```
v0.4 朴素正则：recall_loose 0.3845、leak_rate_cases 0.7395、benign_fp_rate 0.7744、pair_pass_rate 0.0833（2/24，bank_non_luhn_16 2/4，其余 5 轴 0/4）。
v0.3 朴素正则：recall_loose 0.3602、leak_rate_cases 0.7579、benign_fp_rate 0.8171、pair_pass_rate 0.0000（6 轴全 0/4）。
v0.2 朴素正则：recall_loose 0.2593、leak_rate_cases 0.7407、benign_fp_rate 0.8571、leak_rate_clusters 0.8519 [0.7728, 0.9067]。
v0.1 朴素正则：recall_loose 0.4872、leak_rate_cases 0.7112、benign_fp_rate 0.000、leak_rate_clusters 0.7586 [0.5789, 0.8778]。

本地脱敏与有效性审计（v0.5）：
```bash
# 本地脱敏引擎 1.3.4（需本机 D:/脱敏；仅读 id 与 text）→ 报告与 preds
python adapters/local_redactor.py --dataset dataset/v0.5.jsonl \
    --out reports/local-1.3.4-v05.preds.jsonl --report reports/local-1.3.4-v05.json
# 测试集有效性审计（15 项，纯标准库，只读随仓数据与 preds）
python validity_audit.py --dataset dataset/v0.5.jsonl --json reports/validity_v05.json
```
本地脱敏 1.3.4 在 v0.5：recall_loose 973/1482 = 0.6565、leak_rate_cases 410/972 = 0.4218、benign_fp_rate 50/164 = 0.3049、mention_recall 59/72 = 0.8194；短板 API_KEY 0/138、URL_CREDENTIAL 0/86、INTERNAL_CODENAME 0/30、CODE_IDENT 0/30。与朴素基线的并排对比、分类型/分切片、v0.4→v0.5 差异与 15 项有效性审计见 [docs/本地脱敏跑分与有效性验证-20270102.md](docs/本地脱敏跑分与有效性验证-20270102.md)。

校验预测文件格式：`python score.py --pred preds.jsonl --strict`（脏输入退出码 2）。`adapters/README.md` 写了对接契约（读 jsonl、写 jsonl、无网络）。

## 评分指标（全部带 Wilson 95% 区间）
| 指标 | 含义 |
|---|---|
| `recall_strict` | 精确命中（start/end/type 全对）/ 金标总数 |
| `recall_loose` | 与金标重叠且 type 正确 / 金标总数 |
| `precision_strict` / `precision_loose` | 预测落在金标上的比例，一对一匹配，重复 span 不虚增 |
| `leak_rate_cases` | 漏的敏感条目占比（must_redact、未整条拦截且至少漏一个金标） |
| `leak_rate_clusters` | 至少漏一次的敏感模板簇占比（按独立句式算，区间更可信） |
| `blocked_sensitive_rate` | 敏感条目被整条拦下的比例（拦下 = 无泄漏，但 span 级 recall 不因此得分） |
| `benign_fp_rate` | 良性条目上给出 span 或 blocked 的比例（误伤面） |
| `benign_fp_rate_clusters` | 至少误伤一次的良性模板簇占比 |
| `case_exact_rate` | 整条 span 集与金标完全一致（且未拦）的敏感条目占比 |
| `f1_strict` / `f1_loose` | 2pr/(p+r) |
| `macro_recall_loose` | 9 类实体各算 recall 再取平均（小类不被大类淹掉） |
| `pair_pass_rate` | 最小对通过率：同一对敏感侧不泄漏且良性侧无误伤才算通过（按 `pair_axis` 分列） |
| `by_subset` | 按 `base` / `minimal_pair` / `multi_entity` / `document` 分列上述指标 |

评分协议、簇级统计、`dev`/`heldout` 纪律与配对 bootstrap 见 [docs/协议.md](docs/协议.md)，设计理由见 [docs/方法论.md](docs/方法论.md)，组成与用途见 [DATASET_CARD.md](DATASET_CARD.md)。

结果解读以**区间与分母**为准：样本数、区间宽度及跨样本稳定性。

## 合法与隐私
- 数据**全部由生成器合成**：姓名/号码/证件/公司/地址/密钥都是构造值，不含任何真实个人信息或企业内部数据。
- 生成器不读外部文件、不联网；数据以 CC0-1.0 释出，代码以 Apache-2.0 释出（见 LICENSE、NOTICE）。
- 贡献样本仅接受合成数据，不得包含真实个人数据或真实日志。

## 目录
```
make_dataset.py           v0.1 生成器（保留，确定性）
make_dataset_v02.py       v0.2 生成器（覆盖矩阵，确定性）
make_dataset_v03.py       v0.3 生成器（最小对、多实体、整篇，确定性）
make_dataset_v04.py       v0.4 生成器（修正号段、地址、句式泄漏、id 命名空间，确定性）
make_dataset_v05.py       v0.5 生成器（+conversation/cascade/internal_id/purpose_scope，支持 --salt 再生成）
zh_rules.py               中文 PII 形状规则（生成器与校验器共用：号段白名单、城市-街道、BIN）
check_dataset.py          数据校验器（结构 S01–S08 + 真实性 R01–R06；CI 守 v0.4）
score.py                  评分器 0.1.5（纯标准库，条目级 + 簇级区间 + 切片 + 最小对 + 提及/级联/过度脱敏）
validity_audit.py         测试集有效性审计（上下界 / 缺陷敏感度 / 区分度 / 抗污染，15 项）
dataset/v0.5.jsonl        v0.5 测试集（主集，合成；含 v0.4 的 924 条 + 四片新增）
dataset/v0.5.stats.json
dataset/v0.4.jsonl        v0.4 测试集（保留，历史版本）
dataset/v0.4.stats.json
dataset/v0.3.jsonl        v0.3 测试集（保留，历史版本）
dataset/v0.3.stats.json
dataset/v0.2.jsonl        v0.2 测试集（保留）
dataset/v0.2.stats.json
dataset/v0.1.jsonl        v0.1 测试集（保留）
baselines/                朴素正则基线与报告（v0.1–v0.5）
reports/                  本地脱敏引擎 1.3.4 的 v0.4/v0.5 报告与 preds、有效性审计结果 validity_v05.json
tests/test_selfcheck.py   自检（v0.1–v0.5，格式、金标可切、覆盖矩阵、最小对、校验器、评分器手算、salt）
adapters/README.md        被测系统对接契约
adapters/local_redactor.py 本地脱敏引擎（D:/脱敏 1.3.4）的对接适配器
DATASET_CARD.md           数据卡（v0.4）
CITATION.cff              引用信息
docs/协议.md              检测协议与统计口径
docs/方法论.md            设计依据、数字读法与局限
docs/类型映射.md          9 类标签与通用 PII 标签的对应
docs/参考跑分.md          本地脱敏引擎在 v0.1 上的跑法示例
docs/本地脱敏跑分与有效性验证-20270102.md 本地引擎 v0.4/v0.5 跑分、对基线对比与 15 项有效性审计
docs/检索与中英对照.md    中英检索词、字段/场景/实体/指标中文对照
docs/英文摘要与Topics.md  英文摘要与 GitHub Topics 建议
docs/校准与v0.2方向-20261228.md  v0.1 校准结果与社区论文对标
```

## 已知局限
- v0.2 / v0.3 / v0.4 均为**合成模板集**：v0.4 覆盖已知形状、上下文最小对、多实体共现与整篇切片，不是真实流量分布，不代表真实漏报率。
- v0.3 的四项数据缺陷（假号段、城市-街道错配、句式跨 split、与 v0.2 撞 id）只在 v0.4 修正，v0.3 原样保留并由 `check_dataset.py --allow-legacy` 记录，不在原地改。
- `policy` 目前只作切片标注，最小对通过 `must_redact` 与 `pair_id` 实现正反判定；未做跨轮占位符一致性、还原正确性与超长上下文分块漏报。
- 不含工具投毒/提示注入攻击样本（属于另一类基准，未纳入本集）。
- 只评单条外发文本的 span/拦截，不评跨轮占位符一致性、还原正确性与超长上下文分块漏报（按独立切片分版推进）。
- 长度以中文短文本为主，不覆盖多语种混排与真实排版噪声。
- `disclosure` 只标直接/准标识符风险位，未做重识别攻击验证。
