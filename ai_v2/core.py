"""V2 reads V1 arrays without modifying the baseline. Paths anchored to this file."""
import sys,os
from pathlib import Path
V=Path(__file__).resolve().parent
sys.path.insert(0,str(V.parent/'ai'))
from common import *
C=V/'cache'; M=V/'models'; R=V/'reports'; REF=V/'reference'; RAW=V/'raw'
for folder in [C,M,R,REF,RAW,V/'logs']:folder.mkdir(exist_ok=True)
def ca(name,mode='r'):return np.load(C/(name+'.npy'),mmap_mode=mode,allow_pickle=False)
def store(name,x):np.save(C/(name+'.npy'),x,allow_pickle=False)
def mem(name,shape,dtype='f'):return np.lib.format.open_memmap(C/(name+'.npy'),mode='w+',shape=shape,dtype=dtype)
def digest(p):
    with open(p,'rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def read(p):
    with p.open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def zscore(x):
    ok=np.isfinite(x)
    if not ok.any():return np.zeros_like(x)
    a=x[ok];return np.where(ok,np.clip((x-a.mean())/max(a.std(),1e-7),-3,3),0)
def prepare_reference():
    """Freeze the freshly trained V1 predictions needed for walk-forward training."""
    import shutil
    if (V/'earlier').exists():
        raise RuntimeError('已有早期实验缓存。请在独立干净副本中重训。')
    if (CACHE/'refresh.pending').exists() or not (CACHE/'source.json').exists():
        raise RuntimeError('请先运行 python ai/system.py train。')
    src=get(CACHE/'source.json')
    dbfile=ROOT/'data/ashare.duckdb'
    if (get(MODELS/'final/manifest.json')['source']!=src or
        src['mtime']!=dbfile.stat().st_mtime_ns or src['size']!=dbfile.stat().st_size):
        raise RuntimeError('V1 训练快照与当前数据不一致。')
    required=[REP/k for k in ['latest.csv','evaluation.json','periods.csv','strategies.csv','splits.csv']]
    if not all(p.is_file() for p in required) or not all((MODELS/tag/'system.npy').is_file() for tag,_,_ in FOLDS if tag!='seed'):
        raise RuntimeError('缺少 V1 的分期预测或回测结果，请先执行 V1 完整训练。')
    if (REF/'baseline.json').exists():
        freeze()
        assert_data()
        return
    for p in required:
        shutil.copy2(p,REF/p.name)
    for tag,_,_ in FOLDS:
        dst=REF/'models'/tag
        dst.mkdir(exist_ok=True,parents=True)
        for p in (MODELS/tag).iterdir():
            if p.is_file() and p.suffix in ('.pt','.json','.npy','.cbm','.txt','.ubj'):
                shutil.copy2(p,dst/p.name)
    freeze()
    assert_data()

def freeze():
    manifest=REF/'baseline.json'
    files=[p for p in REF.rglob('*') if p.is_file() and p!=manifest]
    hashes={p.relative_to(REF).as_posix():digest(p) for p in files}
    for p,h in hashes.items():
        if p.startswith('models'): src=HOME/p
        elif p.endswith('.zip'):src=HOME/p
        elif p.endswith('.pdf'):src=ROOT/'output/pdf'/p
        else:src=REP/p
        assert digest(src)==h,p
    if manifest.exists():assert get(manifest)['hashes']==hashes
    else:put(manifest,dict(hashes=hashes,source=get(CACHE/'source.json')))
    log('baseline identical',len(hashes))
def assert_data():
    assert get(CACHE/'source.json')==get(REF/'baseline.json')['source']
    assert not (CACHE/'refresh.pending').exists()
    assert str(arr('dates')[-1])==get(CACHE/'source.json')['date']
if __name__=='__main__':freeze();assert_data()
