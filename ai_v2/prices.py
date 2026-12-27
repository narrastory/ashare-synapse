"""Normalize price bars to local exchange dates. Keep flagged rows for audits only."""
from core import *
from collect import jobs,assets
from datetime import datetime
from zoneinfo import ZoneInfo
import re
from functools import lru_cache
OUT=V/'global'
OUT.mkdir(exist_ok=True)
def yahoo(t):
    return RAW/('yahoo_'+t+'.json')
def bars(f):
    r=json.loads(f.read_bytes())['chart']['result'][0]
    m=r['meta'];tz=ZoneInfo(m['exchangeTimezoneName'])
    stamp=r['timestamp']
    assert m['dataGranularity']=='1d'
    day=np.array([datetime.fromtimestamp(q,tz).date().isoformat() for q in stamp])
    quote=r['indicators']['quote'][0]
    v=[np.asarray(quote[k],dtype='d') for k in ('open','high','low','close','volume')]
    adj=np.asarray(r['indicators'].get('adjclose',[{}])[0].get('adjclose',v[3]),dtype='d')
    # Keep last observation for each local date, and retain original data in raw.
    ix=len(day)-1-np.unique(day[::-1],return_index=True)[1]
    days=day[ix]
    a=np.column_stack(v+[adj])[ix]
    op,hi,lo,cl,vol,ac=a.T
    tol=np.maximum(1e-7,abs(cl)*.0001)
    flag=(~np.isfinite(a[:,:4]).all(axis=1))|(cl<=0)|(op<=0)|(lo<=0)|(hi+tol<np.maximum(op,cl))|(lo-tol>np.minimum(op,cl))|(vol<0)
    return days,a,flag,m,len(stamp)-len(ix)
def normalize(f):
    import pyarrow as pa,pyarrow.parquet as pq
    t=f.stem[6:];p=OUT/(f.stem+'.parquet')
    try:
        days,a,bad,m,dup=bars(f)
        valid=~bad
        assert valid.sum()>=2
        data=dict(date=days.astype('datetime64[D]'),open=a[:,0],high=a[:,1],low=a[:,2],close=a[:,3],
                  volume=a[:,4],adj_close=a[:,5],flagged=bad)
        if not p.exists() or p.stat().st_mtime<f.stat().st_mtime:
            tmp=p.with_suffix('.part');pq.write_table(pa.table(data),tmp,compression='zstd');tmp.replace(p)
        return dict(ticker=t,source='Yahoo',category=categories.get(t,'archive'),exchange=m.get('exchangeName',''),
              timezone=m['exchangeTimezoneName'],type=m.get('instrumentType',''),currency=m.get('currency',''),start=days[valid][0],end=days[valid][-1],
              observations=len(days),valid=int(valid.sum()),flagged=int(bad.sum()),duplicate=dup,sha256=digest(f))
    except Exception as err:
        log('quarantine',t,repr(err));return None
categories={t:g for src,g,t in jobs() if src=='yahoo'}
for g in ['indices','fx','commodity','fund','company','hk','overseas']:
    categories.update({symbol:g for symbol in assets[g].split()})
for t in categories.copy():
    if categories[t]!='rates':continue
    if t in ['^IRX','^FVX','^TNX','^TYX']:continue
    categories[t]='indices' if t.startswith('^') else 'fx' if t.endswith('=X') else 'crypto' if t.endswith('-USD') else 'fund'
def inventory():
    from concurrent.futures import ThreadPoolExecutor
    manifest=sorted(RAW.glob('yahoo_*.json'))
    result=[]
    previous={}
    if (R/'inventory.csv').exists():
        previous={r['ticker']:r for r in read(R/'inventory.csv') if r['source']=='Yahoo'}
    def cached(f):
        t=f.stem[6:]
        if t in previous and (OUT/(f.stem+'.parquet')).exists() and previous[t]['sha256']==digest(f):
            rec=previous[t]
            for field in ('observations','valid','flagged','duplicate'):rec[field]=int(rec[field])
            return rec
        return normalize(f)
    with ThreadPoolExecutor(max_workers=4) as ex:
        for k,row in enumerate(ex.map(cached,manifest)):
            if row:result.append(row)
            if k%500==0:log('archive',k,len(manifest))
    import pandas as pd
    macro=[]
    for src,group,t in jobs():
        if src not in ['fred','cboe']:continue
        f=RAW/(src+'_'+t+'.csv')
        if not f.exists():continue
        try:
            df=pd.read_csv(f)
            day=pd.to_datetime(df.iloc[:,0],errors='coerce',format='mixed')
            pos=next((x for x in df if x.strip().upper() in ['CLOSE',t]),df.columns[-1])
            data=pd.DataFrame(dict(date=day,value=pd.to_numeric(df[pos],errors='coerce'))).dropna()
            data=data.drop_duplicates('date',keep='last').sort_values('date')
            assert len(data)>25
            data.to_parquet(OUT/(f.stem+'.parquet'),index=False)
            macro.append(dict(ticker=t,source=src,category='indicator',exchange='',timezone='',type='series',currency='',
                start=str(data.date.min().date()),end=str(data.date.max().date()),observations=len(df),valid=len(data),flagged=len(df)-len(data),duplicate='',sha256=digest(f)))
        except Exception as e:log('quarantine',t,str(e))
    csvout(R/'inventory.csv',result+macro)
    summary={}
    for x in result+macro:
        g=summary.setdefault(x['category'],dict(series=0,valid=0,flagged=0))
        for k in ['valid','flagged']:g[k]+=x[k]
        g['series']+=1
    put(R/'archive.json',summary);log('full archive',len(result),len(macro),sum(x['valid'] for x in result+macro))
if __name__=='__main__':inventory()
