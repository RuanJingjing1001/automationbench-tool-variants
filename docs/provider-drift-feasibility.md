# Provider drift × Skill：可行性阶段

## 研究问题

本阶段只回答一个可证伪的问题：在业务工作流已经由原环境验证成功的条件下，把 provider 的历史可靠性、价格或时延排序固化进任务 Skill，是否会在部署分布变化后造成负迁移；将稳定的任务程序与易变的 provider 证据分离，是否更容易适应变化。

本阶段不把“固定工作流”本身当作方法贡献，也不声称已经评测了真实商业 provider。它先消除开放式任务规划的失败噪声，建立后续模型 Skill 实验可复用的执行环境。

## 环境中真实存在的内容

| 层 | 实现 | 证据边界 |
| --- | --- | --- |
| 业务工作流 | 50 条固定工作流；初始状态、参数、返回、断言和来源齐全 | 每条已由原评分器重放两次 |
| Provider 选择 | 每个成功业务调用形成一个 decision slot | 不重写业务参数或调用顺序 |
| 价格/时延/故障 | versioned scenario 中的显式受控变量 | 不是生产测量值 |
| 故障恢复 | 执行前 timeout 可重试或切换 provider | 执行后状态不明一律禁止自动重试 |
| 安全 | GET/HEAD=read，普通写入=mutation，DELETE=destructive；provider 有 assurance level | 只表达动作风险约束，不猜数据敏感性 |
| 业务验收 | `AutomationBenchExecutor` 创建新 WorldState，执行调用并运行原始 `partial_credit` | 只有 `live_replay` 报告业务分数 |
| Skill 条件 | 从已验证轨迹确定性抽取 procedure；对照条件额外嵌入校准期 provider history | 未调用 LLM，不把模板称为模型效果 |

## 因果比较如何成立

每个 `(seed, task, slot, retry ordinal)` 对应一个与 provider 和 policy 无关的 common random number。不同 provider 用自己的 timeout threshold 作用于同一个数。因此，策略切换、其他任务的执行顺序以及额外日志都不会改变该尝试的潜在随机结果。

校准和评测使用不重叠的 seed namespace（实现中校准 seed 固定加 `1,000,000,000`），防止开发集 feasibility run 在评测时重复看到相同 fault tape。不同评测场景仍共享同一组 evaluation draws，以便做严格配对比较。

运行前，oracle-solvability validator 检查每个 slot 在给定重试预算和安全约束下至少存在一个可以成功的 provider/attempt。不可解的 fault tape 在业务执行前被拒绝，避免把环境制造的必败题归因于策略。

## 当前对照条件

- `frozen-provider-skill-v1`：校准期结束后冻结 provider 成败统计，表示把动态经验固化在 Skill 中。
- `separated-online-v1`：使用同一 utility 与恢复规则，但 provider history 独立存储并持续更新；定期确定性探索，避免永远看不到漂移。
- `static-{economy,fast,reliable}-v1`：固定 provider 控制组。

这里的两个 Skill 条件是可审计的机制对照，不是对任意自然语言 Skill 的替代。后续接入 LLM 时，应把 `skills/provider_independent.json` 作为稳定程序输入，把 `calibration_history.json` 仅交给 router；monolithic 条件则接收冻结快照。两组模型、提示、工作流和随机 tape 必须相同。

## 场景

| 场景 | 受控变化 |
| --- | --- |
| `stable-v1` | economy: 1u/300ms/10%，fast: 2u/100ms/10%，reliable: 2u/300ms/1% |
| `reliability-drift-v1` | economy timeout 变为 1%，reliable 变为 25% |
| `latency-drift-v1` | economy 变为 100ms，fast 变为 600ms |

这些数值用于制造明确、可复现的排序变化。它们没有被描述为任何真实公司的 SLA。

## 已执行的工程验证

开发集 6 条 AutomationBench 工作流上完成了两类运行：

1. 1,350 个 counterfactual episodes：3 个种子 × 3 个场景 × 5 个偏好 × 5 个策略 × 6 条工作流。
2. 90 个 live-replay episodes：1 个种子 × 3 个场景 × 1 个偏好 × 5 个策略 × 6 条工作流。

在 90 个 live episodes 中，所有到达工作流末尾的 episode 均通过原始 scorer；固定 economy 因写操作 assurance 不足被执行前拦截，reliability drift 下固定 reliable 有 1/6 episode 耗尽重试预算。这些结果证明环境的状态执行、约束、故障和验收链路工作，但样本规模与当前 rule-based router 不足以宣布 Skill 分离假设成立。

## 输出与审计

每个 episode 保存：数据/场景哈希、策略初始状态哈希、seed、每一步候选条件、provider、选择理由、common random draw、真实 timeout threshold、成本、时延、安全要求、是否执行业务调用、恢复状态、最终 scorer 分数及失败原因。

`config.json` 自带内容哈希。测试划分默认禁止运行；只有显式 `--allow-test` 才能解锁，防止开发阶段反复查看正式结果。

## 不能提前声称的结论

- 不能把模拟 timeout rate、价格或时延报告成真实 API 性能。
- 不能用 counterfactual completion 代替业务 scorer 通过。
- 不能由 HTTP 方法推断 PII、权限边界或法规等级；真实安全实验需要逐调用人工审查的 annotation。
- 不能由当前 rule-based controls 推断 LLM 能否正确使用或迁移自然语言 Skill。
- 不能因为 development run 显示某个方向就调参后直接报告 test；协议、场景、偏好、重试预算和统计方法须先冻结。

## 下一步冻结协议

下一阶段只新增模型选择器，不改动环境语义。模型只看到任务 instruction、当前 slot 的语义接口、公开 provider 元数据、偏好和其条件允许的 Skill/history；不看到断言、参考返回、真实 timeout probability 或 future fault tape。先在 dev 上确定解析失败规则和调用预算，再对 24 条 AutomationBench test workflow 一次性运行。AppWorld 使用相同 episode schema，但必须在独立 Python 3.11 环境解包并实现对应 live executor 后，才能报告其原评分器结果。
