"""Complementary nonlinear experts on drawdown and realised upside. No forecasting the excluded periods."""
from core import *
from catboost import CatBoostRegressor
import gc
def labels():
    dates,off,d,_=panel()
    dd=ca('dd')[:,2];ret=ca('returns')[:,3];y=mem('utility',(len(d),2))
    y[:]=np.nan
    for l,r in zip(off[:-61],off[1:-60]):
        valid=np.isfinite(ret[l:r])
        if not valid.any():continue
        v=ret[l:r][valid].clip(-.50,.7)
        w=dd[l:r][valid]
        # Avoid systematic dominance of the cross-market variation.
        y[l:r,0][valid]=.6*(v-v.mean())+.12*relrank(v)-.38*(w-w.mean())
        y[l:r,1][valid]=.55*w+.45*(w-w.mean()+.2)
    y.flush()
def train(tag):
    dates,off,d,s=panel()
    l,r=bounds(tag);a=off[l-60]
    path=M/tag;path.mkdir(exist_ok=True)
    target=ca('utility')
    take=np.flatnonzero(np.isfinite(target[:a,0]))
    assert d[take[-1]]+60<l
    x=arr('X')
    weight=years_weight(d[take],l)*np.where(ca('eligible')[take],1.65,.85)
    weight=weight.astype('f');weight/=weight.mean()
    j=slice(off[l],off[r]) if tag!='final' else slice(off[-2],off[-1])
    training=x[take]
    for b,label in enumerate(['reward','path']):
        start=time.time()
        opts=dict(iterations=125 if b==0 else 95,learning_rate=.063,depth=6,l2_leaf_reg=35,
                  random_seed=SEED+b,loss_function='RMSE',allow_writing_files=False,verbose=40,border_count=56,thread_count=10)
        log('fitting',tag,label,len(take))
        model=CatBoostRegressor(**opts,task_type='GPU',devices='0',gpu_ram_part=.76)
        model.fit(training,target[take,b],sample_weight=weight)
        model.save_model(str(path/(label+'.cbm')))
        pred=model.predict(x[j],thread_count=12).astype('f')
        np.save(path/(label+'.npy'),pred)
        put(path/(label+'.json'),dict(n=len(take),last_signal=dates[d[take[-1]]],last_outcome=dates[d[take[-1]]+60],
                elapsed=time.time()-start,features=dict(zip(get(CACHE/'features.json'),model.feature_importances_))))
        log(tag,label,pred.shape,time.time()-start)
        del model;gc.collect()
if __name__=='__main__':
    assert_data();labels()
    for tag in sys.argv[1:] or [x[0] for x in FOLDS]:train(tag)
