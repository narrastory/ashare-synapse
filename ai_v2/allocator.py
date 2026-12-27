"""Regularised differentiable portfolio training on previous frozen predictions only."""
from signals import *
from scipy.special import logit,expit
from scipy.optimize import minimize
def fit_calibration(idx,net):
    ret=ca('returns')[idx,3]
    dd=ca('dd')[idx];entry=arr('entry')[idx]
    day=arr('day')
    sync=ca('coincidence')
    valid=entry&np.isfinite(ret)
    y=ret[valid];a=net[valid];z=dd[valid]
    assert np.isfinite(a).all() and np.isfinite(z).all()
    p={}
    def binary(x,y):
        x=logit(x.clip(.001,.999)).astype('d')
        # Damped logistic calibration; nonnegative slope prevents a polarity reversal.
        def fun(q):
            m=q[0]+x*q[1]
            e=expit(m)-y
            return (np.mean(np.logaddexp(0,m)-y*m)+.006*(q[0]**2+(q[1]-1)**2),
                    np.array([e.mean()+.012*q[0],(e*x).mean()+.012*(q[1]-1)]))
        return minimize(fun,[0.,1.],jac=True,bounds=[(-3,3),(.2,3)],method='L-BFGS-B').x.tolist()
    for k,c,event in [('up',14,y>0),('draw',15,z[:,2]>=.10),('tail',16,z[:,2]>=.25),
                      ('joint',17,(z[:,2]>=.25)&(sync[day[idx[valid]]]>=1/3))]:
        p[k]=binary(a[:,c],event.astype('f'))
    p['lo']=float(np.quantile(y-a[:,9],.05));p['hi']=float(np.quantile(y-a[:,11],.95))
    tail=y<=a[:,9]+p['lo']
    p['es']=float((y[tail]-a[tail,12]).mean())
    p['mean']=float((y.clip(-.98,1.25)-a[:,13]).mean())
    p['dd']=(z-a[:,6:9]).mean(0,dtype='d').tolist()
    return p
def optimize(values,idx):
    import torch
    torch.set_num_threads(4)
    torch.manual_seed(991)
    paths=ca('paths')
    on=lambda x:torch.tensor(x,device='cuda')
    dd=arr('day')[idx];bound=first_index(dd)
    x=on(values);p=on(paths[:len(idx)]);traded=on(arr('entry')[idx].astype('f'))
    group=on((dd-dd[0]).astype('int64'))
    assert dd[-1]-dd[0]+1==len(bound)-1
    prior=on(PRIOR);theta=torch.zeros(len(KEYS),device='cuda',requires_grad=True)
    opt=torch.optim.Adam([theta],lr=.075)
    history=[]
    # Rotate 100-day blocks, each starting date has equal importance, including bad states.
    rng=np.random.default_rng(65)
    for epoch in range(9):
        for j in rng.permutation(np.arange(0,len(bound)-1,100)):
            b,e=int(j),min(int(j+100),len(bound)-1)
            s=slice(bound[b],bound[e]);g=group[s]-b
            opt.zero_grad(set_to_none=True)
            w=prior*.45+.55*torch.softmax(torch.log(prior)+theta,dim=0)
            logits=(x[s]@w)*2.7
            prop=torch.exp(logits.clamp(-7,5.5))
            norm=torch.zeros(e-b,device='cuda').scatter_add_(0,g,prop)
            allocation=prop/norm[g].clamp_min(1.e-6)
            # Cash for unfilled entries. Fixed notional fees paid on entry and exit.
            curve=torch.zeros((e-b,60),device='cuda').index_add_(0,g,p[s]*allocation[:,None])
            fee=torch.zeros(e-b,device='cuda').scatter_add_(0,g,traded[s]*allocation)*.0015
            nav=1+curve-fee[:,None];nav[:,-1]-=fee
            peak=torch.cummax(nav.clamp_min(1),dim=1).values
            loss_path=(1-nav/peak).amax(1)
            net=nav[:,-1]-1
            tail=-net.topk(max(1,(e-b)//10),largest=False).values.mean()
            divergence=((w-prior).square()/prior).sum()
            objective=-net.mean()+.32*loss_path.mean()+.14*tail+.006*divergence
            objective.backward();torch.nn.utils.clip_grad_norm_([theta],1.)
            opt.step()
        history.append(w.detach().cpu().numpy())
    w=np.mean(history[-4:],axis=0)
    assert abs(w.sum()-1)<1e-5 and np.min(w)>0
    return w.tolist(),len(history)
def run():
    dates,off,d,ids=panel();idx=ca('positions')
    severe=ca('dd')[:,2]>=.25
    sync=np.bincount(d,weights=severe)/np.maximum(1,np.bincount(d,weights=np.isfinite(ca('returns')[:,3])))
    store('coincidence',sync)
    full=[];net=[]
    for tag,_,_ in FOLDS:
        l,r=bounds(tag)
        if tag!='seed':
            end=idx.searchsorted(off[l-H]);take=idx[:end]
            assert d[take[-1]]+H<l
            a=np.concatenate(full)[:end];p=np.concatenate(net)[:end]
            assert len(a)==len(take)
            log('optimizing',tag,len(take),dates[d[take[-1]]+H])
            w,epochs=optimize(a,take)
            par=fit_calibration(take,p)
            out=dict(weights=w,keys=KEYS,epochs=epochs,prior=PRIOR.tolist(),calibration=par,
                 through=dates[d[take[-1]]+H],last_signal=dates[d[take[-1]]],n=end,signals=len(np.unique(d[take])))
            put(M/tag/'blend.json',out);log('weights',tag,np.round(w,3))
        if tag=='final':break
        a,b=idx.searchsorted([off[l],off[r]])
        subset=idx[a:b]-off[l]
        for k,coll in [('full_x',full),('mean',net)]:
            coll.append(np.load(M/tag/(k+'.npy'),mmap_mode='r')[subset])
if __name__=='__main__':run()
