"""Frozen walk-forward evaluation. No post-cutoff data in the weights or signal universe."""
from common import *
from fusion import pred_span,load_scores
from scipy.special import expit
from sklearn.metrics import roc_auc_score
COST=.003
GROUPS=['pool','low_vol','momentum','up_tree','rank_tree','risk_tree','temporal_rank','tabular_rank','up','rank','safety','industry','system','bottom']
labels=['全池等权','低波动','20日动量','上涨树','排名树','风险树','时序网络','多源网络','上涨模块','排名模块','低风险组','行业模块','融合系统','系统末组']
def eligible(t,sl):
    return ((arr('valid121')[sl]>=110)&(arr('amt20')[sl]>=1e8)&arr('effective')[sl]&
        ~arr('alert')[sl]&(t-arr('listed')[arr('id')[sl]]>=120)&np.isfinite(arr('r120')[sl]))
def corr(x,y):
    a,b=relrank(x),relrank(y)
    den=np.linalg.norm(a)*np.linalg.norm(b)
    return float(a@b/den) if den>1e-8 else 0.
def auc(y,s):
    return roc_auc_score(y,s) if np.unique(y).size>1 else np.nan
def metrics(y,p):
    return dict(n=len(y),base_rate=float(np.mean(y)),predicted=float(np.mean(p)),auc=float(auc(y,p)),
        accuracy=float(np.mean((p>.5)==y)),brier=float(np.mean((y-p)**2)),brier_half=.25)
def equity_stats(periods,paths):
    vals=np.array([r['net'] for r in periods])
    gross=np.array([r['gross'] for r in periods])
    cum=1.;nav=[1.]
    for a in paths:
        nav.extend(cum*(1+a));cum=nav[-1]
    nav=np.array(nav)
    assert np.isclose(nav[-1],np.prod(1+vals),rtol=1e-5)
    return dict(periods=len(periods),mean_n=float(np.mean([r['n'] for r in periods])),
       win=float(np.mean([r['win'] for r in periods])),breach=float(np.mean([r['breach'] for r in periods])),
       gross=float(gross.mean()),net=float(vals.mean()),positive_periods=int(np.sum(vals>0)),
       compound=float(cum-1),drawdown=float(np.min(nav/np.maximum.accumulate(nav)-1)),
       worst=float(np.min(vals)),mean_stress=float(np.mean([r['stress'] for r in periods])),
       not_entered=sum(r['not_entered'] for r in periods),uncertain=sum(r['uncertain'] for r in periods))
def run():
    dates,off,t,stock=panel()
    first=bounds('test22')[0];last=len(dates)-H
    assert last>first
    test=[tag for tag,_,_ in FOLDS[1:-1]]
    st=off[first]
    model=np.concatenate([np.load(MODELS/k/'system.npy') for k in test])
    raw=np.concatenate([load_scores(k) for k in test])
    assert len(model)==len(t)-st
    entry=arr('entry');ret=arr('y60');risk=arr('worst');stale=arr('stale')
    sec_target=arr('sector_y');secday=arr('sector_days');mk=arr('market_y')
    assert len(ret)==st+len(model)
    log('out of time windows',dates[first],dates[last-1],len(model))
    # Pool fixed at each close before any holding-period observations are inspected.
    indices=[];scores=[];daily=[];sect=[];mkt=[]
    a121=arr('valid121');amount=arr('amt20');ok=arr('effective');flag=arr('alert')
    age=arr('listed');r120=arr('r120');sigmas=arr('vol60');r20=arr('r20')
    byday={}
    for j in range(first,last):
        ss=slice(off[j],off[j+1]);ids=stock[ss]
        legal=(a121[ss]>=110)&(amount[ss]>=1e8)&ok[ss]&~flag[ss]&(j-age[ids]>=120)&np.isfinite(r120[ss])
        chosen=np.flatnonzero(legal)+off[j]
        byday[j]=chosen
        ix=chosen[entry[chosen]]
        if len(ix)<10:continue
        sysr=model[ix-st];b=raw[ix-st];y=ret[ix];z=risk[ix]<=-.1
        indices.append(ix);scores.append(sysr)
        daily.append(dict(date=dates[j],n=len(ix),up_auc=auc(y>0,sysr[:,0]),risk_auc=auc(z,sysr[:,2]),
            rank_ic=corr(sysr[:,1],y),fused_ic=corr(sysr[:,5],y),rank_tree_ic=corr(b[:,1],y),
            temporal_ic=corr(b[:,4],y),tabular_ic=corr(b[:,7],y),lowvol_ic=corr(-sigmas[ix],y)))
        if np.isfinite(mk[j]):mkt.append((j,sysr[0,4],mk[j]>0,b[0,10]))
    for tag in test:
        l,h=bounds(tag);s=np.load(MODELS/tag/'sector.npy')
        for j in range(l,min(h,last)):
            a=(secday==j)&np.isfinite(sec_target)
            if a.sum()>=5:sect.append(dict(date=dates[j],industries=int(a.sum()),ic=corr(s[a],sec_target[a]),
                    top5=float(sec_target[a][np.argsort(s[a])[-5:]].mean())))
    ids=np.concatenate(indices);pred=np.vstack(scores)
    y=ret[ids];z=risk[ids]<=-.10
    mi,mp,my,mr=np.array(mkt).T
    result=dict(signal_start=dates[first],signal_end=dates[last-1],last_mark=dates[-1],
        stocks=int(len(np.unique(stock[ids]))),stock_days=len(ids),overlap_dates=len(daily),sector_dates=len(sect),
        up=metrics(y>0,pred[:,0]),risk=metrics(z,pred[:,2]),market=metrics(my,mp),
        market_raw=metrics(my,expit(mr)),sector_ic=float(np.mean([r['ic'] for r in sect])),
        sector_top5=float(np.mean([r['top5'] for r in sect])))
    for k in list(daily[0])[2:]:result[k]=float(np.nanmean([r[k] for r in daily]))
    csvout(REP/'daily_metrics.csv',daily)
    csvout(REP/'sector_metrics.csv',sect)
    csvout(REP/'market_metrics.csv',[dict(signal=dates[int(j)],market_prob=p,market_positive=int(v),market_return=mk[int(j)]) for j,p,v,_ in mkt])
    calibration=[]
    for key,target,probs in [('up',y>0,pred[:,0]),('risk',z,pred[:,2]),('market',my,mp)]:
        for a in range(10):
            take=(probs>=a/10)&(probs<(a+1)/10)
            if take.any():calibration.append(dict(task=key,bin_lower=a/10,n=int(take.sum()),
                prediction=float(probs[take].mean()),observed=float(target[take].mean())))
    csvout(REP/'calibration.csv',calibration)
    # Independently retrieve next open. Position sizes are fixed at the start, marked daily.
    loc=arr('loc');px=arr('price');codes=arr('codes')
    conn=db();setup(conn)
    points=sorted(set(j+1 for sh in (0,20,40) for j in range(first+sh,last,H)))
    open_rows=conn.execute("""select t,i,open*adj_factor as px from daily join tickers using(code)
                   join cal using(date) where t in ("""+','.join(map(str,points))+")").fetchnumpy()
    opens=np.full((len(dates),len(codes)),np.nan,'f')
    opens[open_rows['t'],open_rows['i']]=open_rows['px'];conn.close()
    paths={};records=[];positions=[];summaries=[]
    for shift in (0,20,40):
        periods=range(first+shift,last,H)
        for j in periods:
            ii=byday[j]
            n=max(1,len(ii)//10)
            m=model[ii-st];b=raw[ii-st]
            value=[None,-sigmas[ii],r20[ii],b[:,0],b[:,1],-b[:,2],b[:,4],b[:,7],
                m[:,0],m[:,1],-m[:,2],np.nan_to_num(m[:,3]),m[:,5],-m[:,5]]
            seq=loc[j+1:j+H+1,stock[ii]]
            filled=np.isfinite(px[seq])&(seq>=0)
            ix=np.maximum.accumulate(np.where(filled,np.arange(H)[:,None],0),axis=0)
            prices=px[np.take_along_axis(seq,ix,axis=0)]
            openp=opens[j+1,stock[ii]]
            bought=entry[ii]
            perf=np.where(bought,prices/openp-1,0.)
            assert np.allclose(perf[-1],ret[ii],atol=1e-5)
            assert np.allclose(np.minimum(perf.min(0),0),risk[ii],atol=1e-5)
            for k,v in zip(GROUPS,value):
                chosen=np.arange(len(ii)) if v is None else np.argsort(-v,kind='stable')[:n]
                a=ii[chosen]
                p=perf[:,chosen].mean(1,dtype='d')
                trade_rate=float(entry[a].mean())
                curve=p-COST/2*trade_rate
                curve[-1]-=COST/2*trade_rate
                paths.setdefault((shift,k),[]).append(curve)
                records.append(dict(offset=shift,group=k,signal=dates[j],entry=dates[j+1],exit=dates[j+H],
                   n=len(a),win=float(np.mean(ret[a]>0)),breach=float(np.mean(risk[a]<=-.1)),gross=p[-1],net=curve[-1],
                   stress=float(np.where(stale[a],-1,ret[a]).mean())-COST*trade_rate,not_entered=int((~entry[a]).sum()),
                   uncertain=int(stale[a].sum()),market_prob=float(m[0,4])))
                if shift==0 and k=='system':
                    for a0 in a:
                        positions.append(dict(signal=dates[j],entry=dates[j+1],exit=dates[j+H],code=codes[stock[a0]],
                          score=float(model[a0-st,5]),up_prob=float(model[a0-st,0]),risk_prob=float(model[a0-st,2]),
                          entered=int(entry[a0]),gross=float(ret[a0]),worst_from_open=float(risk[a0]),uncertain=int(stale[a0])))
        def rows(k):return [r for r in records if r['offset']==shift and r['group']==k]
        def net(k):return np.array([v['net'] for v in rows(k)])
        for k,name in zip(GROUPS,labels):
            metric=equity_stats(rows(k),paths[shift,k])
            metric.update(beat_pool=int((net(k)>net('pool')).sum()),beat_lowvol=int((net(k)>net('low_vol')).sum()),
                  spread=float((net(k)-net('pool')).mean()),spread_lowvol=float((net(k)-net('low_vol')).mean()))
            summaries.append(dict(offset=shift,group=k,label=name,**metric))
        if shift==0:
            result['primary']={r['group']:r for r in summaries}
            result['primary_last_exit']=rows('system')[-1]['exit']
            system=net('system');rng=np.random.default_rng(SEED)
            for base in ['pool','low_vol']:
                diff=system-net(base)
                sampled=rng.choice(diff,size=(10000,len(diff)),replace=True).mean(1)
                result['interval_'+base]=np.percentile(sampled,[2.5,97.5]).tolist()
    csvout(REP/'periods.csv',records)
    csvout(REP/'strategies.csv',summaries)
    csvout(REP/'positions.csv',positions)
    put(REP/'evaluation.json',result)
    log('done',result['primary']['system'])
if __name__=='__main__':run()
