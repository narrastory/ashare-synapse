"""Rebuild daily inputs in a separate area, retaining V1 and V2 research snapshots."""
from core import *
import common,core,shutil,subprocess
live=V/'live'
newraw=live/'raw'
def update():
    from collect import jobs
    import collect,fred_tables
    from concurrent.futures import ThreadPoolExecutor
    import graph
    need={k for g in graph.nodes.values() for k in g.split() if k!='VIX'}
    need.add('PLUG')
    need_f=['DGS2','DGS10','DFII10','T10Y2Y','DEXCHUS','BAMLH0A0HYM2','DCOILBRENTEU','DFF']
    collect.raw=fred_tables.raw=newraw
    sys.argv.extend(['--daily','--refresh'])
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(collect.get,[('yahoo','company',k) for k in sorted(need)]+[('cboe','cboe','VIX')]))
        # The table downloader skips cached files. Use a separate staged copy.
        stage=newraw/'staging';stage.mkdir(exist_ok=True)
        fred_tables.raw=stage
        list(pool.map(fred_tables.fetch,need_f))
        for k in need_f:
            a=stage/('fred_'+k+'.csv')
            if a.exists():a.replace(newraw/a.name)
    # Fall back to an archived series only when its whole file is absent.
    for f in ['yahoo_'+k+'.json' for k in need]+['fred_'+k+'.csv' for k in need_f]+['cboe_VIX.csv']:
        if not (newraw/f).exists() and (RAW/f).exists():shutil.copy2(RAW/f,newraw/f)
def setup_live():
    for p in [live,newraw,live/'cache',live/'features',live/'reports']:p.mkdir(exist_ok=True)
    common.CACHE=core.CACHE=live/'features'
    common.REP=core.REP=live/'reports'
    core.C=live/'cache';core.R=live/'reports'
    core.RAW=newraw
    import collect
    collect.raw=newraw
def stamp():
    f=ROOT/'data/ashare.duckdb';s=ROOT/'raw/quant.duckdb'
    return [(p.stat().st_size,p.stat().st_mtime_ns) for p in (f,s)]
if __name__=='__main__':
    setup_live()
    if '--sync' in sys.argv:
        update();log('finished external inputs')
    else:
        inputs=R if all((R/f).exists() for f in ['global_inputs.csv','macro_inputs.csv']) else ROOT/'results/v2'
        for row in read(inputs/'global_inputs.csv'):
            file='cboe_VIX.csv' if row['ticker']=='VIX' else 'yahoo_'+row['ticker']+'.json'
            if not (newraw/file).exists() and (RAW/file).exists():shutil.copy2(RAW/file,newraw/file)
        for row in read(inputs/'macro_inputs.csv'):
            if row['series']=='VIX':continue
            file='fred_'+row['series']+'.csv'
            if not (newraw/file).exists() and (RAW/file).exists():shutil.copy2(RAW/file,newraw/file)
        import bars,context,graph,prices,macro,residual,inference
        import importlib.util
        aux_spec=importlib.util.spec_from_file_location('fundamental_features',HOME/'fundamental_features.py')
        aux=importlib.util.module_from_spec(aux_spec);aux_spec.loader.exec_module(aux)
        before=stamp()
        with np.errstate(invalid='ignore',divide='ignore'):
            bars.make();aux.make();context.make()
        dates=arr('dates')
        assert stamp()==before
        graph.build(live=True);macro.panel_x(True)
        rows=read(core.R/'global_inputs.csv')
        fresh=sum((np.datetime64(dates[-1])-np.datetime64(r['last_observation_used']))<=np.timedelta64(8,'D') for r in rows)
        if fresh<.90*len(rows) or len(set(r['ticker'] for r in rows))<155:
            raise RuntimeError('海外信号覆盖不足。请运行 system.py sync 后再执行 refresh。')
        for row in read(core.R/'macro_inputs.csv'):
            if np.datetime64(dates[-1])-np.datetime64(row['latest'])>np.timedelta64(int(row['lag'])+12,'D'):
                raise RuntimeError('宏观输入过期 '+row['series'])
        residual.extras()
        pack=inference.load('--cpu' in sys.argv)
        assert stamp()==before
        inference.publish(pack)
        put(live/'source.json',dict(stamp=before,date=dates[-1]))
