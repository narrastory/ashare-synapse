"""Build a portable DuckDB database (no runtime links to raw files) and Parquet extracts."""
from prepare import *
import time
target=Path('data/ashare.duckdb')
tmp=Path('stage/ashare_build.duckdb')
def bind(connection):
    global db,run
    db=connection
    run=db.execute
    run("set preserve_insertion_order=false")
def table(name,sql):
    t=time.time()
    run(f'create or replace table {name} as {sql}')
    print(name,run(f'select count(*) from {name}').fetchone()[0],round(time.time()-t,2),'s',flush=True)
def view(name,sql):
    run(f'create or replace view {name} as {sql}')
def csv_out(sql,filename):
    with open('reports/'+filename,'w',encoding='utf-8-sig',newline='') as f:
        cur=run(sql)
        w=csv.writer(f)
        w.writerow([x[0] for x in cur.description])
        while rows:=cur.fetchmany(4000): w.writerows(rows)
def export(name):
    path=Path('data/'+name+'.parquet')
    run(f"copy {name} to '{path.as_posix()}.part' (format parquet, compression zstd, row_group_size 65536)")
    Path(str(path)+'.part').replace(path)

def main_tables():
    table('securities',"from 'stage/stock.parquet' order by code")
    table('code_changes',"from 'stage/aliases.parquet' order by code")
    table('transfers',"from 'stage/transfers.parquet' order by code")
    table('source_differences',"from 'stage/diff_*.parquet' order by code,ymd,src")
    # Use one provider for the entire factor series per code so scales are never mixed.
    table('adjustments',"""with all_factors as (
        select right(code,6) code, date ex_date,back_factor::double back_factor,'quant' as source, 1 as priority
          from 'stage/quant_adj_factor.parquet'
        union all select stock_code,ex_date::date,back_factor::double,'hf',2 from 'raw/adj_factor.parquet'
        union all select code,ex_date,back_factor,'sina',3 from 'stage/sina_factor.parquet')
        select * exclude(priority) from all_factors semi join securities using(code)
        where back_factor>0 qualify priority=min(priority) over(partition by code) order by code,ex_date""")
    run("""create or replace temp view first_pass as
       select code,ymd,o,h,l,c,volume,nullif(amount,0)::double as amount, extended_volume, 'tdx' as source
         from 'stage/tdx.parquet'
       union all select code,ymd,o,h,l,c,volume,amount,false,'sina'
         from source_differences where src='sina' and tdx_close is null""")
    table('baostock_audit',"""select right(code,6) as code,date::date as date,open::double as open,
       high::double as high,low::double as low,close::double as close,volume::bigint as volume,
       amount::double as amount,tradestatus::int as trade_status from read_csv('raw/baostock/*.csv',
          header=true,all_varchar=true,nullstr=['','null','None']) order by 1,2""")
    table('repairs',"""with bs as (
         select code, strftime(date,'%Y%m%d')::uint32 as ymd, round(open*100)::int as o,
            round(high*100)::int as h,round(low*100)::int as l,round(close*100)::int as c,volume,amount
         from baostock_audit where trade_status=1 and volume>0 and amount>0 and low>0
             and open between low and high and close between low and high
             and amount/volume between low*0.85 and high*1.15 and date<'2004-01-01')
       select b.*,a.source as prior_source,a.c as prior_close_fen,a.volume as prior_volume
       from bs b left join first_pass a using(code,ymd)
       where a.code is null or a.source='sina' or
           (a.amount is null and a.o=b.o and a.h=b.h and a.l=b.l and a.c=b.c)
       order by code,ymd""")
    run("""create or replace temp view rawbars as
         select a.* from first_pass a anti join repairs b using(code,ymd)
         union all select code,ymd,o,h,l,c,volume,amount,false,'baostock' from repairs""")
    run("""create or replace temp view bars as
       select code,make_date((ymd//10000)::int,((ymd//100)%100)::int,(ymd%100)::int) as date,
              (o/100)::decimal(12,2) as open,(h/100)::decimal(12,2) as high,
              (l/100)::decimal(12,2) as low,(c/100)::decimal(12,2) as close,
              volume,amount,source,extended_volume from rawbars""")
    table('selected_daily',"""select b.* from bars b where (starts_with(code,'92') or starts_with(code,'83'))
           and date<'2021-11-15' order by code,date""")
    table('cdr_daily',"select b.* from bars b join securities s using(code) where s.security_type='CDR' order by code,date")
    run("""create or replace temp view listed as
       select b.code,s.exchange,b.date,if(b.date<m.effective_date,m.old_code,b.code) as trade_code,
              b.* exclude(code,date)
       from bars b join securities s using(code) left join code_changes m using(code)
       where security_type='A' and (s.exchange<>'BJ' or b.date>='2021-11-15')""")
    table('daily',"""select p.*, f.back_factor as adj_factor
       from listed p asof left join adjustments f on p.code=f.code and p.date>=f.ex_date
       order by p.code,p.date""")
    derived()
    table('index_daily',"""select code,make_date((ymd//10000)::int,((ymd//100)%100)::int,(ymd%100)::int) as date,
       (o/100)::decimal(14,2) as open,(h/100)::decimal(14,2) as high,(l/100)::decimal(14,2) as low,
       (c/100)::decimal(14,2) as close,volume as volume_raw,amount::double as amount_raw
       from 'stage/indices.parquet' order by code,ymd""")
    run('checkpoint')
    for t in ['daily','coverage','adjustments','code_changes','index_daily']:export(t)

def derived():
    table('sessions',"""select exchange,date,count(*) as symbols, countif(volume>0) as traded,
       row_number() over(partition by exchange order by date) as session_no
       from daily group by exchange,date order by exchange,date""")
    table('coverage',"""with g as (
         select code,min(date) as first_date,max(date) as last_date,count(*) as bars,
            countif(amount is null)::bigint as missing_amount, countif(volume=0)::bigint as zero_volume,
            countif(adj_factor is null)::bigint as missing_factor,countif(source not in ('tdx','tdx_day'))::bigint as supplemented
         from daily group by code)
       select s.*,g.* exclude(code),f.source as factor_source,
              (e.session_no-b.session_no+1)-g.bars as internal_absences,
              greatest(first_date-list_date,0) as start_delay_days,
              first_date<list_date as starts_before_list
       from securities s left join g using(code)
       left join (select code,arg_max(source,ex_date) as source from adjustments group by code) f using(code)
       left join sessions b on s.exchange=b.exchange and first_date=b.date
       left join sessions e on s.exchange=e.exchange and last_date=e.date
       where s.security_type='A' order by s.code""")
    table('gaps',"""with seq as (
       select d.code,d.exchange,d.date,s.session_no,lag(s.session_no) over w as prior_no,lag(d.date) over w as prior_date
       from daily d join sessions s using(exchange,date) window w as (partition by d.code order by d.date))
       select code,exchange,prior_date,date as next_date,session_no-prior_no-1 as sessions_absent
       from seq where session_no>prior_no+1 order by code,date""")
    view('adjusted_daily',"""select d.*,
       open*adj_factor as open_hfq,high*adj_factor as high_hfq,low*adj_factor as low_hfq,close*adj_factor as close_hfq,
       open*adj_factor/last_factor as open_qfq,high*adj_factor/last_factor as high_qfq,
       low*adj_factor/last_factor as low_qfq,close*adj_factor/last_factor as close_qfq
       from daily d join (select code,arg_max(adj_factor,date) as last_factor from daily group by code) f using(code)""")

def other_tables():
    table('valuation',"""select stock_code as code,date::date as date,turn,pe_ttm,pb_mrq,ps_ttm,is_st,circ_mv
        from 'raw/valuation.parquet' order by code,date""")
    table('market_metrics',"""select right(q.code,6) as code,date,turnover,float_share,trade_status
        from 'stage/quant_daily_bar.parquet' q semi join securities s on right(q.code,6)=s.code order by 1,2""")
    table('daily_extras',"""select left(code,6) as code,date,prev_close,quote_rate,high_limit,low_limit,
        turnover_rate,turnover_rate_f,volume_ratio,pe,pe_ttm,pb,ps,ps_ttm,dv_ratio,dv_ttm,
        total_share,float_share,free_share,total_mv,circ_mv from 'stage/price_extras.parquet'
        qualify row_number() over(partition by code,date order by total_mv desc nulls last,turnover desc,pe desc,
        hash(prev_close,quote_rate,high_limit,low_limit,turnover_rate,turnover_rate_f,volume_ratio,pe,pe_ttm,pb,ps,
          ps_ttm,dv_ratio,dv_ttm,total_share,float_share,free_share,total_mv,circ_mv))=1 order by 1,2""")
    table('fundamentals',"""select stock_code as code,try_cast(pub_date as date) as pub_date,
        stat_date::date as stat_date,* exclude(stock_code,pub_date,stat_date)
        from 'raw/fundamentals.parquet' order by 1,3""")
    for src,name in [('financial_report','income'),('fin_extra','balance_items'),('dividend','dividend_history')]:
        table(name,f"""select right(a.code,6) as code,a.* exclude(code) from 'stage/quant_{src}.parquet' a
              semi join securities s on right(a.code,6)=s.code order by 1,2""")
    # Preserve every version for keys with multiple source records. Keep only
    # values shared by all versions in the one-row-per-period analysis table.
    run("""create or replace temp view cw_raw as with t as (select code,stat_date,
       try_strptime(lpad(FN314::integer::varchar,6,'0'),'%y%m%d')::date as announced,
       * exclude(code,stat_date) from 'stage/cw.parquet')
       select code,stat_date,if(announced>=stat_date,announced,NULL) as pub_date,* exclude(code,stat_date,announced) from t""")
    run("""create or replace temp table repeated as select code,stat_date from cw_raw
           group by code,stat_date having count(*)>1""")
    table('financial_variants',"select * from cw_raw semi join repeated using(code,stat_date)")
    cols=run("select * from financial_variants limit 0").description[2:]
    shared=','.join(f'if(min({k})=max({k}) and count({k})=count(*),min({k}),null) as {k}' for k,*_ in cols)
    table('financials',f"""select * from cw_raw anti join repeated using(code,stat_date)
           union all select code,stat_date,{shared} from financial_variants group by code,stat_date""")
    csv_out("""select code,stat_date,count(*) as source_rows,count(distinct hash(v)) as variants,
      min(fn337) as min_fn337,max(fn337) as max_fn337,min(fn358) as min_fn358,max(fn358) as max_fn358,
      min(fn359) as min_fn359,max(fn359) as max_fn359 from financial_variants v
      group by code,stat_date order by code,stat_date""",'financial_duplicates.csv')
    table('distributions',"""select security_code as code,security_name_abbr as name,report_date::date as report_date,
       plan_notice_date::date as plan_date,notice_date::date as notice_date,equity_record_date::date as record_date,
       ex_dividend_date::date as ex_date,assign_progress as progress,impl_plan_profile as plan_text,
       bonus_ratio as bonus_per10,it_ratio as transfer_per10,pretax_bonus_rmb as cash_per10,total_shares
       from 'stage/bonus.parquet' order by 1,3""")
    table('index_members',"""select upper(replace(index_code,'.','')) as index_code,date,
       right(code,6) as code from 'stage/quant_index_member.parquet' order by 1,2,3""")
    table('market_sentiment',"from 'stage/quant_market_sentiment.parquet' order by 1")
    table('suspensions',"""select security_code as code,security_name_abbr as name,
            suspend_start_time::timestamp as start_time, suspend_end_time::timestamp as end_time,
            suspend_reason as reason,suspend_expire as duration_text,predict_resume_date::date as expected_resume_date
            from 'stage/suspensions.parquet' order by code,start_time""")
    view('latest_absences',"""select c.code,c.exchange,c.name,c.last_date,s.start_time,s.end_time,s.reason,
          s.expected_resume_date from coverage c cross join (select max(date) as asof_date from daily) d
          left join suspensions s on c.code=s.code and s.start_time::date<=d.asof_date
              and coalesce(s.end_time::date,d.asof_date)>=d.asof_date
          where not c.is_delisted and c.last_date<d.asof_date""")
    for name in ('cashflow','balance','income'):
        table('em_'+name,f"""select a.* from 'stage/em_{name}.parquet' a
                 semi join coverage s using(code) order by code,report_date""")
    for src in ['stock_concept','stock_industry']:
        table(src,f"""select stock_code as code,* exclude(stock_code,as_of),as_of::date as as_of from 'raw/{src}.parquet'""")
    for src,name in [('lhb/detail_*','lhb'),('lhb/seat_*','lhb_seats'),('limit/*','limit_up')]:
        table(name,f"from read_parquet('raw/{src}.parquet',union_by_name=true)")
    run('checkpoint')
    export('distributions')
    export('financials')

def audit():
    results={}
    for t in ['daily','index_daily','valuation','market_metrics','daily_extras','adjustments','selected_daily']:
        d='ex_date' if t=='adjustments' else 'date'
        count,stocks,start,end,dup=run(f"""select count(*),count(distinct code),min({d}),max({d}),
                 count(*)-count(distinct (code,{d})) from {t}""").fetchone()
        results[t]=dict(rows=count,codes=stocks,start=start,end=end,duplicate_keys=dup)
        if dup:raise ValueError((t,'duplicate keys',dup))
    for label,sql in {
       'uncovered':'select count(*) from coverage where bars is null',
       'price_errors':"""select count(*) from daily where open is null or close is null or low is null or high is null
           or low<=0 or close not between low and high or open not between low and high or volume<0 or amount<0""",
       'unmatched_gaps':"""select count(*) from coverage c left join (select code,sum(sessions_absent) n from gaps group by 1) g
          using(code) where c.internal_absences<>coalesce(g.n,0)""",
       'duplicate_trade_codes':"select count(*)-count(distinct (trade_code,date)) from daily",
       'other_types':"select count(*) from daily anti join coverage using(code)"
    }.items():
        results[label]=run(sql).fetchone()[0]
        if results[label]:raise ValueError((label,results[label]))
    results['listed'],results['delisted'],results['n_missing_amt'],results['n_zero_volume'],results['n_no_adj'],results['supplemented']=run(
      """select countif(not is_delisted),countif(is_delisted),sum(missing_amount),sum(zero_volume),
         sum(missing_factor),sum(supplemented) from coverage""").fetchone()
    results['latest_bars']=run("select count(*) from daily where date=(select max(date) from daily)").fetchone()[0]
    results['latest_halted']=run("select count(distinct code) from latest_absences where start_time is not null").fetchone()[0]
    results['bar_sources']=dict(run("select source,count(*) from daily group by source").fetchall())
    csv_out("from latest_absences order by code",'latest_absences.csv')
    csv_out("from repairs order by code,ymd",'repairs.csv')
    csv_out("from coverage order by code",'coverage.csv')
    csv_out("from code_changes order by code",'code_changes.csv')
    csv_out("from gaps order by code,prior_date",'gaps.csv')
    csv_out("""select code,exchange,name,first_date,list_date,last_date,delist_date,bars,
       internal_absences,missing_amount,zero_volume,missing_factor,supplemented from coverage
       where list_date<>first_date or not is_delisted and last_date<(select max(date) from daily)
        or zero_volume>0 or missing_factor>0 order by code""",'review.csv')
    csv_out("""select * from daily where extended_volume or amount is null or volume=0 or adj_factor is null
       or amount>volume*high*1.15 or amount<volume*low*0.85 order by code,date""",'unusual_bars.csv')
    csv_out("select exchange,is_delisted,count(*) as stocks,sum(bars) as bars,min(first_date) as first_date,max(last_date) as last_date from coverage group by all order by 1,2",'by_market.csv')
    csv_out("select year(date) as year,count(distinct code) as stocks,count(*) as bars,count(distinct date) as days from daily group by 1 order by 1",'by_year.csv')
    csv_out("from source_differences where tdx_close is not null or src<>'sina' order by code,ymd",'disagreements.csv')
    csv_out("select table_name,column_name,data_type from information_schema.columns where table_catalog=current_database() order by table_name,ordinal_position",'schema.csv')
    csv_out("select table_name,estimated_size as row_count from duckdb_tables() where not temporary order by table_name",'tables.csv')
    print(results,flush=True)
    Path('reports/summary.json').write_text(json.dumps(results,indent=2,default=str,ensure_ascii=False),encoding='utf8')
if __name__=='__main__':
    if Path('reports/deep.json').exists():raise SystemExit('Deep database already installed. Use update.py.')
    bind(duckdb.connect(str(tmp),config={'threads':5,'memory_limit':'4GB'}))
    if '--resume-aux' not in sys.argv and '--resume-audit' not in sys.argv:main_tables()
    if '--resume-audit' not in sys.argv:other_tables()
    audit()
    db.close()
    tmp.replace(target)
