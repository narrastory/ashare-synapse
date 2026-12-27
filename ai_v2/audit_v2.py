"""Read-only control integrity plus time, external source and simulation checks."""
from core import *
from collections import Counter
def external():
    import pandas as pd
    from universe import universe
    def vals(name):
        a=pd.read_parquet(V/'global'/(name+'.parquet'))
        if 'flagged' in a:a=a.loc[~a.flagged]
        return pd.Series(a['close' if 'close' in a else 'value'].values,index=pd.to_datetime(a.date))
    comp=[];conflicts=[]
    for left,right in [('^GSPC','fred_SP500'),('^IXIC','fred_NASDAQCOM'),('^NDX','fred_NASDAQ100'),('^SOX','fred_NASDAQSOX'),
        ('^VIX','cboe_VIX'),('^DJI','fred_DJIA'),('^N225','fred_NIKKEI225'),('^VXN','cboe_VXN'),('^VVIX','cboe_VVIX')]:
        z=pd.concat([vals('yahoo_'+left),vals(right)],axis=1,sort=True).dropna().sort_index()
        assert z.index.is_unique and len(z)>1000
        err=(z.iloc[:,0]/z.iloc[:,1]-1).abs()
        for d in err[err>.01].index:
            conflicts.append(dict(asset=left,date=str(d.date()),provider_close=z.loc[d].iloc[0],other=right,
                            comparison_close=z.loc[d].iloc[1],absolute_relative_gap=err.loc[d]))
        comp.append(dict(asset=left,other=right,common=len(err),first=str(err.index[0].date()),end=str(err.index[-1].date()),
              within_one_per_mille=float((err<=.001).mean()),over_one_percent=int((err>.01).sum()),max_error=float(err.max())))
    csvout(R/'crosscheck.csv',comp)
    if conflicts:csvout(R/'conflicts.csv',conflicts)
    allrows=read(R/'inventory.csv')
    inv={(r['source'],r['ticker']):r for r in allrows}
    assert len(allrows)==len(inv)
    for item in read(R/'global_inputs.csv')+read(R/'macro_inputs.csv'):
        t=item.get('ticker',item.get('series'))
        source='cboe' if t=='VIX' else 'fred' if 'series' in item else 'Yahoo'
        assert inv[source,t]['sha256']==item['sha256'],t
    from collect import jobs
    not_found=[dict(source=s,group=g,ticker=t) for s,g,t in list(jobs())+list(universe())
                    if ('Yahoo' if s=='yahoo' else s,t) not in inv]
    if not_found:csvout(R/'missing.csv',not_found)
    themes=read(R/'global_inputs.csv')
    us=[r for r in allrows if r['type']=='EQUITY' and r['timezone']=='America/New_York' and r['currency']=='USD']
    return dict(archive=len(allrows),valid=sum(int(r['valid']) for r in allrows),us=len(us),usrows=sum(int(r['valid']) for r in us),
        early=min(r['start'] for r in allrows),last=max(r['end'] for r in allrows),excluded=sum(int(r['flagged']) for r in allrows),
        quotes=sum(r['source']=='Yahoo' for r in allrows),fred=sum(r['source']=='fred' for r in allrows),cboe=sum(r['source']=='cboe' for r in allrows),
        missing=len(not_found),graph_series=len(set(r['ticker'] for r in themes)),themes=len(set(r['theme'] for r in themes)),
        macro=len(read(R/'macro_inputs.csv'))-1,crosschecks=comp,discrepancies=sum(r['over_one_percent'] for r in comp))
def audit():
    freeze();assert_data()
    dates,off,d,s=panel()
    ref=get(REF/'evaluation.json');v=get(R/'metrics.json')
    for key,new in [('drawdown','dd'),('compound','compound'),('net','net')]:
        assert abs(ref['primary']['system'][key]-v['main']['V1'][new])<1e-7
    rows=[]
    for tag,_,_ in FOLDS:
        p=M/tag;l,r=bounds(tag)
        last=str(dates[l-1]);first=str(dates[l]) if tag!='final' else '部署'
        for k in ['peer','reward','path']:
            assert get(p/(k+'.json'))['last_outcome']==last
        for n in [143,947,2381]:
            exp=get(p/f'experts_{n}.json')
            assert exp['last_input']==last and exp['epochs']==5
            for key,t in exp['last_signal'].items():assert dates.searchsorted(t)+int(key)==l-1
        if tag!='seed':
            blend=get(p/'blend.json')
            assert blend['through']==last and np.isclose(sum(blend['weights']),1)
        for m in get(p/'macro.json').values():assert m['last_outcome']<=last
        rows.append(dict(fold=tag,end=last,last60=dates[l-61],forecast=first,rows=exp['rows'],
           labelled=get(p/'path.json')['n'],blend=blend['n'] if tag!='seed' else 0))
    csvout(R/'splits.csv',rows)
    scores=read(R/'latest.csv')
    used=[x for x in scores if x['V2排名']]
    assert [int(x['V2排名']) for x in used]==list(range(1,len(used)+1))
    ref_rank={r['代码']:r['排名'] for r in read(REF/'latest.csv')}
    for row in scores:
        assert row['V1排名']==ref_rank[row['代码']]
        if not row['V2得分']:continue
        assert abs(float(row['V2得分'])-sum(float(row[k]) for k in ('基准贡献','同类贡献','专家贡献')))<1e-6
        for keys in [('回撤5日','回撤20日','回撤60日'),('同步重挫概率','60日回撤超25%概率','60日回撤超10%概率'),('尾部均值05','收益下分位05','收益中位50','收益上分位95')]:
            a=[float(row[k]) for k in keys]
            assert np.isfinite(a).all() and a==sorted(a)
    dates0=read(R/'nav.csv')
    for k in ('V1','V2'):
        nav=np.array([float(x[k]) for x in dates0])
        assert abs(v['main'][k]['dd']-(nav/np.maximum.accumulate(nav)-1).min())<1e-7
        ledger=[r for r in read(R/'ledger.csv') if r['variant']==k and r['offset']=='0']
        assert len(ledger)==v['main'][k]['periods'] and abs(nav[-1]-1-v['main'][k]['compound'])<1e-7
        for j,row in enumerate(ledger):
            assert abs(float(row['net'])-(nav[(j+1)*60]/nav[j*60]-1))<1e-6
            if j>0:assert row['signal']==ledger[j-1]['end']
    info=get(R/'latest.json');results=external()
    live=V/'live/reports/latest.csv'
    if live.exists() and read(live)[0]['日期']==info['date']:
        ls={r['代码']:r for r in read(live)}
        results['refresh_error']=max(abs(float(a['V2得分'])-float(ls[a['代码']]['V2得分'])) for a in scores if a['V2得分'])
        results['refresh_ranks_changed']=sum(a['V2排名']!=ls[a['代码']]['V2排名'] for a in scores)
    results.update(passed=True,signals=len(d),assets=len(arr('codes')),v1_assets=len(get(REF/'baseline.json')['hashes']),snapshot=info['date'],recent=int(len(d)-off[dates.searchsorted('2022-01-01')]))
    put(R/'audit.json',results);log('audited',results['archive'],results['valid'],results['us'],results['missing'])
if __name__=='__main__':audit()
