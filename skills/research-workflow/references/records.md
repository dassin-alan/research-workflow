# 记录结构与证据边界

## 文献记录

search_log.csv：`date,source,query,filters,status,count,result_file,error`。保留失败和零结果；结果文件可由 CLI 或实际使用的领域数据库导出。

evidence.csv：`evidence_id,doi,title,year,source_url,locator,claim_supported,verification_status,notes`。

- `unverified`：尚未核对。
- `metadata_verified`：题录已核对，不表示阅读全文。
- `source_read`：实际阅读原文，填写 locator；可记录不支持主张。
- `support_checked`：已针对特定主张检查原文支持范围。

locator 应指向页码、章节、图表、定理或段落。claim_supported 用文字描述支持和不支持什么，不能将标题或引用次数当作支持性证据。

## 数据字典

data_dictionary.csv：`variable,definition,unit,missing_rule,source`。数值数据填写物理单位、独立采样单位与缺失规则；理论项目可填写符号和定义，单位不适用时明确说明。

raw_manifest.json 保存 `captured_at` 与 `files` 数组，每项为项目相对 `path`、`sha256`、`size`。实验、计算和文献研究至少一条实际输入；纯理论可为空，但仍需要数据来源/前提记录、符号字典和独立证明检查。

## 图表来源

source_data_manifest.json 的结构如下。值必须来自真实文件和实际检查；示例仅说明字段：

```json
{
  "figures": [
    {
      "id": "F1",
      "path": "results/figures/figure1.png",
      "sha256": "actual output hash",
      "kind": "computed",
      "source_paths": ["results/tables/summary.csv"],
      "source_sha256": {"results/tables/summary.csv": "actual input hash"},
      "script_path": "analysis/plot.py",
      "script_sha256": "actual script hash",
      "qa_status": "reviewed"
    }
  ]
}
```

kind 可为 measured、computed、schematic。schematic 可以没有数值源数据，仍需可追溯的生成代码或编辑源文件与渲染检查。不将实际论文图片的存在当作完成视觉检查。

## 论文主张与缺陷

claim_evidence_matrix.csv：`claim_id,claim,evidence_type,evidence_refs,manuscript_location,scope_limit,status`。

evidence_type 可为 observed、computed、literature、theory、planned、hypothesis。evidence_refs 用 `|` 分隔证据 ID 或项目内文件路径；源文件存在不能证明论断正确。status 为 supported 或 limited；规划和假设必须 limited 并写范围。其他尚无依据的主张应先修正或撤回。

issues.csv：`issue_id,severity,status,evidence,resolution`。P0/P1 未解决阻断阶段，零行只说明未登记问题，需要 review.md 记录实际审查范围。

## 实际运行与审阅

runs.jsonl 为逐行 JSON，由 run 命令写实际命令、解释器版本、输入输出哈希、脚本、日志、退出码、开始/结束时间。成功运行与科研结论成立是不同问题；失败运行保留。

reviews.jsonl 记录 reviewer、reviewer_kind、decision、note、时间和被审产物 fingerprint。名称与 human-confirmation 为用户/审阅者自述，不验证身份。审阅对象变化后摘要不同，旧记录失效。

state.json 记录 schema_version、project_id、title、study_type、current_stage、completed 和 history。推进要求前序已完成且未失效；回退保留历史并作废受影响的阶段审阅。`finished` 不代表外部投稿、录用、发表、伦理或人工验收。
