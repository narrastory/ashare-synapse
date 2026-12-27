"""Targeted public quotes. One sequential, rate-limited queue per provider."""
from download import raw,agent
import sys,time,datetime,json,gzip,requests,duckdb,re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
folder=raw/'deep'
folder.mkdir(exist_ok=True)
def targets():
    d=duckdb.connect('data/ashare.duckdb',read_only=True)
    return d.execute("""select code,lower(exchange),year(date)//2*2 y,min(date),max(date) from daily
        where amount is null or volume=0 or adj_factor is null or amount>volume*high*1.15 or amount<volume*low*.85
        group by all order by min(date),code""").fetchall()
def fetch(service,todo):
    path=folder/service
    path.mkdir(exist_ok=True)
    s=requests.Session()
    s.headers.update({'User-Agent':agent})
    fail=0
    for n,(c,ex,y,first,last) in enumerate(todo):
        symbol=ex+c
        start=first-datetime.timedelta(days=5)
        end=last+datetime.timedelta(days=5)
        f=path/(symbol+('' if service=='sina' else '_'+str(y))+'.json.gz')
        if f.exists():continue
        if service=='sohu':
            url='https://q.stock.sohu.com/hisHq'
            params=dict(code='cn_'+c,start=start.strftime('%Y%m%d'),end=end.strftime('%Y%m%d'),stat=1,order='A',period='d',rt='json')
        elif service=='qq':
            url='https://web.ifzq.gtimg.cn/appstock/app/fqkline/get'
            params=dict(param=f'{symbol},day,{start},{end},640,')
        else:
            url='https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData'
            params=dict(symbol=symbol,scale=240,ma='no',datalen=10000)
        try:
            r=s.get(url,params=params,timeout=(8,20))
            if r.status_code in (403,429):print(service,'server limit',r.status_code);break
            r.raise_for_status()
            obj=json.loads(r.content.decode('gb18030' if service=='sohu' else 'utf8','replace'))
            if service=='sina':
                if not isinstance(obj,list):raise ValueError('no quotes')
                obj=[x for x in obj if start.isoformat()<=x['day']<=end.isoformat()]
            if service=='qq':obj=(obj.get('data') or {}).get(symbol,{}).get('day',[])
            if service=='sohu':obj=obj[0].get('hq',[]) if isinstance(obj,list) and obj else []
            f.write_bytes(gzip.compress(json.dumps(obj).encode(),mtime=0))
            fail=0
        except Exception as e:
            fail+=1
            if fail<=2:print(service,c,str(e)[-90:],flush=True)
            if fail>=8:break
        if n%100==0:print(service,n,len(todo),flush=True)
        time.sleep(.4 if service!='sina' else .55)
    print(service,'files',len(list(path.glob('*.gz'))))
if __name__=='__main__':
    t=targets()
    sina={}
    for c,ex,y,a,b in t:
        if c not in sina:sina[c]=[c,ex,y,a,b]
        else:sina[c][-1]=b
    with ThreadPoolExecutor(3) as pool:
        jobs=[pool.submit(fetch,k,t if k!='sina' else list(sina.values())) for k in ('qq','sohu','sina')]
        for j in jobs:j.result()
