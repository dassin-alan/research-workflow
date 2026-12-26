# 命令入口与运行方式

以下 PowerShell 示例从本技能目录执行。选择一个属于你的空目录。命令使用 Python 3.10+ 标准库。项目生成的说明通过环境变量 `RESEARCH_WORKFLOW_CLI` 引用脚本，移动项目后可以重新设置。

```powershell
$workflowCli = (Resolve-Path ./scripts/research_workflow.py).Path
$env:RESEARCH_WORKFLOW_CLI = $workflowCli
$studyRoot = Join-Path $HOME 'my-first-study'
python -X utf8 $workflowCli doctor
python -X utf8 $workflowCli init --root $studyRoot --title '我的课题' --study-type computational
python -X utf8 $workflowCli status --root $studyRoot
python -X utf8 $workflowCli check --root $studyRoot
python -X utf8 $workflowCli check --root $studyRoot --stage question --artifacts-only
```

退出码 0 表示当前命令范围内成功；2 表示阶段、运行或来源未满足要求；1 表示输入、路径或格式错误。`--artifacts-only` 跳过当前阶段审阅记录要求，不表示自动认可科研结论。

## 项目与阶段

```powershell
# 实际完成材料检查后，由执行检查的代理记录自己的意见。
python -X utf8 $workflowCli review --root $studyRoot --stage question --reviewer 'Codex' --kind agent --decision approved --note '已检查实际的问题、范围、资源和失败条件，证据缺口已记录。'
python -X utf8 $workflowCli advance --root $studyRoot

# 仅当对应的人类确实给出该决定时记录，不能由代理代签。
python -X utf8 $workflowCli review --root $studyRoot --stage protocol --reviewer '真实审阅者姓名' --kind human --human-confirmation --decision approved --note '记录该审阅者对当前协议实际确认的内容和条件。'

python -X utf8 $workflowCli reopen --root $studyRoot --stage protocol --reason '新证据改变了预设设计，需要重新审阅。'
```

可用阶段 ID：question、literature、protocol、data、analysis、figures、manuscript、audit、submission、archive。`protocol`、`analysis`、`submission` 的最终决定需要真实 human 记录。其他阶段允许真实 agent 检查记录。审阅记录为自述来源，不是身份认证或官方审批。

## 基础检索与引用核对

以下两个命令会向 Crossref 发送查询。先核对网络授权和数据可公开范围。

```powershell
python -X utf8 $workflowCli search --root $studyRoot --query 'your actual research question' --rows 10
python -X utf8 $workflowCli verify-doi --root $studyRoot --doi 10.1038/nature14539 --expected-title 'Deep learning' --expected-year 2015
```

两种命令保存检索/核验 JSON。search 自动追加 search_log.csv；verify-doi 使用 DOI、预期题名和可选年份严格核对元数据，结果为 MATCH/MISMATCH/UNVERIFIED。元数据匹配时 `support_for_claim` 仍为 NOT_ASSESSED。仅检索 Crossref 不能代表 PubMed、中文数据库或领域库的全面检索。

## 原始记录、分析运行与归档

```powershell
python -X utf8 $workflowCli snapshot --root $studyRoot --kind raw

# 下列脚本、输入和输出须替换成项目内已经定义的实际路径。
python -X utf8 $workflowCli run --root $studyRoot --script analysis/analyze.py --input data/raw/observations.csv --output results/run-001/summary.csv

# 归档显式选择稳定研究文件；不要包含清单本身、实时 state 或 reviews。
python -X utf8 $workflowCli snapshot --root $studyRoot --kind archive --path manuscript/main.md --path analysis/analyze.py --path uv.lock
```

`run` 不通过 shell 执行命令。可重复使用 `--input`、`--output`，`--arg=--flag` 向脚本传参，`--timeout` 设置秒数。输出必须是新文件，脚本应自行创建新结果目录。原始输入发生改变时记录失败并保留现场，不悄悄回滚。日志和 runs.jsonl 位于 `.research/analysis`。

检查器不能阻止自选脚本本身访问其他资源；运行分析时仍需遵守项目权限与数据许可。`snapshot` 保存当时的文件内容基线，不判断内容真假。重新快照前应解释变化并重新审阅受影响阶段。
