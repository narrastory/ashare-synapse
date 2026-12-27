"""Local AI entrypoint. No network and no broker integrations."""
from common import *
import argparse,subprocess,contextlib,zipfile,shutil
def invoke(*args):
    log('run',*args)
    subprocess.run([sys.executable,'-u',str(HOME/args[0]),*args[1:]],cwd=ROOT,check=True)
def source_stamp():
    with db() as c:
        n,d=c.execute('select count(*),max(date) from daily').fetchone()
    file=ROOT/'data/ashare.duckdb'
    return dict(rows=n,date=str(d),size=file.stat().st_size,mtime=file.stat().st_mtime_ns)
def refresh():
    snapshot=source_stamp()
    dirty=CACHE/'refresh.pending'
    dirty.touch()
    for k in ('bars','fundamental_features','context'):invoke(k+'.py')
    assert source_stamp()==snapshot,'data updated while building'
    put(CACHE/'source.json',snapshot)
    dirty.unlink()
def check_source():
    if (CACHE/'refresh.pending').exists() or not (CACHE/'source.json').exists() or source_stamp()!=get(CACHE/'source.json'):
        raise SystemExit('数据版本与特征不一致。请先执行 system.py refresh。')
def freeze():
    f=MODELS/'final'
    files=['up.txt','rank.ubj','risk.cbm','sector.txt','market.txt','encoder.pt','tabular.pt','fusion.json']
    params={name:hashlib.sha256((f/name).read_bytes()).hexdigest() for name in files}
    put(f/'manifest.json',dict(system='A-share 60',version=1,source=get(CACHE/'source.json'),
       features=get(CACHE/'features.json'),group_features=get(CACHE/'aggregate_names.json'),hashes=params,
       weights_order=['up','rank','safety','industry'],horizon=H,grid='pilot' if PILOT else 'daily'))
def pack():
    f=MODELS/'final'
    target=HOME/'ashare60.zip'
    with zipfile.ZipFile(target.with_suffix('.part'),'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for path in [*sorted(f.iterdir()),*sorted(HOME.glob('*.py')),HOME/'print_report.ps1',HOME/'environment.txt',HOME/'README.md',ROOT/'LICENSE',ROOT/'LICENSE-DATA.md']:
            if path.is_file() and path.suffix!='.npy':z.write(path,path.relative_to(ROOT).as_posix())
    target.with_suffix('.part').replace(target)
    with zipfile.ZipFile(target) as z:assert z.testzip() is None
def train():
    if PILOT:raise SystemExit('实验版本仅作存档，正常训练请取消 AI_TRAINING_GRID。')
    refresh()
    for k in ['trees','temporal','tabular','fusion','evaluate']:invoke(k+'.py')
    freeze()
    invoke('predict.py','--verify')
    invoke('audit.py')
    invoke('report.py')
    pack()
def query(code):
    check_source()
    with (REP/'latest.csv').open(encoding='utf-8-sig') as f:
        rows=list(csv.DictReader(f))
    if rows[0]['日期']!=get(CACHE/'source.json')['date']:raise SystemExit('请先执行 predict')
    match=[r for r in rows if r['代码']==code.zfill(6) or r['简称']==code]
    if not match:raise SystemExit('未匹配当前在市证券。使用当前六位代码或完整简称。')
    for row in match:
        for k,v in row.items():
            if '概率' in k and v:v=f'{float(v):.2%}'
            print(k,v or '—')
def main():
    if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf8')
    p=argparse.ArgumentParser(description='沪深北 A 股多模型预测系统')
    p.add_argument('action',choices=['predict','query','refresh','train','evaluate','check','pack'])
    p.add_argument('code',nargs='?')
    p.add_argument('--cpu',action='store_true',help='CPU 推理')
    a=p.parse_args()
    if a.action=='query':
        if not a.code:p.error('请提供股票代码')
        return query(a.code)
    if a.action=='pack':return pack()
    if a.action=='train':return train()
    if a.action=='refresh':refresh()
    check_source()
    if a.action in ('predict','refresh'):invoke('predict.py',*(['--cpu'] if a.cpu else []))
    else:
        if get(MODELS/'final/manifest.json')['source']!=get(CACHE/'source.json'):
            raise SystemExit('当前特征版本与训练快照不一致。历史测试请查原报告，更新测试需完整重训。')
        if a.action=='evaluate':invoke('evaluate.py')
        if a.action=='check':
            invoke('predict.py','--verify')
            invoke('audit.py')
if __name__=='__main__':
    # Cooperate with the existing updater, without touching the published DB.
    if os.name=='nt':
        import msvcrt
        with (HOME/'ai.lock').open('a+b') as fp:
            if fp.tell()==0:fp.write(b'0');fp.flush()
            fp.seek(0)
            msvcrt.locking(fp.fileno(),msvcrt.LK_NBLCK,1)
            main()
    else:main()
