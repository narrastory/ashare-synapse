"""Incremental archive of listed US equity issues, outside predictive universe."""
import csv,re,sys,random,concurrent.futures
from collect import raw,jobs,get
def universe():
    used={k for s,g,k in jobs() if s=='yahoo'}
    def rows(name,delimiter):
        with (raw/name).open(encoding='utf-8-sig') as f:return list(csv.DictReader(f,delimiter=delimiter))
    hi=[x['Symbol'] for x in rows('sp500.csv',',')]
    pool=[]
    for x in rows('symdir.txt','|'):
        if x['Test Issue']!='N' or x['ETF']!='N' or x['Nasdaq Traded']!='Y':continue
        if not re.fullmatch('[A-Z]{1,5}(?:[.][A-Z])?',x['Symbol']):continue
        if re.search(r'\b(preferred|units?|warrants?|rights?|debentures?|notes?|bonds?|PFD|ETF|ETN|acquisition)\b',x['Security Name'],re.I):continue
        pool.append(x['Symbol'])
    random.Random(2026).shuffle(pool)
    for t in hi+pool:
        k=t.replace('.','-')
        if k in used or k in ('CON','PRN','NUL','AUX'):continue
        used.add(k)
        yield ('yahoo','archive',k)
if __name__=='__main__':
    work=list(universe())
    print('candidate count',len(work),flush=True)
    if '--reverse' in sys.argv:work.reverse()
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(get,work))
