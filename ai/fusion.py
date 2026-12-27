"""Time-ordered fusion. All fitted parameters derive from past out-of-fold scores."""
from common import *
from scipy.special import expit
from trees import pred_span
def load_scores(tag):
    f=MODELS/tag
    read=lambda k:np.load(f/(k+'.npy'),allow_pickle=False)
    a=pred_span(tag)
    sid=arr('sector_index')[a]
    return np.column_stack([read('up'),read('rank'),read('risk'),read('temporal'),read('tabular'),
                      np.where(sid<0,np.nan,read('sector')[sid]),read('market')[arr('day')[a]]]).astype('f')
def standard(x,d):
    # Day-level z scores are computed only within that close's available cross-section.
    k=d-d[0]
    good=np.isfinite(x);v=np.where(good,x,0).astype('f')
    n=np.maximum(1,np.bincount(k,weights=good))
    avg=np.bincount(k,weights=v)/n
    sd=np.sqrt(np.maximum(1e-10,np.bincount(k,weights=v*v)/n-avg*avg))
    return np.where(good,np.clip((v-avg[k].astype('f'))/sd[k].astype('f'),-3,3),0).astype('f')
def design(raw,d,k):
    vals=[standard(raw[:,j],d) for j in [k,k+3,k+6]]
    if k!=1:
        # Keep both within-market and absolute components. Limit outlier logits.
        vals.extend([np.clip(raw[:,j],-3,3) for j in [k,k+3,k+6,10]])
    return np.column_stack(vals)
def calibration(x,y,w,linear=False):
    # Damped low-dimensional Newton solver. Weights sum to one across signal dates.
    w=w.astype('d');w/=w.sum()
    x=np.column_stack((np.ones(len(x),'f'),x))
    a=np.zeros(x.shape[1]);pen=np.diag([0]+[.013]*(len(a)-1))
    for _ in range(1 if linear else 8):
        g=pen@a;h=pen.copy()
        for i in range(0,len(y),180000):
            s=slice(i,i+180000)
            v=x[s].astype('d')
            m=v@a if linear else expit(v@a)
            u=w[s] if linear else w[s]*m*(1-m)
            g+=v.T@((m-y[s])*w[s])
            h+=v.T@(v*u[:,None])
        delta=np.linalg.solve(h,g)
        a-=delta
        if np.max(np.abs(delta))<1e-6:break
    return a.tolist()
def apply(x,beta,linear=False):
    a=np.asarray(beta,'f')
    z=x@a[1:]+a[0]
    return z if linear else expit(z)
def components(raw,d,params):
    out=np.column_stack([apply(design(raw,d,k),params[key],k==1)
                         for k,key in enumerate(['up','rank','risk'])])
    sector=raw[:,9]
    market=apply(raw[:,10:11],params['market'])
    return np.column_stack((out,sector,market))
def inputs(parts,d):
    a,b,c,e,m=parts.T
    return np.column_stack([standard(a,d),standard(b,d),-standard(c,d)*(1.5-m),standard(e,d)])
def combine(parts,d,params):
    w=np.array(params['weights'],'f')
    total=inputs(parts,d)@w
    return np.column_stack([parts,total])
def fit(tag,prior):
    dates,off,day,ids=panel()
    l,_=bounds(tag)
    j=off[bounds('seed')[0]];z=off[l-H]
    raw=np.concatenate(prior)[:z-j]
    assert len(raw)==z-j
    d=day[j:z]
    assert d[-1]+H<l
    ok=np.isfinite(arr('target_rank')[j:z])
    count=np.maximum(1,np.bincount(d[ok],minlength=l))
    weight=years_weight(d[ok],l)/count[d[ok]]
    yt=[arr('y60')[j:z][ok]>0,arr('target_rank')[j:z][ok],arr('worst')[j:z][ok]<=-.1]
    param=dict(rows=int(ok.sum()),last_signal=dates[d[-1]],last_outcome=dates[d[-1]+H],first_signal=dates[d[0]])
    for k,name in enumerate(['up','rank','risk']):
        param[name]=calibration(design(raw,d,k)[ok],yt[k],weight,k==1)
    md=np.unique(d,return_index=True)[1]
    mk=arr('market_y')[d[md]]
    valid=np.isfinite(mk)
    param['market']=calibration(raw[md[valid],10:11],mk[valid]>0,years_weight(d[md[valid]],l))
    parts=components(raw,d,param)
    a=inputs(parts,d)[ok]
    # Convex prior keeps every task represented. Utility explicitly trades upside for path risk.
    utility=yt[1]+.25*yt[0]-.35*yt[2]
    weight=weight/weight.sum()
    mat=(a.T*weight)@a
    rhs=a.T@(weight*utility)
    from scipy.optimize import nnls
    L=np.linalg.cholesky(mat+np.eye(4)*.08)
    co=nnls(L.T,np.linalg.solve(L,rhs))[0]
    base=np.array([.20,.45,.20,.15])
    param['weights']=(.70*(co/co.sum() if co.sum()>0 else base)+.30*base).tolist()
    param['weight_order']=['up','rank','safety','industry']
    put(MODELS/tag/'fusion.json',param)
    return param
def make():
    prev=[]
    for tag,_,_ in FOLDS:
        scores=load_scores(tag)
        assert np.isfinite(scores[:,:9]).all()
        if tag!='seed':
            p=fit(tag,prev)
            ix=pred_span(tag)
            d=arr('day')[ix]
            result=combine(components(scores,d,p),d,p)
            assert np.isfinite(result[:,5]).all()
            np.save(MODELS/tag/'system.npy',result)
            log(tag,p['last_outcome'],p['rows'],np.round(p['weights'],3),'market',np.round(p['market'],4))
        prev.append(scores)
if __name__=='__main__':make()
