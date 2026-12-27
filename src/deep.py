"""Offline reconciliation of archived quotes. Only corroborated candidates can enter daily."""
import build as b
from pathlib import Path
import json
def run(sql):return b.run(sql)
def scalar(sql):return run(sql).fetchone()[0]
def require(ok,failure):
    if not ok:raise ValueError(failure)
def check_zero(sql,why):
    n=scalar(sql)
    require(n==0,(why,n))
def temp(name,sql):run(f"create or replace temp table {name} as {sql}")
table=b.table
view=b.view
weak="""amount is null or volume=0 or adj_factor is null
        or amount>volume*high*1.15 or amount<volume*low*.85"""
def sources():
    files=[str(x.as_posix()) for x in sorted(Path('raw/deep').rglob('*.csv')) if x.stem.isdigit()]
    temp('all_bs',f"""select * from baostock_audit union select right(code,6) as code,date::date as date,
       open::double,high::double,low::double,close::double,volume::bigint,amount::double,tradestatus::int
       from read_csv({files},header=true,all_varchar=true,nullstr=['','null','None'])""")
    check_zero("select count(*)-count(distinct(code,date)) from all_bs","conflicting BaoStock duplicates")
    table('baostock_audit','from all_bs order by code,date')
    for s in ('qq','sohu','sina'):
        temp(s,f"from 'stage/evidence/{s}.parquet'")
    table('reference_review',"""with z as (select d.code,d.date,d.close as prev_close,d.volume prev_volume,
       q.open::double o,q.high::double h,q.low::double l,q.close::double c,round(q.volume::double*100) v
       from daily d join 'stage/evidence/qlib.parquet' q using(code,date) where q.close>0 and q.volume>0
       and (greatest(abs(d.open-q.open),abs(d.close-q.close),abs(d.high-q.high),abs(d.low-q.low))>.0051
       or abs(d.volume-q.volume::double*100)>greatest(101,d.volume*.001)))
       select z.*,f.open fo,f.high fh,f.low fl,f.close fc,f.volume fv from z
       left join 'raw/daily.parquet' f on z.code=f.stock_code and z.date=f.date""")
    # Union includes missing sessions, including gaps where no primary bar ever existed.
    temp('wanted',f"""with alt as (
       select code,date from baostock_audit where volume>0 union select code,date from sohu where v>0
       union select code,date from qq where v>0 union select code,date from sina where v>0)
       select code,date from daily where {weak}
       union select code,date from reference_review
       union select code,date from alt anti join daily using(code,date) semi join coverage using(code)
       union select code,date from daily where code='600656' and date in ('1991-01-02','1992-01-02')
       union select t.code,t.date from daily t join baostock_audit a using(code,date)
          where t.date between '1995-01-01' and '1995-12-31' and a.volume>0 and abs(t.close-a.close)>.015""")
    def fields(alias,cols):
        return ','.join(f'{alias}.{c} as {alias}_{n}' for c,n in zip(cols,'ohlcvm'))
    def eq(a,t):
        return '('+' and '.join(f'abs({a}_{x}-{t}_{x})<.0051' for x in 'ohlc')+')'
    temp('comp',f"""select w.code,w.date,e.exchange,e.list_date,e.delist_date,
       d.source prior_source,d.adj_factor prior_factor,{fields('d','open high low close volume amount'.split())},
       a.trade_status,{fields('a','open high low close volume amount'.split())},
       {fields('r','ohlcv')},r.fo,r.fh,r.fl,r.fc,r.fv,
       {fields('q','ohlcv')},{fields('s','ohlcvm')},{fields('n','ohlcv')},
       ((a.close is not null)::int+(s.c is not null)::int+(n.c is not null)::int+(q.c is not null)::int+
         (r.c is not null)::int+(r.fc is not null)::int) as sources
       from wanted w join coverage e using(code) left join daily d using(code,date)
       left join baostock_audit a using(code,date) left join qq q using(code,date)
       left join sohu s using(code,date) left join sina n using(code,date)
       left join reference_review r using(code,date)""")
    table('cross_check',f"""with x as (select *,
       {eq('a','s')} and abs(a_v-s_v)<=100 and s_m>0 and abs(a_m-s_m)<=greatest(101,a_m*.002) as bs_sohu,
       {eq('a','q')} and abs(a_v-q_v)<=100 and q_v>0 as bs_qq,
       {eq('a','n')} and abs(a_v-n_v)<=100 and n_v>0 as bs_sina,
       {eq('a','r')} and abs(a_v-r_v)<=greatest(100,a_v*.00001) and
          greatest(abs(a_o-fo),abs(a_h-fh),abs(a_l-fl),abs(a_c-fc))<.0051
          and abs(a_v-fv)<=greatest(100,a_v*.00001) as bs_qlib_hf,
       {eq('q','s')} and abs(q_v-s_v)<=50 and q_v>0 as qq_sohu,
       a_l>0 and a_c between a_l and a_h and a_o between a_l and a_h and trade_status=1 and
          a_v>0 and a_m/a_v between a_l*.98 and a_h*1.02 as ba_valid,
       case when d_c is null then 1 else a_c/d_c end between .80 and 1.25 as same_unit
       from comp),y as (select *,case
         when date<list_date or date>=delist_date then 'outside_listing'
         when code='600656' and date in ('1991-01-02','1992-01-02') then 'mixed_scale'
         when ba_valid and same_unit and bs_qlib_hf then 'bs_confirmed'
         when ba_valid and same_unit and (bs_sohu or bs_qq or bs_sina) and
              (d_c is null or {eq('d','a')} or (bs_sohu and (bs_qq or bs_sina)) or (bs_qq and bs_sina) or d_v=0)
            then 'bs_confirmed'
         when qq_sohu and (d_c is null or d_v=0) and coalesce(trade_status,1)=1
              and (a_c is null or {eq('a','q')}) and s_m/q_v between q_l*.98 and q_h*1.02
              and (d_c is null or q_c/d_c between .8 and 1.25) then 'qq_sohu_confirmed'
         when d_m is null and d_v>0 and a_v=d_v and abs(s_v-a_v)<=50 and
              a_m>0 and s_m>0 and abs(a_m-s_m)<=50 and qq_sohu
              and a_m/d_v between q_l*.98 and q_h*1.02 then 'cash_only_unit_review'
         when prior_source is null then 'candidate_only'
         when not same_unit then 'unit_review' else 'keep_review' end as decision from x)
       select * from y order by code,date""")
    run("""update cross_check set decision='unconfirmed_session'
        where prior_source is null and not exists (select 1 from sessions s
        where s.exchange=cross_check.exchange and s.date=cross_check.date)""")
    temp('approved',"""select c.code,exchange,date,if(date<m.effective_date,m.old_code,c.code) as trade_code,
       if(decision='bs_confirmed',a_o,if(decision='qq_sohu_confirmed',q_o,d_o))::decimal(12,2) as open,
       if(decision='bs_confirmed',a_h,if(decision='qq_sohu_confirmed',q_h,d_h))::decimal(12,2) as high,
       if(decision='bs_confirmed',a_l,if(decision='qq_sohu_confirmed',q_l,d_l))::decimal(12,2) as low,
       if(decision='bs_confirmed',a_c,if(decision='qq_sohu_confirmed',q_c,d_c))::decimal(12,2) as close,
       if(decision='qq_sohu_confirmed',q_v,a_v) as volume,if(decision='qq_sohu_confirmed',s_m,a_m) as amount,
       decision as source,false as extended_volume,f.back_factor as adj_factor
       from cross_check c left join code_changes m on m.code=c.code
       asof left join adjustments f on c.code=f.code and c.date>=f.ex_date
       where decision in ('bs_confirmed','qq_sohu_confirmed','cash_only_unit_review')""")
    # New isolated bars must be in the same price units as adjacent sessions.
    temp('neighbors',"""select code,date,close,adj_factor from daily semi join approved using(code)
       anti join approved using(code,date) union all select code,date,close,adj_factor from approved""")
    temp('proposals',"""select a.*,p.close*p.adj_factor as prior,n.close*n.adj_factor as following
       from approved a asof left join neighbors p on p.code=a.code and a.date>p.date
       asof left join neighbors n on n.code=a.code and a.date<n.date""")
    table('cleaning_changes',"""select a.* exclude(prior,following),c.prior_source,c.d_o as prior_open,
       c.d_h prior_high,c.d_l prior_low,c.d_c prior_close,c.d_v prior_volume,c.d_m prior_amount,
       if(c.prior_source is null,'insert','update') as operation
       from proposals a join cross_check c using(code,date) where a.adj_factor>0 and
       ((c.prior_source is not null and (c.d_o,c.d_h,c.d_l,c.d_c,c.d_v,c.d_m) is distinct from
        (a.open,a.high,a.low,a.close,a.volume,a.amount)) or
          (c.prior_source is null and a.date<='2009-12-31' and (a.prior is not null or a.following is not null)
          and coalesce(a.close*a.adj_factor/a.prior,1) between .5 and 2
          and coalesce(a.close*a.adj_factor/a.following,1) between .5 and 2))
       order by a.code,a.date""")
    before=scalar('select count(*) from daily')
    table('daily',"""select * from daily anti join cleaning_changes using(code,date)
        union all select code,exchange,date,trade_code,open,high,low,close,volume,amount,source,extended_volume,adj_factor
           from cleaning_changes order by code,date""")
    require(scalar('select count(*) from daily')==before+scalar("select count(*) from cleaning_changes where operation='insert'"),'repair count')
    b.derived()
def enrichment():
    table('status_observations',"""with t as (select symbol,left(symbol,6) original_code,dt as valid_from,
       lead(dt,1,date '2026-10-22') over(partition by symbol order by dt) valid_until,is_st,halted,member
       from 'stage/evidence/states.parquet')
       select c.code,t.* exclude(member) from t left join code_changes a on a.old_code=t.original_code
       join coverage c on c.code=coalesce(a.code,t.original_code) where member order by c.code,valid_from""")
    table('status_history',"""with cuts as (select code,valid_from dt from status_observations
       union select code,valid_until dt from status_observations),
       intervals as (select code,dt,lead(dt) over(partition by code order by dt) until_dt from cuts)
       select i.code,i.dt as valid_from,i.until_dt as valid_until,
          if(count(distinct s.is_st)=1,bool_or(s.is_st),NULL) as is_st,
          if(count(distinct s.halted)=1,bool_or(s.halted),NULL) as halted,
          count(distinct s.is_st)>1 or count(distinct s.halted)>1 as conflict
       from intervals i join status_observations s on i.code=s.code and i.dt>=s.valid_from and i.dt<s.valid_until
       group by i.code,i.dt,i.until_dt order by 1,2""")
    table('st_intervals',"""select left(symbol,6) original_code,starts,ends from read_csv('stage/evidence/st.tsv',
       delim='\t',header=false,columns={'symbol':'VARCHAR','starts':'DATE','ends':'DATE'})""")
    table('name_history',"""select c.code,n.* from 'stage/evidence/names.parquet' n
       left join code_changes a on n.original_code=a.old_code join coverage c on c.code=coalesce(a.code,n.original_code)
       order by c.code,effective,source""")
    view('short_names',"""select * from name_history where source<>'szse_full' qualify
       row_number() over(partition by code,effective order by source='szse' desc,announced desc,new_name)=1""")
    table('industry_observations',"""with events as (
       select *, 'ADD' as action from 'stage/evidence/industry_initial.parquet' union all
       from 'stage/evidence/industry_changes.parquet'), t as (select *,lead(date,1,date '2026-10-23')
         over(partition by symbol,level,industry_code order by date,action desc) valid_until from events)
       select c.code,t.symbol,t.level,t.industry_code,t.date as valid_from,t.valid_until from t
       left join code_changes a on left(t.symbol,6)=a.old_code join coverage c on c.code=coalesce(a.code,left(t.symbol,6))
       where action='ADD' and valid_until>date order by c.code,t.level,t.date""")
    table('industry_history',"""with cuts as (select code,level,valid_from dt from industry_observations
       union select code,level,valid_until dt from industry_observations),
       intervals as (select code,level,dt,lead(dt) over(partition by code,level order by dt) until_dt from cuts)
       select i.code,i.level,i.dt as valid_from,i.until_dt as valid_until,
          if(count(distinct s.industry_code)=1,min(s.industry_code),NULL) as industry_code,
          count(distinct s.industry_code)>1 as conflict
       from intervals i join industry_observations s on i.code=s.code and i.level=s.level
           and i.dt>=s.valid_from and i.dt<s.valid_until
       group by i.code,i.level,i.dt,i.until_dt order by 1,2,3""")
    table('industry_labels',"""select level,industry_code,industry_name,industry_index,date as valid_from,
       lead(date,1,date '2026-10-23') over(partition by level,industry_code order by date) valid_until
       from (select *,lag(industry_name) over(partition by level,industry_code order by date) prev
         from 'stage/evidence/industry_catalog.parquet') where prev is distinct from industry_name""")
    table('trade_reference',"""select code,date,round(up_limit::double,2)::decimal(12,2) upper_price,
       round(down_limit::double,2)::decimal(12,2) lower_price,factor,volume>0 and close>0 traded
       from 'stage/evidence/qlib.parquet' semi join coverage using(code) order by code,date""")
    table('quote_differences',"""select d.code,d.date,d.open,d.high,d.low,d.close,d.volume,
       q.open as ref_open,q.high as ref_high,q.low as ref_low,q.close as ref_close,round(q.volume::double*100) ref_volume
       from daily d join 'stage/evidence/qlib.parquet' q using(code,date) where q.close>0 and q.volume>0
       and (greatest(abs(d.open-q.open),abs(d.close-q.close),abs(d.high-q.high),abs(d.low-q.low))>.0051
       or abs(d.volume-q.volume::double*100)>greatest(101,d.volume*.001)) order by 1,2""")
    check_zero('select count(*) from trade_reference anti join daily using(code,date) where traded','missing active comparison bars')
    for name in ['income','balance_items','financials','fundamentals','em_cashflow','em_balance','em_income']:
        pub='announce_date' if name=='income' else 'pub_date' if name in ('financials','fundamentals') else 'notice_date'
        period='stat_date' if pub=='pub_date' else 'report_date'
        boundary=f'greatest(f.{pub},f.effective_date-1)' if name in ('income','balance_items') else f'f.{pub}'
        view(name+'_pit',f"""select f.*,case when f.{pub}>=f.{period} and f.{pub}>=cal.first_session then s.date end available_from
           from {name} f join securities c using(code)
           join (select exchange,min(date) first_session from sessions group by exchange) cal using(exchange)
           asof left join sessions s on s.exchange=c.exchange and {boundary}<s.date""")
