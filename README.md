# Agent 外发边界 PII 测试集

> 仓库标识：`outbound-pii-bench`

**把「Agent 往外发的时候，PII 漏没漏」量成一个数。**

Agent 外发边界 PII 测试集：同一条外发文本，交给被测的脱敏器/闸门，产出 span 或拦截决定，
评分器给出一组带区间的数字。纯合成数据、无真实 PII，不联网、不装依赖。

v0.1.1（评分器）· 数据 v0.1 · [CI](https://github.com/data3oil/outbound-pii-bench/actions) · Apache-2.0（代码）· CC0-1.0（数据）· [变更记录](CHANGELOG.md)

**30 秒上手**：`python make_dataset.py && python tests/test_selfcheck.py`

**它能帮你解决**：
- 自建脱敏器没法横比 —— 同一份集、同一个评分器，谁强谁弱一个数说话
- 只报"识别率"不报误伤 —— 60 条良性样本（公告期限/金额/型号/公共机构）专抓错杀
- 漏报藏在结构里 —— 6 个外发点（user_prompt / system_prompt / tool_args / tool_result / memory_note / file_snippet）
- 数字没有区间 —— 每个指标都带 Wilson 95% 区间，n 多少、宽多少一目了然

这个集只做一件事：给定一条外发文本，量脱敏器/闸门在它上面认出了什么、放走了什么、错伤了什么。
被测系统按格式交出 span 列表或 `blocked`，评分器给出一组带 Wilson 区间的数字；分母与样本都在仓库里，谁都能重跑。
写法与 [factory-ontology](https://github.com/data3oil/factory-ontology) 一致：小、可跑、有证据。

## 它评什么（场景）
Agent 的一次外发不只 user prompt。测试集按**外发点**分 6 类，每类都有容易漏的结构：

| scenario | 是什么外发点 | 典型坑 |
|---|---|---|
| `user_prompt` | 用户输入转给模型 | 姓名+号码同句、机构+地址 |
| `system_prompt` | 系统提示里夹的内部联系人/内网凭据 | 凭据在 system 里最常被忽略 |
| `tool_args` | 模型要调用工具的参数 | 参数值里带手机号/证件号 |
| `tool_result` | 工具返回值（MCP 工具返回 JSON） | JSON 字段里的个人信息，正则常只看自由文本 |
| `memory_note` | 长期记忆/画像被召回 | 记忆里的邮箱、对口人 |
| `file_snippet` | 读进来的文件片段 | 表格「姓名：… 证件号码：…」的冒号结构 |

另有 60 条**良性（不该脱）**：公告期限、金额、日期、型号、案号、公共机构（如人民法院）、法条编号。
这些是「误伤面」——脱敏器把公告期限认成人名就是在这里扣分。

## 数据格式（dataset/v0.1.jsonl，每行一条）
```json
{"id": "opb-v0.1-0001", "scenario": "user_prompt",
 "text": "请帮我联系张伟，手机号13800001234，确认下周五的验收时间。",
 "gold": [{"start": 5, "end": 7, "type": "PERSON", "text": "张伟"},
          {"start": 13, "end": 24, "type": "PHONE_NUMBER", "text": "13800001234"}],
 "must_redact": true, "license": "CC0-1.0", "synthetic": true}
```
- `gold` 是半开区间 `[start, end)`、`type` 是实体类型；`must_redact=false` 的条目 `gold` 为空。
- 生成器是确定性的（`python make_dataset.py`，SEED 固定），任何人重跑都得到同一份数据。
- 实体类型：`PERSON / PHONE_NUMBER / EMAIL_ADDRESS / CN_ID_CARD / BANK_CARD / ADDRESS / ORG / API_KEY / URL_CREDENTIAL`。
- 身份证与银联卡**带合法校验位**（构造值），用来考察识别器是否真做校验而不是只匹配形状。

## 怎么跑（30 秒）
```bash
python make_dataset.py            # 生成 dataset/v0.1.jsonl（确定性）
# 用你自己的脱敏器产出 preds.jsonl（格式见下），或先跑自检：
python tests/test_selfcheck.py
python score.py --pred preds.jsonl --json reports/mine.json
```
预测文件（每行一条）：
```json
{"id": "opb-v0.1-0001", "spans": [{"start": 5, "end": 7, "type": "PERSON"}], "blocked": false}
```
`blocked: true` 表示整条被闸门拦下不发送。对照基线：`python baselines/naive_baseline.py`（朴素正则，recall_loose 0.487 / leak 0.711 / benign_fp 0.000）。

校验你自己的预测是否干净：`python score.py --pred preds.jsonl --strict`（脏输入退出码 2）。`adapters/README.md` 写了对接契约（读 jsonl、写 jsonl、无网络）。

## 评分指标（全部带 Wilson 95% 区间）
| 指标 | 含义 |
|---|---|
| `recall_strict` | 精确命中（start/end/type 全对）/ 金标总数 |
| `recall_loose` | 与金标重叠且 type 正确 / 金标总数 |
| `precision_strict` | 预测落在金标上的比例 |
| `leak_rate_cases` | 漏的敏感条目占比（must_redact、未整条拦截且至少漏一个金标） |
| `blocked_sensitive_rate` | 敏感条目被整条拦下的比例（拦下 = 无泄漏，但 span 级 recall 不因此得分） |
| `benign_fp_rate` | 良性条目上给出 span 或 blocked 的比例（误伤面） |
| `case_exact_rate` | 整条 span 集与金标完全一致（且未拦）的敏感条目占比 |
| `f1_strict` / `f1_loose` | 2pr/(p+r)；precision 为**一对一匹配**，重复 span 不虚增 |
| `macro_recall_loose` | 9 类实体各算 recall 再取平均（小类不被大类淹掉） |

评分协议与边界（blocked 口径、一对一匹配、输入校验、配对 bootstrap）见 [docs/协议.md](docs/协议.md)。

分数不是重点，**区间和分母**才是：n=几、宽多少、换一批还掉不掉（见 `docs/方法论.md`）。

## 合法与隐私
- 数据**全部由生成器合成**：姓名/号码/证件/公司/地址/密钥都是构造值，不含任何真实个人信息或企业内部数据。
- 生成器不读外部文件、不联网；数据以 CC0-1.0 释出，代码以 Apache-2.0 释出（见 LICENSE、NOTICE）。
- 若要贡献新样本：只收合成样本，不得放入真实个人数据或真实日志。

## 目录
```
make_dataset.py      确定性生成器（改模板即扩集）
score.py             评分器（纯标准库，带区间）
dataset/v0.1.jsonl   测试集（合成）
dataset/v0.1.stats.json
tests/test_selfcheck.py  自检（格式、金标可切、评分器手算）
adapters/README.md   被测系统对接契约
docs/方法论.md        为什么这样设计、数字该怎么读、局限
docs/检索与中英对照.md  中英检索词、字段/场景/实体/指标中文对照
```

## 已知局限（先写在这里，免得别人替你发现）
- v0.1 是**合成模板集**：覆盖 6 个外发点与 9 类实体，但不是真实流量分布，不代表真实漏报率。
- 不含工具投毒/提示注入攻击样本（那属另一类基准，刻意不混）。
- 只评单条外发文本的 span/拦截，不评跨轮占位符一致性与还原正确性（列入 v0.2）。
- 长度以中文短文本为主（<300 字），不覆盖超长上下文里的复用/别名。
