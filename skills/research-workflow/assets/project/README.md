# {{PROJECT_TITLE}}

这是新建的科研项目，尚无研究结果或投稿认可。先完成 `.research/question.md`。

请在本机把 PowerShell 环境变量 `{{WORKFLOW_CLI}}` 指向已安装的 research_workflow.py 脚本。

```powershell
python -X utf8 "{{WORKFLOW_CLI}}" status --root .
python -X utf8 "{{WORKFLOW_CLI}}" check --root .
```

`data/raw` 保存原始输入，`data/derived` 保存处理数据，`analysis` 保存分析代码，`results` 保存输出，`manuscript` 保存稿件。`.research` 保存协议、来源、运行、审阅与状态。

使用 `$research-workflow` 续接当前阶段。研究协议、结果解释和投稿材料需要真实人类审阅记录；安装技能不等于数据源已经连接或研究结果已经成立。
