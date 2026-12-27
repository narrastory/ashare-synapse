"""Normalize external files, keeping source tables separate and read-only."""
from prepare import *
def write_query(db,sql,path):
    t=db.sql(sql).to_arrow_reader(batch_size=131072)
    with pq.ParquetWriter(path,t.schema,compression='zstd') as w:
        for part in t: w.write_batch(part)
    print(path,pq.ParquetFile(path).metadata.num_rows,flush=True)
def aux():
    # Restrict third-party DuckDB to reading known physical tables only.
    db=duckdb.connect('raw/quant.duckdb',read_only=True,config={'enable_external_access':'false','threads':4,'memory_limit':'2GB'})
    actual=set(x[0] for x in db.execute("select table_name from duckdb_tables() where schema_name='main'").fetchall())
    for t in ['adj_factor','index_member','daily_bar','financial_report','fin_extra','st_daily','market_sentiment','dividend']:
        if t not in actual: raise ValueError(t)
        write_query(db,'select * from main.'+t,stage/('quant_'+t+'.parquet'))
    db.close()
    db=duckdb.connect(config={'threads':5,'memory_limit':'3GB'})
    db.execute("set preserve_insertion_order=false")
    db.execute("""copy (select * from read_csv('raw/all-prices.csv',header=true,
            types={'date':'DATE','code':'VARCHAR','list_date':'DATE'},sample_size=100000))
            to 'stage/price_extras.parquet' (format parquet, compression zstd)""")
    print('CSV converted',flush=True)
def actions():
    bonus=[]
    for f in sorted((raw/'bonus').glob('*.json')):
        res=json.loads(f.read_bytes())['result']
        bonus.extend(res['data'])
    if len(bonus)!=res['count'] or len({(x['SECURITY_CODE'],x['REPORT_DATE']) for x in bonus})!=len(bonus):
        raise ValueError('Dividend count')
    store('bonus',bonus)
    factors=[]
    for f in sorted((raw/'sina').glob('*.json')):
        for x in json.loads(f.read_bytes()):
            factors.append(dict(code=f.stem[-6:],ex_date=day(x['d']),back_factor=float(x['f'])))
    store('sina_factor',factors)
    early=[]
    for f in sorted((raw/'early').glob('*.json')):
        for x in json.loads(f.read_bytes()):
            early.append(dict(code=f.stem[-6:],ymd=int(x['day'].replace('-','')),
                              volume=int(x['volume']),**{k:round(float(x[t])*100)
                              for k,t in zip('ohlc',['open','high','low','close'])}))
    store('early',early)
if __name__=='__main__':
    actions()
    if '--events-only' not in sys.argv:aux()
