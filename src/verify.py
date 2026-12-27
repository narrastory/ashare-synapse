"""Read-only smoke tests, export examples, verify Parquet against DuckDB and fingerprint inputs."""
from download import ROOT,raw
import duckdb,hashlib,csv,json,sys
from pathlib import Path

def verify():
    con=duckdb.connect("data/ashare.duckdb",read_only=True,config={'threads':5,'memory_limit':'3GB'})
    def one(sql):return con.execute(sql).fetchone()
    s=json.loads(Path('reports/summary.json').read_text(encoding='utf8'))
    for path in sorted(Path('data').glob('*.parquet')):
        name=path.stem
        if name not in ['daily','coverage','financials','code_changes','adjustments','distributions','index_daily']:continue
        sql="select count(*),bit_xor(hash(t)),sum(hash(t)::hugeint) from {} t"
        db_values=one(sql.format(name))
        pq_values=one(sql.format("'"+path.as_posix()+"'"))
        if db_values!=pq_values:raise ValueError((str(path),db_values,pq_values))
        print('verified',name,db_values[0])
    if one("select count(*) from daily")[0]!=s['daily']['rows']:raise ValueError('wrong summary')
    if one("select count(*) from coverage where is_delisted=false and last_date<(select max(date) from daily)")[0]+s['latest_bars']!=s['listed']:
        raise ValueError('latest coverage')
    if one("select count(*) from daily where code='600646' and date='1993-05-04' and close=26.60 and amount>0")[0]!=1:
        raise ValueError('delisted history')
    if one("select count(*) from daily where code='920819' and ((date='2025-04-30' and trade_code='833819') or (date='2025-05-06' and trade_code='920819'))")[0]!=2:
        raise ValueError('ticker switch')
    if one("select volume from daily where code='600010' and date='2025-10-14'")[0]!=5171252926:
        raise ValueError('large volume')
    if one("select count(*) from adjusted_daily where date=(select max(date) from daily) and (close_qfq is null or abs(close_qfq-close)>0.000001)")[0]:
        raise ValueError('factor alignment')
    if one("select count(*) from daily where code like '92%' and date<'2021-11-15'")[0]:
        raise ValueError('pre-BJ prices')
    checks=con.execute("""select code,name,last_date from coverage where is_delisted=false and last_date<(select max(date) from daily)
                         and code not in (select code from latest_absences where start_time is not null)""").fetchall()
    print('unexplained latest absences',checks)
    for name in ('em_cashflow','em_balance','em_income','income','balance_items','financials','fundamentals','distributions'):
        col='report_date' if name not in ('financials','fundamentals') else 'stat_date'
        result=one(f"select count(*),count(distinct code),min({col}),max({col}),count(*)-count(distinct (code,{col})) from {name}")
        print(name,result)
        if result[-1]:raise ValueError((name,'duplicate report keys'))
    for query,f in [
        ("""select d.code, d.exchange,c.name,d.date,d.open,d.high,d.low,d.close,d.volume,d.amount
          from daily d join coverage c using(code) where date=(select max(date) from daily) order by code""",'latest.csv'),
        ("""select code,date,trade_code,open,high,low,close,volume,amount,adj_factor,close_qfq,close_hfq,source
          from adjusted_daily where code='600519' order by date""",'sample_600519.csv')]:
        cur=con.execute(query)
        with open('reports/'+f,'w',encoding='utf-8-sig',newline='') as fp:
            w=csv.writer(fp)
            w.writerow([x[0] for x in cur.description])
            w.writerows(cur.fetchall())
    con.close()

def manifest():
    with open('reports/sha256.csv','w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f)
        w.writerow(['relative_path','bytes','sha256'])
        for folder in (raw,Path('data')):
            for p in sorted(folder.rglob('*')):
                if not p.is_file():continue
                with p.open('rb') as src:digest=hashlib.file_digest(src,'sha256').hexdigest()
                w.writerow([p.as_posix(),p.stat().st_size,digest])
if __name__=='__main__':
    verify()
    if '--quick' not in sys.argv:manifest()
