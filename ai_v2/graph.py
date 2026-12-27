"""Signed lagged sector graph. Global prices enter only after the session day ends."""
from core import *
from prices import bars,yahoo
from scipy.special import softmax
nodes={
'美股大盘':'^GSPC ^DJI SPY RSP ^RUT IWM',
'纳斯达克':'^NDX ^IXIC QQQ XLK IGV MSFT ORCL',
'芯片':'^SOX SOXX SMH NVDA AMD AVGO MU INTC TSM 2330.TW 005930.KS ASML',
'电子硬件':'AAPL QCOM 2317.TW DELL HPQ CSCO GLW',
'汽车电池':'TSLA GM F TM ALB LIT 1211.HK',
'中概':'FXI MCHI KWEB PGJ CQQQ BABA JD BIDU NTES PDD',
'港股':'^HSI EWH 0700.HK 0941.HK 0388.HK 1299.HK',
'东亚':'^N225 ^KS11 ^TWII ^STI EWJ EWT EWY',
'欧洲':'^GDAXI ^STOXX50E ^FCHI ^FTSE ^AEX ^SSMI VGK',
'新兴市场':'EEM VWO ^BSESN ^BVSP ^MXX ^JKSE',
'波动率':'VIX ^VXN ^VVIX ^MOVE',
'美债收益率':'^TNX ^FVX ^TYX ^IRX',
'债券':'TLT IEF TIP LQD HYG EMB',
'美元':'DX-Y.NYB UUP JPY=X CNY=X KRW=X TWD=X',
'能源':'CL=F BZ=F XLE USO XOM CVX NG=F',
'金属':'HG=F XME FCX BHP RIO VALE COPX',
'贵金属':'GC=F SI=F GLD SLV GDX',
'农产品':'ZC=F ZS=F ZW=F DBA CORN WEAT',
'医疗':'XLV XBI IBB PFE MRK LLY JNJ',
'消费':'XLP XLY XRT PG WMT KO NKE COST',
'工业':'XLI ITA CAT HON GE UPS BA LMT',
'金融地产':'XLF XLRE KRE JPM BAC GS MS',
'新能源':'ICLN FSLR ENPH PLUG NEE XLU',
'互联网':'META AMZN GOOG NFLX CRM ADBE DIS',
'资源出口国':'^AXJO ^GSPTSE EWA EWC EWZ',
'运输':'IYT ^DJT FDX UPS CSX UNP'}
# Fixed research hypotheses, not claims that current names existed historically.
edges={11:[17],21:[14,15,24],22:[14,15],23:[15,24],24:[15,16,24],27:[2,3,7],28:[4,20],
33:[3,19],34:[17,19],35:[19],36:[17,19],37:[18],41:[14,22],42:[14,25],43:[21,12],45:[19,5],
46:[19,5],48:[21,11],49:[21,6],61:[15,21],62:[20,21],63:[4,22],64:[20,2],65:[20],
71:[1,2,23],72:[23,5],73:[2,3],74:[14,24],75:[14],76:[22],77:[19,18]}
def align(t,dt):
    if t=='VIX':
        from datetime import datetime
        rows=read(RAW/'cboe_VIX.csv')
        day=np.array([datetime.strptime(a['DATE'],'%m/%d/%Y').date().isoformat() for a in rows])
        val=np.array([float(a['CLOSE']) for a in rows]);file=RAW/'cboe_VIX.csv'
    else:
        file=yahoo(t)
        if not file.exists():return None
        day,x,bad,m,_=bars(file)
        good=~bad
        day=day[good]
        # Ratios only. Remove observations with non-positive adjusted prices.
        val=x[good,5]
        if np.isfinite(val).sum()<.9*len(day):val=x[good,3]
    good=np.isfinite(val)&(val>0)
    day=day[good];val=val[good]
    if len(val)<60:return None
    assert (day[1:]>day[:-1]).all()
    p=day.searchsorted(dt,side='left')-1
    age=(dt.astype('datetime64[D]')-day[p].astype('datetime64[D]')).astype(int)
    assert np.all(day[p[p>=0]]<dt[p>=0])
    ok=(p>=20)&(age<=8)
    # Use ratios with robust caps, never fill knowledge backwards.
    z=np.log(val)
    one=np.diff(z,prepend=z[0]).clip(-.25,.25)
    rv=np.sqrt(np.maximum(0,np.convolve(one**2,np.ones(20)/20,'full')[:len(val)]))
    out=np.column_stack([np.tanh((z[p]-z[(p-h)%len(day)])/scale) for h,scale in [(1,.023),(5,.05),(20,.105)]]+[np.tanh(rv[p]/.025)])
    out[~ok]=np.nan
    return out,dict(ticker=t,start=day[0],end=day[-1],valid=len(val),first_used=dt[ok][0],last_used=dt[ok][-1],
           trading_days=int(ok.sum()),last_observation_used=day[p[ok][-1]],sha256=digest(file))
def build(live=False):
    if not live:assert_data()
    dt=arr('dates');T=len(dt);G=len(nodes)
    v=np.zeros((T,G,5),'f')
    history={};used=[];missing=[]
    for j,(name,symbols) in enumerate(nodes.items()):
        group=[]
        for t in symbols.split():
            if t not in history:history[t]=align(t,dt)
            if history[t] is None:missing.append(t);continue
            a,row=history[t];group.append(a)
            used.append(dict(theme=name,**row))
        num=np.sum(np.isfinite(np.array(group)[:,:,0]),axis=0)
        v[:,j,:4]=np.nansum(group,axis=0)/np.maximum(1,num[:,None])
        v[:,j,4]=num/len(group)
    csvout(R/'global_inputs.csv',used)
    log('themes',v.shape,'series',len(history)-len(set(missing)),'missing',missing)
    # Dynamic edges from the 126 most recent market days; no forward targets.
    x=arr('sector_x');t=arr('sector_days');codes=arr('sector_codes')
    sx=np.full((T,78),np.nan)
    sx[t,codes]=x[:,get(CACHE/'aggregate_names.json')['sector'].index('ret1')]
    A=np.zeros((T,78,G),'f')
    def roll(z):
        a=np.cumsum(z,axis=0,dtype='d')
        a[126:]-=a[:-126]
        return a
    valid=v[:,:,4]>0;a=v[:,:,0]
    for j in [0,*np.unique(codes)]:
        prior=np.zeros(G)
        prior[edges.get(j,[])]=1.3
        if j==0:A[:,j]=softmax(np.broadcast_to(prior,(T,G))+np.where(valid,0,-50),axis=1);continue
        z=sx[:,j,None];ok=np.isfinite(z)&valid
        z=np.clip(np.nan_to_num(z),-.12,.12)
        n=np.maximum(1,roll(ok))
        x1=roll(z*ok);x2=roll(a*ok)
        den=np.sqrt(np.maximum(1e-10,(roll(z*z*ok)-x1*x1/n)*(roll(a*a*ok)-x2*x2/n)))
        corr=np.where(n>=60,(roll(z*a*ok)-x1*x2/n)/den,0).clip(-1,1)
        logits=prior+np.abs(corr)*3+np.where(valid,0,-50)
        A[:,j]=softmax(logits,axis=1)*np.where(corr<-.12,-1,1)
    store('adj',A);store('nodes',v)
    put(C/'graph.json',dict(themes=nodes,edges=edges,missing=missing))
    log('graph',A.shape)
if __name__=='__main__':build()
