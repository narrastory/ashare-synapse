"""Matched re-training ablation using domestic-only input, including a freshly fit allocator."""
from core import *
from signals import components,original,score,stable,standard,span,SEEDS
import experts,allocator
from compare import stats
alt=V/'domestic'
alt.mkdir(exist_ok=True)
def run():
    import shutil,torch,gc
    for tag,_,_ in FOLDS:
        path=alt/tag;path.mkdir(exist_ok=True)
    class Domestic(experts.Experts):
        def forward(self,x,nodes,edges,state,mode='full'):
            return super().forward(x,nodes,edges,state,mode='noglobal')
    first=experts.predict
    # Reuse the already verified forward regime filter. No graph features reach any head.
    experts.Experts=Domestic
    experts.M=alt
    def one(model,features,state,idx,mode):
        if mode=='full':return first(model,features,state,idx,mode)
        return np.zeros((1,1),'f')
    experts.predict=one
    if '--evaluate' not in sys.argv:
        experts.train([t[0] for t in FOLDS[:-1]])
    gc.collect();torch.cuda.empty_cache()
    for tag,_,_ in FOLDS[:-1]:
        p=alt/tag
        a=span(tag);d=arr('day')[a]
        state=ca('state_'+tag)[d[0]:d[-1]+1]
        mkt=ca('macro_'+tag)[d[0]:d[-1]+1]
        x,net,_=components(original(tag),[np.load(p/f'full_{seed}.npy',mmap_mode='r') for seed in SEEDS],d,state,mkt,mode='noglobal')
        np.save(p/'full_x.npy',x);np.save(p/'mean.npy',net)
        del x,net
    allocator.M=alt
    allocator.run()
    dates,off,d,s=panel()
    pos=ca('positions');start=bounds('test22')[0]
    lo=pos.searchsorted(off[start]);idx=pos[lo:];pp=ca('paths')[lo:]
    sc=[]
    for tag,_,_ in FOLDS[1:-1]:
        par=get(alt/tag/'blend.json')
        z=span(tag);day=d[z]
        a,b=idx.searchsorted([z.start,z.stop]);ix=idx[a:b]-z.start
        raw=np.load(REF/'models'/tag/'system.npy')
        base=(standard(raw[:,1],day)-standard(raw[:,2],day))*.5
        peer=standard(np.load(M/tag/'peer.npy'),day)
        inner=score(np.load(alt/tag/'full_x.npy'),par['weights'],'V2')
        sc.append(stable(base,peer,inner,'V2')[ix])
    sc=np.concatenate(sc)
    g=first_index(d[idx]);nav=[];fills=arr('entry')[idx]
    for l,r in zip(g,g[1:]):
        k=np.argsort(-sc[l:r],kind='stable')[:(r-l)//10]+l
        cost=.0015*fills[k].mean();p=pp[k].mean(0,dtype='d')-cost;p[-1]-=cost
        nav.append(p)
    nav=np.stack(nav);main=ca('curves')[:,1]
    rows=[]
    for i in range(60):
        a=stats(nav[i::60])[0];b=stats(main[i::60])[0]
        rows.append(dict(offset=i,local_net=a['compound'],local_dd=a['dd'],global_net=b['compound'],global_dd=b['dd'],
                         net_delta=b['compound']-a['compound'],dd_delta=b['dd']-a['dd']))
    csvout(R/'domestic.csv',rows)
    x=np.array([[r['net_delta'],r['dd_delta']] for r in rows])
    result=dict(main=rows[0],win=(x>0).sum(0).tolist(),both=int((x>0).all(1).sum()),median=np.median(x,axis=0).tolist())
    put(R/'domestic.json',result);log(result)
if __name__=='__main__':run()
