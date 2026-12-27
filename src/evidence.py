"""Transform archived comparison datasets. No source code or pickle files executed."""
from download import raw,ROOT
import numpy as np
import pyarrow as pa,pyarrow.parquet as pq
import hashlib,zipfile,re,io,datetime,openpyxl,json,csv,sys
from pathlib import Path
p=raw/'deep'
cache=Path('stage/evidence')
cache.mkdir(parents=True,exist_ok=True)
def save(name,rows):
    t=rows if isinstance(rows,pa.Table) else pa.Table.from_pylist(rows)
    print(name,len(t),flush=True)
    pq.write_table(t,cache/f'{name}.parquet',compression='zstd')
def readz(z,name):return pq.read_table(io.BytesIO(z.read(name)))
def status():
    states=[]; names=[]; sessions=[]
    with zipfile.ZipFile(p/'ashare_status_v2.zip') as z:
        root='ashare_status_v2/'
        state={r['symbol']:r['state'] for r in readz(z,root+'2016-01-04_2016-01-29/initial.parquet').to_pylist()}
        def add(s,d,v):
            states.append(dict(symbol=s,dt=d,member=bool(v&1),is_st=None if v&8 else bool(v&2),
                               halted=None if v&16 else bool(v&4)))
        for s,v in state.items():add(s,datetime.date(2016,1,4),v)
        from collections import defaultdict,Counter
        counts=Counter(state.values())
        for k in sorted(x for x in z.namelist() if x.startswith(root) and x.endswith('/changes.parquet')):
            part=k.rsplit('/',1)[0]
            changes=defaultdict(list)
            for e in readz(z,k).to_pylist():changes[e['date']].append(e)
            for day in readz(z,part+'/coverage.parquet').to_pylist():
                sessions.append(day)
                for r in changes[day['date']]:
                    s=r['symbol'];v=r['state'];before=state.get(s,0)
                    if r['before']!=before:raise ValueError((day['date'],s,before,r))
                    counts[before]-=1;counts[v]+=1;state[s]=v;add(s,r['date'],v)
                for key,bit in [('members',1),('st',2),('paused',4),('st_unknown',8),('paused_unknown',16)]:
                    if sum(n for v,n in counts.items() if v&bit)!=day[key]:raise ValueError((day,key,counts))
            names+=readz(z,part+'/name_changes.parquet').to_pylist()
        save('states',states);save('state_coverage',sessions)
    nr=[]
    for n in names:
        nr.append(dict(original_code=n['symbol'][:6],effective=n['change_date'],announced=n['report_date'],
                       old_name=n['original_name'],new_name=n['stock_name'],source='status'))
    for file,kind in [('szname2.xlsx','szse'),('szname.probe','szse_full')]:
        wb=openpyxl.load_workbook(io.BytesIO((p/file).read_bytes()),read_only=True)
        ws=wb.active;ws.reset_dimensions()
        for dt,c,_,old,new in list(ws.values)[1:]:
            if c.startswith(('00','30')):
                nr.append(dict(original_code=c,effective=datetime.date.fromisoformat(dt),announced=None,
                               old_name=old,new_name=new,source=kind))
        wb.close()
    save('names',nr)
    with zipfile.ZipFile(p/'shenwan_industry.zip') as z:
        for name in ['industry_initial','industry_changes','industry_catalog','industry_latest']:
            save(name,readz(z,'shenwan_industry/'+name+'.parquet'))
def qlib():
    manifest=json.loads((p/'qlib_manifest.txt').read_bytes())
    hashes={r['path']:r['sha256'] for r in manifest['files']}
    with zipfile.ZipFile(p/'cn_data.zip') as z:
        def get(k):
            b=z.read(k)
            if hashlib.sha256(b).hexdigest()!=hashes[k]:raise ValueError(k)
            return b
        dates=np.array(get('cn_data/calendars/day.txt').decode().split(),dtype='datetime64[D]')
        blocks=[]; writer=None
        for i,k in enumerate(sorted(q for q in z.namelist() if q.endswith('/close.day.bin'))):
            symbol=k.split('/')[-2]
            data={}
            for v in ['close','open','high','low','up_limit','down_limit','volume','vwap','factor']:
                vals=np.frombuffer(get(k.replace('close.day.bin',v+'.day.bin')),'<f4')
                if v=='close':
                    idx=int(vals[0]);n=len(vals)-1
                    data={'code':np.full(n,symbol[:6]),'date':dates[idx:idx+n]}
                if n!=len(vals)-1 or idx!=int(vals[0]):raise ValueError(k)
                data[v]=pa.array(vals[1:],from_pandas=True)
            blocks.append(pa.table(data))
            if len(blocks)>=60:
                b=pa.concat_tables(blocks).combine_chunks()
                if writer is None: writer=pq.ParquetWriter(cache/'qlib.parquet',b.schema,compression='zstd')
                writer.write_table(b);blocks.clear()
        if blocks:writer.write_table(pa.concat_tables(blocks))
        writer.close()
        print('qlib',i+1,len(dates),flush=True)
        print(get('cn_data/instruments/st.txt')[:100])
        (cache/'st.tsv').write_bytes(get('cn_data/instruments/st.txt'))
if __name__=='__main__':
    if '--qlib' not in sys.argv:status()
    if '--status' not in sys.argv:qlib()
