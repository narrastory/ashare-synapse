"""Optional BaoStock audit of the earliest quotes. Stream rows without deprecated DataFrame.append()."""
from pathlib import Path
import sys,csv,time,os,socket
root=Path(__file__).resolve().parents[1]
os.chdir(root)
sys.path[:0]=['stage/bs','.packages']
import baostock as bs
socket.setdefaulttimeout(25)
dest=Path('raw/baostock')
dest.mkdir(parents=True,exist_ok=True)
codes='000005 600646 000578 600709 000003 000004 600653 600604 600605 600606 600607 600608 600651 600652 600654 000502 000001 000002 000009 000012 600601 600602 600656 600665 000515 600568 002647 600600 600651'.split()
def fetch(code,dates=None):
    stock=('sh.' if code.startswith('6') else 'sz.')+code
    path=dest/(code+'.csv')
    if path.is_file():return
    start,end=dates or {'600568':('2015-11-18','2015-11-30'),'002647':('2025-03-01','2025-03-20')}.get(code,('1990-12-01','2003-12-31' if code in ('600646','000578','600709','600607') else '1996-12-31'))
    r=bs.query_history_k_data_plus(stock,'date,code,open,high,low,close,volume,amount,tradestatus',start_date=start,end_date=end,frequency='d',adjustflag='3')
    if r.error_code!='0': raise RuntimeError((code,r.error_code,r.error_msg))
    rows=[]
    while r.next():
        rows.append(r.get_row_data())
    if r.error_code!='0': raise ValueError(r.error_msg)
    print(stock,len(rows),rows[:1],flush=True)
    if rows:
        with path.open('w',encoding='utf8',newline='') as f:
            w=csv.writer(f)
            w.writerow(r.fields)
            w.writerows(rows)
    time.sleep(.35)
if __name__=='__main__':
    if bs.login().error_code!='0':raise SystemExit('login failed')
    try:
        if '--amounts' in sys.argv:
            import duckdb
            for code,first,last in duckdb.sql("""select code,min(ymd),max(ymd) from 'stage/tdx.parquet'
                where amount=0 and volume>0 group by code order by count(*) desc,code""").fetchall():
                def iso(n):return time.strftime('%Y-%m-%d',time.strptime(str(n),'%Y%m%d'))
                if code not in codes:fetch(code,(iso(first),iso(last)))
        else:
            for code in dict.fromkeys(codes):fetch(code)
    finally:bs.logout()
