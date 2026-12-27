"""Suspension notices. An open-ended record does not imply an indefinite halt."""
from download import raw,agent
import requests, json, time, sys
import pyarrow as pa, pyarrow.parquet as pq
def gather():
    data=[]
    page=1
    folder=raw/'suspensions'
    folder.mkdir(exist_ok=True)
    while True:
        target=folder/f'{page:03d}.json'
        if not target.exists():
            if '--offline' in sys.argv:raise FileNotFoundError(target)
            p={'sortColumns':'SUSPEND_START_DATE','sortTypes':'-1','pageSize':'500','pageNumber':str(page),
               'reportName':'RPT_CUSTOM_SUSPEND_DATA_INTERFACE','columns':'ALL','source':'WEB','client':'WEB',
               'filter':"""(MARKET="全部")(DATETIME='1990-12-01')"""}
            r=requests.get('https://datacenter-web.eastmoney.com/api/data/v1/get',params=p,
                           headers={'User-Agent':agent,'Referer':'https://data.eastmoney.com/'},timeout=50)
            r.raise_for_status()
            if not r.json()['result']:raise ValueError('suspension response')
            target.write_bytes(r.content)
            time.sleep(.7)
        result=json.loads(target.read_bytes())['result']
        data.extend(result['data'])
        if page==result['pages']:break
        page+=1
    if len(data)!=result['count']:raise ValueError('suspension count')
    print(len(data),min(x['SUSPEND_START_DATE'] for x in data),max(x['SUSPEND_START_DATE'] for x in data))
    pq.write_table(pa.Table.from_pylist(data),'stage/suspensions.parquet')
if __name__=='__main__':gather()
