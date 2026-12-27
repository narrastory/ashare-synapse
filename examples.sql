-- 在 data/ashare.duckdb 中执行，可直接使用 6 位文本代码。
-- 查看每个市场的样本数、时间范围和数据量
SELECT exchange, is_delisted, count(*) AS stocks, sum(bars) AS bars,
       min(first_date) AS start_date, max(last_date) AS end_date
FROM coverage
GROUP BY ALL ORDER BY exchange, is_delisted;

-- 单只股票按交易日的原价和复权价。前复权以本快照最后一次可用因子为基准。
SELECT date, code, trade_code, open, high, low, close, volume, amount,
       round(close_qfq, 4) AS close_qfq, round(close_hfq, 4) AS close_hfq
FROM adjusted_daily
WHERE code='600519' AND date >= DATE '2025-01-01'
ORDER BY date DESC LIMIT 20;

-- 按当时的股票代码查历史，避免使用现行代码作展示
SELECT code, trade_code, date, close FROM daily
WHERE trade_code='833819' ORDER BY date DESC LIMIT 5;

-- 单日横截面。coverage.name 是快照简称，不能用来判定历史 ST 状态。
SELECT d.code, d.date, c.name AS snapshot_name, d.close, d.volume, d.amount,
       v.turn, v.pe_ttm, v.is_st, v.circ_mv
FROM daily d JOIN coverage c USING(code) LEFT JOIN valuation v USING(code,date)
WHERE d.date=DATE '2024-12-31' ORDER BY d.amount DESC LIMIT 20;

-- 除权除息日的收益用因子还原。先取上一个实际有成交的交易日，再截取研究区间。
WITH prices AS (
    SELECT code,date,close*adj_factor AS px FROM daily
    WHERE code='000001' AND volume>0
), returns AS (
    SELECT code,date,px/lag(px) OVER(PARTITION BY code ORDER BY date)-1 AS ret FROM prices
)
SELECT * FROM returns WHERE date>=DATE '2024-01-01' ORDER BY date DESC LIMIT 20;

-- 只查历史上某个日期之前已披露的利润表。公告可能经过更正，源表并非完整的历次版本。
SELECT code, report_date, notice_date, TOTAL_OPERATE_INCOME, PARENT_NETPROFIT
FROM em_income_pit
WHERE code='600519' AND available_from <= DATE '2025-01-01'
ORDER BY report_date DESC,notice_date DESC LIMIT 8;

-- 检查缺口与最近一个交易日未出现的在市股
SELECT * FROM gaps WHERE code='000001' ORDER BY sessions_absent DESC LIMIT 10;
SELECT * FROM latest_absences ORDER BY code;

-- 有证据支持的实际新增日线，以及每次变动的前后值
SELECT code,date,operation,prior_close,close,prior_volume,volume,prior_amount,amount,source
FROM cleaning_changes ORDER BY date DESC,code LIMIT 15;
SELECT classification,count(*) AS missing_sessions FROM gap_audit
GROUP BY classification ORDER BY missing_sessions DESC;

-- 研究视图排除了仍带警报的记录。先标明跨度以免把多日收益当作单日收益。
WITH t AS (
    SELECT d.code,d.date,d.close_hfq,s.session_no FROM research_adjusted d
    JOIN sessions s USING(exchange,date) WHERE d.code='000001'
)
SELECT date,session_no-lag(session_no) OVER w AS elapsed_sessions,
       close_hfq/lag(close_hfq) OVER w-1 AS holding_return
FROM t WINDOW w AS (ORDER BY date) ORDER BY date DESC LIMIT 10;

-- 以历史当日有效的状态与行业归类，保留未知或冲突项
SELECT h.code,h.date,h.is_st,h.last_observed_name,i.industry_code,i.conflict,
       n.industry_name FROM historical_status h
LEFT JOIN industry_history i ON i.code=h.code AND i.level=1
  AND h.date>=i.valid_from AND h.date<i.valid_until
LEFT JOIN industry_labels n ON i.industry_code=n.industry_code AND n.level=i.level
  AND h.date>=n.valid_from AND h.date<n.valid_until
WHERE h.code='600519' AND h.date=DATE '2025-06-30';

-- 仅使用有已知公告日期且已到保守可用日的记录
SELECT code,report_date,announce_date,effective_date,available_from,revenue,net_profit
FROM income_pit WHERE code='600519' AND available_from<=DATE '2025-05-06'
ORDER BY report_date DESC LIMIT 4;
