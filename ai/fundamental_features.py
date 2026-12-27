"""As-of alignment, event calendars, supplementary price feeds. No today-only membership backcasts."""
from common import *
from bars import roll

def make():
    c=db();setup(c)
    d,o,t,i=panel();N=len(arr('codes'));D=len(d);n=len(t)
    data={};keys=[];cols=CACHE/'cols'
    def pack(k,v,s=1):
        a=fixed(v,s)
        assert len(a)==n and k not in keys,k
        np.save(cols/(k+'.npy'),a)
        keys.append(k)
        data[k]=dict(observations=int(np.sum(a!=-128)),latest=int(np.sum(a[o[-2]:]!=-128)))
    def lookup(src,sql,fields,ttl=0,age=False,delay=0):
        # Most recently released observation at or before t. Do not backfill observations.
        q=c.execute(f"""select t,i,a.* exclude(code,date) from ({sql}) a join tickers using(code)
            join cal using(date) order by t,i""").fetchnumpy()
        ix=np.full((D,N),-1,'i')
        rows=q['t']+delay;valid=rows<D
        assert len(rows)>0,src
        ix[rows[valid],q['i'][valid]]=np.flatnonzero(valid)
        if ttl:np.maximum.accumulate(ix,axis=0,out=ix)
        pos=ix[t,i];del ix
        delta=t-rows[pos]
        ok=(pos>=0)&(delta<=ttl)
        assert np.all(delta[ok]>=0)
        if age:pack(src+'_age',np.where(ok,delta,np.nan),120)
        for name,scale in fields.items():
            v=np.ma.filled(q[name].astype('f'),np.nan)[pos]
            v[~ok]=np.nan
            pack(name,v,scale)
        log(src,len(rows),'rows',int(ok.sum()),'aligned')
    lookup('valuation',"""select code,date,1/nullif(pe_ttm,0) as earning_yield,1/nullif(pb_mrq,0) as book_yield,
        1/nullif(ps_ttm,0) as sales_yield,ln(nullif(circ_mv,0)/1e10) log_mv,turn as turnover_v,
        is_st::float as st_v from valuation""",dict(earning_yield=.09,book_yield=.8,sales_yield=1.2,log_mv=2.5,turnover_v=6,st_v=1),12)
    lookup('market_metrics',"""select code,date,turnover as turnover_m,ln(nullif(float_share,0)/1e9) shares from market_metrics""",
           dict(turnover_m=6,shares=2),3)
    lookup('daily_extras',"""select code,date,volume_ratio as vr,dv_ttm as div_yield,
        free_share/nullif(total_share,0) free_ratio,turnover_rate_f as turn_free from daily_extras""",
           dict(vr=2,div_yield=4,free_ratio=.7,turn_free=8))
    lookup('trade_reference',"""select q.code,q.date,(d.close/q.upper_price-1) upper_gap,(d.close/q.lower_price-1) lower_gap
        from trade_reference q join daily d using(code,date) where q.traded and q.upper_price>0 and q.lower_price>0""",
           dict(upper_gap=.18,lower_gap=.18))
    lookup('close_snapshot',"""select code,date,open/nullif(preclose,0)-1 open_ref from close_snapshot where volume>0""",
           dict(open_ref=.04))
    lookup('spot_quotes',"""select code,date,turn_pct as spot_turn,1/nullif(pb,0) spot_bp
        from spot_quotes where provider='qq'""",dict(spot_turn=6,spot_bp=.8))
    for name,period,expr,fields in [
        ('financials','stat_date','FN1 as eps, FN6 as roe_tdx, FN7 as cash_ps, FN159 as current_ratio, FN175 as asset_turn',
          dict(eps=1.5,roe_tdx=15,cash_ps=2,current_ratio=3,asset_turn=1)),
        ('income','report_date','revenue_yoy rev_growth, net_profit_yoy profit_growth, roe_ann as roe_i, gross_margin as gross_i',
          dict(rev_growth=40,profit_growth=90,roe_i=18,gross_i=45)),
        ('balance_items','report_date','cash/nullif(total_cur_liab,0) cash_ratio,receivable/nullif(cash,0) ar_cash',
          dict(cash_ratio=1.5,ar_cash=2)),
        ('fundamentals','stat_date','roe as roe_f,net_profit_margin margin_f,yoy_asset as asset_growth,yoy_eps as eps_growth',
          dict(roe_f=.16,margin_f=.25,asset_growth=.5,eps_growth=.9)),
        ('em_income','report_date','PARENT_NETPROFIT/nullif(TOTAL_OPERATE_INCOME,0) as margin_em, TOTAL_OPERATE_COST/nullif(TOTAL_OPERATE_INCOME,0) as cost_rate',
          dict(margin_em=.22,cost_rate=1.5)),
        ('em_balance','report_date','TOTAL_LIABILITIES/nullif(TOTAL_ASSETS,0) leverage,INVENTORY/nullif(TOTAL_ASSETS,0) inventory_pct,MONETARYFUNDS/nullif(TOTAL_ASSETS,0) cash_assets',
          dict(leverage=.65,inventory_pct=.35,cash_assets=.4)),
        ('em_cashflow','report_date','NETCASH_OPERATE/nullif(abs(SALES_SERVICES),0) operating_cf, NETCASH_INVEST/nullif(abs(SALES_SERVICES),0) investing_cf',
          dict(operating_cf=.4,investing_cf=.6))]:
        # Keep latest known accounting period, even if an older one is revised later.
        sql=f"""with z as (select *,max({period}) over(partition by code order by available_from
          range between unbounded preceding and current row) as newest from {name}_pit where available_from is not null)
          select code,available_from as date,{expr} from z where {period}=newest"""
        lookup(name,sql,fields,380,name=='em_income')
    lookup('distributions',"""select code,ex_date as date,max(cash_per10) cash10,
        max(coalesce(bonus_per10,0)+coalesce(transfer_per10,0)) stock10 from distributions
        where ex_date is not null and notice_date<=ex_date group by code,ex_date""",dict(cash10=6,stock10=6),250,True)
    lookup('dividend_history',"""select code,ex_date as date,max(dps) as last_dps from dividend_history
        where plan_date<=ex_date group by 1,2""",dict(last_dps=.6),250)
    # Calendar intervals mapped to observed bars only.
    def interval(sql,endfill=0,dtype='f',missing=np.nan):
        a=np.full((D,N),missing,dtype)
        for code,first,last,x in c.execute(f"select i,q.* exclude(code) from ({sql}) q join tickers using(code) order by i,2").fetchall():
            if x is not None:
                left,right=d.searchsorted([str(first),str(last)])
                if endfill and str(last)=='2026-10-23':right=min(D,right+endfill)
                a[left:right,code]=x
        return a[t,i]
    st=interval("select code,valid_from,valid_until,is_st from status_history")
    pack('st_status',st)
    pack('halt_status',interval("select code,valid_from,valid_until,halted from status_history"))
    pack('st_ref',interval("""select coalesce(a.code,h.original_code) as code,starts,ends+1 as last,1 as value
           from st_intervals h left join code_changes a on a.old_code=h.original_code"""))
    lookup('quant_st','select code,date,1 as st_quant from quant_st',dict(st_quant=1))
    lookup('short_names',"""select code,effective as date,contains(upper(new_name),'ST')::int name_st
        from short_names where announced is null or announced<=effective""",dict(name_st=1),500,True)
    for level in [1,2]:
        industry=interval(f"""select code,valid_from,valid_until,substr(industry_code,2)::integer as sector
             from industry_history where not conflict and level={level}""",125,'i',-1)
        save('sector'+str(level),industry)
    # Positive flags do not extend beyond the next published component list.
    for index in ['HS300','ZZ500']:
        pack(index,interval(f"""with dates as (select date,lead(date,1,date+40) over(order by date) as endd
        from (select distinct date from index_members where index_code='{index}'))
        select code,date+1,endd+1,1 as value from index_members join dates using(date) where index_code='{index}'"""))
    lookup('selected_daily',"""select coalesce(a.code,h.code) as code,max(date) as date,count(*) as selected_exposure
       from selected_daily h left join transfers a on a.old_code=h.code group by 1""",dict(selected_exposure=130),1500,False,1)
    lookup('stock_concept',"""select code,as_of as date,count(distinct concept_code) concepts from stock_concept
       group by 1,2""",dict(concepts=20),125,False,1)
    lookup('stock_industry',"""select code,as_of as date,count(*) as classifications from stock_industry
       group by 1,2""",dict(classifications=5),125,False,1)
    # Public events enter with an extra session of delay.
    lookup('limit_up',"""select 代码 as code,日期::date as date,1 as limit_event from limit_up group by 1,2""",dict(limit_event=1),10,True,1)
    lookup('lhb',"""select 代码 as code,上榜日::date as date,avg(龙虎榜净买额/nullif(市场总成交额,0)) as lhb_net from lhb group by 1,2""",
           dict(lhb_net=.12),10,True,1)
    lookup('lhb_seats',"""select 代码 as code,上榜日::date as date,count(distinct 营业部代码) as seat_count,
        avg(净额/nullif(市场总成交额,0)) as seat_net from lhb_seats group by 1,2""",dict(seat_count=12,seat_net=.03),10,False,1)
    lookup('suspensions',"""select code,start_time::date as date,1 as suspension_event from suspensions group by 1,2""",
           dict(suspension_event=1),45,False,1)
    # Only physical tables and selected non-forward fields from the external DuckDB.
    import duckdb
    qdb=duckdb.connect(str(ROOT/'raw/quant.duckdb'),read_only=True,config={'enable_external_access':'false','threads':4})
    for tab,expr,fields,ttl,delay in [
      ('factor_daily','date,beta_60 as beta,turnover_20 as turn20,amihud_20 as illiq_q',dict(beta=1.8,turn20=6,illiq_q=.1),0,0),
      ('st_notice','notice_date as date,1 as risk_notice',dict(risk_notice=1),45,1),
      ('st_forecast','notice_date as date,sign("upper") as forecast_sign',dict(forecast_sign=1),100,1),
      ('st_pledge','trade_date as date,ratio as pledge_ratio',dict(pledge_ratio=55),30,1)]:
        import pyarrow as pa
        assert qdb.execute('select count(*) from duckdb_tables() where table_name=?',[tab]).fetchall()[0][0]==1
        q=qdb.sql(f"select right(code,6) as code,{expr} from main.{tab}").to_arrow_table()
        c.execute('select 1').fetchall()
        c.register('sourceframe',q)
        lookup(tab,"select code,date,"+','.join(f"avg({k}) as {k}" for k in fields)+" from sourceframe group by 1,2",fields,ttl,False,delay)
        c.unregister('sourceframe')
    qdb.close()
    put(CACHE/'aux.json',keys)
    put(REP/'feature_coverage.json',data)
    c.close()
    log('auxiliary done',len(keys))
if __name__=='__main__':make()
