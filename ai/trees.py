"""Stage 1. Three individual tasks, plus two group tasks."""
from common import *
import gc
def pred_span(tag):
    _,off,_,_=panel();l,r=bounds(tag)
    return slice(int(off[l]),int(off[r])) if tag!='final' else slice(int(off[-2]),int(off[-1]))
def learn_tree(tag,kind):
    dates,off,t,ids=panel()
    l,r=bounds(tag);path=MODELS/tag;path.mkdir(exist_ok=True)
    a=int(off[l-H])
    ok=np.isfinite(arr('target_rank')[:a])
    if PILOT and tag!='final':ok&=t[:a]%5==0
    idx=np.flatnonzero(ok)
    assert t[idx[-1]]+H<l
    x=arr('X')
    features=get(CACHE/'features.json')
    # Reserve missing as a separate numerical bin. Avoid flattening the entire float panel in memory.
    recent=years_weight(t[idx],l)
    sizes=np.bincount(t[idx],minlength=len(dates))
    weight=recent*np.sqrt(3000/np.maximum(300,sizes[t[idx]])).astype('f')
    weight/=weight.mean()
    start=time.time()
    log(tag,kind,'training',len(idx),'end',dates[t[idx[-1]]],dates[t[idx[-1]]+H-0])
    pred=pred_span(tag)
    if kind=='rank':
        import xgboost as xgb
        class Batches(xgb.DataIter):
            def __init__(self):
                self.cursor=0
                super().__init__(release_data=True)
            def reset(self):self.cursor=0
            def next(self,input_data):
                if self.cursor>=len(idx):return False
                k=slice(self.cursor,self.cursor+300000)
                b=idx[k]
                input_data(data=x[b].astype('f'),label=arr('target_rank')[b],weight=weight[k])
                self.cursor+=300000
                return True
        d=xgb.QuantileDMatrix(Batches(),max_bin=48,nthread=12)
        model=xgb.train({'objective':'reg:squarederror','eta':.068,'max_depth':5,'tree_method':'hist',
          'device':'cuda','subsample':.85,'colsample_bytree':.74,'max_bin':48,'min_child_weight':450,
          'lambda':30,'nthread':12,'seed':SEED},d,num_boost_round=74)
        model.save_model(path/'rank.ubj')
        model.set_param({'device':'cpu'})
        score=model.inplace_predict(x[pred].astype('f'))
        gains=model.get_score(importance_type='total_gain')
        imp=[gains.get('f'+str(j),0) for j in range(len(features))]
    elif kind=='risk':
        from catboost import CatBoostClassifier
        y=(arr('worst')[idx]<=-.10).astype('i')
        training=x[idx]
        params=dict(iterations=82,learning_rate=.075,depth=6,l2_leaf_reg=12,random_seed=SEED,
                border_count=48,verbose=20,thread_count=12,allow_writing_files=False,loss_function='Logloss')
        try:
            model=CatBoostClassifier(**params,task_type='GPU',devices='0',gpu_ram_part=.76)
            model.fit(training,y,sample_weight=weight)
        except Exception as err:
            log('GPU unavailable; CPU fallback',str(err)[:220])
            model=CatBoostClassifier(**params,task_type='CPU')
            model.fit(training,y,sample_weight=weight)
        model.save_model(str(path/'risk.cbm'))
        imp=model.feature_importances_
        score=model.predict(x[pred],prediction_type='RawFormulaVal',thread_count=10)
    elif kind=='up':
        import lightgbm as lgb
        y=(arr('y60')[idx]>0).astype('i')
        class Data(lgb.Sequence):
            batch_size=65536
            def __len__(self):return len(idx)
            def __getitem__(self,k):
                return np.asarray(x[idx[k]],dtype=np.float64)
        train=lgb.Dataset(Data(),label=y,weight=weight,feature_name=features)
        model=lgb.train(dict(objective='binary',max_bin=47,learning_rate=.06,num_leaves=21,max_depth=6,
            min_data_in_leaf=1000,lambda_l2=28.,feature_fraction=.75,bagging_fraction=.78,bagging_freq=2,
            num_threads=12,verbosity=-1,force_col_wise=True,seed=SEED),train,num_boost_round=76)
        model.save_model(str(path/'up.txt'))
        imp=model.feature_importance('gain')
        score=model.predict(x[pred].astype('f'),raw_score=True,num_threads=12)
    assert np.isfinite(score).all()
    np.save(path/(kind+'.npy'),score.astype('f'))
    put(path/(kind+'.json'),dict(task=kind,tag=tag,n_train=len(idx),last_signal=dates[t[idx[-1]]],last_outcome=dates[t[idx[-1]]+H],
             seconds=time.time()-start,importance=dict(zip(features,imp))))
    log(tag,kind,'finished',len(score),'elapsed',round(time.time()-start,1))
def train_groups(tag):
    import lightgbm as lgb
    path=MODELS/tag;path.mkdir(exist_ok=True)
    dates=arr('dates')
    l,r=bounds(tag)
    for k in ['market','sector']:
        x=arr(k+'_x');target=arr(k+'_y')
        days=np.arange(len(dates)) if k=='market' else arr('sector_days')
        train=np.isfinite(target)&(days+H<l)
        y=(target[train]>0).astype('i') if k=='market' else target[train]
        w=years_weight(days[train],l)
        cfg=dict(objective='binary' if k=='market' else 'regression',max_depth=3 if k=='market' else 4,
            num_leaves=6 if k=='market' else 12,min_data_in_leaf=120 if k=='market' else 160,
            learning_rate=.047,feature_fraction=.65,lambda_l2=22.,num_threads=8,max_bin=47,
            verbosity=-1,seed=SEED,force_col_wise=True)
        model=lgb.train(cfg,lgb.Dataset(x[train],label=y,weight=w),num_boost_round=45 if k=='market' else 65)
        model.save_model(str(path/(k+'.txt')))
        s=model.predict(x,raw_score=True,num_threads=6).astype('f')
        np.save(path/(k+'.npy'),s)
        features=get(CACHE/'aggregate_names.json')[k]
        put(path/(k+'.json'),dict(task=k,tag=tag,n_train=int(train.sum()),last_signal=dates[days[train].max()],
             last_outcome=dates[days[train].max()+H],importance=dict(zip(features,model.feature_importance('gain')))))
        log(tag,k,len(y))
if __name__=='__main__':
    for kind in [k for k in sys.argv[1:] if k!='--history'] or ['group','up','rank','risk']:
        for tag,_,_ in FOLDS:
            if kind=='group':train_groups(tag)
            elif tag!='final' or '--history' not in sys.argv:learn_tree(tag,kind)
            gc.collect()
