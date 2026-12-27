from common import *
def lag(x,h):
    a=np.empty_like(x);a[:h]=np.nan;a[h:]=x[:-h]
    return a
def roll(x,h):
    a=np.nancumsum(x,axis=0,dtype='d')
    a[h:]-=a[:-h]
    return a.astype('f')
def carry(x):
    return np.take_along_axis(x,np.maximum.accumulate(np.where(np.isfinite(x),np.arange(len(x),dtype='i')[:,None],0),axis=0),axis=0)
def make():
    c=db();setup(c)
    dates=np.array([str(r[0]) for r in c.execute("select date from cal order by t").fetchall()])
    rows=c.execute("select code,name,exchange,list_date,delist_date from coverage order by code").fetchall()
    codes,names,ex,listed,delist=map(np.array,zip(*rows))
    start=dates.searchsorted([str(d) if d else '1900' for d in listed])
    stop=dates.searchsorted([str(d) if d else '9999' for d in delist])
    save('dates',dates);save('codes',codes);save('names',names.astype(str));save('ex',ex)
    save('delist',stop);save('listed',start)
    D,N=len(dates),len(codes)
    log('price panel',D,N,dates[-1])
    loc=np.full((D,N),-1,np.int32)
    price,op,hi,lo,amt,vol=[np.full((D,N),np.nan,'f') for _ in range(6)]
    flags=np.zeros((D,N),bool)
    for y in range(1990,int(dates[-1][:4])+1):
        a=c.execute(f"""select t,i, (d.open*d.adj_factor)::float as o,(d.high*d.adj_factor)::float as h,
          (d.low*d.adj_factor)::float as l,(d.close*d.adj_factor)::float as p,amount::float as a,volume::float as v
          from daily d join cal using(date) join tickers using(code)
          where date between '{y}-01-01' and '{y}-12-31'""").fetchnumpy()
        ix=a['t'],a['i']
        loc[ix]=0
        for x,k in zip((price,op,hi,lo,amt,vol),'pohlav'):x[ix]=np.ma.filled(a[k],np.nan)
    a=c.execute('select t,i from bar_alerts join cal using(date) join tickers using(code)').fetchnumpy()
    flags[a['t'],a['i']]=True
    day,ids=(z.astype('i') for z in np.nonzero(loc>=0))
    n=len(day)
    offsets=np.r_[np.zeros(1,'i'),np.cumsum(np.bincount(day,minlength=D),dtype='i')]
    loc[day,ids]=np.arange(n,dtype='i')
    assert n==c.execute('select count(*) from daily').fetchone()[0]
    for k,x in [('loc',loc),('id',ids),('day',day),('offsets',offsets),('alert',flags[day,ids])]:save(k,x)
    c.close()
    good=(vol>0)&(price>0)&(amt>0)
    flat=(hi==lo)&good
    price[~good]=np.nan
    log('packed',n)
    # Only use historical observations in signal features. Missing sessions are marked, not filled as trades.
    p=carry(price);prior=lag(p,1)
    dayret=np.clip(np.nan_to_num(p/prior-1),-.4,.4)
    save('ret1',dayret[day,ids])
    save('flat',flat[day,ids])
    save('effective',good[day,ids])
    save('price',price[day,ids])
    directory=CACHE/'cols';directory.mkdir(exist_ok=True)
    features=[]
    def add(name,value,scale=1):
        v=value[day,ids] if value.ndim==2 else value
        np.save(directory/(name+'.npy'),fixed(v,scale))
        features.append(name)
    add('intraday',price/op-1,.05)
    add('gap_open',op/prior-1,.035)
    add('range',(hi-lo)/prior,.07)
    add('close_pos',(price-lo)/np.maximum(hi-lo,1e-7)-.5,.45)
    add('single_price',flat)
    add('log_age',np.log1p(np.maximum(day-start[ids],0))-6,2)
    add('beijing',ex[ids]=='BJ')
    add('growth',np.isin(np.array([s[:2] for s in codes]),['30','68'])[ids])
    add('amount',np.log(amt/1e8),2.5)
    for h in (1,5,10,20,60,120,240):
        z=p/lag(p,h)-1
        add(f'mom{h}',z,.037*h**.46)
        if h in (20,60,120):save('r'+str(h),z[day,ids])
    del z
    amt=np.where(good,amt,0)
    v20=roll(amt,20)/20
    save('amt20',v20[day,ids])
    add('amount20',np.log(np.maximum(v20,1)/1e8),2.5)
    add('amount_jump',amt/v20-1,1)
    add('amount_5_20',roll(amt,5)/5/v20-1,.55)
    add('amount_20_60',v20/(roll(amt,60)/60)-1,.6)
    add('volume_jump',vol/(roll(vol,20)/20)-1,1)
    add('illiquidity',np.log(roll(abs(dayret)/(1+amt/1e6),20)+.00001)+5,2.5)
    add('rise_ratio',roll(dayret>0,20)/20-.5,.23)
    add('limit_proxy',roll(abs(dayret)>.095,20),2)
    cnt=roll(good,121)
    save('valid121',cnt[day,ids].astype('u1'))
    add('empty20',20-roll(good,20),3)
    add('empty60',60-roll(good,60),6)
    for h in (5,20,60,120):
        sd=np.sqrt(np.maximum(roll(dayret*dayret,h)/h-(roll(dayret,h)/h)**2,0))
        if h==60:save('vol60',sd[day,ids])
        add('vol'+str(h),sd-.025,.025)
        add('ma'+str(h),p/(roll(p,h)/h)-1,.024*h**.46)
        if h==20:add('downside20',np.sqrt(roll(np.minimum(dayret,0)**2,20)/20),.03)
    from scipy.ndimage import maximum_filter1d,minimum_filter1d
    mx=maximum_filter1d(np.nan_to_num(p),size=60,axis=0,origin=29,mode='constant',cval=0)
    add('from_high60',p/mx-1,.2)
    mn=minimum_filter1d(np.nan_to_num(p,nan=1e20),size=60,axis=0,origin=29,mode='constant',cval=1e20)
    add('from_low60',p/mn-1,.25)
    # Daily peer percentiles, computed without any future membership data.
    for k in ['r20','r60','vol60','amt20']:
        x=arr(k);v=np.full(n,np.nan,'f')
        for i,j in zip(offsets,offsets[1:]):
            z=x[i:j];ok=np.isfinite(z)
            v[i:j][ok]=relrank(z[ok])
        add('rank_'+k,v,1.3)
    put(CACHE/'bars.json',features)
    log('price factors',len(features))
    del mx,mn,prior,vol,sd,dayret,cnt,amt,hi,lo,v20
    entry=np.full_like(op,np.nan)
    entry[:-1]=np.where(good[1:]&~flat[1:],op[1:],np.nan)
    buy=np.isfinite(entry)&good
    save('entry',buy[day,ids])
    # Last observed close and worst daily close measured from next session's open.
    # No entry => cash. No new quotation at horizon => mark carried price, flag uncertain exits.
    for h in (5,20,H):
        y=np.full(n,np.nan,'f')
        m=offsets[D-h]
        z=p[h:]/entry[:-h]-1
        z[~buy[:-h]]=0
        y[:m]=z[day[:m],ids[:m]]
        save('y'+str(h),y)
    bottom=minimum_filter1d(np.nan_to_num(p,nan=1e20),size=H,axis=0,origin=H//2-1,mode='constant',cval=1e20)
    worst=np.full(n,np.nan,'f')
    m=offsets[D-H];t=day[:m];s=ids[:m]
    worst[:m]=np.where(buy[t,s],np.minimum(bottom[t+H,s]/entry[t,s]-1,0),0)
    save('worst',worst)
    stale=np.zeros(n,bool)
    stale[:m]=buy[t,s]&(~good[t+H,s]|flat[t+H,s]|(stop[s]<=t+H))
    save('stale',stale)
    # Ranking target only among stocks whose entry was possible. Cash remains in economic evaluation.
    rank=np.full(n,np.nan,'f');buy_long=arr('entry')
    for i,j in zip(offsets[:D-H],offsets[1:D-H+1]):
        take=buy_long[i:j]
        if take.any():rank[i:j][take]=relrank(y[i:j][take])
    save('target_rank',rank)
    for ix in np.random.default_rng(SEED).integers(0,m,1000):
        t,s=day[ix],ids[ix]
        if buy[t,s]:
            assert np.isclose(worst[ix],min(0,np.nanmin(p[t+1:t+61,s])/op[t+1,s]-1),atol=1e-5)
            assert np.isclose(y[ix],p[t+60,s]/op[t+1,s]-1,atol=1e-5)
    log('targets',dates[D-61],m,np.isfinite(rank).sum(),'mature tradable')
if __name__=='__main__':
    np.seterr(invalid='ignore',divide='ignore')
    make()
