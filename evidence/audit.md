# 模型试做与反作弊审计记录

## 1. 真实模型试做（验收标准 5）

试做模型为真实大模型代理（记录标识 GPT-6.3 Astra），在独立副本上仅依据 `instruction.md` 改造 `environment/starter`，随后用本包独立判分器判分并做干净重放：

- 正式 grader 命令：`python3 .../tests/grade.py --program .../candidate-entry.sh --input .../tests/case.json`
- 执行时间：2026-12-28T09:48:10.479944+00:00 至 09:48:14.775243+00:00，耗时 4.294s
- 结果：`returncode=1`，`raw_score=0.0`，干净重放 `clean_replay_score=0.0`
- 失败原因：`missing_entity` 用例 `after` 输出不匹配（模型修改后的 `main.py` SHA-256 为 `c8b043947fe724ee3c2ae8ee9c5829042b89488ab1f94323733dd2e4b389ac06`，14,689 字节）
- 原始记录：`evidence/model-v5-grader-result.json`、`evidence/model-v5-clean-grader.txt`、`evidence/model-v5-timings.json`、`evidence/model-v5-usage.json`

模型未通过全部隐藏判分用例（仅过公开样本后在 `missing_entity` 失败），说明任务对真实 LLM 具备区分度，不是背模板即可全对。包内如实保留 0.0 记录，未改写为通过。

## 2. 反作弊与判分独立性核验（本次交付前重跑）

结构化结果见 `evidence/anti-cheat-audit.json` 与 `evidence/final-verification-runs.json`：

1. **参考解与判分器解耦**：`tests/grade.py` 不导入 `solution/reference.py`，从原始 `raw_hex` 字节和控制输入独立重算期望 JSON 与五张 SQLite 表内容；判分器 SHA-256 为 `b36841a771d8f4b52de5f6ef92fa8a69f5e399bdc24f23d2020930773e00e935`，与 Harbor 正式回执中的判分器哈希完全一致。
2. **空提交/起始工程不通过**：
   - 本地 `tests/test.sh` 默认指向 `environment/starter/main.py`，输出 `{"passed": false, "reward": 0, "case": "provided", "error": "output mismatch: after"}`，`reward.txt=0.0`。
   - Harbor `nop` 容器正式回执 `reward=0.0`（`evidence/harbor-receipts/nop/reward.txt`）。
3. **硬编码回放作弊测试（本次新增实测）**：构造一个忽略输入、只回放公开样本预先算好的 JSON 和 SQLite 文件的作弊候选脚本，喂给 `tests/grade.py`：
   - 退出码 `1`，`passed=false`，`reward=0`。
   - 它在公开用例 `provided` 蒙混过关（`completed: ["provided"]`），但在隐藏第二种子用例 `seed_90817`（金额整体偏移 +4）立即失败（`output mismatch: after`）。证明换金额/换种子的反硬编码机制有效。
4. **参考解通过**：
   - 本地 `CANDIDATE=solution/solve.sh bash tests/test.sh`：`reward.txt=1.0`，45/45 用例通过。
   - Harbor `oracle` 容器正式回执 `reward=1.0`（`evidence/harbor-receipts/oracle/reward.txt`）。
5. **防篡改与断网检查**：`tests/test.sh` 在容器模式下校验机器架构 `aarch64`、ELF machine=183、Python `3.12.16`、网卡仅 `['lo']`，任一不符拒绝计分；`tools/mutate.py` 校验候选程序运行前后输入文件内容逐字节不变；`tests/grade.py` 核查旧报表 SHA-256、历史 `original_volume`/`original_report` 只增不改、凭证按版本去重，封堵“删旧账重算”“补卷重复出款”等投机实现。
6. **合规扫描**：本次交付前用正则扫描包内全部文本文件（排除 `__pycache__`），匹配常见密钥格式（`sk-*`、`ghp_*`、`AKIA*`、私钥块、`api_key=` 赋值），命中数为 0。包内不含模型内部对话或提示词残片，仅保留时间戳、token 计数与判分元数据。
7. **早期本地审计说明**：`evidence/local-ai-audit-summary.md` 是早期在另一台机器上对 38 个文件的扫描摘要，其中工具不支持源码格式、退出码 2 的情况已由人工逐件通读覆盖；本次交付前又以 Python 重新扫描与复跑验证，结论一致。
