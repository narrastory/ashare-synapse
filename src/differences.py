"""Re-query Qlib disagreements against online daily archives."""
from history import *
import corroborate as co
import duckdb
def fetch_missing():
    db=duckdb.connect('data/ashare.duckdb',read_only=True)
    tasks=db.execute("""select code,lower(exchange),year(date)//2*2,min(date),max(date)
             from reference_review join coverage using(code) group by all order by 1,3""").fetchall()
    db.close()
    co.folder=Path('raw/deep/extra')
    co.folder.mkdir(exist_ok=True)
    def bao():
        if bs.login().error_code!='0':raise RuntimeError('login')
        try:
            for code,ex,y,a,b in tasks:
                folder=co.folder/str(y)
                folder.mkdir(exist_ok=True)
                f=folder/(code+'.csv')
                if f.exists():continue
                r=bs.query_history_k_data_plus(ex+'.'+code,'date,code,open,high,low,close,volume,amount,tradestatus',
                 start_date=str(a),end_date=str(b),frequency='d',adjustflag='3')
                if r.error_code!='0':raise RuntimeError(r.error_msg)
                with f.with_suffix('.part').open('w',encoding='utf8',newline='') as fp:
                    w=csv.writer(fp);w.writerow(r.fields)
                    while r.next():w.writerow(r.get_row_data())
                    if r.error_code!='0':raise RuntimeError(r.error_msg)
                f.with_suffix('.part').replace(f);time.sleep(.4)
        finally:bs.logout()
    with co.ThreadPoolExecutor(3) as pool:
        jobs=[pool.submit(bao),pool.submit(co.fetch,'sohu',tasks),pool.submit(co.fetch,'qq',tasks)]
        for job in jobs:job.result()
if __name__=='__main__':fetch_missing()
