"""Separate 2019-21 retrospective check. Refit 2017-18 OOF and calibrate both systems only through 2018."""
import sys,shutil
from pathlib import Path
from core import *
import common,core
root=V/'earlier'
r1=root/'ref';r2=root/'models';rc=root/'cache'
for p in [r1/'models/seed',r2/'seed',r2/'test22',rc]:p.mkdir(parents=True,exist_ok=True)
# Overrides are process-local and never point a writer to the original models.
common.FOLDS=core.FOLDS=[('seed','2017-01-01','2019-01-01'),('test22','2019-01-01','2022-01-01')]
common.MODELS=r1/'models'
common.REP=root
core.REF=r1;core.M=r2;core.R=root
origin=core.ca
def fetch(key,mode='r'):
    if key in ['paths','positions','pooltarget','coincidence'] or key.startswith(('state_','macro_')):
        return np.load(rc/(key+'.npy'),mmap_mode=mode,allow_pickle=False)
    return origin(key,mode)
core.ca=fetch
core.store=lambda key,v: np.save(rc/(key+'.npy'),v)
core.mem=lambda key,shape,dtype='f':np.lib.format.open_memmap(rc/(key+'.npy'),mode='w+',shape=shape,dtype=dtype)
shutil.copy2(REF/'baseline.json',r1/'baseline.json')
def run():
    import trees,temporal,tabular,fusion,boost,residual,experts,paths,states,macro,signals,allocator
    import torch,gc
    dest=r1/'models/test22'
    if not dest.exists():shutil.copytree(REF/'models/seed',dest)
    for item in (M/'seed').iterdir():
        if not (r2/'test22'/item.name).exists():shutil.copy2(item,r2/'test22'/item.name)
    if not (r1/'models/seed/sector.json').exists():trees.train_groups('seed')
    for k in ['risk','rank','up']:
        if not (r1/'models/seed'/(k+'.json')).exists():trees.learn_tree('seed',k);gc.collect()
    for k,mod in [('temporal',temporal),('tabular',tabular)]:
        if not (r1/'models/seed'/(k+'.json')).exists():mod.run(['seed']);gc.collect();torch.cuda.empty_cache()
    fusion.make()
    if not (r2/'seed/path.json').exists():boost.train('seed')
    if not (r2/'seed/peer.json').exists():residual.fit('seed')
    if not (rc/'paths.npy').exists():paths.main()
    states.fit('seed');macro.train()
    if not (r2/'seed/experts_2381.json').exists():experts.train(['seed'])
    gc.collect();torch.cuda.empty_cache()
    signals.stacked('seed');allocator.run()
    check()
def check():
    from compare import variant_scores,stats
    log('earlier check')
    dates,off,d,_=panel();l,r=bounds('test22');end=r-H
    ii=fetch('positions')
    a,b=ii.searchsorted([off[l],off[end]]);idx=ii[a:b];paths=fetch('paths')[a:b]
    groups=first_index(d[idx])
    sc,_,_=variant_scores('test22',idx-off[l])
    mask=arr('entry')[idx]
    assert d[idx[-1]]+60<r
    curves=np.zeros((len(groups)-1,3,60))
    for j,(i,z) in enumerate(zip(groups,groups[1:])):
        n=max(1,(z-i)//10)
        for k,src in enumerate([0,1,8]):
            ix=np.argsort(-sc[i:z,src],kind='stable')[:n]+i
            fee=.0015*mask[ix].mean()
            curves[j,k]=paths[ix].mean(0,dtype='d')-fee
            curves[j,k,-1]-=fee
    rows=[]
    for sh in range(60):
        for k,name in enumerate(['V1','V2','equal_rs']):
            p=curves[sh::60,k];m,_,_,_=stats(p)
            rows.append(dict(offset=sh,name=name,start=dates[l+sh],end=dates[l+sh+len(p)*60],**m))
    csvout(R/'earlier.csv',rows)
    z=np.array([[q['compound'],q['dd']] for q in rows]).reshape(60,3,2)
    imp=z[:,1]-z[:,0]
    result=dict(main=rows[:3],median=np.median(z,0).tolist(),win=(imp>0).sum(0).tolist(),
                both=int((imp>0).all(1).sum()),last_label=get(r2/'test22/blend.json')['through'])
    put(R/'earlier.json',result);log(result)
if __name__=='__main__':
    assert_data()
    if '--check' in sys.argv:check()
    else:run()
