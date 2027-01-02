# Research Workflow · 科研工作流

[复现四个案例](examples/studies/README.md)，包括时序泄漏、真实混凝土数据的分组留出、热响应反演与百分比反例。

[English](README.md) · [研究阶段与归档](skills/research-workflow/references/usage.md) · [信号诊断](skills/physics-signal-modeling/SKILL.md)

仓库提供三个可独立安装的 Skill。Research Workflow 记录研究过程，Evidence Guard 核对主张与证据，Physics Signal Modeling 检查传感器数据。分别复制 `skills/` 下需要的完整目录即可，保留已有定制。

## Evidence Guard · 数字对了，样本也对吗？

两批合金的厚度恰好都是 3.5 ± 0.1 mm。[报告](examples/evidence-guard/materials/challenge.json)写的是 A 批，引用的却是 [B 批的测量记录](examples/evidence-guard/materials/evidence.json)。只比数值和单位会漏掉这个错误。

在仓库根目录使用 Python 3.10 或以上版本运行，只需标准库。第一条命令故意引用错误，预期退出码为 2。第二条使用修正后的引用，预期退出码为 0。

~~~sh
python skills/evidence-guard/scripts/check.py --root examples/evidence-guard/materials --challenge
python skills/evidence-guard/scripts/check.py --root examples/evidence-guard/materials --format json
~~~

| [合成案例](examples/evidence-guard) | 默认报告 · PASS | 增加 `--challenge` · BLOCKED |
| --- | --- | --- |
| `materials` | 厚度和样本编号都匹配 | 相同材料、相同数值，批次错误 |
| `sensor` | 0.25 ± 0.001 V 换算为 250 ± 1 mV | 报告误写成 250 V |
| `study` | 记录两个变量存在关联 | 将关联写成因果结论 |

将命令末尾的案例目录换成 `sensor` 或 `study` 即可切换。使用 `--format json` 查看每条主张的证据编号、来源位置、判断理由和下一步处理建议。

### 在研究中使用

1. 对照研究记录整理主张和证据。保留原有主张编号，明确对象、样本、指标、条件及证据定位。参考[输入格式与最小示例](skills/evidence-guard/references/format.md)。
2. 核实来源后，冻结 `evidence.json` 的字节摘要，将可信的 `guard.json` 单独保管。后续遇到摘要不符时，追查版本变化。
3. 运行 [Evidence Guard](skills/evidence-guard/SKILL.md)。它逐条核对引用，同时查找相同样本和条件下未被引用的冲突记录。实验条件缺失时不得自行补全。
4. 对照原文人工复核。“尚不能证明存在因果关系”属于研究限制。“已经证明没有因果关系”属于否定性的因果断言，需要相应证据。

| 状态 | 退出码 | 处理 |
| --- | --- | --- |
| BLOCKED | 2 | 处理明确冲突、格式错误或版本变化 |
| UNKNOWN | 3 | 补充缺少的来源，消除对象或语义歧义 |
| REVIEW | 1 | 人工审查假设或限定性表述 |
| PASS | 0 | 记录已完成的结构化比较和适用边界 |

多项问题同时出现时，按表格从上到下确定总状态。程序保留单项结果。工具不会自动理解任意自然语言、评判研究设计或批准研究阶段。摘要相符只说明文件与记录的版本一致。

## 原有工作流与测试

按[离线研究示例](README.md#start-an-offline-study)在空目录初始化研究。初次检查缺少问题定义和人工复核记录时，退出码 2 符合预期。信号诊断和全套测试需要 NumPy 2.x。单独验证 Evidence Guard 时无需安装 NumPy。

~~~sh
python -m unittest discover -s tests -p test_guard.py -v
python -m unittest discover -s tests -v
~~~

## 四个研究案例的独立复算

[研究案例与来源](examples/studies/README.md)包含三个合成实验和一个真实公开数据案例。混凝土案例使用 Yeh 的 UCI 抗压强度数据集，原始 1,030 行，授权为 CC BY 4.0。私人数据、审阅记录和可识别信息应留在获准的本地环境。

使用 Python 3.10 及以上和 NumPy 2.2.6，在仓库根目录指定不存在的输出目录。

~~~sh
python examples/studies/run.py run01
python examples/studies/recompute.py run01
~~~

复算器检查文件清单、时间序列的时序留出误差、混凝土配方分组和独立拟合结果、冷却曲线的时间常数与剖面区间，以及检测率的分母和百分数。混凝土测试集包含 86 种配方、177 行观测。按观测等权时平均绝对误差为 7.46 MPa，改按配方等权为 7.21 MPa。两者回答的问题不同。所有结果仅经过自动化核对，缺少外部实验室验证和科研人员审阅。
