"""Market and industry panels using the composition observable on each signal day."""
from common import *
from bars import roll

def aggregate(group,size,x,clip=None):
    ok=np.isfinite(x)&(group>=0)
    y=x[ok]
    if clip:y=np.clip(y,-clip,clip)
    index=group[ok]
    count=np.bincount(index,minlength=size)
    total=np.bincount(index,weights=y,minlength=size)
    return np.divide(total,count,out=np.full(size,np.nan),where=count>0).astype('f'),count
def make():
    c=db();setup(c)
    dates,off,day,ids=panel()
    n=len(day);D=len(dates)
    m={};fac={};sector=arr('sector1')
    dc=c.execute("""with a as (select date,code,close/lag(close) over(partition by code order by date)-1 as r
        from index_daily where close>0)
        select t,avg(greatest(-.3,least(r,.3))) as avg_index,avg((r>0)::int) as index_breadth,
        stddev(r) as dispersion,max(r) filter(code='SH000300') as hs300,max(r) filter(code='SH000001') as sse,
        max(r) filter(code='SZ399006') as chinext,max(r) filter(code='BJ899050') as bse
        from a join cal using(date) where r is not null group by t""").fetchnumpy()
    for key in dc:
        if key=='t':continue
        v=np.full(D,np.nan,'f');v[dc['t']]=np.ma.filled(dc[key],np.nan)
        m[key]=v
        if key in ('hs300','sse','avg_index','chinext','index_breadth'):
            for h in (5,20,60):
                z=roll(np.log1p(v) if key!='index_breadth' else v,h)
                z[roll(np.isfinite(v),h)<h]=np.nan
                m[key+str(h)]=z
    for sql in ["""select t,turnover_med,amt_top5,rv,vix,above_ma20,big_up/nullif(n,0) as big_up_share,
                  big_down/nullif(n,0) as big_down_share from market_sentiment join cal using(date)""",
                """select t,ln(1+amount) as cdr_activity from cdr_daily join cal using(date)""",
                """select t,ln(1+sum(amount)) as selected_activity from selected_daily join cal using(date) group by t"""]:
        r=c.execute(sql).fetchnumpy()
        for key,v in r.items():
            if key!='t':
                x=np.full(D,np.nan,'f');x[r['t']]=np.ma.filled(v.astype('f'),np.nan);m[key]=x
    labels=c.execute("""select industry_code,arg_max(industry_name,valid_from) from industry_labels where level=1 group by 1""").fetchall()
    put(CACHE/'sector_names.json',{str(int(k[1:])):v for k,v in labels})
    c.close()
    longid=day*100+sector
    valid=sector>=0
    u,a=np.unique(longid[valid],return_inverse=True)
    sid=np.full(n,-1,'i');sid[valid]=a
    save('sector_index',sid)
    sd=(u//100).astype('i');sc=u%100
    save('sector_days',sd);save('sector_codes',sc)
    K=len(sd)
    keys=[]
    def add(key,z,scale):
        np.save(CACHE/'cols'/(key+'.npy'),fixed(z,scale))
        keys.append(key)
    # This aggregate is based only on today's constituents. Membership is frozen when measuring forward performance.
    for key in ['ret1','r20','r60','vol60','amt20','rise_ratio','from_high60','earning_yield',
                'turnover_m','gross_i','cash_assets','log_mv','amount_jump','limit_proxy','leverage','rank_r60','downside20','st_v','mom5','mom120']:
        if (CACHE/(key+'.npy')).exists():x=arr(key).astype('f')
        else:
            x=arr('cols/'+key).astype('f')
            x[x==-128]=np.nan
        if key=='amt20':x=np.log1p(x/1e6)
        cap={'r20':.6,'r60':1.,'ret1':.2}.get(key)
        m[key],_=aggregate(day,D,x,cap)
        fac[key],_=aggregate(sid,K,x,cap)
        if key in ('r20','r60','vol60','amt20','ret1','rank_r60','turnover_m'):
            fac['rel_'+key]=fac[key]-m[key][sd]
        if key in ('r20','r60','vol60','ret1'):
            scale={'r20':.15,'r60':.26,'vol60':.03,'ret1':.05}[key]
            z=fac[key][sid];z[~valid]=np.nan
            add('sector_'+key,z,scale)
            add('peer_diff_'+key,x-z,scale)
    sub=arr('sector2');subidx=np.full(n,-1,'i')
    mask=sub>=0
    names,a=np.unique(day[mask]*10000+sub[mask],return_inverse=True)
    subidx[mask]=a
    for k in ['r20','r60']:
        v,_=aggregate(subidx,len(names),arr(k),.7)
        z=v[subidx];z[~mask]=np.nan
        add('sub_'+k,z,.2)
    r=arr('ret1')
    for name,v in [('breadth',r>0),('big_up',r>.07),('big_down',r<-.07),('absret',abs(r))]:
        m[name]=aggregate(day,D,v)[0];fac[name]=aggregate(sid,K,v)[0]
        if name=='breadth':
            z=fac[name][sid];z[~valid]=np.nan;add('sector_breadth',z-.5,.4)
    for h in (5,20,60,120):
        for k in ['breadth','ret1','absret','big_up','big_down','r20']:
            m[k+'_'+str(h)]=roll(m[k],h)/h
    # Equal-weight future peer returns, excluding unfillable entries from supervised targets.
    y=np.where(arr('entry'),arr('y60'),np.nan)
    sec,num=aggregate(sid,K,y,1)
    mk,bn=aggregate(day,D,y,1)
    target=np.full(K,np.nan,'f')
    for j in np.unique(sd):
        a=np.flatnonzero((sd==j)&(num>=5)&np.isfinite(sec))
        if len(a)>=5:target[a]=relrank(sec[a])
    mk[bn<30]=np.nan
    mx=np.column_stack(list(m.values())).astype('f')
    sx=np.column_stack(list(fac.values())).astype('f')
    mx[~np.isfinite(mx)]=np.nan;sx[~np.isfinite(sx)]=np.nan
    save('market_x',mx);save('market_y',mk)
    save('sector_x',sx);save('sector_y',target);save('sector_return',sec)
    put(CACHE/'context.json',keys)
    put(CACHE/'aggregate_names.json',dict(market=list(m),sector=list(fac)))
    files=sum([get(CACHE/(k+'.json')) for k in ['bars','aux','context']],[])
    assert len(files)==len(set(files))
    x=np.lib.format.open_memmap(CACHE/'X.npy',mode='w+',dtype='int8',shape=(n,len(files)))
    col=[arr('cols/'+k) for k in files]
    for j in range(0,n,200000):
        x[j:j+200000]=np.stack([a[j:j+200000] for a in col],axis=1)
    x.flush()
    put(CACHE/'features.json',files)
    log('all matrices ready',x.shape,sx.shape,mx.shape)
if __name__=='__main__':make()
