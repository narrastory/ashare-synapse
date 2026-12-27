"""Fetch historical status and trade data for suspect windows, skipping already covered dates."""
from history import bs,Path,csv,time,sys
import duckdb
import datetime as dt
out=Path('raw/deep/bs')
out.mkdir(exist_ok=True)
def collect():
    d=duckdb.connect('data/ashare.duckdb',read_only=True)
    todo=d.execute("""select d.code,lower(exchange),min(d.date),max(d.date),count(*) n
      from daily d anti join baostock_audit b using(code,date)
      where d.exchange<>'BJ' and (d.amount is null or d.volume=0 or d.adj_factor is null
            or d.amount>d.volume*d.high*1.15 or d.amount<d.volume*d.low*.85)
      group by 1,2 order by n desc,d.code""").fetchall()
    d.close()
    for i,(code,ex,a,b,n) in enumerate(todo):
        f=out/(code+'.csv')
        if f.exists():continue
        r=bs.query_history_k_data_plus(ex+'.'+code,'date,code,open,high,low,close,volume,amount,tradestatus',
            start_date=str(a),end_date=str(b),frequency='d',adjustflag='3')
        if r.error_code!='0':raise RuntimeError((code,r.error_code,r.error_msg))
        rows=[]
        while r.next():rows.append(r.get_row_data())
        if r.error_code!='0':raise RuntimeError((code,r.error_code,r.error_msg))
        with f.with_suffix('.part').open('w',encoding='utf8',newline='') as fp:
            w=csv.writer(fp);w.writerow(r.fields);w.writerows(rows)
        f.with_suffix('.part').replace(f)
        if i%40==0:print(i,len(todo),code,len(rows),flush=True)
        time.sleep(.32)
if __name__=='__main__':
    if bs.login().error_code!='0':raise RuntimeError('login')
    try:collect()
    finally:bs.logout()
