"""Collect public corporate-action factors for Beijing and uncovered tickers; do not execute JS."""
from download import raw,agent
import json,zipfile,re,time,requests,duckdb
def retrieve(refresh=False):
    codes={'bj'+r['xxzqdm'] for r in json.loads((raw/'bse.json').read_bytes())}
    codes.update(['bj920680','bj920305','bj833994','bj832317','bj833874'])
    seen={r[0] for r in duckdb.sql("select distinct stock_code from 'raw/adj_factor.parquet'").fetchall()}
    with zipfile.ZipFile(raw/'hsjday.zip') as z:
        for k in z.namelist():
            if k[-12:-8] in ['sh60','sh68','sz00','sz30'] and k[-10:-4] not in seen:
                codes.add(k[-12:-4])
    directory=raw/'sina'
    directory.mkdir(exist_ok=True)
    failed=[]
    with requests.Session() as s:
        for i,c in enumerate(sorted(codes)):
            path=directory/(c+'.json')
            if path.exists() and not refresh:continue
            url='https://finance.sina.com.cn/realstock/company/'+c+'/hfq.js'
            try:
                r=s.get(url,headers={'User-Agent':agent},timeout=10)
                r.raise_for_status()
                obj=json.JSONDecoder().raw_decode(r.content.decode('ascii','ignore').split('=',1)[1].lstrip())[0]
                if not obj['data'] or not all(re.fullmatch(r'\d{4}-\d{2}-\d{2}',x['d']) and float(x['f'])>0 for x in obj['data']):raise ValueError('invalid factors')
                path.write_text(json.dumps(obj['data']),encoding='utf8')
            except Exception as e:
                failed.append(c)
                if len(failed)<6:print(c,str(e)[:110])
                if len(failed)>10 and len(failed)>.9*(i+1): break
            time.sleep(.28)
    print('Sina factors',len(list(directory.glob('*.json'))),'missing',failed)
if __name__=='__main__':
    import sys
    retrieve('--refresh' in sys.argv)
