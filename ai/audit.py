"""Release audit. Verify labels, per-fold boundaries, feature coverage, provenance and arithmetic."""
from common import *
def source_rows(c):
    mapping={}
    def group(names,role,how):
        for x in names.split():
            assert x not in mapping
            mapping[x]=(role,how)
    group('daily adjustments','价格及标签','成交时点、日线价量与历史因子，因子已对齐到 daily')
    group('coverage securities code_changes sessions','证券与日历','统一证券、退市样本、交易日映射。退市日期只在事后压力测试使用')
    group('index_daily market_sentiment','市场模型','全指数涨跌广度、主要指数收益、情绪基础量')
    group('selected_daily transfers cdr_daily','补充特征','原精选层交易经历、转板映射、存托凭证成交背景。没有混入个股目标')
    group('balance_items income fundamentals financials em_balance em_cashflow em_income','财报特征','经过对应 _pit 视图，公告后可用，按最新已知报告期对齐，保留有限有效期')
    group('valuation market_metrics daily_extras trade_reference','个股特征','估值、流通、换手和价格区间。按字段保留缺失')
    group('distributions dividend_history','个股特征','有公告日约束的历史除权分红')
    group('index_members name_history st_intervals status_history quant_st','个股特征','历史成分、名称、风险标记和状态。观察记录无公告时间时存在回填偏差')
    group('industry_history industry_labels','行业模型','按有效区间映射行业和行业名称，到档案结束后最多沿用 125 个市场日')
    group('stock_concept stock_industry','短期及自监督','只有 2026-11-20 快照，仅在快照后引入分类数量，尚无 60 日标签')
    group('close_snapshot spot_quotes','近期及自监督','参考前收、换手、估值补充。最新点只用于当下计算和去噪任务')
    group('lhb lhb_seats limit_up suspensions','事件特征','交易日聚合，次一市场日后使用，有限时效')
    group('bar_alerts','研究池过滤','仅筛除信号日有警报的股票。警报源于修订后的历史数据')
    group('baostock_audit repairs cleaning_changes cross_check factor_audit quote_differences reference_review source_differences',
          '行情质量证据','价格核验、已采纳修订或分歧审查。事后修订标识不作为预测因子')
    group('financial_variants industry_observations status_observations','冲突处理','通过上游去重或冲突留空生成正式表，原始重复版本不训练第二次')
    group('gap_audit gaps','日历质量证据','检查单股内部缺口与停牌。跨未来区间的长度不允许作为输入')
    tables=c.execute("select table_name from duckdb_tables() where not temporary order by 1").fetchall()
    rows=[]
    for (name,) in tables:
        count=c.execute('select count(*) from "'+name+'"').fetchone()[0]
        role,how=mapping.get(name,('待核实','尚未登记'))
        rows.append(dict(表=name,记录数=count,用途=role,口径=how))
    assert set(mapping)=={v[0] for v in tables},set(mapping)^{v[0] for v in tables}
    import duckdb
    with duckdb.connect(str(ROOT/'raw/quant.duckdb'),read_only=True,config={'enable_external_access':'false'}) as ref:
        for x in ['factor_daily','st_notice','st_pledge','st_forecast']:
            val=ref.execute('select count(*) from main.'+x).fetchone()[0]
            rows.append(dict(表='quant.'+x,记录数=val,用途='补充特征',口径='仅选历史量价因子或具有可核对日期的事件字段'))
    csvout(REP/'sources.csv',rows)
    return len(tables)
def run():
    d,o,t,s=panel();n=len(t)
    assert n==o[-1] and len(d)==len(o)-1 and np.all(np.diff(o)>0)
    assert arr('X').shape==(len(t),len(get(CACHE/'features.json')))
    with db() as c:
        N=source_rows(c)
        assert c.execute('select count(*) from daily').fetchone()[0]==n
        assert c.execute('select sum(sessions_absent) from gaps').fetchone()[0]==c.execute('select count(*) from gap_audit').fetchone()[0]
        assert c.execute('select count(*) from daily d join cleaning_changes c using(code,date) where d.close<>c.close or d.volume<>c.volume').fetchone()[0]==0
        for a,b in [('income','announce_date'),('em_balance','notice_date'),('em_cashflow','notice_date'),('em_income','notice_date'),
             ('balance_items','notice_date'),('financials','pub_date'),('fundamentals','pub_date')]:
            assert c.execute(f'select count(*) from {a}_pit where available_from<={b}').fetchone()[0]==0
        assert c.execute("select count(*) from daily d join code_changes a using(code) where d.trade_code<>if(date<a.effective_date,a.old_code,d.code)").fetchone()[0]==0
    folds=[]
    for tag,_,_ in FOLDS:
        l,r=bounds(tag)
        path=MODELS/tag
        for kind in ['up','rank','risk','market','sector','temporal','tabular','fusion']:
            if tag=='seed' and kind=='fusion':continue
            stats=get(path/(kind+'.json'))
            ending=stats.get('last_outcome',d[l-1])
            if tag!='final':assert ending<d[l]
            size=stats.get('n_train',stats.get('rows'))
            if kind in ['up','risk','rank']:
                ix=np.isfinite(arr('target_rank')[:o[l-H]])
                assert ix.sum()==size
            if kind in ['temporal','tabular']:assert size==o[l]
            if kind=='fusion':
                assert np.isclose(sum(stats['weights']),1.) and min(stats['weights'])>0
            folds.append(dict(阶段=tag,模块=kind,训练行数=size,训练结果或自监督输入上限=ending,预测起点=d[l] if l<len(d) else '部署'))
    csvout(REP/'splits.csv',folds)
    x=arr('X');count=np.zeros(x.shape[1],'int64');mature=np.zeros_like(count)
    seen=arr('entry')
    for i in range(0,len(t),100000):
        sl=slice(i,i+100000)
        ok=x[sl]!=-128
        count+=ok.sum(0);mature+=ok[seen[sl]&(t[sl]+60<len(d))].sum(0)
    cols=get(CACHE/'features.json')
    cov=[dict(feature=k,total=int(c),trainable_60d=int(a),latest=int(z))
         for k,c,a,z in zip(cols,count,mature,(x[o[-2]:]!=-128).sum(0))]
    csvout(REP/'features.csv',cov)
    assert min(count)>0
    for name in ('concepts','classifications'):
        pos=cols.index(name)
        assert (x[:o[d.searchsorted('2026-11-20')+1],pos]==-128).all()
    assert not np.isfinite(arr('y60')[o[-61]:]).any()
    m=get(REP/'evaluation.json')
    main=m['primary']['system']
    def read(file):
        with (REP/file).open(encoding='utf-8-sig') as fp:return list(csv.DictReader(fp))
    periods=[r for r in read('periods.csv') if r['group']=='system' and r['offset']=='0']
    holds=read('positions.csv')
    assert all(a['exit']<b['entry'] for a,b in zip(periods,periods[1:]))
    assert len(periods)==main['periods']
    for row in periods:
        h=[v for v in holds if v['signal']==row['signal']]
        assert len(h)==int(row['n'])==len(set(r['code'] for r in h))
        val=np.mean([float(z['gross'])-.003*int(z['entered']) for z in h])
        assert abs(val-float(row['net']))<2e-6
    forecasts=read('latest.csv')
    assert len(forecasts)==len(set(z['代码'] for z in forecasts))==get(REP/'latest.json')['active']
    for z in forecasts:
        if not z['综合分']:continue
        assert 0<=float(z['上涨概率'])<=1 and 0<=float(z['触及负10%概率'])<=1
        assert abs(sum(float(z[k+'贡献']) for k in ('上涨','排名','风险','行业'))-float(z['综合分']))<5e-6
    a=dict(passed=True,db_tables=N,features=len(cols),mature_features=int((mature>0).sum()),rows=n,
        securities=len(np.unique(s)),mature_STOCK_targets=int(np.isfinite(arr('target_rank')).sum()),
        supervised_final_signals={str(h):str(d[-h-1]) for h in [5,20,60]},holdings=len(holds),rebalance_periods=len(periods),
        recent_features=[cols[i] for i in np.flatnonzero(mature==0)],snapshot=str(d[-1]),
        last_five_years=int(n-o[d.searchsorted(str(int(d[-1][:4])-4)+'-01-01')]))
    put(REP/'audit.json',a);log('audit passed',a)
if __name__=='__main__':run()
