# English Abstract & GitHub Topics

## English Abstract (for README / repo description / paper appendix)

**outbound-pii-bench (Agent Outbound Boundary PII Benchmark)** measures whether a redactor or outbound gate leaks personally identifiable information when an LLM agent sends a message. Each case is a single Chinese outbound text drawn from one of six egress points (`user_prompt`, `system_prompt`, `tool_args`, `tool_result`, `memory_note`, `file_snippet`) and labeled with character-level spans across nine entity types.

Version 0.2 contains **788 fully synthetic cases** (648 sensitive, 140 benign, 648 gold spans) built from a 6 x 9 coverage matrix with two independent sentence templates per cell, plus six classes of benign near-miss traps that look sensitive by shape but are not redactable by policy. Templates are split by cluster into fixed `dev` and `heldout` sets (394 / 394) with zero template overlap. Optional `surface_form`, `disclosure`, and `policy` fields enable slice-level scoring.

The pure-stdlib scorer reports strict/loose recall and precision (one-to-one matching), case-level leak rate, false-positive rate on benign cases, and **both item-level and template-cluster-level Wilson 95% intervals**, alongside SHA-256 fingerprints for dataset and predictions. The generator is deterministic and requires no network access. Data is CC0-1.0; code is Apache-2.0.

Not a leaderboard, not training data, and not a prompt-injection benchmark. Scores on this synthetic set do not extrapolate to production leak rates.

## Suggested GitHub Topics

```
pii-detection, pii-redaction, llm-agent, agent-safety, data-leakage-prevention,
privacy-benchmark, outbound-gate, synthetic-dataset, chinese-nlp,
span-annotation, evaluation-benchmark
```

## 中文一句话对照

把「Agent 往外发的时候，PII 漏没漏」量成一个带区间的数；v0.2 共 788 条纯合成样本、54 格覆盖矩阵、6 类良性陷阱、dev/heldout 固定划分。
