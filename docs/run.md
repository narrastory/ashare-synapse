# 运行与复现实验

请在仓库根目录执行命令。日常运行不需要训练。选择与目标相符的路径即可。

| 目标 | 需要的本地材料 | 操作 |
| --- | --- | --- |
| 检查已公开回测 | 仓库、Python 3.11+ | `python tools/verify.py` |
| 查看单只股票的盘中报价 | Python 与网络 | `python tools/quote.py 600519` |
| 查已保存的评分 | 模型环境和本地评分表 | `python ai_v2/system.py query 600519` |
| 新日期评分 | 主库、补充库、海外输入、仓库权重 | `python ai_v2/system.py refresh` |
| 重做滚动训练和逐股回测 | 训练环境、完整研究输入与充足硬盘空间 | 按下文先训练 V1 再训练 V2 |

## 1　环境

开发环境为 Windows、PowerShell 7 和 Python 3.14。以下命令建立独立环境。确认 `python --version` 后执行。

~~~powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-ai.txt
python tools/model_size.py
python tools/verify.py
~~~

若要重训，请在安装依赖前按 [PyTorch 安装说明](https://pytorch.org/get-started/locally/)选择与驱动匹配的 CUDA 构建。本次实验采用 PyTorch 2.9.1+cu130，完整版本表见 [ai/environment.txt](../ai/environment.txt)。需要支持 BF16 的 NVIDIA 显卡，训练还使用 XGBoost 和 CatBoost 的 GPU 实现。CPU 可用于推理。不同计算设备的浮点差异可能改变相邻名次。

~~~powershell
python -c "import torch; print(torch.__version__, torch.cuda.is_available(), torch.cuda.is_bf16_supported())"
~~~

只运行 A 股数据维护时可单独安装 `requirements.txt`。早期补查工具需要 `python -m pip install baostock==0.9.4`。海外采集使用系统的 curl。请保留 Python 的断言检查，不要开启优化模式。

## 2　准备数据

仓库不包含本地行情数据库。输入清单、表结构和各来源获取脚本见[数据说明](data.md)。仅在已经合法取得本项目格式的整合包时执行以下示例，把路径替换为自己的 ZIP 路径。

~~~powershell
python tools/dataset.py verify "D:\datasets\ashare-synapse-dataset-20261225.zip"
python tools/dataset.py install "D:\datasets\ashare-synapse-dataset-20261225.zip"
python update.py --check
~~~

`verify` 检查归档目录、文件大小及逐文件 SHA-256。`install` 先解压至临时目录并重复核验，全部通过后在当前仓库写入数据，不覆盖同名文件。需要支持硬链接的本地文件系统，如 NTFS。清单只能检查一致性，请另行核实来源和整包摘要。建议使用全新副本，安装完成后再启动维护。

模型读取 `data/ashare.duckdb`、`raw/quant.duckdb` 及 `ai_v2/raw/`。只装两个数据库不足以做 V2 评分。维护还使用七张 Parquet 表及 `reports/` 中的质量清单。打包本地兼容快照可用 `python tools/package_dataset.py 输出文件名.zip`，需先关闭写连接，保留完整研究输出及海外归档。此动作不会上传数据。

## 3　推理、报价和日线更新

数据齐全时可离线运行。首次刷新需要扫描全历史并生成本地特征缓存，先确认空间充足。

~~~powershell
python ai_v2/system.py refresh --cpu
python ai_v2/system.py query 600519
~~~

评分在 `ai_v2/live/reports/latest.csv`，生产日期和覆盖人数在同目录的 `latest.json`。查询时优先读取最新的本地刷新结果。`--snapshot` 选择研究快照，需要对应的 `ai_v2/reports/latest.csv`。证券代码用六位文本保存，无有效报价或未通过筛选的行可能缺少排名。两个版本应比较同日名次。

盘中只读查询示例每 30 秒取一次，共 3 次。参数最多接受 50 个代码、120 次采样，间隔至少 10 秒。休市时可能返回前一交易日的数据。

~~~powershell
python tools/quote.py 600519 000001 --count 3 --interval 30
~~~

收盘后，可运行下方命令完成每日更新。第一步从通达信等来源拉取日线、名单及停牌信息，检查重复、交易日期、证券覆盖、价格范围和双源冲突。第二步离线核验导出表。第三步同步模型使用的海外市场输入，第四步计算新评分。任一步异常都应先排查日志。命令不会注册系统计划任务。

~~~powershell
python update.py && python update.py --check && python ai_v2/system.py sync && python ai_v2/system.py refresh
~~~

- 维护流程会在副本中验证后再发布。`stage/publish.json` 存在时等待恢复，不能同时训练或刷新。行情任务的最新状态见 `reports/quality_latest.json`。上次发布前的备份在 `backups/previous`。
- 初始交易日历覆盖 2026 年 12 月及 2027 年，需根据交易所公告维护 `update.py` 中的 `calendar`。若存量日期早于上游增量窗口，需先补足历史。财务、分红、行业和指数附表不会随日线自动全量更新。
- 同步时要核对 `ai_v2/live/reports/global_inputs.csv` 和 `macro_inputs.csv`。数据源可能限流或变更代码。覆盖不足时刷新会停止，仍可能查到上次评分，请始终核对日期。
- `python test_update.py` 是维护者使用的增量回放测试。除了已安装数据库，还需要对应日期下原始的 `raw/live/年月日.zip`、名单、报价与停牌响应。这些响应未随模型数据包保存。日常离线检查请用 `python update.py --check`。

## 4　完整重训与回测

固定研究快照后，在独立副本中执行。请将两个版本、对照模型、海外输入和缓存保持在同一个时间截面。训练时不要运行日线更新。若输入延伸到新的研究年份，先调整 [分段配置](../ai/common.py)并检查回测期。

~~~powershell
python ai/system.py train
python ai/system.py check
python ai_v2/system.py train
python ai_v2/system.py check
~~~

V1 训练生成历史分期预测与最终权重。V2 在 `ai_v2/reference` 固定 V1 权重和各期预测，训练新增分支，执行主回测、国内重训、早期校准对照和审计。训练会覆盖相应的模型、研究结果及本地打包文件。请保留初始克隆或先备份。重新生成的报告在 `ai/reports/model_report.html` 及 `ai_v2/reports/model_report.html`，公开的原始实验表保留在 `results/`。

~~~powershell
python ai/system.py evaluate
python ai_v2/system.py evaluate
python ai_v2/system.py report
~~~

这些命令依赖同一训练快照的预测矩阵和持有路径。发布仓库不携带逐股票日预测缓存。单独下载权重能够在准备好数据后完成推理，无法由最终模型重建过去每一期的预测。若仅需验证公开表内数字，请在未改写权重的副本运行 `python tools/verify.py`。

## 5　结果文件

| 文件 | 解释 |
| --- | --- |
| [nav.csv](../results/v2/nav.csv) | 主起点日净值，包含两版、全池、低波动和简单对照 |
| [ledger.csv](../results/v2/ledger.csv) | 各信号日、各策略的模拟入场日、持有期末、费用后收益及成交缺口 |
| [strategies.csv](../results/v2/strategies.csv) | 13 个策略 × 60 个起点，`net` 为每期平均净收益，`compound` 为区间复利，`dd` 为负值回撤 |
| [daily.csv](../results/v2/daily.csv) | `ic1` 和 `ic2` 是 V1、V2 综合分对 60 日收益的日截面秩相关，其余列为各期限预测信号 |
| [metrics.json](../results/v2/metrics.json) | `interval` 两行为重采样的 2.5% 与 97.5% 分位，三列依次为平均收益差、累计收益差、回撤差 |
| [audit.json](../results/v2/audit.json) | 原研究环境的覆盖与校验记录，包含原环境对照文件统计 |
| [V1 实验记录](../results/v1/) | 基础模型、分段、特征覆盖及校准记录 |
