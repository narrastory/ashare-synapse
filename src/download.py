"""Reproducible local snapshots. Only public, read-only data endpoints are used."""
import sys, os, time, re, json, hashlib, zipfile, argparse
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'.packages'))
import requests
os.chdir(ROOT)
raw = Path('raw')
raw.mkdir(exist_ok=True)
agent = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36'
tdx = 'https://data.tdx.com.cn/'
hf = 'https://huggingface.co/datasets/'
base = 'CryUshio/ashare-market-base/resolve/7943d4c4460117f7e6e933384e286b5e52c88afa/'
ell = 'ellendan/a-share-prices/resolve/c74a2d70361e8cae2a9093e1e293e31e6c421d62/'
quant = 'zsm2245/quant_data/resolve/41eed92d186366d238bc022afd3c2285f51c772e/'
fields_url = 'https://help.tdx.com.cn/quant/docs/markdown/TdxQuant.md/mindoc-1h10m001ic888.html'
def check_file(path,size,md5):
    if not path.is_file() or not path.stat().st_size: return False
    if size and path.stat().st_size!=size:return False
    if md5 and hashlib.md5(path.read_bytes()).hexdigest()!=md5:return False
    return True

def fetch(name,url,ref=None,size=None,md5=None,refresh=False):
    path=raw/name
    if not refresh and check_file(path,size,md5):return path
    path.parent.mkdir(exist_ok=True,parents=True)
    tmp=path.with_suffix(path.suffix+'.part')
    for retry in range(4):
        try:
            headers={'User-Agent':agent}
            if ref:headers['Referer']=ref
            if size and tmp.exists() and 0<tmp.stat().st_size<size:
                headers['Range']=f'bytes={tmp.stat().st_size}-'
            with requests.get(url,headers=headers,timeout=(15,90),stream=True) as r:
                r.raise_for_status()
                mode='ab' if r.status_code==206 and 'Range' in headers else 'wb'
                with tmp.open(mode) as f:
                    for block in r.iter_content(1024*1024):f.write(block)
                if not check_file(tmp,size,md5): raise ValueError('size or checksum mismatch')
                if path.suffix in ('.zip','.xlsx') and not zipfile.is_zipfile(tmp):
                    raise ValueError('invalid archive')
                if path.suffix=='.json':json.loads(tmp.read_bytes())
                if path.suffix=='.parquet':
                    with tmp.open('rb') as f:
                        if f.read(4)!=b'PAR1':raise ValueError('not Parquet')
                tmp.replace(path)
                print(name,path.stat().st_size,flush=True)
                return path
        except Exception as e:
            if retry==3:raise RuntimeError(f'{name} {str(e)[:160]}') from None
            time.sleep(2**retry)
def bse():
    rows=[]
    with requests.Session() as session:
        for page in range(100):
            for attempt in range(4):
                try:
                    r=session.post('https://www.bse.cn/nqxxController/nqxxCnzq.do',
                        headers={'Referer':'https://www.bse.cn/nq/listedcompany.html','User-Agent':agent},
                        data={'page':page,'typejb':'T','xxfcbj[]':'2','sortfield':'xxzqdm','sorttype':'asc'},timeout=30)
                    r.raise_for_status()
                    a=json.loads(r.content.decode().split('(',1)[1].rsplit(')',1)[0])[0]
                    if a['number']!=page:raise ValueError('BSE pagination')
                    break
                except Exception:
                    if attempt==3:raise
                    time.sleep(2**attempt)
            rows.extend(a['content'])
            if a['lastPage']:break
            time.sleep(.3)
    if len({i['xxzqdm'] for i in rows})!=a['totalElements'] or len(rows)<300:raise ValueError('BSE list')
    (raw/'bse.json.part').write_text(json.dumps(rows,ensure_ascii=False),encoding='utf8')
    (raw/'bse.json.part').replace(raw/'bse.json')
def core(refresh):
    fetch('hsjday.zip',tdx+'vipdoc/hsjday.zip',refresh=refresh)
    fetch('bjlday.zip','https://www.tdx.com.cn/products/data/data/vipdoc/bjlday.zip')
    lists(refresh)
def lists(refresh):
    for st in (1,8):
        for status in (2,3,7):
            url=f'https://query.sse.com.cn/sseQuery/commonQuery.do?STOCK_TYPE={st}&sqlId=COMMON_SSE_CP_GPJCTPZ_GPLB_GP_L&pageHelp.pageSize=10000&COMPANY_STATUS={status}'
            fetch(f'sh{st}_{status}.json',url,'https://www.sse.com.cn/',refresh=refresh)
            time.sleep(.25)
    for k,params in [('sz','1110&TABKEY=tab1'),('sz_del','1793_ssgs&TABKEY=tab2')]:
        fetch(k+'.xlsx','https://www.szse.cn/api/report/ShowReport?SHOWTYPE=xlsx&CATALOGID='+params,
            'https://www.szse.cn/market/product/stock/list/index.html',refresh=refresh)
    fetch('code.html','https://www.bse.cn/service/code_mapping.html',refresh=refresh)
    if refresh or not (raw/'bse.json').exists():bse()
def extra():
    files = ['stock_basic','stock_industry','stock_concept','daily','index_daily','adj_factor',
             'trade_calendar','fundamentals','valuation','dividends']
    jobs=[(f+'.parquet',hf+base+'base/'+f+'.parquet') for f in files]
    jobs+=[('CryUshio.txt',hf+base+'README.md'),('metadata.json',hf+base+'base/metadata.json')]
    for year in range(2010,2027):
        jobs.append((f'limit/{year}.parquet',hf+base+f'base/limit_up/{year}/limit_up.parquet'))
        if year>=2024:
            for t in ('detail','seat'):
                jobs.append((f'lhb/{t}_{year}.parquet',hf+base+f'base/lhb/{year}/{t}.parquet'))
    batch(jobs)
def batch(jobs,workers=3):
    errors=[]
    def run(args):
        try:fetch(*args)
        except Exception as e:errors.append(str(e))
    with ThreadPoolExecutor(workers) as pool:list(pool.map(run,jobs))
    if errors:raise RuntimeError(errors)
def finance(refresh):
    index=fetch('tdx_cw.txt',tdx+'tdxfin/gpcw.txt',refresh=refresh)
    jobs=[]
    for line in index.read_text().splitlines():
        name,digest,size=line.strip().split(',')
        if not re.fullmatch(r'gpcw\d{8}\.zip',name):raise ValueError(name)
        if int(size)>180:jobs.append(('cw/'+name,tdx+'tdxfin/'+name,None,int(size),digest))
    jobs.append(('tdx_fields.html',fields_url))
    batch(jobs)
def extended():
    batch([('ellendan.txt',hf+ell+'README.md'),('quant.txt',hf+quant+'README.md'),
           ('all-prices.csv',hf+ell+'all-prices.csv',None,2793906310),
           ('quant.duckdb',hf+quant+'quant.duckdb',None,3803983872)],2)
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('groups',nargs='+',choices=['core','extra','finance','extended'])
    p.add_argument('--refresh',action='store_true',help='Re-fetch live TDX and exchange lists. HF snapshots stay pinned.')
    a=p.parse_args()
    if 'core' in a.groups:core(a.refresh)
    if 'extra' in a.groups:extra()
    if 'finance' in a.groups:finance(a.refresh)
    if 'extended' in a.groups:extended()
