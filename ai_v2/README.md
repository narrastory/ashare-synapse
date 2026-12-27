# V2　A 股排序、同类比较和跨市场专家

[整体架构与回测](../README.md) · [安装与运行](../docs/run.md) · [模型输入](../docs/data.md) · [研究结果](../results/v2/)

项目根目录中的 `python ai_v2/system.py refresh --cpu` 读取本地日线、辅助库、海外输入和两套权重，写入 `ai_v2/live/`，与固定研究快照隔离。`sync` 只更新海外输入，`query` 只读本地评分。使用 `python ai_v2/system.py query 600519 --snapshot` 可指定原有快照。查询输出的概率为模型估计。回撤指标是从入场起算的峰谷损失幅度，数值越大代表风险越高。

| 任务 | 主要入口 |
| --- | --- |
| 收益、峰谷回撤与可成交路径 | [targets.py](targets.py)、[paths.py](paths.py) |
| 主题图、三状态概率和宏观风险 | [graph.py](graph.py)、[states.py](states.py)、[macro.py](macro.py) |
| 收益与回撤树、同类比较 | [boost.py](boost.py)、[residual.py](residual.py) |
| 多周期网络、信号和内层权重 | [experts.py](experts.py)、[signals.py](signals.py)、[allocator.py](allocator.py) |
| 主回测、仅国内重训、早期重估 | [compare.py](compare.py)、[domestic.py](domestic.py)、[earlier.py](earlier.py) |
| 评分与审计 | [inference.py](inference.py)、[live.py](live.py)、[audit_v2.py](audit_v2.py) |

完整训练先执行 V1 的 `train`，再运行 `python ai_v2/system.py train`。训练开始时先核实 V1 的数据戳，复制权重及各期预测到 `reference/` 并固定摘要。请保留 [manifest.json](manifest.json) 列出的 [V2 权重](models/final/)及 [V1 对照权重](reference/models/final/)的原始路径和字节。发布目录另附各滚动分段的权重。原始行情与逐股分期预测矩阵均不在仓库内。

独立训练环境的 `evaluate` 使用各分段历史预测重新计算回测，`check` 验证训练快照与权重，`report` 生成中文研究报告。`pack` 会把本机研究快照和逐股明细加入本地归档，该归档请勿直接上传。公开发布的权重压缩包仅含权重、元数据和许可文件。
