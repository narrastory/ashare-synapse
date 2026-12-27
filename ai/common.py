"""A-share research system. All paths relative to this project; source database stays read-only."""
import os,sys,json,csv,time,hashlib
from pathlib import Path
os.environ.setdefault("OMP_NUM_THREADS","12")
os.environ.setdefault("OPENBLAS_NUM_THREADS","2")
os.environ.setdefault("MKL_NUM_THREADS","4")
import numpy as np
HOME=Path(__file__).resolve().parent
ROOT=HOME.parent
sys.path.append(str(ROOT/'.packages'))
CACHE=HOME/'cache'/'features'
REP=HOME/'reports'
MODELS=HOME/'models'
for p in [CACHE,REP,MODELS,HOME/'logs']:p.mkdir(parents=True,exist_ok=True)
H=60
SEED=20261226
PILOT=os.environ.get('AI_TRAINING_GRID')=='pilot'
# Fixed ahead of simulation. Each evaluation period uses labels strictly before its start.
FOLDS=[('seed','2019-01-01','2022-01-01'),('test22','2022-01-01','2024-01-01'),
       ('test24','2024-01-01','2026-01-01'),('test26','2026-01-01','2099-01-01'),
       ('final','2099-01-01','2100-01-01')]
def db():
    import duckdb
    c=duckdb.connect(str(ROOT/'data/ashare.duckdb'),read_only=True,config={'threads':8,'memory_limit':'8GB'})
    c.execute("set preserve_insertion_order=false")
    return c
def log(*args):print(time.strftime('%H:%M:%S'),*args,flush=True)
def put(path,value):
    tmp=path.with_suffix(path.suffix+'.part')
    tmp.write_text(json.dumps(value,default=lambda v:v.item() if isinstance(v,np.generic) else str(v),
        ensure_ascii=False,indent=2,allow_nan=False),encoding='utf8')
    tmp.replace(path)
def get(path):return json.loads(path.read_text(encoding='utf8'))
def csvout(path,rows):
    with path.open('w',encoding='utf-8-sig',newline='') as fp:
        w=csv.DictWriter(fp,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
def save(k,x):np.save(CACHE/(k+'.npy'),x,allow_pickle=False)
def arr(k,mode='r'):return np.load(CACHE/(k+'.npy'),mmap_mode=mode,allow_pickle=False)
def relrank(v):
    # mid-ranks, including ties. Centered percentiles on [-1,1].
    if not len(v):return np.empty(0,dtype=np.float32)
    un,ix,n=np.unique(v,return_inverse=True,return_counts=True)
    return ((2*np.cumsum(n)-n)[ix]/len(v)-1).astype('f')
def panel():
    dates=arr('dates')
    return dates,arr('offsets'),arr('day'),arr('id')
def bounds(tag):
    _,a,b=next(r for r in FOLDS if r[0]==tag)
    dates=arr('dates')
    l,r=dates.searchsorted([a,b])
    return int(l),int(r)
def years_weight(t,l):
    # Earlier regimes are retained. The last four years have most influence.
    return (.25+.75*np.exp2((t.astype('f')-l)/(4*243))).astype('f')
def setup(c):
    c.execute("create or replace temp table tickers as select code,(row_number() over(order by code)-1)::int as i from coverage")
    c.execute("create or replace temp table cal as select date,(row_number() over(order by date)-1)::int as t from (select distinct date from sessions)")
def fixed(v,k=1):
    v=np.asarray(v,dtype=np.float32)
    return np.where(np.isfinite(v),np.rint(100*np.tanh(v/k)),-128).astype('int8')
def first_index(a):
    return np.concatenate(([0],np.flatnonzero(np.diff(a))+1,[len(a)]))
