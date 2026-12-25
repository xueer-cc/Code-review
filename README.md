# Code-review：DSH AI 开发治理试验仓库

这是一个面向 DSH Agent 的规则驱动开发与 AICR 最小试验仓库。Agent 在开发前读取根目录 `AGENTS.md` 与 `.ai-dev/` 下的项目规则；评审 Agent 分工产出 JSON；`.ai-dev/tools/aicr.py` 按策略和 Schema 聚合发现并执行阻断门禁。GitHub Actions 要求 AICR 报告提交紧跟被评审代码提交，并对当前代码 SHA 做完整角色校验；另用只读 GitHub API 检查每个受影响模块的每位负责人是否审批了当前 PR head。

## 本地运行

```bash
python -m unittest discover -s .ai-dev/tests -v
python .ai-dev/tools/aicr.py --reports .ai-dev/examples/findings/clean.json --out .ai-dev/reports/aicr.md
```

阻断样例：

```bash
python .ai-dev/tools/aicr.py --reports .ai-dev/examples/findings/correctness.json --out .ai-dev/reports/blocked.md
```

第二条应退出码 1，因为示例包含 High 问题。

## DSH 与 PR 报告协议

1. 代码提交 `C` 推到 PR 分支后，由 DSH 按 `.ai-dev/agents/` 四个角色并行评审，所有 JSON 的 `commit_sha` 都填写 `C`。
2. 将四份 JSON 保存为 `.ai-dev/reports/{architecture,correctness,security,tests}.json`，只提交这些报告文件，形成报告提交 `R`（因此 `R^ == C`）。CI 只在报告提交满足这个形状时执行真正 AICR gate；代码再变更会令报告 SHA 过期并失败关闭。
3. 四类 Agent 全部存在、Schema 校验通过、报告绑定 `R^` 且无 Critical/High，`aicr-gate` 才通过；报告和 Markdown 汇总作为 workflow artifact/summary 留档。
4. `module-owner-approvals` 根据 PR API 的 changed files、`.ai-dev/ownership.json` 和评审记录，要求每个受影响模块的**每一位配置 owner**批准精确的当前 PR head SHA。

当前没有 GitHub Actions 中的 DSH 模型调用凭据，也没有可安全复用的 DSH runner API，因此 GitHub Actions 不冒充多 Agent；DSH Agent 负责生成报告，GitHub 负责验证、聚合、阻断和存档。具体调度步骤见 `.ai-dev/agents/orchestrator.md`。CI 另运行 Gitleaks 扫描仓库历史。根 `AGENTS.md` 是 DSH 项目规则入口。

## GitHub 管理员必做

在 Settings → Rules → Rulesets / Branch protection 中针对 `main` 要求 PR、要求以下状态检查通过：`aicr-package-tests`、`aicr-gate`、`module-owner-approvals`；启用 Code Owner review、拒绝过期审批（dismiss stale approvals）、限制绕过/直接推送。`CODEOWNERS` 和 workflow 文件不能自行打开这些仓库级设置。试验仓库当前 owner 为 `xueer-cc`；若 PR 作者就是该账号，需要另一位有权限的负责人账号审批，GitHub 不允许作者批准自己的 PR。
