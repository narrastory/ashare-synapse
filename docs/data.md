# 数据来源、结构与获取方法

研究截止日为 2026-12-25。整合数据包仅在本地留存，不提供公开下载。数据联系邮箱为 [NarratorCMH@aliyun.com](mailto:NarratorCMH@aliyun.com)。请先确认自己对相关数据的访问和使用权限，参见[许可说明](../LICENSE-DATA.md)。

## 模型输入清单

| 本地位置 | 内容与公开索引 |
| --- | --- |
| `data/ashare.duckdb` | 沪深北主库，含 18,500,774 条日线。[表与行数](tables.csv) · [字段字典](schema.csv) · [各表用于哪些特征](../results/v1/sources.csv) |
| `raw/quant.duckdb` | 辅助因子、财务和状态表，按数据来源的许可自行获取 |
| `data/*.parquet` | 七张导出表，分别为日线、覆盖、复权、换码、分红、财务和指数 |
| `reports/` | 数据来源摘要、完整性、缺口、异常、停牌与清洗报告 |
| `ai_v2/raw/` | 海外市场原始响应和两个证券名录。[序列清单](../results/v2/inventory.csv)只列标识、日期、数量、异常和摘要 |
| `ai_v2/global/` | 按交易所本地日期规范的海外数据，检查 `flagged` 标志。不同提供方的同一标的分别计数 |
| `ai_v2/reports/` | 本地模型输入和评分输出。公开[主题输入清单](../results/v2/global_inputs.csv)与[宏观输入清单](../results/v2/macro_inputs.csv) |
| `ai/reports/` | 本地 V1 快照和持仓记录，公开[特征覆盖](../results/v1/features.csv)和[汇总结果](../results/v1/evaluation.json) |

整合包为可运行的研究快照，包含模型所需数据库、规范化表、海外归档、质量清单和部分历史结果。原始采集请求、逐阶段的训练缓存、Python 环境、私人研究记录和登录信息均不属于整合包。行情变更、供应商修订或缺失历史响应都会使重新获取的结果发生变化。

## 国内行情和财报

1. 从[上交所](https://www.sse.com.cn/assortment/stock/list/share/)、[深交所](https://www.szse.cn/market/product/stock/list/index.html)、[北交所](https://www.bse.cn/nq/listedcompany.html)获取名单、退市和换码信息。日线及财务主要来自[通达信行情](https://www.tdx.com.cn/article/vipdata.html)与[专业财务](https://www.tdx.com.cn/article/stockfin.html)。
2. [基础下载脚本](../src/download.py)固定了 [ashare-market-base](https://huggingface.co/datasets/CryUshio/ashare-market-base)、[a-share-prices](https://huggingface.co/datasets/ellendan/a-share-prices) 和 [quant_data](https://huggingface.co/datasets/zsm2245/quant_data) 的版本。分别确认使用条件后按需选择 `core`、`finance`、`extra`、`extended` 组。后两组包含较大的对照资料。
3. [东方财富](https://data.eastmoney.com/)提供财报和停牌补充。[BaoStock](http://www.baostock.com/)、[腾讯](https://stock.qq.com/)、[新浪](https://finance.sina.com.cn/)与[搜狐](https://q.stock.sohu.com/)用于核查。不同供应商可能共享底层来源。

以下是分阶段研究入口。请在新副本执行，逐步检查各步统计。数据源可能限流或无法提供旧版资料，遇到缺失应先核对文件。`rebuild.py` 仅从已有的完整原始输入重建基础版本。

~~~powershell
python src/download.py core finance extra extended
python src/prepare.py
python src/history.py
python src/history.py --amounts
python src/events.py
python src/sina.py
python src/suspensions.py
python src/statements.py
python rebuild.py
~~~

深度版本额外使用[证券历史状态和行业档案](https://huggingface.co/datasets/kinokokkaa/ashare-shsz-market-data)以及 [Qlib 研究数据](https://huggingface.co/datasets/joshuaxql/qlib_data)。[证据表解析](../src/evidence.py)要求 `raw/deep/` 下有 `ashare_status_v2.zip`、`shenwan_industry.zip`、`cn_data.zip`。作者据异常清单分批执行 [BaoStock 补查](../src/bs_deep.py)、[跨源核查](../src/corroborate.py)、[供应商规范化](../src/vendor.py)和[盘后行情采集](../src/dayfeed.py)。[深度清洗](../src/deep.py)与[质量检测](../src/quality.py)会生成可用日视图并保留冲突记录。

初次执行 `python update.py --install-deep` 要求基础版、对应日期的原始报价与证据表全部到位。历史时点的盘中响应可能已无法重新取得。仅运行上述基础版命令无法保证复原相同的深度数据库或直接训练。已安装深度快照后请使用 `python update.py --check`，不要再执行首次安装。

## 海外与宏观输入

海外归档包括 Yahoo Finance 的 5,903 个序列、FRED 的 85 个序列和 Cboe 的 21 个序列。纽约时区、美元计价、类型为股票的序列有 5,594 个。完整历史退市美股覆盖未得到保证。存档包含部分晚于 A 股快照的日期，训练时通过可得性筛选。主题中同一代码可以出现多次。

- [Yahoo Finance](https://finance.yahoo.com/)提供全球股票、指数、基金、汇率及商品等数据。[Cboe](https://www.cboe.com/tradable-products/vix/vix-historical-data)提供波动率指数。[FRED](https://fred.stlouisfed.org/)提供利率、信用、能源、汇率和对照序列。请单独阅读[使用条款](https://fred.stlouisfed.org/legal/)及序列来源说明。
- 扩展池参考 [Nasdaq Trader](https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqtraded.txt) 和 [标普成分目录](https://github.com/datasets/s-and-p-500-companies)。历史报告只将该扩展池作为归档，不使用今天的股票名单回填过去的投资范围。

按目标选择一条命令。日常评分只需第一条。研究归档重建会请求大量数据，请确认许可、访问限额和磁盘空间。执行第二、三条后检查本地 `ai_v2/reports/inventory.csv`。缺失或无效记录应单独调查。

~~~powershell
python ai_v2/system.py sync
python tools/fetch_world.py --workers 1
python tools/fetch_world.py --archive --workers 1
~~~

第一条写入 `ai_v2/live/raw/`，供日常刷新使用。第二条获取预设研究序列，第三条额外覆盖扩展池与证券目录，供完整训练及跨源审计使用。后两条写入 `ai_v2/raw/` 并重建规范化清单，已有文件默认跳过。执行完整审计需要目录、比较序列和对应归档。上游数据会变化，不保证字节级复现。
