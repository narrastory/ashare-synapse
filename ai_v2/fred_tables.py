"""Alternative public HTML table for FRED series when the CSV endpoint times out."""
from collect import *
import re,csv
def fetch(s):
    url='https://fred.stlouisfed.org/data/'+s+'.txt'
    f=raw/('table_'+s+'.html');out=raw/('fred_'+s+'.csv')
    if out.exists():return
    q=subprocess.run([shutil.which('curl.exe') or 'curl','-fLsS','--max-time','25','--compressed','-o',str(f),url],capture_output=True)
    if q.returncode:print('failed',s,str(q.stderr)[:50]);return
    a=f.read_text(encoding='utf8',errors='replace')
    rows=re.findall(r'(\d{4}-\d\d-\d\d)</th>\s*<td[^>]*>\s*([0-9.+-]+)\s*</td>',a)
    rows+=re.findall(r'#(\d{4}-\d\d-\d\d)\|\s*([0-9.+-]+)',a)
    rows=sorted(dict(rows).items())
    bounds=re.search(r'(\d{4}-\d\d-\d\d) to (\d{4}-\d\d-\d\d)',a)
    if not rows or not bounds or bounds[1]!=rows[0][0] or bounds[2]!=rows[-1][0]:
        print('incomplete',s,len(rows),rows[:1],rows[-1:],bounds);return
    tmp=out.with_suffix('.parse')
    with tmp.open('w',newline='',encoding='utf8') as fp:
        writer=csv.writer(fp);writer.writerow(['observation_date',s]);writer.writerows(rows)
    tmp.replace(out)
    print('ok',s,len(rows),rows[0],rows[-1],flush=True)
    time.sleep(.45)
if __name__=='__main__':
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(fetch,assets['fred'].split()))
