# 支付清结算·数据管道重构（多卷清分 v5，Harbor 任务 #17350）

离线合成数据题包：旧清分管道在多卷缺卷、版本混乱、重复传输和坏字节场景下错误放行或全盘停摆。候选人须保留旧账与历史凭证，按固定宽度字节解码、清单版本与顺序、控制总数、跨卷余额链和组间依赖重构清结算管道，实现组级隔离、缺卷先行放行无关组、补卷后原子放行与幂等落库。

包内不含生产流水、有效凭证、个人隐私或真实支付接口。运行全程断网（`network_mode = "no-network"`，Harbor 实测容器网卡仅 `['lo']`），不监听任何端口。

## 一键本地复验（无需 Docker、无需外网）

依赖：Python 3.12 标准库 + SQLite（无需 pip 安装第三方包）。在本目录运行：

```sh
python run_tests.py          # 依次执行 check.py、mutate.py、replay.py
python tools/check.py        # 语法编译 + 45 用例独立判分 + A1 控制数隔离检查
python tools/mutate.py       # 8 项真实输入变异测试，全部须被隔离阻断
python tools/replay.py       # seed 17350 / 90817 双种子冷回放与确定性校验
```

Shell 验收入口（Git Bash / Linux / macOS）：

```sh
# 参考解：期望 reward=1.0
CANDIDATE="$PWD/solution/solve.sh" REWARD_DIR="$PWD/evidence/local-verifier" bash tests/test.sh
# 空提交/起始工程基线：期望 reward=0.0（tests/test.sh 本身退出码 0，但 reward.txt 为 0.0）
REWARD_DIR="$PWD/evidence/default-baseline" bash tests/test.sh
```

注意：`tests/test.sh` 在未指定 `CANDIDATE` 时检查故意有缺陷的 `environment/starter/main.py`，这是空提交基线，不是参考解成绩。

## Harbor 复现

环境固定为 `python:3.12.16-slim-trixie`（digest `sha256:94f81d83e0b4004eac3b36d9895112740bd9d5524a2981fe6fb7b3e4324f7170`，linux/arm64）。`environment/Dockerfile` 仅复制本地 starter 并生成公开样本，可用 `docker build --network none` 在已缓存基础镜像下离线构建。Harbor 0.28.0 正式回执：

- oracle（参考解）：reward=1.0，45/45 判分用例通过，判分器 SHA-256 `b36841a771d8f4b52de5f6ef92fa8a69f5e399bdc24f23d2020930773e00e935`，耗时 349.26s。
- nop（空提交）：reward=0.0，首用例 `provided` 即失败（`output mismatch: after`），耗时 86.19s。
- 原始回执与汇总见 `evidence/harbor-receipt.json` 与 `evidence/harbor-receipts/`。

```sh
harbor run --path . --agent oracle --n-samples 1 --n-concurrent 1 --max-retries 0 --yes
harbor run --path . --agent nop --n-samples 1 --n-concurrent 1 --max-retries 0 --yes
```

## 目录与验收对应

- 任务说明与环境（验收 1）：`instruction.md`、`task.toml`、`environment/Dockerfile`、`environment/docker-compose.yaml`、`environment/starter/`、`reference/case.json`、`BRIEF.md`。
- 参考解（验收 1、2）：`solution/reference.py`、`solution/solve.sh`（同时安装到 `/task/solution/` 的镜像内起始入口见 `environment/Dockerfile`；Harbor oracle 回执见上）。
- 判分测试与基线（验收 2）：`tests/grade.py`（独立从原始字节与输入推导预期，不导入参考解，45 个用例含第二种子 90817）、`tests/test.sh`、`tests/case.json`。
- 变异测试与回放（验收 3）：`tools/mutate.py`、`tools/check.py`、`tools/replay.py`、`run_tests.py`、结果 `evidence/mutations.json`、`evidence/mutate-run.json`、`evidence/replay-run.json`。
- 里程碑、依赖图、检查点与时间/token 记录（验收 4）：`milestones/plan.md`、`milestones/dag.json`、`milestones/checkpoints.json`、`milestones/timings-and-tokens.json`。
- 模型试做与反作弊审计（验收 5）：`evidence/audit.md`、`evidence/anti-cheat-audit.json`、`evidence/model-v5-grader-result.json`、`evidence/model-v5-clean-grader.txt`、`evidence/model-v5-timings.json`、`evidence/model-v5-usage.json`、`evidence/local-ai-audit-summary.md`。
- 来源与授权（验收 6）：`SOURCES.md`、`THIRD_PARTY_LICENSES.md`。

## 交付边界

Harbor 正式成绩以 `evidence/harbor-receipts/` 中实际容器回执为准。模型试做正式判分为 0.0（GPT-6.3 Astra，失败点 `missing_entity`），已如实记录，未把失败写成通过。交付包不提交平台正式提交接口（由草稿落库流程处理）。
