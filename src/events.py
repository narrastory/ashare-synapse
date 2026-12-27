"""Download historical distribution announcements, plus early quotes for cross-checks."""
from download import raw,agent
import time,json,requests
from pathlib import Path
from datetime import date

def actions():
    out=raw/'bonus'
    out.mkdir(exist_ok=True)
    with requests.Session() as s:
        s.headers.update({'Referer':'https://data.eastmoney.com/','User-Agent':agent})
        pages=1
        page=1
        while page<=pages:
            p=out/f'{page:03d}.json'
            if not p.exists():
                for retry in range(4):
                    try:
                        r=s.get('https://datacenter-web.eastmoney.com/api/data/v1/get',
                            params=dict(reportName='RPT_SHAREBONUS_DET',columns='ALL',pageSize=3000,
                                        pageNumber=page,sortColumns='REPORT_DATE,SECURITY_CODE',sortTypes='-1,1'),
                            timeout=45)
                        r.raise_for_status()
                        result=r.json()['result']
                        if not result or not result['data']:raise ValueError(str(r.content[:160]))
                        p.write_bytes(r.content)
                        time.sleep(.65)
                        break
                    except Exception:
                        if retry==3:raise
                        time.sleep(2**retry)
            result=json.loads(p.read_bytes())['result']
            pages=result['pages']
            if pages>400:raise ValueError('Unexpected page count')
            print(page,pages,len(result['data']),result['count'],flush=True)
            page+=1

def early():
    out=raw/'early'
    out.mkdir(exist_ok=True)
    with requests.Session() as s:
        s.headers.update({'User-Agent':agent,'Referer':'https://finance.sina.com.cn/'})
        for code in ['sh600646','sz000578','sh600709','sh600604','sh600605','sh600606','sh600607','sh600608','sh600665',
                     'sz000001','sz000002','sz000003','sz000004','sz000005','sz000009','sz000012',
                     'sh600601','sh600602','sh600651','sh600652','sh600653','sh600654','sh600655','sh600656']:
            p=out/(code+'.json')
            if p.exists():continue
            r=s.get('https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData',
                   params=dict(symbol=code,scale=240,ma='no',datalen=10000),timeout=25)
            if r.ok and r.content.strip().startswith(b'[') and r.json():
                cutoff='2004-01-01' if code in {'sh600646','sz000578','sh600709','sh600604','sh600605','sh600606','sh600607','sh600608','sh600665'} else '1993-01-01'
                rows=[row for row in r.json() if row['day']<cutoff]
                print(code,len(rows),rows[:1],flush=True)
                p.write_text(json.dumps(rows),encoding='utf8')
            time.sleep(.5)

if __name__=='__main__':
    early()
    actions()
