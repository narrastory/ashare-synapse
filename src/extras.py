"""Supplement remaining candidates using the other historical endpoints."""
import corroborate as co
from pathlib import Path
def collect():
    d=co.duckdb.connect('data/ashare.duckdb',read_only=True)
    tasks=d.execute("""select code,lower(exchange),year(date)//2*2,min(date),max(date)
        from cross_check where (decision='candidate_only' and a_v>0 and a_m/a_v between a_l*.98 and a_h*1.02)
        or (prior_source is not null and d_m is null and decision='keep_review')
        group by all order by 1,3""").fetchall()
    d.close()
    co.folder=Path('raw/deep/last')
    co.folder.mkdir(exist_ok=True)
    single={}
    for c,ex,y,a,b in tasks:
        if c not in single:single[c]=[c,ex,y,a,b]
        else:single[c][-1]=b
    with co.ThreadPoolExecutor(2) as pool:
        jobs=[pool.submit(co.fetch,'sohu',tasks),pool.submit(co.fetch,'sina',list(single.values()))]
        for job in jobs:job.result()
if __name__=='__main__':collect()
