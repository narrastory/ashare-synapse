"""Reload saved components for the most recent published market. No orders, no network."""
from common import *
from fusion import combine,components,inputs
from evaluate import eligible
F=MODELS/'final'
def neural(sl,cpu=False):
    import torch
    import temporal,tabular
    device='cuda' if torch.cuda.is_available() and not cpu else 'cpu'
    torch.set_num_threads(5)
    torch.backends.mha.set_fastpath_enabled(False)
    net=temporal.Network()
    net.load_state_dict(torch.load(F/'encoder.pt',map_location='cpu',weights_only=True))
    x=arr('X');tab=tabular.Encoder(x.shape[1])
    tab.load_state_dict(torch.load(F/'tabular.pt',map_location='cpu',weights_only=True))
    net.to(device).eval();tab.to(device).eval()
    dates,off,t,i=panel()
    lookup=arr('loc')[(len(dates)-1-np.array(temporal.LOOK))[None,:],i[sl,None]]
    seq=np.stack([arr('cols/'+k)[lookup] for k in temporal.SEQ],axis=2)
    seq[(seq==-128)|(lookup[:,:,None]<0)]=0
    with torch.no_grad():
        with torch.autocast(device_type=device,enabled=device=='cuda',dtype=torch.bfloat16):
            a=net(torch.tensor(seq,device=device).float()/100).cpu().numpy()
        b=tab(torch.tensor(x[sl],device=device)).cpu().numpy()
    return a[:,:3],b[:,:3],device
def scores(cpu=False):
    dates,off,t,i=panel()
    sl=slice(int(off[-2]),int(off[-1]))
    a,b,device=neural(sl,cpu)
    import lightgbm as lgb,xgboost as xgb
    from catboost import CatBoostClassifier
    raw=arr('X')[sl];x=raw.astype('f')
    def boost(k,v):
        m=lgb.Booster(model_file=str(F/(k+'.txt')))
        return m.predict(v,raw_score=True,num_threads=6).astype('f')
    upr=boost('up',x)
    rank=xgb.Booster()
    rank.load_model(F/'rank.ubj')
    rank.set_param({'device':'cpu','nthread':6})
    r=rank.inplace_predict(x)
    risk=CatBoostClassifier()
    risk.load_model(str(F/'risk.cbm'))
    u=risk.predict(raw,prediction_type='RawFormulaVal',thread_count=6)
    sid=arr('sector_index')[sl]
    sect=boost('sector',arr('sector_x')[sid.clip(min=0)])
    sect[sid<0]=np.nan
    mk=boost('market',arr('market_x')[-1:])[0]
    pred=np.column_stack([upr,r,u,a,b,sect,np.full(len(r),mk)]).astype('f')
    params=get(F/'fusion.json')
    parts=components(pred,t[sl],params)
    system=combine(parts,t[sl],params)
    terms=inputs(parts,t[sl])*np.array(params['weights'],'f')
    assert np.isfinite(system[:,[0,1,2,4,5]]).all()
    assert np.allclose(terms.sum(1),system[:,5],atol=1e-5)
    return system,terms,device
def publish(cpu=False,verify=False):
    dates,off,t,ids=panel()
    j=len(dates)-1;day=str(dates[-1])
    pack=F/'manifest.json'
    if pack.exists():
        manifest=get(pack)
        if get(CACHE/'features.json')!=manifest['features']:raise RuntimeError('feature definition mismatch')
        for name,digest in manifest['hashes'].items():
            if hashlib.sha256((F/name).read_bytes()).hexdigest()!=digest:raise RuntimeError('model check failed '+name)
    with db() as c:
        asof,rows=c.execute('select max(date),count(*) from daily').fetchone()
        if str(asof)!=day or len(t)!=rows:raise RuntimeError('database changed, run system.py refresh')
        active=c.execute("select code,name,exchange from coverage where not is_delisted order by code").fetchall()
        industry_until=c.execute('select max(valid_until)-1 from industry_history').fetchone()[0]
        stcodes={v[0] for v in c.execute("select code from close_snapshot where date=? and contains(upper(feed_name),'ST')",[asof]).fetchall()}
    pred,terms,device=scores(cpu)
    if verify:
        old=np.load(F/'system.npy')
        delta=float(np.nanmax(abs(old-pred)))
        assert np.allclose(old,pred,rtol=1e-4,atol=.0005,equal_nan=True),delta
        log('model reload maximum absolute difference',delta)
    sl=slice(off[-2],off[-1])
    stocks=ids[sl]
    valid=eligible(j,sl)
    ranks=np.full(len(valid),-1)
    chosen=np.flatnonzero(valid)
    ranks[chosen[np.argsort(-pred[chosen,5],kind='stable')]]=np.arange(1,len(chosen)+1)
    sec=arr('sector1')[sl]
    labels=get(CACHE/'sector_names.json')
    bycode=dict(zip(arr('codes')[stocks],range(len(stocks))))
    flags=arr('alert')[sl];avg=arr('amt20')[sl];cnt=arr('valid121')[sl]
    out=[]
    for code,name,ex in active:
        row={'日期':day,'代码':code,'简称':name,'市场':ex,'状态':'无当日报价','排名':'','综合分':'',
             '上涨概率':'','收益排名信号':'','触及负10%概率':'','行业参考':'','行业信号':'','市场上涨概率':'',
             '上涨贡献':'','排名贡献':'','风险贡献':'','行业贡献':'','20日均成交额_元':'','风险警示简称':int(code in stcodes)}
        if code in bycode:
            k=bycode[code];v=pred[k]
            reason='入池' if valid[k] else '行情警报' if flags[k] else '历史不足' if cnt[k]<110 else '流动性不足' if avg[k]<1e8 else '不满足历史条件'
            row.update({'状态':reason,'排名':int(ranks[k]) if valid[k] else '','综合分':round(float(v[5]),6),
                '上涨概率':round(float(v[0]),6),'收益排名信号':round(float(v[1]),6),'触及负10%概率':round(float(v[2]),6),
                '行业参考':labels.get(str(sec[k]),''),'行业信号':round(float(v[3]),6) if np.isfinite(v[3]) else '',
                '市场上涨概率':round(float(v[4]),6),'20日均成交额_元':round(float(avg[k]),2)})
            for key,num in zip(['上涨贡献','排名贡献','风险贡献','行业贡献'],terms[k]):row[key]=round(float(num),6)
        out.append(row)
    out.sort(key=lambda v:(v['排名'] or 100000,v['代码']))
    assert len(out)==len(active) and sum(bool(v['排名']) for v in out)==len(chosen)
    file=REP/'latest.csv';tmp=REP/'latest.partial'
    csvout(tmp,out);tmp.replace(file)
    sectors=[]
    for k in np.unique(sec[sec>=0]):
        tok=sec==k
        sectors.append(dict(信号日=day,分类截至=str(industry_until),行业代码='S'+str(k),名称=labels.get(str(k),''),
               有报价=int(tok.sum()),合格=int((valid&tok).sum()),行业分=float(pred[tok,3][0])))
    if sectors:csvout(REP/'industries.csv',sorted(sectors,key=lambda r:-r['行业分']))
    info=dict(date=day,device=device,active=len(out),quoted=len(pred),eligible=len(chosen),sector_source_through=str(industry_until),
              industry_unmapped=int((sec<0).sum()),market_probability=float(pred[0,4]),mean_up=float(pred[valid,0].mean()),
              mean_breach=float(pred[valid,2].mean()),train_label_through=get(F/'fusion.json')['last_outcome'])
    put(REP/'latest.json',info)
    log(info)
    return out
if __name__=='__main__':publish('--cpu' in sys.argv,'--verify' in sys.argv)
