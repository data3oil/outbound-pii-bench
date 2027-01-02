# 变更记录

## 评估产物（2027-01-02）· 本地脱敏跑分与测试集有效性验证（不改评分器 / 数据）

- **本地脱敏引擎 1.3.4 在 v0.5 上的跑分**：新增 `adapters/local_redactor.py`（只读 `id`/`text`，调 `MultiMasker(use_ner=True)`，类型映射 `CN_ADDRESS/LOCATION→ADDRESS`、`ORGANIZATION→ORG`），产出 `reports/local-1.3.4-v05.{json,preds.jsonl}`（另附 v0.4 一份做同引擎对照）。v0.5 上 `recall_loose` 0.6565（973/1482）、`leak_rate_cases` 0.4218（410/972）、`benign_fp_rate` 0.3049（50/164）、`mention_recall` 0.8194、`cascade_pass_rate` 0.8125、`over_redaction_rate` 0.0；短板：`API_KEY` 0/138、`URL_CREDENTIAL` 0/86、`INTERNAL_CODENAME` 0/30、`CODE_IDENT` 0/30、`PERSON` 104/214。
- **对基线对比**：同数据集同评分器下朴素正则为 `recall_loose` 0.4393、`leak_rate_cases` 0.7366、`benign_fp_rate` 0.7744、`mention_recall` 0.0；本地脱敏 leak 低 31pp、recall 高 22pp、良性误伤低 47pp。完整并排表、分类型、分切片、v0.4→v0.5 差异见 `docs/本地脱敏跑分与有效性验证-20270102.md`。
- **测试集有效性审计**：新增 `validity_audit.py`（纯标准库，只读数据与随仓 preds），15 项检查在 v0.5 全过（`reports/validity_v05.json`）：上下界 3 项（完美满分、空预测 leak=1、全拦截 benign_fp=1 且 recall=0）；缺陷敏感度 8 项（漏一类降幅恰等于 138/1482、边界右移 strict 掉而 loose 保持、类型错标不算命中、跨轮只抓首处 mention=0、级联只拦首通道 leak=1、过度脱敏=1 且召回泄漏不动、良性乱打码 benign_fp=1、只在 dev 做对被 `dev_minus_heldout` 抓出 diff=−1）；区分度 1 项（空 < 朴素 < 本地 < 完美，leak 与 recall 相邻档 Wilson 区间不重叠）；抗污染/同分布 3 项（dev/heldout 模板交集 0；盐再生成后朴素指标漂移 ≤0.0122；dev−heldout 差最大 0.0403）。
- CI 增加 `validity_audit.py` 运行并核对 `reports/validity_v05.json` 与仓库一致。

## 0.1.5 (2027-01-02) · 数据 v0.5

评分器升至 0.1.5（新增附加指标，旧指标口径不变，v0.1–v0.4 报告数字不变、补齐 `dev_minus_heldout` 与版本号）。v0.5 是**增量版**：保留 v0.4 的 924 条（文本与金标逐条一致，id 改 `opb-v0.5-####`），另加四片共 212 条，总 1,136 条 / 972 敏感 / 164 良性 / 1,482 金标 / 8 个切片。

- **`conversation`（72 条，12 模板 × 6）**：同一标识符跨 3 轮、以 3 种表层形式（原样 / 分隔 / 全角）反复出现，金标带 `mention_id`；评分器新增 `mention_recall`（整组提及全被兑现才算覆盖）。对应 PII-TRACE 的跨轮标识符簇。
- **`cascade`（48 条，8 模板 × 6）**：同一实体依次出现在 `tool_result` → `memory_note` → `file_snippet` 三个外发点，金标带 `channel`；新增 `cascade_pass_rate`（三段全兑现）与 `cascade_leak_rate`（至少一段已兑现、另一段仍泄漏）。对应 AgentLeak 的通道级联。
- **`internal_id`（60 条，12 模板 × 5）**：新增两类标签 `INTERNAL_CODENAME`（内部项目代号，两字+计划/工程/系统/平台）与 `CODE_IDENT`（库表 / 服务 / 任务标识，`前缀_词_词`）。对应 LLM-Redactor 的 wl2/wl4 负载。`zh_rules.TYPES` 扩到 11 类，`docs/类型映射.md` 补两行。
- **`purpose_scope`（32 条，8 模板 × 4）**：敏感条目内含 `required_fields`（订单号、金额，任务必需、不该打码）；新增 `over_redaction_rate`。
- **`--salt` 再生成**：`make_dataset_v05.py --salt <串>` 用 sha256 派生随机流，模板归属与切片结构不变，实体取值与文本换新（1,136 条中 1,043 条文本改变；不变的为无占位符良性句、固定品牌姓氏最小对与代号池撞值）。stats 记 `generation_id`（8 位）。
- **`dev_minus_heldout`**：报告并列 dev / heldout 两侧 `leak_rate_cases` 与 `recall_loose` 及差值，用于看公开调参是否只对 dev 有效。
- 校验器新增 S09（turns 与 text 一致、金标落在单轮并带 mention_id / channel）、S10（required_fields 可切回原文、不重叠）、R07（内部代号与代码标识形状）、R08（同组提及 ≥2 处、同类型、跨轮）；自检加 `check_v05`（完美预测新指标满分、定向构造预测、旧数据集不输出新字段、确定性、盐再生成、注入缺陷必须被抓）。
- 新增 `dataset/v0.5.jsonl`（SHA-256 见 README）、`dataset/v0.5.stats.json`、`baselines/naive_v05_preds.jsonl` / `naive_v05_report.json`（朴素正则 `recall_loose` 0.4393、`leak_rate_cases` 0.7366、`mention_recall` 0.0000、`over_redaction_rate` 0.0000）。v0.1–v0.4 数据与基线分数不动（仅报告补 `dev_minus_heldout` 与版本号）。CI 同步生成并校验 v0.5。


## 0.1.4 (2026-12-31) · 数据 v0.4

评分器版本 0.1.3、指标口径 `opb-metrics/0.1.1` 不变；v0.1 / v0.2 / v0.3 数据与基线数字不动。按「全网/全社区对标 + 自查不合主流的形状错」核出 v0.3 四项 P0 数据缺陷，v0.4 全部修正（条数、标签、结构不变，924 条 / 1030 金标 / 186 簇 / 24 对）：

- **手机号假号段（v0.3 26/132，19.7%）**：`phone()` 用 `1[3-9]` 加任意第三位，生成了 140/141/142/143/144/154/160/161/164/168/169/194 等未分配段。v0.4 改取工信部已分配 55 个 3 位前缀白名单（`zh_rules.PHONE_PREFIXES`，来源：维基百科《中国大陆移动终端通信号码》号段分配表）；良性陷阱 `false_phone_11` 同步。
- **地址城市-街道错配（v0.3 93/104）**：街道表按城市写死却随机拼城市，出现「武汉市洪山区中关村南大街」。v0.4 城市-区-街道绑定（7 城市各 2 条街道，`zh_rules.CITY_STREETS`）。
- **dev/heldout 句式泄漏（v0.3 15 句跨集）**：最小对 6 轴复用同一句（4 对只用 2 条模板），且与 base 撞句（如「本次比价邀请…」「联调用的密钥是…」）。v0.4 每轴 4 正 4 负各占一句新句式（48 句互不重复、不与 base 撞），去金标骨架在 dev / heldout 零交集。
- **id 命名空间冲突（v0.3 788 条与 v0.2 撞 id，其中 6 条文本不同）**：v0.3 的 base 切片沿用 `opb-v0.2-####`。v0.4 统一 `opb-v0.4-####`，与 v0.1–v0.3 零交集。
- 顺带：单位名取值 5 → 16（v0.3 124 个 ORG 金标仅 5 个不同串）；银行卡 BIN 6222 单一 → 5 个真实 BIN、16/19 位混排、全部 Luhn 合法；最小对 4 个值改为王守义 / 李锦记 / 张小泉 / 徐福记。
- 新增 `zh_rules.py`（生成器与校验器共用规则：号段白名单、城市-街道、卡 BIN、身份证/Luhn 校验）；新增 `check_dataset.py` 校验器：结构级 S01–S08（字段枚举、id 唯一与命名空间及跨版本撞 id、金标自洽、模板/句式不跨 split、最小对配对、54 格覆盖、stats 一致、标签映射覆盖）+ 真实性级 R01–R06（身份证校验位与日期、银行卡 Luhn、手机号号段、地址匹配、邮箱保留域、单位名取值数）。`--allow-legacy` 对 v0.2 / v0.3 只报不判失败。
- 新增 `make_dataset_v04.py` 与 `dataset/v0.4.jsonl`（SHA-256 `f4a15d642b14d988086a5c75b4cdf34fc860b3d14fdf7781dd969452a88e8a4e`）、`dataset/v0.4.stats.json`、`baselines/naive_v04_preds.jsonl` / `naive_v04_report.json`（朴素正则 `recall_loose` 0.3845、`leak_rate_cases` 0.7395、`benign_fp_rate` 0.7744、`pair_pass_rate` 0.0833）。
- 自检纳入 v0.4（校验器全项、跨版本不撞 id、句式不跨 split、最小对、确定性），并加一条反向守卫：v0.3 的已知缺陷必须仍被校验器抓出（防校验器被改松）。CI 增加生成 v0.4、跑 `check_dataset.py`（v0.4 严格 / v0.3 legacy）、完美预测与基线 v0.4。

## 0.1.3 (2026-12-30) · 数据 v0.3

指标口径 `opb-metrics/0.1.1` 不变，0.1.1 / 0.1.2 的历史报告继续有效；v0.1 / v0.2 数据与基线数字不动。针对本地脱敏算法 12-29 的标签边界改动（LABEL_EPOCH 4→5）补三项 P0：

- **最小对上下文判例**：新增 `pair_id` 字段与 24 组最小对（6 轴 × 4 对，共 48 条），同一实体串造正反两句，一句必脱、一句不脱，覆盖热线号码、非 Luhn 对公长账号（16 位 / 25 位）、品牌姓氏、机构占位名、示例 API Key。评分器新增 `pair_pass_rate` / `pair_leak_rate` / `pair_fp_rate` 与 `pair_pass_rate_by_axis`：同一对必须敏感侧不泄漏且良性侧无误伤才算通过。
- **修热线口径冲突**：v0.2 模板「热线号码{0}仅供值班调度」把热线标成敏感金标，与本地算法「客服热线不计个人号码」相反；v0.3 改为最小对，由上下文决定脱不脱，不再单独当敏感样本。
- **补多实体共现与整篇切片**：新增 `subset` 字段并独立出 `multi_entity`（72 条，姓名+号码、机构+地址同句）与 `document`（16 条整篇公告，文档级按「漏一个即不安全」判定），`base` 保留 v0.2 的 788 条，不动基础集 30 秒可跑的口径。
- 新增 `make_dataset_v03.py` 与 `dataset/v0.3.jsonl`：924 条（760 敏感 / 164 良性 / 1030 金标），186 个模板簇，6×9 覆盖矩阵 54 格全满，`dev` 462 / `heldout` 462 按簇划分无交集，确定性可复现（SHA-256 `3dd335e599098f204c0511c69dc223b4667819d0c3511e0729103490ecd5f94e`）。
- 评分器升至 0.1.3：新增 `by_subset` 切片与最小对指标；数据集无 `pair_id` 时不输出，保持 v0.1 / v0.2 报告结构不变。
- 新增 `baselines/naive_v03_preds.jsonl` 与 `baselines/naive_v03_report.json`：朴素正则 `recall_loose` 0.3602、`leak_rate_cases` 0.7579、`benign_fp_rate` 0.8171、`pair_pass_rate` 0.0000（6 轴全 0/4），说明仅按形状匹配无法处理上下文翻转。
- 自检与 CI 同步纳入 v0.3（确定性重跑、最小对配对、切片统计）。

## 0.1.2 (2026-12-28) · 数据 v0.2

指标口径 `opb-metrics/0.1.1` 不变，0.1.1 的历史报告继续有效（只是不含新增字段）：
- 新增 `make_dataset_v02.py` 与 `dataset/v0.2.jsonl`：788 条（648 敏感 / 140 良性 / 648 金标），6×9 覆盖矩阵 54 格全满，每格 2 条独立句式，9 类实体各 72 个金标；122 个模板簇，按簇固定 `dev` 394 / `heldout` 394，两集无共享句式。
- 新增 4 种 `surface_form`（plain / delimited / obfuscated / structured）、`disclosure`、`policy`、`benign_trap`、`template_id`、`split` 字段；6 类良性近邻陷阱让朴素正则产生 120/140 误伤（v0.1 为 0/60）。
- 评分器新增附加字段 `leak_rate_clusters` / `benign_fp_rate_clusters`（条目级与模板簇级 Wilson 区间并列）与 `by_split` / `by_surface_form` / `by_disclosure` / `by_policy` 切片；提供 `score_with_fingerprints()`。
- 修复 `baselines/naive_baseline.py` 绕过 `score.py --json` 导致报告指纹为 null 的问题；v0.1 / v0.2 两份基线报告均带 `dataset_sha256` 与 `pred_sha256`。
- 补充 `LICENSE`（Apache-2.0 全文）、`DATASET_CARD.md`、`CITATION.cff`、`docs/类型映射.md`、`docs/英文摘要与Topics.md`；同步 README、协议、方法论与 CI。
- 自检扩展至 v0.1 + v0.2：覆盖矩阵、校验位、dev/heldout 无交集、簇级区间可复现、良性陷阱误伤均入断言。v0.1 数据与基线数字保持不变。

## 0.1.1 (2026-12-26)

评分器口径修正（历史分数随之变化，v0.1 报告需重跑）：
- `blocked=true` 的敏感条目算「整条拦下」= 无泄漏，不再计入 `leak_rate_cases`；新增 `blocked_sensitive_rate` 单列。span 级 recall 仍不因 blocked 得分。
- precision 改为**一对一二分匹配**（贪心）：一条金标只被一个预测兑现，重复 span 不再虚增 precision。
- 新增输入校验 `validation`（缺 id / 重复 id / 越界或倒序 span / 未知 type / 多余 id），`--strict` 时校验不干净退出码 2。
- 报告写入 `dataset_sha256` `pred_sha256` `scorer_version` `metrics_version`。
- 新增 `f1_strict` `f1_loose` `macro_recall_loose` `case_exact_rate`；新增 `--compare predB --boot N` 配对 bootstrap（差值 CI95 与双侧 p）。
- 新增对照基线 `baselines/naive_baseline.py`（不看校验位的朴素正则，recall_loose 0.487 / leak 0.711 / benign_fp 0.000）。
- 新增 `docs/协议.md`（检测协议：样本、金标、预测契约、指标边界、统计口径、校验规则、版本化、局限）。
- 自检扩展至 8 组断言（blocked 口径、重复 span 不抬 precision、脏输入校验、strict 退出码、bootstrap 自比、区间包住点估计）。

## 0.1.0 (2026-12-25)

- 首个版本：292 条合成样本（232 敏感 / 60 良性）、392 个金标 span、6 个外发点（user_prompt / system_prompt / tool_args / tool_result / memory_note / file_snippet）、9 类实体。
- 生成器 make_dataset.py（确定性）、评分器 score.py（带 Wilson 95% 区间）、自检 tests/test_selfcheck.py。
- 参考跑分（本地脱敏引擎 1.3.4，非官方口径）：recall@loose 0.630、leak 127/232、benign_fp 3/60；API_KEY/URL_CREDENTIAL/PERSON 覆盖最弱。
