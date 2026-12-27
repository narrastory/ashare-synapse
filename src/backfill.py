"""Query missing stock/session pairs, storing only the matching observations."""
from history import *
import duckdb,datetime as dt
import corroborate
def collect():
    db=duckdb.connect('data/ashare.duckdb',read_only=True)
    db.execute("""create temp table missing as
      with t as (select g.code,g.exchange,s.session_no+i num from gaps g join sessions s on g.exchange=s.exchange
       and s.date=g.prior_date, lateral range(1,g.sessions_absent+1) r(i) where g.prior_date<'2016-01-04')
      select code,lower(t.exchange) ex,date from t join sessions s on s.exchange=t.exchange and s.session_no=t.num
        where date<'2016-01-04'
      union select code,lower(c.exchange),date from coverage c join sessions s using(exchange)
        where c.list_date<=date and date<c.first_date and date<'2016-01-04'""")
    quotes=db.execute("""select code,ex,year(date)//2*2 y,min(date),max(date) from missing where date<'1997-01-01'
               group by all order by min(date),code""").fetchall()
    if '--full' not in sys.argv:db.execute("delete from missing where date>='1997-01-01'")
    points=db.execute("""select code,ex,list(date order by date) dates from missing group by all
          order by if(min(date)<'1997-01-01',0,1),count(*) desc,code""").fetchall()
    db.close()
    output=Path('raw/deep/gap')
    output.mkdir(exist_ok=True)
    if '--quotes' in sys.argv:
        corroborate.folder=output
        return corroborate.fetch('sohu',quotes)
    if '--full' not in sys.argv:
        output=output/'early'
        output.mkdir(exist_ok=True)
    if bs.login().error_code!='0':raise RuntimeError('BS login')
    try:
        for i,(code,ex,dates) in enumerate(points):
            path=output/(code+'.csv')
            if path.exists():continue
            r=bs.query_history_k_data_plus(ex+'.'+code,'date,code,open,high,low,close,volume,amount,tradestatus',
                 start_date=str(dates[0]),end_date=str(dates[-1]),frequency='d',adjustflag='3')
            if r.error_code!='0':raise RuntimeError((code,r.error_msg))
            wanted=set(map(str,dates))
            with path.with_suffix('.part').open('w',encoding='utf8',newline='') as fp:
                w=csv.writer(fp);w.writerow(r.fields)
                while r.next():
                    row=r.get_row_data()
                    if row[0] in wanted:w.writerow(row)
                if r.error_code!='0':raise RuntimeError((code,r.error_msg))
            path.with_suffix('.part').replace(path)
            if i%50==0:print(i,len(points),code,len(wanted),flush=True)
            time.sleep(.30)
    finally:bs.logout()
if __name__=='__main__':collect()
