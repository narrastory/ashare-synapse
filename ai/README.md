# V1　五个基础模型与对照系统

本目录的五个基础模型分别对应上涨概率、横截面收益排名、持有期跌幅风险、时序网络和多源表格网络。另有两个树模型处理行业与市场信号。研究期和训练数据见[主文](../README.md)，安装与完整命令见[运行指南](../docs/run.md)。

| 步骤 | 代码 |
| --- | --- |
| 行情面板、可成交标签、多源特征和行业截面 | [bars.py](bars.py)、[fundamental_features.py](fundamental_features.py)、[context.py](context.py) |
| 个股与群体树模型 | [trees.py](trees.py) |
| 因果卷积、长短期记忆网络和注意力 | [temporal.py](temporal.py) |
| 多源去噪、缺失掩码和辅助任务 | [tabular.py](tabular.py) |
| 分期预测与校准 | [fusion.py](fusion.py) |
| 历史模拟、当前推理与审计 | [evaluate.py](evaluate.py)、[predict.py](predict.py)、[audit.py](audit.py) |

在项目根目录操作。已有数据后可运行 `python ai/system.py refresh --cpu` 重建特征并评分，再用 `python ai/system.py query 600519` 查询。生成的 `reports/latest.csv` 仅保存在本地。更新特征后，原训练环境的历史回测需要回到训练时的数据快照。

在独立副本运行 `python ai/system.py train` 会覆盖本目录下的模型及本地训练结果。`python ai/system.py check` 要求训练时的特征、历史预测和数据版本。V2 训练依赖此处各阶段生成的预测矩阵。各阶段权重在 [models](models/)，最终推理文件见[清单](models/final/manifest.json)。发布时保存的[历史结果](../results/v1/)可独立核对。
