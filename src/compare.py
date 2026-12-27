"""Cross-check every overlapping bar, store only differences and supplemental candidates."""
from prepare import *
db=duckdb.connect(config={'threads':5,'memory_limit':'4GB'})
run=db.execute
run("set preserve_insertion_order=false")
run("create temp table ref as select code::int as id,ymd::int as d,o,h,l,c,volume from 'stage/tdx.parquet'")
run("create view valid as select code from 'stage/stock.parquet'")
for tag,query in [
    ('hf',"""select stock_code as code, date, open,high,low,close,volume,amount from 'raw/daily.parquet'"""),
    ('quant',"""select right(code,6) as code,date,open,high,low,close,volume,amount from 'stage/quant_daily_bar.parquet'"""),
    ('prices',"""select left(code,6) as code,date,open,high,low,close,volume*100 as volume,turnover*1000 as amount from 'stage/price_extras.parquet'"""),
    ('sina',"""select code,strptime(ymd::varchar,'%Y%m%d') as date,o/100 as open,h/100 as high,l/100 as low,c/100 as close,volume,NULL::double as amount from 'stage/early.parquet'""")]:
    run(f"""create or replace temp table candidate as
        select b.code::int id,(year(date)*10000+month(date)*100+day(date))::int d,
            round(open*100)::int o,round(high*100)::int h,round(low*100)::int l,round(close*100)::int c,
            round(volume)::bigint as volume,amount::double as amount
        from ({query}) b semi join valid using(code)
        where volume>0 and low>0 and open between low and high and close between low and high""")
    run(f"""copy (select lpad(a.id::varchar,6,'0') as code,a.d ymd,a.o,a.h,a.l,a.c,a.volume,a.amount,
       b.c as tdx_close,b.volume as tdx_volume,'{tag}' as src
       from candidate a left join ref b using(id,d)
       where b.id is null or a.c<>b.c or a.o<>b.o or a.h<>b.h or a.l<>b.l or b.volume=0)
       to 'stage/diff_{tag}.parquet' (format parquet, compression zstd)""")
    print(tag,run('select count(*) from candidate').fetchone(),
          run(f"""select count(*),count(*) filter(tdx_close is null), count(*) filter(tdx_close<>c),
            count(distinct code) filter(tdx_close is null) from 'stage/diff_{tag}.parquet'""").fetchone(),flush=True)
    print(run(f"""select code,count(*),min(ymd),max(ymd) from 'stage/diff_{tag}.parquet' where tdx_close is null
            group by code order by 2 desc limit 12""").fetchall(),flush=True)
