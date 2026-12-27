"""Recompute both reference and challenger scores from the saved binaries. No trades."""
from core import *
from signals import components,score,calibrated,stable,standard
def load(cpu=False):
    import experts,torch,macro,states,lightgbm as lgb,xgboost as xgb
    import predict as v1
    from catboost import CatBoostRegressor,CatBoostClassifier
    from fusion import components as v1_parts,combine
    dates,off,day,ids=panel()
    sl=slice(off[-2],off[-1]);d=day[sl];final=M/'final';baseline=REF/'models/final'
    manifest=get(baseline/'manifest.json')
    assert manifest['features']==get(CACHE/'features.json') and manifest['group_features']==get(CACHE/'aggregate_names.json')
    for name,h in manifest['hashes'].items():assert digest(baseline/name)==h
    v1.F=baseline
    temporal,tabular,device=v1.neural(sl,cpu)
    raw=arr('X')[sl];x=raw.astype('f')
    def lgbmodel(k,data):
        model=lgb.Booster(model_file=str(baseline/(k+'.txt')))
        return model.predict(data,raw_score=True,num_threads=6).astype('f')
    up=lgbmodel('up',x)
    model=xgb.Booster();model.load_model(baseline/'rank.ubj')
    model.set_param(dict(device='cpu',nthread=6));rank=model.inplace_predict(x)
    risk=CatBoostClassifier();risk.load_model(str(baseline/'risk.cbm'))
    risk=risk.predict(raw,prediction_type='RawFormulaVal',thread_count=8).astype('f')
    sid=arr('sector_index')[sl]
    sector=lgbmodel('sector',arr('sector_x')[sid.clip(min=0)]);sector[sid<0]=np.nan
    market=lgbmodel('market',arr('market_x')[-1:])[0]
    prior=np.column_stack([up,rank,risk,temporal,tabular,sector,np.full(len(d),market)]).astype('f')
    par=get(baseline/'fusion.json');b=combine(v1_parts(prior,d,par),d,par)
    def cat(k,data):
        model=CatBoostRegressor();model.load_model(str(final/(k+'.cbm')))
        return model.predict(data,thread_count=8).astype('f')
    newer=np.column_stack([rank,risk,up,tabular[:,1],temporal[:,1],sector,cat('reward',raw),cat('path',raw)])
    peer=standard(cat('peer',np.column_stack([raw,ca('extras')[sl]])),d)
    state=states.signals(get(final/'hmm.json'))
    mkt=macro.infer(macro.panel_x(),get(final/'macro.json'))
    experts.supported()
    features,_=experts.data(device,sl);pred=[]
    for seed in experts.SEEDS:
        net=experts.Experts(raw.shape[1])
        net.load_state_dict(torch.load(final/f'experts_{seed}.pt',map_location='cpu',weights_only=True))
        net.to(device)
        pred.append(experts.predict(net,features,torch.tensor(state,device=device),torch.arange(len(d),device=device)))
    a,mean,dev=components(newer,pred,d,state[-1:],mkt[-1:])
    params=get(final/'blend.json')
    p=calibrated(mean,params['calibration'])
    anchor=.5*(standard(b[:,1],d)-standard(b[:,2],d))
    inner=score(a,params['weights'],'V2')
    total=stable(anchor,peer,inner,'V2')
    terms=np.column_stack([.70*anchor,.15*peer,.15*inner])
    assert np.allclose(total,terms.sum(1),atol=1e-6)
    assert np.isfinite(total).all() and np.isfinite(p).all()
    return dict(score=total,terms=terms,net=p,device=device,dev=dev,base=b,market=mkt[-1],state=state[-1])
def check_load(pack):
    from compare import variant_scores
    check,output,b=variant_scores('final',slice(None))
    a=pack['score'];p=pack['net']
    delta=float(np.max(abs(a-check[:,1])))
    assert np.allclose(pack['base'],b,atol=.0001,equal_nan=True)
    assert np.allclose(p,output,atol=.0001)
    assert delta<.001,delta
    log('reload checked',len(a),'max abs',delta)
    return delta
def publish(pack,verify=False):
    from evaluate import eligible
    dates,off,day,ids=panel();sl=slice(off[-2],off[-1]);date=dates[-1]
    eligible_now=eligible(len(dates)-1,sl)
    valid=np.flatnonzero(eligible_now)
    a=pack['score'];p=pack['net'];b=pack['base'];t=pack['terms']
    def ranks(values):
        order=valid[np.argsort(-values[valid],kind='stable')]
        rank=np.full(len(a),0)
        rank[order]=np.arange(len(order))+1
        return rank
    r1=ranks(b[:,5]);r2=ranks(a)
    fromcodes=dict(zip(arr('codes')[ids[sl]],range(len(a))))
    with db() as c:
        active=c.execute('select code,name,exchange from coverage where not is_delisted order by code').fetchall()
        through=c.execute('select max(date) from daily').fetchone()[0]
        assert str(through)==date
        until=str(c.execute('select max(valid_until)-1 from industry_history').fetchone()[0])
    sectors=get(CACHE/'sector_names.json');sec=arr('sector1')[sl]
    blank=['V2排名','V1排名','V2得分','V1得分','行业参考','基准贡献','同类贡献','专家贡献','上涨概率_V1',
        '回撤5日','回撤20日','回撤60日','60日回撤超10%概率','60日回撤超25%概率','同步重挫概率',
        '收益下分位05','收益中位50','收益上分位95','尾部均值05','模型分歧','5日信号','10日信号','20日信号','60日信号','120日信号','250日信号']
    rows=[]
    for code,name,ex in active:
        row=dict(日期=date,代码=code,简称=name,市场=ex,状态='无当日报价')
        row.update(dict.fromkeys(blank,''))
        if code in fromcodes:
            i=fromcodes[code];row['状态']='入池' if eligible_now[i] else '未入池'
            v=[r2[i] or '',r1[i] or '',a[i],b[i,5],sectors.get(str(sec[i]),''),*t[i],b[i,0],*p[i,6:9],*p[i,15:18],*p[i,9:13],pack['dev'][i],*p[i,:6]]
            assert len(v)==len(blank)
            row.update(dict(zip(blank,[round(float(z),7) if isinstance(z,(float,np.floating)) else z for z in v])))
        rows.append(row)
    rows.sort(key=lambda x:(x['V2排名'] or 1e6,x['代码']))
    assert sum(bool(r['V2排名']) for r in rows)==len(valid)
    delta=check_load(pack) if verify else None
    tmp=R/'latest.tmp';csvout(tmp,rows);tmp.replace(R/'latest.csv')
    summary=dict(date=date,listed=len(rows),quoted=len(a),eligible=len(valid),first_industry_unavailable=int((sec<0).sum()),
      sector_end=until,device=pack['device'],market_dd20=float(pack['market'][2]),market_dd60=float(pack['market'][3]),
      regime=pack['state'].tolist(),reload_error=delta,overlap_top10=int(((r1[valid]<=len(valid)//10)&(r2[valid]<=len(valid)//10)).sum()))
    put(R/'latest.json',summary);log(summary)
if __name__=='__main__':
    assert_data()
    publish(load('--cpu' in sys.argv),'--verify' in sys.argv)
