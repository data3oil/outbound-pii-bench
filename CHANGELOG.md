# 变更记录

## 0.1.0 (2026-12-25)

- 首个版本：292 条合成样本（232 敏感 / 60 良性）、392 个金标 span、6 个外发点（user_prompt / system_prompt / tool_args / tool_result / memory_note / file_snippet）、9 类实体。
- 生成器 make_dataset.py（确定性）、评分器 score.py（带 Wilson 95% 区间）、自检 tests/test_selfcheck.py。
- 参考跑分（本地脱敏引擎 1.3.4，非官方口径）：recall@loose 0.630、leak 127/232、benign_fp 3/60；API_KEY/URL_CREDENTIAL/PERSON 覆盖最弱。
