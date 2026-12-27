"""Small TDX daily archives, checked against exchange calendar and secondary quotes."""
from download import raw,agent
import datetime as dt,struct,re,zipfile,time,requests,io,math,os,json
from pathlib import Path
import pyarrow as pa,pyarrow.parquet as pq
import duckdb
live=raw/'live'
live.mkdir(exist_ok=True)
TDX='https://www.tdx.com.cn'
PAGE=TDX+'/tdxonline/down/datadown_dc.html'
def get(url):
    for attempt in range(3):
        try:
            r=requests.get(url,headers={'User-Agent':agent,'Referer':TDX+'/'},timeout=(12,45))
            r.raise_for_status()
            return r.content
        except requests.RequestException as e:
            if attempt==2 or (e.response is not None and e.response.status_code in (403,429)):raise
            time.sleep(3+attempt)
def save(path,b):
    tmp=path.with_suffix(path.suffix+'.part')
    tmp.write_bytes(b)
    tmp.replace(path)
def listed():
    b=get(PAGE)
    dates=sorted(set(dt.datetime.strptime(k,'%Y%m%d').date() for k in re.findall(r'g4day/(\d{8})\.zip',b.decode('gb18030','ignore'))))
    if not dates:raise ValueError('no daily file links')
    save(live/'available.html',b)
    return dates
def download(day):
    ymd=day.strftime('%Y%m%d')
    path=live/(ymd+'.zip')
    if not path.exists():
        b=get(TDX+'/products/data/data/g4day/'+ymd+'.zip')
        with zipfile.ZipFile(io.BytesIO(b)) as z:
            if z.testzip():raise ValueError('CRC mismatch '+ymd)
            for ex in ('sh','sz','bj'):
                for suffix in ['.cod','.md1']:z.getinfo(ex+ymd[2:]+suffix)
        save(path,b)
        time.sleep(.38)
    return path
def decode(path,day,include_indices=False):
    with zipfile.ZipFile(path) as z:
        seen=set()
        for ex in ['sh','sz','bj']:
            stem=ex+day.strftime('%y%m%d')
            codes=z.read(stem+'.cod'); prices=z.read(stem+'.md1')
            if len(codes)%150 or len(prices)!=len(codes)//150*512:raise ValueError('TDX layout changed')
            for i in range(len(codes)//150):
                symbol=codes[i*150:i*150+6]
                if not symbol.isdigit():continue
                code=symbol.decode()
                tag=(ex+code)[:5]
                is_index=tag in ('sh000','sz399','bj899','sh880','sh881','sh887','sh888')
                if tag[:4] not in ('sh60','sh68','sz00','sz30','bj92') and not (include_indices and is_index):continue
                if (ex,code) in seen:raise ValueError(('duplicate instrument',ex,code))
                seen.add((ex,code))
                previous,o,h,l,c,clock,vol,amount=struct.unpack_from('<4x5dI8xQ8xd',prices,512*i)
                name=codes[i*150+40:i*150+65].split(b'\0')[0].decode('gb18030','replace').strip()
                if not all(map(math.isfinite,[previous,o,h,l,c,amount])):raise ValueError((day,code,'nonfinite'))
                yield dict(date=day,exchange=ex.upper(),code=code,feed_name=name,preclose=previous,
                           open=o,high=h,low=l,close=c,volume=vol,amount=amount,quote_time=clock,is_index=is_index)
def spot(day):
    # The two quote endpoints return the latest session only. Record their own as-of dates.
    folder=live/(day.strftime('%Y%m%d')+'_spot')
    folder.mkdir(exist_ok=True)
    names=[r['exchange'].lower()+r['code'] for r in decode(download(day),day) if r['volume']>0]
    def collect(provider):
        s=requests.Session();s.headers.update({'User-Agent':agent,'Referer':'https://finance.sina.com.cn/'})
        url='https://hq.sinajs.cn/list=' if provider=='sina' else 'https://qt.gtimg.cn/q='
        for start in range(0,len(names),70):
            file=folder/f'{provider}_{start:05d}.txt'
            if file.is_file():continue
            r=s.get(url+','.join(names[start:start+70]),timeout=20)
            r.raise_for_status()
            if len(r.content)<80:raise ValueError('empty quote batch')
            save(file,r.content);time.sleep(.38)
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(2) as pool:list(pool.map(collect,['sina','qq']))
def spot_rows(folder):
    for f in sorted(folder.glob('*.txt')):
        src=f.stem.split('_')[0]
        for ex,code,v in re.findall(r'(?:hq_str_|v_)(sh|sz|bj)(\d{6})="([^"]*)"',f.read_bytes().decode('gb18030','replace')):
            if not v:continue
            try:
                if src=='sina':
                    a=v.split(',');day=dt.date.fromisoformat(a[30])
                    o,h,l,c,prev,vol,m=map(float,[a[1],a[4],a[5],a[3],a[2],a[8],a[9]])
                    turn=pe=pb=mv=upper=lower=None
                else:
                    a=v.split('~');day=dt.datetime.strptime(a[30][:8],'%Y%m%d').date()
                    o,h,l,c,prev,vol=map(float,[a[5],a[33],a[34],a[3],a[4],a[36]])
                    if not code.startswith('68'):vol*=100
                    m=float(a[35].split('/')[-1])
                    def number(i):
                        try:return float(a[i])
                        except (ValueError,IndexError):return None
                    turn,pe,pb,mv,upper,lower=map(number,[38,39,46,44,47,48])
                yield dict(provider=src,code=code,date=day,open=o,high=h,low=l,close=c,preclose=prev,volume=round(vol),
                           amount=m,turn_pct=turn,pe=pe,pb=pb,float_mv_100m=mv,high_limit=upper,low_limit=lower)
            except (ValueError,IndexError):continue
if __name__=='__main__':
    days=listed()
    print(len(days),days[0],days[-1],flush=True)
    for d in reversed(days):download(d)
    print('daily packs ready',flush=True)
    spot(days[-1])
