"""Condition on comparable risk / industry to avoid double-counting low-volatility exposure."""
from core import *
from catboost import CatBoostRegressor
def extras():
    dates,off,d,s=panel();loc=arr('loc')
    price=arr('price');ret=arr('ret1');n=loc.shape[1]
    out=mem('extras',(len(d),14),'int8');out[:]=-128
    a=arr('market_x')[:,get(CACHE/'aggregate_names.json')['market'].index('ret1')]
    a=np.nan_to_num(a.astype('d')).clip(-.15,.15)[:,None]
    def roll(z,h):
        t=np.cumsum(z,axis=0,dtype='d');t[h:]-=t[:-h];return t
    for i in range(0,n,300):
        positions=loc[:,i:i+300];good=positions>=0
        ix=positions[good]
        p=np.where(good,price[positions],np.nan)
        r=np.nan_to_num(np.where(good,ret[positions],0.)).clip(-.20,.20).astype('d')
        k=0
        def emit(x,scale):
            nonlocal k
            out[ix,k]=fixed(x[good],scale);k+=1
        for h in [60,250]:
            count=roll(good,h).clip(1)
            x=roll(r,h)/count;y=roll(good*a,h)/count
            var=roll(good*a*a,h)/count-y*y
            cov=roll(r*a,h)/count-x*y
            vr=roll(r*r,h)/count-x*x
            beta=cov/var.clip(1e-6)
            down=np.minimum(a,0)
            def enough(z):return np.where(count>=.8*h,z,np.nan)
            emit(enough(beta),1.5);emit(enough(np.sqrt((vr-cov*beta).clip(0))),.025)
            emit(enough(roll(r*down,h)/roll(good*down**2,h).clip(1e-5)),1.5)
            emit(enough(cov/np.sqrt((var*vr).clip(1e-12))),.60)
            emit(enough((x-beta*y)*h),.4)
        for h in [250,500,750]:
            z=np.full_like(p,np.nan)
            z[h:]=np.log(p[h-20:-20]/p[:-h])
            emit(z,.75)
        hi=roll(np.maximum(r,0)**2,120)
        lo=roll(np.minimum(r,0)**2,120)
        emit(np.log((hi+1e-6)/(lo+1e-6)),.75)
        assert k==14
    out.flush();log('computed trailing risk factors')
def target():
    dt,off,d,s=panel()
    vol=arr('vol60');sid=arr('sector1')
    y=ca('returns')[:,3];out=mem('peer_target',(len(d),));out[:]=np.nan
    for i,j in zip(off[:-61],off[1:-60]):
        k=np.flatnonzero(np.isfinite(y[i:j]))+i
        if not len(k):continue
        v=y[k].clip(-.45,.60)
        risk=np.nan_to_num(vol[k],nan=.04)
        bucket=np.minimum(9,((1+relrank(risk))*5).astype('i'))
        def residual(keys):
            center=np.bincount(keys,weights=v)/np.maximum(1,np.bincount(keys))
            r=v-center[keys]
            return .65*r+.10*relrank(r)
        out[k]=.65*residual(bucket)+.35*residual((sid[k]+1).astype('i'))
    out.flush()
def fit(tag):
    dates,off,d,s=panel();l,r=bounds(tag)
    a=int(off[l-60]);y=ca('peer_target')
    k=np.flatnonzero(np.isfinite(y[:a]))
    assert d[k[-1]]+60<l
    log(tag,'peer training',len(k))
    x=arr('X');ext=ca('extras')
    weight=years_weight(d[k],l)*np.where(ca('eligible')[k],2.5,.6)
    weight*=np.where(np.nan_to_num(arr('vol60')[k],nan=.04)<.025,1.45,.80)
    weight=(weight/weight.mean()).astype('f')
    def batch(j):return np.column_stack([x[j],ext[j]])
    model=CatBoostRegressor(iterations=155,learning_rate=.055,depth=6,l2_leaf_reg=32,
        random_seed=124,loss_function='RMSE',allow_writing_files=False,verbose=50,border_count=54,thread_count=10,
        task_type='GPU',devices='0',gpu_ram_part=.7)
    model.fit(batch(k),y[k],sample_weight=weight)
    model.save_model(str(M/tag/'peer.cbm'))
    ps=slice(off[l],off[r]) if tag!='final' else slice(off[-2],off[-1])
    pred=model.predict(batch(ps),thread_count=8).astype('f')
    np.save(M/tag/'peer.npy',pred)
    put(M/tag/'peer.json',dict(n=len(k),last_outcome=dates[d[k[-1]]+60],importance=model.feature_importances_.tolist()))
if __name__=='__main__':
    assert_data()
    extras();target()
    for tag,_,_ in FOLDS:fit(tag)
