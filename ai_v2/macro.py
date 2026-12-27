"""Domestic and cross-market market drawdown forecasts on an expanding information set."""
from core import *
from scipy.special import expit
from sklearn.linear_model import LogisticRegression
def panel_x(export=False):
    dates=arr('dates');dt=dates.astype('datetime64[D]')
    names=get(CACHE/'aggregate_names.json')['market']
    keys=['ret1','r20','r60','breadth','breadth_20','absret_20','vol60','big_down_5']
    x=arr('market_x')[:,[names.index(k) for k in keys]].astype('d')
    countries=['DGS2','DGS10','DFII10','T10Y2Y','DEXCHUS','BAMLH0A0HYM2','DCOILBRENTEU','DFF']
    extra=[];inventory=[]
    for k in ['VIX',*countries]:
        if k=='VIX':
            f=RAW/'cboe_VIX.csv'
            from datetime import datetime
            r=[(datetime.strptime(a['DATE'],'%m/%d/%Y').date().isoformat(),float(a['CLOSE'])) for a in read(f)]
            lag=1
        else:
            f=RAW/('fred_'+k+'.csv')
            r=[(list(a.values())[0],float(a[k])) for a in read(f) if a[k] not in ('','.','NA',None)]
            lag=15 if k in ['DEXCHUS','DCOILBRENTEU','BAMLH0A0HYM2'] else 5
        day=np.array([a[0] for a in r],dtype='datetime64[D]')
        assert (day[1:]>day[:-1]).all()
        delta=np.timedelta64(lag,'D')
        v=np.array([a[1] for a in r]);ix=day.searchsorted(dt-delta,side='right')-1
        assert (day[ix[ix>=0]]+delta<=dt[ix>=0]).all()
        h=5 if k=='VIX' else 20
        good=(ix>=h)&(dt-day[ix]<np.timedelta64(lag+12,'D'))
        a=np.log(v.clip(.01)) if k in ('VIX','DEXCHUS','DCOILBRENTEU') else v
        if k in ('VIX','T10Y2Y','BAMLH0A0HYM2'):extra.append(np.where(good,a[ix],np.nan))
        extra.append(np.where(good,a[ix]-a[ix-h],np.nan))
        inventory.append(dict(series=k,lag=lag,valid=int(good.sum()),latest=str(day[ix[good][-1]]),sha256=digest(f)))
    if export:csvout(R/'macro_inputs.csv',inventory)
    return x,np.column_stack([x,*extra])
def calc(x,p):return expit(np.clip(np.nan_to_num((x-p['mean'])/p['sd']),-4,4)@p['coef']+p['bias'])
def train():
    dates=arr('dates');target=ca('pooltarget')
    data=panel_x(True)
    idx=np.arange(len(dates))
    for tag,_,_ in FOLDS:
        par={};l,r=bounds(tag)
        for name,x in zip(('domestic','global'),data):
            for h,k in [(20,1),(60,2)]:
                fit=(idx+h<l)&np.isfinite(target[:,k])
                y=target[fit,k]>=(.05 if h==20 else .1)
                train=x[fit].copy()
                train[:,np.isfinite(train).sum(0)<250]=0
                avg=np.nanmean(train,axis=0);sd=np.nanstd(train,axis=0).clip(1e-6)
                model=LogisticRegression(alpha=180.,max_iter=500).fit(np.nan_to_num((train-avg)/sd).clip(-4,4),y)
                param=dict(mean=avg.tolist(),sd=sd.tolist(),coef=model.coef_[0].tolist(),bias=float(model.intercept_[0]),
                           n=int(fit.sum()),last_outcome=dates[idx[fit][-1]+h])
                par[name+str(h)]=param
        put(M/tag/'macro.json',par)
        state=infer(data,par)
        store('macro_'+tag,state)
        log(tag,state[max(l,0):r].mean(0) if r>l else state[-1])
def infer(data,par):
    return np.column_stack([calc(x,par[name+str(h)]) for name,x in zip(['domestic','global'],data) for h in [20,60]]).astype('f')
if __name__=='__main__':train()
