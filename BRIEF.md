# 交付简报

- 题号：17350
- 版本：payment-batch-reconcile-v5
- 内容：多卷清分、固定宽度 UTF-8 字节、控制总数、局部隔离、SQLite 幂等放行
- 本地状态：独立判分 45 项通过，包含第二种子、字节和控制异常、清单顺序、重复卷、依赖及同库补卷和升版复验
- 起始工程：保留在 `environment/starter/`，公开输入同时保留在 `reference/case.json` 与 `tests/case.json`
- Harbor：仅以实际容器回执为准，不把本地参考解结果冒充 Harbor reward
- 模型试做：正式 grader 结果如实记录为 `0.0`，失败原因保留，未通过不得写成通过
- 平台状态：只做本地准备，未提交平台
