# DSH AICR 调度提示

1. 固定要审的代码 SHA `C`，确认它是当前 PR 中最新的代码提交；记录 diff 范围和项目规则版本。
2. 并行委派四个独立角色，分别读取对应的 `review-*.md`，并共享同一份 diff、规则目录和 SHA `C`；不得让一个 Agent 的结论影响其他 Agent 的独立判断。
3. 要求每个 Agent 输出且仅输出符合 `schemas/review-report.schema.json` 的 JSON。顶层 `reviewer` 必须分别是 `correctness-agent`、`security-agent`、`tests-agent`、`architecture-agent`，`commit_sha` 必须均为 `C`。
4. 把结果写成 `.ai-dev/reports/correctness.json`、`security.json`、`tests.json`、`architecture.json`。运行：

   ```bash
   python .ai-dev/tools/aicr.py \
     --reports .ai-dev/reports/architecture.json .ai-dev/reports/correctness.json .ai-dev/reports/security.json .ai-dev/reports/tests.json \
     --expected-commit C \
     --require-reviewers architecture-agent correctness-agent security-agent tests-agent \
     --out .ai-dev/reports/aicr.md
   ```

5. 若有 Critical/High，先修代码并形成新的代码提交，再让四个角色对新 SHA 重新评审；旧报告不可复用。若无阻断发现，在 MR 分支另建一个**只包含四个 JSON 报告文件**的报告提交。不要把报告和源代码改动放在同一个 commit。
6. 不替任何负责人审批，不合并 MR。最终验收由 CI 和模块负责人门禁共同决定。
