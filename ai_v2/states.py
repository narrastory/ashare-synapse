"""Three-state diagonal Gaussian HMM. Only forward filtered probabilities are signals."""
from core import *
def inputs():
    a=arr('market_x');names=get(CACHE/'aggregate_names.json')['market']
    fields=['ret1_20','ret1_5','breadth_20','absret_20','big_down_5']
    val=np.array(a[:,[names.index(k) for k in fields]],dtype='d')
    return np.nan_to_num(val)
def fwd(x,mu,var,tr,full=False):
    logp=-.5*((x[:,None]-mu)**2/var+np.log(var)).sum(2)
    p=np.exp(logp-logp.max(axis=1,keepdims=True))
    a=np.ones(3)/3;alpha=np.zeros_like(p)
    for j,v in enumerate(p):
        a=(a@tr)*v;a/=a.sum();alpha[j]=a
    if not full:return alpha
    beta=np.ones_like(p)
    for k in range(len(x)-2,-1,-1):
        b=tr@(p[k+1]*beta[k+1]);beta[k]=b/b.sum()
    y=alpha*beta;y/=y.sum(1,keepdims=True)
    joints=alpha[:-1,:,None]*tr*(beta[1:]*p[1:])[:,None,:]
    joints/=joints.sum((1,2),keepdims=True)
    return y,joints.sum(0)
def fit(tag):
    a=inputs();l,r=bounds(tag);start=arr('dates').searchsorted('1998-01-01')
    scale=a[start:l].std(0).clip(1e-7);avg=a[start:l].mean(0)
    x=((a-avg)/scale).clip(-3,3);z=x[start:l]
    mu=np.array([[-1,-1,-1,.5,1],[0,0,0,-.4,-.3],[1,.8,1,.3,-.3]])
    var=np.ones_like(mu);tr=np.eye(3)*.94+.02
    for i in range(14):
        y,t=fwd(z,mu,var,tr,True)
        tr=t+np.eye(3)*50+1;tr/=tr.sum(1,keepdims=True)
        mu=(y.T@z)/y.sum(0)[:,None];var=((y.T@(z*z))/y.sum(0)[:,None]-mu**2).clip(.12,6)
    ix=mu[:,0].argsort()
    param=dict(mean=avg.tolist(),scale=scale.tolist(),mu=mu[ix].tolist(),var=var[ix].tolist(),trans=tr[ix][:,ix].tolist(),through=arr('dates')[l-1])
    put(M/tag/'hmm.json',param)
    probs=signals(param)
    assert np.allclose(probs.sum(1),1)
    store('state_'+tag,probs)
    log(tag,np.round(mu[ix,0],3),np.round(probs[start:l].mean(0),3))
def signals(param):
    x=((inputs()-param['mean'])/param['scale']).clip(-3,3)
    p=fwd(x,*[np.asarray(param[k]) for k in ('mu','var','trans')])
    return p.astype('f')
if __name__=='__main__':
    for tag,_,_ in FOLDS:fit(tag)
