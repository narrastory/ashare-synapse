"""Decode the TDX record layout, build exchange listings, preserve original market codes."""
from download import raw,ROOT
import zipfile,struct,collections,re,html,json,csv,sys,warnings
from datetime import date,datetime
from pathlib import Path
import numpy as np
import duckdb,openpyxl
import pyarrow as pa
import pyarrow.parquet as pq
stage=Path('stage')
stage.mkdir(exist_ok=True)
for p in ['data','reports']: Path(p).mkdir(exist_ok=True)
warnings.filterwarnings('ignore',message='Workbook contains no default style.*')
def day(d):
    if d in ['-',None,'']:return None
    if isinstance(d,datetime):return d.date()
    return datetime.strptime(str(d).replace('-','').strip(),'%Y%m%d').date()
def xlsx(f):
    b=openpyxl.load_workbook(raw/f,read_only=True)
    ws=b.active
    ws.reset_dimensions()
    rows=list(ws.values)
    b.close()
    return rows[1:]
def store(name,rows):
    pq.write_table(pa.Table.from_pylist(rows),stage/(name+'.parquet'),compression="zstd")

def listings():
    stocks={}
    def add(code,exchange,name,board,start,end=None,company=None,province=None,industry=None):
        if code in stocks or not re.fullmatch(r'\d{6}',code):raise ValueError(code)
        first=day(start)
        stocks[code]=dict(code=code,exchange=exchange,name=re.sub(r'\s+','',name),
                board=board,list_date=max(first,date(2021,11,15)) if exchange=='BJ' else first,
                delist_date=day(end),is_delisted=bool(day(end)),
                company=company,province=province,industry=industry,
                selected_date=first if exchange=='BJ' and first<date(2021,11,15) else None,
                security_type='CDR' if code.startswith('689') else 'A')
    for t in (1,8):
        for status in (2,3,7):
            rows=json.loads((raw/f'sh{t}_{status}.json').read_bytes())['result']
            for x in rows:
                add(x['A_STOCK_CODE'],'SH',x['COMPANY_ABBR'],'沪市主板' if t==1 else '科创板',
                    x['LIST_DATE'],x['DELIST_DATE'],x['FULL_NAME'],x['AREA_NAME_DESC'],x['CSRC_CODE_DESC'])
    for r in xlsx('sz.xlsx'):
        add(r[4],'SZ',r[5],'深市主板' if r[0]=='主板' else r[0],r[6],None,r[1],r[15],r[17])
    for code,name,start,end in xlsx('sz_del.xlsx'):
        if code.startswith(('00','30')):add(code,'SZ',name,'深市主板' if code.startswith('00') else '创业板',start,end)
    for x in json.loads((raw/'bse.json').read_bytes()):
        add(x['xxzqdm'],'BJ',x['xxzqjc'],'北交所',x['fxssrq'] or x['xxgprq'],None,None,x['xxssdq'],x['xxhyzl'])
    add('920680','BJ','广道退','北交所',20211115,20260105,'深圳市广道数字技术股份有限公司','广东省')
    add('920305','BJ','云创退','北交所',20210826,20260730,'南京云创大数据科技股份有限公司','江苏省')
    aliases=[dict(old_code=a,code=b,effective_date=day(d)) for a,b,d in [
        ('000022','001872',20181226),('000043','001914',20191216),
        ('300114','302132',20250217),('600849','601607',20100309)]]
    table=(raw/'code.html').read_text(encoding='utf8')
    for row in re.findall('<tr[^>]*>(.*?)</tr>',table,re.S):
        a=re.sub('<[^>]+>',' ',row).split()
        if len(a)>=5 and re.fullmatch(r'920\d{3}',a[-1]):
            old,code=a[-2:]
            pilot=old in ('833819','830799','831445','430489','839167','834682')
            aliases.append(dict(old_code=old,code=code,effective_date=day(20250506 if pilot else 20251009)))
    if len(aliases)!=252:raise ValueError('Unexpected alias count')
    transfers=[dict(old_code=c,code=new,name=n,selected_date=day(20200727),bj_end=day(end)) for c,new,n,end in [
        ('832317','688287','观典防务',20220426),('833874','301192','泰祥股份',20220718),('833994','301321','翰博高新',20220725)]]
    store('stock',list(stocks.values()))
    store('aliases',aliases)
    store('transfers',transfers)
    return stocks,transfers

def bars(stocks,transfers):
    dtype=np.dtype('<u4,<i4,<i4,<i4,<i4,<f4,<u4,<u4')
    writers={}
    counts=collections.Counter()
    # Batch small arrays together so row groups don't align to individual tickers.
    chunks=collections.defaultdict(list)
    def flush(tag):
        if not chunks[tag]:return
        tab=pa.concat_tables(chunks[tag]).combine_chunks()
        if tag not in writers:writers[tag]=pq.ParquetWriter(stage/(tag+'.parquet'),tab.schema,compression='zstd')
        writers[tag].write_table(tab,row_group_size=65536)
        chunks[tag].clear()
    def decode(tag,code,b,ex,lower=0):
        if len(b)%32:raise ValueError('Invalid day file '+code)
        arr=np.frombuffer(b,dtype)
        arr=arr[arr['f0']>=lower]
        if len(arr)==0:raise ValueError('No prices for '+code)
        t,o,h,l,c,amt,v,flag=[arr[f] for f in arr.dtype.names]
        if np.any(t[1:]<=t[:-1]):
            if tag!='indices':raise ValueError('Date order '+code)
            # SH000833 has an out-of-order segment. Keep last source record per date.
            ix=len(t)-1-np.unique(t[::-1],return_index=True)[1]
            counts['duplicate_index_dates']+=len(t)-len(ix)
            t,o,h,l,c,amt,v,flag=[arr[f][ix] for f in arr.dtype.names]
        volume=v.astype('int64')
        big=(flag>>16)==0xc364
        volume[big]=volume[big]*100+(flag[big]&65535)
        if big.any() and np.any((flag[big]&65535)>=100):raise ValueError('volume format')
        counts['large_volume']+=int(big.sum())
        table=pa.table(dict(code=np.full(len(t),code if tag!='indices' else ex+code,dtype='U8'),
                 ymd=t,o=o,h=h,l=l,c=c,volume=volume,amount=amt,extended_volume=big))
        chunks[tag].append(table)
        if len(chunks[tag])>=96:flush(tag)
        counts[tag]+=len(t)
    with zipfile.ZipFile(raw/'hsjday.zip') as z:
        keys={k[-12:-4]:k for k in z.namelist() if k.endswith('.day')}
        extra=[k for k in keys if k[:4] in ('sh60','sh68','sz00','sz30','bj92')
               and k[2:] not in stocks and k[2:] not in ('300114','600849')]
        if extra:raise ValueError('Unclassified symbols '+str(extra))
        for code,x in sorted(stocks.items()):
            ex=x['exchange']
            k=ex.lower()+code
            if k not in keys:
                print('No TDX history',code);continue
            decode('tdx',code,z.read(keys[k]),ex)
        for k,path in sorted(keys.items()):
            if k[:5] in ('sh000','sz399','bj899','sh880','sh881','sh887','sh888'):
                decode('indices',k[2:],z.read(path),k[:2].upper())
    with zipfile.ZipFile(raw/'bjlday.zip') as z:
        for x in transfers:
            c=x['old_code']
            decode('tdx',c,z.read(f'bj{c}.day'),'BJ',20200727)
    for tag in chunks:flush(tag)
    for writer in writers.values():writer.close()
    print('decoded',counts,flush=True)

def finance():
    s=(raw/'tdx_fields.html').read_text(encoding='utf8')
    fields={}
    for row in re.findall('<tr[^>]*>(.*?)</tr>',s,re.S):
        a=[html.unescape(re.sub('<[^>]+>','',x)).strip() for x in re.findall('<td[^>]*>(.*?)</td>',row,re.S)]
        if a and re.fullmatch('FN[0-9]+',a[0]):fields[a[0]]=a[-1]
    writer=None
    periods=[]
    blocks=[]
    def flush():
        nonlocal writer
        if not blocks:return
        batch=pa.concat_tables(blocks).combine_chunks()
        if writer is None:writer=pq.ParquetWriter(stage/'cw.parquet',batch.schema,compression='zstd')
        writer.write_table(batch)
        blocks.clear()
    for f in sorted((raw/'cw').glob('gpcw*.zip')):
        with zipfile.ZipFile(f) as z:b=z.read(f.stem+'.dat')
        version,ymd,n,_,width,_=struct.unpack_from('<hIHIII',b)
        if n==0:continue
        if width%4 or f.stem!='gpcw'+str(ymd):raise ValueError(f)
        idx=np.frombuffer(b,dtype='S6,u1,<u4',count=n,offset=20)
        offsets=idx['f2']
        base=20+n*11
        if not np.array_equal(offsets,base+width*np.arange(n)):raise ValueError(f)
        cols=width//4
        values=np.frombuffer(b,dtype='<f4',offset=base,count=n*cols).reshape(n,cols)
        data=dict(code=idx['f0'].astype('U6'),stat_date=pa.array([day(ymd)]*n,type=pa.date32()))
        for i in range(cols):data[f'FN{i+1}']=values[:,i]
        blocks.append(pa.table(data))
        if len(blocks)>=14:flush()
        periods.append((ymd,n,cols))
    flush()
    writer.close()
    with open('reports/financial_fields.csv','w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f)
        w.writerow(['column','tdx_api_description'])
        for i in range(1,cols+1):w.writerow([f'FN{i}',fields.get(f'FN{i}','')])
    print('financial records',len(periods),sum(r[1] for r in periods),periods[0],periods[-1],flush=True)
if __name__=='__main__':
    stocks,transfers=listings()
    if '--finance-only' not in sys.argv:bars(stocks,transfers)
    if '--bars-only' not in sys.argv:finance()
