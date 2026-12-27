"""Rebuild V1 and V2 on identical next-open fills for all 60 offsets."""
from signals import *
from evaluate import COST,corr
from sklearn.metrics import roc_auc_score,brier_score_loss
def variant_scores(tag,ix):
    p=M/tag
    load=lambda k:np.load(p/(k+'.npy'),mmap_mode='r')[ix]
    b=np.load(REF/'models'/tag/'system.npy',mmap_mode='r')[ix]
    par=get(p/'blend.json')
    x=load('full_x')
    out=[b[:,5]]
    d=arr('day')[span(tag)]
    allpred=np.load(REF/'models'/tag/'system.npy',mmap_mode='r')
    anchor=((standard(allpred[:,1],d)-standard(allpred[:,2],d))*.5)[ix]
    peer=standard(np.load(p/'peer.npy',mmap_mode='r'),d)[ix]
    for v in VARIANTS[1:8]:
        a=load('nostate_x') if v=='no_state' else load('noglobal_x') if v=='no_global' else x
        out.append(stable(anchor,peer,score(a,par['weights'],v),v))
    out.append(anchor)
    out.append(-arr('vol60')[span(tag)][ix]);out.append(np.zeros(len(b),'f'))
    out.append(score(x,par['weights'],'V2'))
    out.append(stable(anchor,peer,out[-1],'no_peer'))
    return np.column_stack(out),calibrated(load('mean'),par['calibration']),b
def stats(paths):
    nav=np.r_[1.,(np.cumprod(np.r_[1.,1+paths[:-1,-1]])[:,None]*(1+paths)).ravel()]
    dd=nav/np.maximum.accumulate(nav)-1
    t=dd.argmin();peak=nav[:t+1].argmax()
    z=paths[:,-1]
    return dict(periods=len(z),net=z.mean(),compound=nav[-1]-1,dd=dd.min(),win=int((z>0).sum()),
           worst=z.min(),tail=np.sort(z)[:max(1,int(np.ceil(len(z)*.1)))].mean()),nav,peak,t
def bootstrap(p):
    # Paired resampling of complete paths. No independence claimed for overlapping starts.
    rng=np.random.default_rng(9921);out=[]
    for _ in range(100):
        index=rng.integers(0,len(p),size=(100,len(p)))
        def trial(a):
            z=1+a[:,:,-1]
            nav=(np.cumprod(np.c_[np.ones(len(a)),z[:,:-1]],1)[:,:,None]*(1+a)).reshape(len(a),-1)
            nav=np.c_[np.ones(len(a)),nav]
            dd=(nav/np.maximum.accumulate(nav,1)-1).min(1)
            return np.column_stack((z.mean(1)-1,nav[:,-1]-1,dd))
        out.append(trial(p[index,1])-trial(p[index,0]))
    return np.percentile(np.vstack(out),[2.5,97.5],axis=0).tolist()
def evaluate():
    assert_data()
    dates,off,day,stock=panel()
    first=bounds('test22')[0];last=len(dates)-60
    pos=ca('positions');a=pos.searchsorted(off[first]);idx=pos[a:];pp=ca('paths')[a:]
    groups=first_index(day[idx]);T=len(groups)-1;K=len(VARIANTS)
    assert T==last-first
    entry=arr('entry')[idx];stale=arr('stale')[idx];ret=arr('y60')[idx];worst=arr('worst')[idx]
    rr=ca('returns')[idx];dd=ca('dd')[idx];codes=arr('codes')[stock[idx]]
    values=[];pred=[];system=[];market=[]
    for tag,_,_ in FOLDS[1:-1]:
        l,r=bounds(tag)
        q,h=idx.searchsorted([off[l],off[r]])
        sc,net,b=variant_scores(tag,idx[q:h]-off[l])
        values.append(sc);pred.append(net);system.append(b)
        market.extend(ca('macro_'+tag)[l:min(r,last)])
    values=np.vstack(values);pred=np.vstack(pred);system=np.vstack(system);market=np.asarray(market)
    assert len(values)==len(idx) and np.isfinite(values).all() and len(market)==T
    log('evaluation',T,len(idx),len(values),K)
    curves=np.zeros((T,K,H));fills=np.zeros((T,K))
    ledger=[];selection=[];daily=[]
    names=['ic1','ic2','ic5','ic10','ic20','ic60','ic120','ic250']
    for j in range(T):
        t=first+j
        l,r=groups[j:j+2];n=(r-l)//10
        assert n>0
        tradable=np.flatnonzero(entry[l:r])+l
        v=values[tradable];y=ret[tradable]
        ic=[corr(v[:,i],y) for i in [0,1]]
        for i in range(6):
            good=tradable[np.isfinite(rr[tradable,i])]
            ic.append(corr(pred[good,i],rr[good,i]) if len(good)>30 else None)
        daily.append(dict(date=dates[t],**dict(zip(names,ic))))
        for k,name in enumerate(VARIANTS):
            ix=l+(np.argsort(-values[l:r,k],kind='stable')[:n] if name!='pool' else np.arange(r-l))
            trade=entry[ix].mean();fills[j,k]=trade
            curve=pp[ix].mean(0,dtype='d')-COST/2*trade
            curve[-1]-=COST/2*trade;curves[j,k]=curve
            ledger.append(dict(offset=j%60,variant=name,label=LABELS[k],signal=dates[t],entry=dates[t+1],end=dates[t+60],n=len(ix),
                    net=curve[-1],positive=np.mean(ret[ix]>0),breach=np.mean(worst[ix]<=-.10),
                    uncertain=int(stale[ix].sum()),unfilled=int((~entry[ix]).sum()),
                    stress=np.where(stale[ix],-1,ret[ix]).mean()-COST*trade))
            if j%60==0 and k<2:
                for m,i in enumerate(ix):
                    selection.append(dict(variant=name,date=dates[t],code=codes[i],rank=m+1,score=values[i,k],entered=int(entry[i]),
                           gross=ret[i],drawdown=dd[i,2] if entry[i] else '',uncertain=int(stale[i])))
    store('curves',curves)
    csvout(R/'ledger.csv',ledger);csvout(R/'selections.csv',selection);csvout(R/'daily.csv',daily)
    summary=[];nav=[];primary={};pair=[]
    for offset in range(60):
        ords=curves[offset::60]
        for k,v in enumerate(VARIANTS):
            block=ords[:,k,:]
            metrics,eq,peak,trough=stats(block)
            periods=ledger[offset*K+k::K*60]
            assert len(periods)==len(block)
            for f in ['positive','breach','stress','n']:
                metrics[f]=np.mean([x[f] for x in periods])
            for f in ['uncertain','unfilled']:
                metrics[f]=sum(x[f] for x in periods)
            metrics.update(peak=dates[first+offset+peak],trough=dates[first+offset+trough],
                         beat_v1=int((block[:,-1]>ords[:,0,-1]).sum()))
            summary.append(dict(offset=offset,variant=v,label=LABELS[k],**metrics))
            if offset==0:
                primary[v]=metrics
                log(v,round(metrics['compound']*100,3),round(metrics['dd']*100,3))
                if k==0:nav=[dict(date=d) for d in dates[first:first+len(eq)]]
                if v in ('V1','V2','equal_rs','low_vol','pool'):
                    for i,u in enumerate(eq):nav[i][v]=u
        base,pro=summary[-K:-K+2]
        pair.append(dict(offset=offset,start=dates[first+offset],periods=len(ords),v1=base['compound'],v2=pro['compound'],
                 old_dd=base['dd'],new_dd=pro['dd'],difference=pro['compound']-base['compound'],improvement=pro['dd']-base['dd']))
    csvout(R/'strategies.csv',summary);csvout(R/'paired.csv',pair);csvout(R/'nav.csv',nav)
    expected={int(r['offset']):r for r in read(REF/'strategies.csv') if r['group']=='system'}
    for i,row in expected.items():
        for key,old in [('v1','compound'),('old_dd','drawdown')]:
            assert abs(pair[i][key]-float(row[old]))<1e-6
    ab=[]
    for k,v in enumerate(VARIANTS):
        z=np.array([[r['compound'],r['dd']] for r in summary[k::K]])
        old=np.array([[r['compound'],r['dd']] for r in summary[::K]])
        changed=z-old
        delta=z-np.array([[r['compound'],r['dd']] for r in summary[1::K]])
        ab.append(dict(variant=v,label=LABELS[k],median_return=np.median(z[:,0]),median_dd=np.median(z[:,1]),
                  win_return=int(sum(changed[:,0]>0)),smaller_dd=int(sum(changed[:,1]>0)),
                  both=int((changed>0).all(1).sum()),delta_vs_v1=np.median(changed[:,0]),dd_vs_v1=np.median(changed[:,1]),
                  delta_vs_v2=np.median(delta[:,0]),dd_vs_v2=np.median(delta[:,1])))
    csvout(R/'robustness.csv',ab)
    cost=[]
    for rate in (0,.0015,.003,.005):
        for k in (0,1):
            p=curves[::60,k].copy()
            p+=(COST/2-rate)*fills[::60,k,None]
            p[:,-1]+=(COST/2-rate)*fills[::60,k]
            cost.append(dict(variant=VARIANTS[k],fee_one_side=rate,**stats(p)[0]))
    csvout(R/'costs.csv',cost)
    # Forecast tests apply to filled entries only. No sampling of rows or horizons.
    test=entry
    y=ret[test];z=dd[test];p=pred[test];b=system[test]
    def auc(a,v):return float(roc_auc_score(a,v))
    def brier(a,v):return float(brier_score_loss(a,v))
    severe=z[:,2]>=.25
    sync=ca('coincidence')[day[idx[test]]]>=1/3
    quant=dict(observed=float(((y>=p[:,9])&(y<=p[:,11])).mean()),lower=float((y<p[:,9]).mean()),
              width=float((p[:,11]-p[:,9]).mean()),es=float(p[:,12].mean()),real_tail=float(y[y<p[:,9]].mean()))
    probs=[]
    for name,label,pr in [('V1_up',y>0,b[:,0]),('V2_up',y>0,p[:,14]),('V2_dd10',z[:,2]>=.1,p[:,15]),
                          ('V2_dd25',severe,p[:,16]),('V2_joint',severe&sync,p[:,17])]:
        probs.append(dict(name=name,n=len(y),auc=auc(label,pr),brier=brier(label,pr),base=label.mean(),model=pr.mean()))
    for name,m in zip(['CN20','CN60','global20','global60'],range(4)):
        h=1+m%2;label=ca('pooltarget')[first:last,h]>=(.05 if h==1 else .10)
        pr=market[:,m]
        probs.append(dict(name=name,n=len(label),auc=auc(label,pr),brier=brier(label,pr),base=label.mean(),model=pr.mean()))
    csvout(R/'probabilities.csv',probs)
    ic={k:float(np.mean([r[k] for r in daily if r[k] is not None])) for k in names}
    errors=[float(np.abs(z[:,i]-p[:,6+i]).mean()) for i in range(3)]
    out=dict(snapshot=dates[-1],first=dates[first],last=dates[last-1],end=nav[-1]['date'],signals=T,
             eligible=len(idx),tradable=int(entry.sum()),main=primary,ablation=ab,probabilities=probs,ic=ic,
             dd_mae=errors,quantile=quant,cost=cost,interval=bootstrap(curves[::60,:2,:]))
    put(R/'metrics.json',out)
    log('robust',ab[1]);log('interval',out['interval'])
if __name__=='__main__':evaluate()
