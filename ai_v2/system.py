"""Command interface for frozen A-share V2, isolated live scores, and reproducible studies."""
from core import *
import argparse,subprocess,zipfile,shutil
def run(*args):
    log('run',*args)
    subprocess.run([sys.executable,'-u',str(V/args[0]),*args[1:]],cwd=ROOT,check=True)
def hashes():
    files=[f for p in (M/'final',REF/'models/final') for f in p.glob('*') if f.suffix not in ('.npy','.part')]
    return {f.relative_to(ROOT).as_posix():digest(f) for f in files}
def certify():
    put(V/'manifest.json',dict(version='2.0',snapshot=get(REF/'baseline.json')['source'],weights=hashes(),formula=[.70,.15,.15]))
def check():
    manifest=get(V/'manifest.json')
    if hashes()!=manifest['weights']:raise RuntimeError('权重摘要与发布清单不一致。')
def pack():
    check()
    target=V/'ashare-v2.zip'
    files=[*V.glob('*.py'),*V.glob('*.ps1'),V/'README.md',V/'manifest.json',REF/'baseline.json',
        *[ROOT/k for k in hashes()],*HOME.glob('*.py'),HOME/'environment.txt',ROOT/'LICENSE',ROOT/'LICENSE-DATA.md',
        *[R/name for name in ('model_report.html','macro_inputs.csv','global_inputs.csv','latest.csv','latest.json',
           'metrics.json','paired.csv','robustness.csv','domestic.csv','earlier.csv','nav.csv','audit.json','strategies.csv',
           'domestic.json','earlier.json','splits.csv','archive.json','costs.csv','probabilities.csv','crosscheck.csv',
           'inventory.csv','selections.csv','ledger.csv','daily.csv')]]
    if (R/'missing.csv').exists():files.append(R/'missing.csv')
    with zipfile.ZipFile(target.with_suffix('.part'),'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for f in files:z.write(f,f.relative_to(ROOT).as_posix())
    with zipfile.ZipFile(target.with_suffix('.part')) as z:
        assert z.testzip() is None
        for name,h in hashes().items():assert hashlib.sha256(z.read(name)).hexdigest()==h
    target.with_suffix('.part').replace(target);log('package validated',target.stat().st_size)
def query(code,snapshot):
    live=V/'live/reports/latest.csv'
    f=R/'latest.csv' if snapshot or not live.exists() else live
    if not f.exists():raise SystemExit('未找到本地评分，请先准备数据并执行 python ai_v2/system.py refresh。')
    rows=read(f);match=[r for r in rows if r['代码']==code.zfill(6) or r['简称']==code]
    if not match:raise SystemExit('请使用当前六位代码或完整简称。')
    for row in match:
        print('来自',f.relative_to(ROOT))
        for k,v in row.items():
            if v and ('概率' in k or k.startswith(('回撤','收益','尾部'))):v=f'{float(v):.2%}'
            print(k,v or '—')
def main():
    ap=argparse.ArgumentParser(description='A 股多模型 V2.0 | 研究与评分')
    ap.add_argument('task',choices=['query','predict','sync','refresh','check','evaluate','train','archive','report','pack'])
    ap.add_argument('code',nargs='?')
    ap.add_argument('--snapshot',action='store_true')
    ap.add_argument('--cpu',action='store_true')
    args=ap.parse_args()
    if args.task=='query':
        if not args.code:ap.error('缺少代码')
        return query(args.code,args.snapshot)
    cpu=['--cpu'] if args.cpu else []
    if args.task=='train':
        prepare_reference()
        for file in ['targets','graph','states','paths','macro','boost','residual','experts','signals','allocator','compare']:
            run(file+'.py')
        run('inference.py','--verify')
        run('domestic.py')
        run('earlier.py')
        for file in ['prices','audit_v2','report_v2']:run(file+'.py')
        certify();pack();return
    if args.task=='archive':return run('prices.py')
    if args.task=='sync':return run('live.py','--sync')
    check()
    if args.task=='predict':return run('inference.py',*cpu)
    if args.task=='refresh':return run('live.py',*cpu)
    if args.task=='check':run('inference.py','--verify');return run('audit_v2.py')
    if args.task=='evaluate':return run('compare.py')
    if args.task=='report':return run('report_v2.py')
    if args.task=='pack':return pack()
if __name__=='__main__':
    if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf8')
    if os.name=='nt':
        import msvcrt
        with (V/'v2.lock').open('a+b') as f:
            if not f.tell():f.write(b'0');f.flush()
            f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            main()
    else:main()
