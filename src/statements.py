"""Quarterly statement summaries from Eastmoney with resumable, low-rate pagination."""
from download import raw,agent
import time,requests,json,gzip
from concurrent.futures import ThreadPoolExecutor
import sys
from pathlib import Path
tables=['cashflow','balance','income']
def pages(t):
    folder=raw/'statements'/t
    folder.mkdir(exist_ok=True,parents=True)
    with requests.Session() as session:
        session.headers.update({'User-Agent':agent,'Referer':'https://data.eastmoney.com/'})
        i=1
        last=1
        while i<=last:
            path=folder/f'{i:04d}.json.gz'
            if path.is_file():
                if i==1:last=json.loads(gzip.decompress(path.read_bytes()))['result']['pages']
                i+=1
                continue
            for attempt in range(4):
                try:
                    res=session.get('https://datacenter-web.eastmoney.com/api/data/v1/get',
                      params=dict(reportName='RPT_DMSK_FN_'+t.upper(),columns='ALL',pageSize=500,pageNumber=i,
                                  sortColumns='REPORT_DATE,SECURITY_CODE',sortTypes='1,1'),
                      timeout=(10,40))
                    if res.status_code in (403,429):print(t,'server limit',res.status_code);return
                    res.raise_for_status()
                    data=res.json()['result']
                    if not data or not data['data']:raise ValueError('empty response')
                    if data['pages']>1000:raise ValueError('unexpected page count')
                    if i==1:last=data['pages']
                    if data['pages']!=last:raise ValueError('snapshot changed')
                    path.with_suffix('.part').write_bytes(gzip.compress(res.content,compresslevel=2,mtime=0))
                    path.with_suffix('.part').replace(path)
                    if i==1 or i%100==0 or i==last:print(t,i,last,data['count'],flush=True)
                    time.sleep(.4)
                    break
                except Exception:
                    if attempt==3:raise
                    time.sleep(2**(attempt+1))
            i+=1

def prepare():
    import duckdb
    db=duckdb.connect(config={'threads':4,'memory_limit':'2GB'})
    for t in tables:
        folder=raw/'statements'/t
        paths=sorted(folder.glob('*.json.gz'))
        stats=json.loads(gzip.decompress(paths[0].read_bytes()))['result']
        if len(paths)!=stats['pages']:raise ValueError((t,len(paths),stats['pages']))
        path=Path(f'stage/em_{t}.ndjson')
        with path.open('wb') as f:
            for p in paths:
                rows=json.loads(gzip.decompress(p.read_bytes()))['result']['data']
                for row in rows:
                    f.write(json.dumps(row,ensure_ascii=False,separators=(',',':')).encode()+b'\n')
        db.execute(f"""copy (select SECURITY_CODE::varchar as code,REPORT_DATE::date report_date,
              NOTICE_DATE::date as notice_date,* exclude(SECURITY_CODE,REPORT_DATE,NOTICE_DATE)
              from read_json_auto('{path.as_posix()}',format='newline_delimited',sample_size=-1,
              maximum_sample_files=1) order by code,report_date)
              to 'stage/em_{t}.parquet' (format parquet, compression zstd)""")
        check=db.execute(f"""select count(*),count(distinct(code,report_date)),min(report_date),max(report_date)
            from 'stage/em_{t}.parquet'""").fetchone()
        print(t,check,flush=True)
        if check[0]!=stats['count']: raise ValueError((t,'missing rows'))
        path.unlink()
if __name__=='__main__':
    if '--offline' not in sys.argv:
        with ThreadPoolExecutor(3) as pool:list(pool.map(pages,tables))
    prepare()
