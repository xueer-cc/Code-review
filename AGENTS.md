# DSH 项目开发契约

开始任何代码任务前，必须先读取 `.ai-dev/rules/common.md`、`.ai-dev/rules/evolution.md`、`.ai-dev/policies/review-policy.json` 及本次变更涉及的规则。生成或修改代码时遵循这些规则，补充必要测试，并真实运行项目检查。

完成实现后，分别按 `.ai-dev/agents/review-correctness.md`、`review-security.md`、`review-tests.md`、`review-architecture.md` 组织独立评审。每个 Agent 输出符合 `.ai-dev/schemas/review-report.schema.json` 的 JSON，保存为 `correctness.json`、`security.json`、`tests.json`、`architecture.json`；评审后再运行 `.ai-dev/tools/aicr.py` 聚合。报告需与被评审代码 commit SHA 一致，报告 JSON 单独提交，不得和代码改动混在同一提交。无阻断发现不等于验收：CI 必须通过，且受影响模块负责人需审批当前 PR head。

禁止将未运行的测试/CI 描述成通过；禁止 Agent 自行修改规则以豁免当前代码；禁止 AI 代替人工审批或合并。
