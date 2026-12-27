"""Append only complete market sessions. Feed snapshots include non-trading tickers."""
from deep import *
import dayfeed as feed
import download,prepare,sys,time,datetime as dt,os
import pyarrow as pa
import pyarrow.parquet as pq
import duckdb,requests
from concurrent.futures import ThreadPoolExecutor
def register(name,t):
    run("select 1").fetchall()
    b.db.register(name,t)
def pack(day):
    return [r for r in feed.decode(feed.download(day),day) if not r['code'].startswith('689') and
            (r['volume']>0 or r['preclose']>0)]
def quotes(day):
    rows=[r for r in feed.spot_rows(feed.live/(day.strftime('%Y%m%d')+'_spot'))
          if r['date']==day and not r['code'].startswith('689')]
    require(len(rows)>0,'no dated comparison quotes')
    return pa.Table.from_pylist(rows)
def validate_quotes(day):
    n=scalar(f"select count(*) from close_snapshot where date='{day}' and volume>0")
    for provider in ['qq','sina']:
        count,conflicts=run(f"""select count(*),countif(greatest(abs(q.close-s.close),abs(q.open-s.open),
          abs(q.low-s.low),abs(q.high-s.high))>.005) from close_snapshot s join spot_quotes q using(code,date)
          where s.volume>0 and s.date='{day}' and provider='{provider}'""").fetchone()
        require(count>=n*.95 and conflicts<=max(2,n*.001),(day,provider,count,n,conflicts))
    check_zero(f"""select count(*) from (select s.code from close_snapshot s join spot_quotes q using(code,date)
       where s.date='{day}' and s.volume>0 group by 1 having count(distinct provider)>=2
       and bool_and(greatest(abs(q.close-s.close),abs(q.open-s.open),abs(q.high-s.high),abs(q.low-s.low))>.005)
       or count(distinct provider)>=2 and bool_and(abs(q.volume-s.volume)>greatest(101,s.volume*.01)
            or abs(q.amount-s.amount)>greatest(10,s.amount*.01)))""",'both sources contradict primary')
def initial():
    paths=sorted(feed.live.glob('????????.zip'))
    days=[dt.datetime.strptime(p.stem,'%Y%m%d').date() for p in paths]
    latest=scalar('select max(date) from daily')
    days=[day for day in days if day<=latest]
    require(days and days[-1]==latest,'latest daily file missing')
    for i,day in enumerate(days):
        t=pa.Table.from_pylist(pack(day))
        register('packet',t)
        if i==0:table('close_snapshot','select * from packet semi join coverage using(code)')
        else:run('insert into close_snapshot select * from packet semi join coverage using(code)')
    register('spotframe',quotes(latest))
    table('spot_quotes',"select * from spotframe semi join coverage using(code)")
    validate_quotes(latest)
    rawdb=duckdb.connect('raw/quant.duckdb',read_only=True,config={'enable_external_access':'false','threads':3})
    try:
        register('risk',rawdb.sql("select right(code,6) as code,date from main.st_daily").to_arrow_table())
        table('quant_st','select distinct * from risk semi join coverage using(code) order by code,date')
    finally:rawdb.close()
    run('checkpoint')
    print('snapshots',days[0],days[-1],flush=True)
def stock_list(day):
    folder=feed.live/(day.strftime('%Y%m%d')+'_lists')
    folder.mkdir(exist_ok=True)
    old=(download.raw,prepare.raw,prepare.stage)
    try:
        download.raw=prepare.raw=prepare.stage=folder
        download.lists(False)
        prepare.listings()
    finally:download.raw,prepare.raw,prepare.stage=old
    return folder
def notices(day):
    target=feed.live/(day.strftime('%Y%m%d')+'_suspensions.json')
    if not target.exists():
        p=dict(sortColumns='SUSPEND_START_DATE',sortTypes='-1',pageSize='500',pageNumber='1',
          reportName='RPT_CUSTOM_SUSPEND_DATA_INTERFACE',columns='ALL',source='WEB',client='WEB',
          filter=f"""(MARKET="全部")(DATETIME='{day}')""")
        r=requests.get('https://datacenter-web.eastmoney.com/api/data/v1/get',params=p,
                     headers={'User-Agent':download.agent,'Referer':'https://data.eastmoney.com/'},timeout=30)
        r.raise_for_status()
        result=r.json()['result']
        if result and result['pages']>1:raise ValueError('notice pagination')
        if result:feed.save(target,json.dumps(result['data'],ensure_ascii=False).encode())
    if target.exists():return json.loads(target.read_bytes())
    return []
def acquire(days):
    latest=days[-1]
    def packets():
        for day in days:feed.download(day)
        feed.spot(latest)
    with ThreadPoolExecutor(3) as pool:
        jobs=[pool.submit(packets),pool.submit(stock_list,latest),pool.submit(notices,latest)]
        for job in jobs:job.result()
def refresh_metadata(latest):
    folder=feed.live/(latest.strftime('%Y%m%d')+'_lists')
    temp('listed_today',f"from '{folder.as_posix()}/stock.parquet' where list_date<='{latest}'")
    check_zero("select count(*)-count(distinct code) from listed_today","duplicate listing")
    check_zero("""select count(*) from securities anti join listed_today using(code) where not is_delisted""",
       "listed stock disappeared without delisting confirmation")
    check_zero("""select count(*) from securities c join listed_today t using(code)
      where c.exchange<>t.exchange or (c.is_delisted and not t.is_delisted) or c.list_date<>t.list_date""","security mapping changed")
    b.db.execute("""insert into name_history select c.code,c.code,?::date,NULL,c.name,t.name,'exchange_snapshot'
        from securities c join listed_today t using(code) where t.name<>c.name and c.security_type='A'""",[latest])
    table('securities',"""select * from securities anti join listed_today using(code) union all
       select * from listed_today order by code""")
    file=feed.live/(latest.strftime('%Y%m%d')+'_suspensions.json')
    if file.exists():
        news=json.loads(file.read_bytes())
        rows=[(i['SECURITY_CODE'],i['SECURITY_NAME_ABBR'],i['SUSPEND_START_TIME'],i['SUSPEND_END_TIME'],
               i['SUSPEND_REASON'],i['SUSPEND_EXPIRE'],i['PREDICT_RESUME_DATE']) for i in news]
        if rows:
            run('create or replace temp table ns as from suspensions where false')
            b.db.executemany('insert into ns values (?,?,?,?,?,?,?)',rows)
            run('delete from suspensions using ns where ns.code=suspensions.code and ns.start_time=suspensions.start_time')
            run('insert into suspensions from ns')
def validate_pack(day):
    check_zero(f"""select count(*) from packet where date<>'{day}' or volume<0 or
       not isfinite(amount) or volume>0 and (amount<=0 or low<=0 or quote_time<150000 or
       open not between low and high or close not between low and high)
       or volume=0 and (amount<>0 or open>0)""","invalid or incomplete bar")
    check_zero("select count(*)-count(distinct code) from packet","duplicate symbol")
    check_zero("""select count(*) from packet p left join securities s using(code)
       where p.volume>0 and (s.code is null or p.exchange<>s.exchange or s.security_type<>'A' or
       p.date<s.list_date or p.date>=s.delist_date)""","unresolved listing change")
    check_zero(f"""select count(*) from securities anti join packet using(code) where security_type='A'
        and list_date<='{day}' and (delist_date is null or delist_date>'{day}')""","ticker missing from daily file")
    check_zero(f"""with prev as (select exchange,arg_max(traded,date) n from sessions where date<'{day}' group by 1),
        today as (select exchange,count(*) n from packet where volume>0 group by 1)
        select count(*) from prev left join today using(exchange) where coalesce(today.n,0)<prev.n*.90""",
        'market-wide coverage drop')
def append(day):
    require(day>scalar("select max(date) from daily"),'date already exists or out of order')
    register('packet',pa.Table.from_pylist(pack(day)))
    validate_pack(day)
    run("""insert into close_snapshot select * from packet semi join securities using(code)""")
    temp('yesterday',"""select code,max(date) prev_date,arg_max(close,date) prior,arg_max(adj_factor,date) prior_factor
        from daily group by 1""")
    temp('changes',"""select p.code,p.date,p.preclose,y.prior,y.prior_factor,y.prev_date from packet p
        left join yesterday y using(code) where p.volume>0 and
        (prior is null or (preclose>0 and abs(prior-preclose)>.005))""")
    check_zero("""select count(*) from changes where prior is not null and
        (prior_factor is null or prior/preclose not between .5 and 5)""",'abnormal ex-date factor')
    # Preserve the old factor base. These are estimates, explicitly distinguished from source factors.
    run("""insert into adjustments select code,date,coalesce(prior_factor*prior/nullif(preclose,0),1),
        if(prior is null,'ipo_base','tdx_preclose_estimate') from changes""")
    run("""insert into daily select p.code,p.exchange,p.date,p.code,p.open,p.high,p.low,p.close,p.volume,p.amount,
        'tdx_day',p.volume>4294967295,f.back_factor from packet p asof left join adjustments f
        on p.code=f.code and p.date>=f.ex_date where p.volume>0 order by p.code""")
    run(f"""update suspensions set end_time=date '{day}'-interval 1 day where end_time is null
        and start_time::date<date '{day}' and code in (select code from packet where volume>0)""")
def apply(days):
    latest=days[-1]
    refresh_metadata(latest)
    for day in days:append(day)
    register('spotframe',quotes(latest))
    run('insert into spot_quotes select * from spotframe semi join securities using(code)')
    validate_quotes(latest)
    b.derived()
