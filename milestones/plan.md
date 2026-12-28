# 里程碑拆解、子任务依赖图与检查点

本任务模拟真实支付清结算数据管道重构，难点来自工程内部相互依赖（字节级报文编码 → 卷内控制总数 → 跨卷余额链与清单版本 → 组级隔离与依赖传播 → SQLite 原子放行、历史不可篡改与幂等补卷），而非简单拉长代码量。Harbor agent 超时上限设为 12 小时（`task.toml` 中 `timeout_sec = 43200`），设计工作量为资深工程师数小时至数天量级的排障、重构与多轮同库回归。

## 子任务依赖图（DAG）

`milestones/dag.json` 定义 5 个节点与 5 条有向边（已由 `tools/check.py` 校验无环、检查点一一对应）：

```text
        ┌──────────────► M2 卷内控制总数校验 ──────────┐
M1 字节解码与清单选版                                ├─► M4 清算组隔离与依赖传播 ─► M5 原子放行与补卷落库
        └──────────────► M3 多卷顺序与余额链重构 ─────┘
```

- 边：`M1→M2`、`M1→M3`、`M2→M4`、`M3→M4`、`M4→M5`。
- 并行性：M1 完成后 M2 与 M3 可并行推进；两者汇入 M4 后才能安全做组级隔离与放行；M5 依赖 M4 的放行/阻断结论。

## 各里程碑检查点（详见 `milestones/checkpoints.json`）

| 里程碑 | 检查点 | 触发命令 / 输入操作 | 预期通过条件 | 失败下游状态 |
| --- | --- | --- | --- | --- |
| M1 固定宽度字节解码与版本选取 | C1 | 解码含中文商户名的 32 字节记录 | 按字节区间 `[0,8)` 解出 `甲户`，金额字段仍为整数分 | M2、M3 受阻（下游阻塞） |
| M2 卷内控制总数与期初期末 | C2 | 将 A1 `credit_cents` 从 400 改为 401 | G-A 以 `A1:control_credit_cents` 阻断，不误报整批崩溃 | M4 不得放行 G-A |
| M3 多卷顺序、清单版本与余额链 | C3 | 从 `after_volume_ids` 移除 A2 并调整 seq | G-A 报 `missing_volume` 或 `sequence_gap`，无部分放行 | M4 不得部分放行 G-A |
| M4 组级隔离、冲突重复与依赖阻断 | C4 | 追加同号同版但金额不同的 A1 冲突对象 | 仅 G-A 隔离（`conflicting_duplicate`），G-B 仍放行 800 | M5 只提交未阻断组 |
| M5 原子放行、补卷升版与幂等落库 | C5 | 同一 SQLite 连续重放完整 A1+A2 两次及升版补卷 | G-A 仅签发一张 1100 分凭证，调整 `delta=-200`，`reported_ledger_sha256` 不变，`adjustment` 无残留 | 整组事务回滚 |

## 时间戳、等待时长与 token 记录

完整结构化记录见 `milestones/timings-and-tokens.json`，原始来源如下：

1. 真实 LLM 试做（GPT-6.3 Astra）轨迹时间戳与 token 用量：`evidence/model-v5-timings.json`、`evidence/model-v5-usage.json`。
   - 输入 token 15,340（缓存输入 0），输出 token 12,467（其中推理 token 8,783）。
   - `thread.started` 2026-12-28T09:41:24.212Z → `turn.completed` 2026-12-28T09:41:45.426Z 起算约 261.2s（turn.completed `elapsed_ms=262197.149`）。正式判分命令自身耗时 4.29s，clean replay 判分 0.0。
2. Harbor oracle / nop 运行时间戳与等待时长：`evidence/harbor-receipt.json` 及 `evidence/harbor-receipts/*/trial-result.json`（oracle agent 阶段 3.65s、verifier 阶段 293.58s；nop agent 阶段 0.003s、verifier 阶段 30.32s）。oracle/nop 为确定性非 LLM 代理，Harbor 原生 `n_input_tokens` / `n_output_tokens` 为 `null`（如实记录，不虚构 token 数）。
3. 本机终验各步骤起止时间戳与等待秒数：`evidence/final-verification-runs.json`。

## 检查点与下游阻断规则

每个检查点对应独立可执行命令。任一前置里程碑检查点失败时，下游检查点标记为 `blocked` 而不跳过根因排查；业务实现中同理，卷/组校验未全部通过前 SQLite 不得写入放行凭证或调整记录。
