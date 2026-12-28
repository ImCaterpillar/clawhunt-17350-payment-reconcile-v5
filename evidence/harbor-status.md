# Harbor 运行状态（已更新：正式 Harbor 回执已落盘）

早期草稿曾记录“Windows Docker/WSL daemon 不可用、未写入 Harbor 回执”。该状态已被后续正式运行取代，现以实际 Harbor 0.28.0 容器回执为准：

- 任务 checksum：`33a1e6f64edda5375409aee14babdacf4b4903963c0aa3ae59736249b6c5a9dd`
- 判分器 `tests/grade.py` SHA-256：`b36841a771d8f4b52de5f6ef92fa8a69f5e399bdc24f23d2020930773e00e935`
- 运行环境：Linux `aarch64`、Python `3.12.16`、SQLite `3.46.1`、网卡 `['lo']`（no-network 生效）

| Agent | reward | 结果摘要 | 墙钟耗时 | 回执目录 |
| --- | --- | --- | --- | --- |
| oracle（参考解） | `1.0` | 45/45 用例通过（`passed: true`），退出码 0 | 349.26s（setup 33.72s，agent 3.65s，verifier 293.58s） | `evidence/harbor-receipts/oracle/` |
| nop（空提交） | `0.0` | 首用例 `provided` 失败：`output mismatch: after`，退出码 0（verifier 正常判 0 分） | 86.19s（setup 25.78s，verifier 30.32s） | `evidence/harbor-receipts/nop/` |

汇总元数据见 `evidence/harbor-receipt.json`。`trial-trial.log` / `job-result.json` / `reward.txt` / `test-stdout.txt` 均为运行器原始输出副本。

## 模型试做摘要

GPT-6.3 Astra 试做（非 Harbor oracle/nop，而是真实 LLM 候选解）正式 grader 原始回执为 `reward=0.0`，失败位置为 `missing_entity` 用例的 `after` 输出不匹配，干净重放分数仍为 `0.0`。该结果保留在 `model-v5-grader-result.json` 与 `model-v5-clean-grader.txt`，未写成通过。
