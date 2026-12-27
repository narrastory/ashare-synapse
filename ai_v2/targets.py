"""Exact peak-to-trough labels, including the next session opening mark."""
from core import *
def build():
    assert_data()
    dates,off,d,s=panel();D=len(dates);N=len(arr('codes'));L=len(d)
    with db() as conn:
        setup(conn)
        px=np.full((D,N),np.nan,'f')
        for year in range(1990,int(dates[-1][:4])+1):
            a=conn.execute(f"""select t,i,(open*adj_factor)::float p from daily join cal using(date) join tickers using(code)
                   where date between '{year}-01-01' and '{year}-12-31'""").fetchnumpy()
            px[a['t'],a['i']]=np.ma.filled(a['p'],np.nan)
    store('opens',px)
    loc=arr('loc');p=arr('price')
    close=np.where(loc>=0,p[loc],np.nan)
    index=np.maximum.accumulate(np.where(np.isfinite(close),np.arange(D,dtype='i')[:,None],0),axis=0)
    close=np.take_along_axis(close,index,axis=0)
    del index
    mask=(arr('valid121')>=110)&(arr('amt20')>=1e8)&arr('effective')&~arr('alert')&(d-arr('listed')[s]>=120)&np.isfinite(arr('r120'))
    store('eligible',mask)
    entry=arr('entry')
    horizons=[5,10,20,60,120,250]
    ret=mem('returns',(L,6));ranks=mem('ranks',(L,6));dd=mem('dd',(L,3))
    ret[:]=np.nan;ranks[:]=np.nan;dd[:]=np.nan
    for b,h in enumerate(horizons):
        end=off[D-h]
        start=np.flatnonzero(entry[:end])
        ret[start,b]=close[d[start]+h,s[start]]/px[d[start]+1,s[start]]-1
        if h in (5,20,60):assert np.allclose(ret[start,b],arr('y'+str(h))[start],atol=1e-5)
        for j in range(D-h):
            a=slice(off[j],off[j+1]);ok=entry[a]
            if ok.any():ranks[a,b][ok]=relrank(ret[a,b][ok])
        log('return',h,len(start),dates[D-h-1])
    rng=np.random.default_rng(512)
    for k in range(0,L,250000):
        ii=np.flatnonzero(entry[k:k+250000])+k
        t=d[ii];ids=s[ii]
        peak=px[t+1,ids];worst=np.zeros(len(ii),'f')
        for h in range(1,61):
            now=close[np.minimum(t+h,D-1),ids]
            np.maximum(peak,now,out=peak);np.maximum(worst,1-now/peak,out=worst)
            if h in (5,20,60):
                ok=t+h<D
                dd[ii[ok],[5,20,60].index(h)]=worst[ok]
        if k%5000000==0:log('drawdown',k)
    for i in rng.choice(np.flatnonzero(entry[:off[D-60]]),1000):
        j,u=d[i],s[i];nav=np.r_[px[j+1,u],close[j+1:j+61,u]]
        path=1-nav/np.maximum.accumulate(nav)
        assert np.allclose(dd[i],[path[:h+1].max() for h in (5,20,60)])
    assert np.nanmin(dd[:,2]+arr('worst'))>-1e-5
    assert np.isfinite(ret[:off[-61],3][entry[:off[-61]]]).all()
    for x in [dd,ret,ranks]:x.flush()
    log('target audit passed')
if __name__=='__main__':build()
