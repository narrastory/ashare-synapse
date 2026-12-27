from evidence import *
import gzip,collections
def parse(service,r):
    if service=='sina':
        dt=r['day'];o,h,l,c,v=(float(r[x]) for x in ('open','high','low','close','volume'));m=None
    elif service=='sohu':
        dt=r[0];o,h,l,c=(float(r[x]) for x in (1,6,5,2));v=round(float(r[7])*100);m=round(float(r[8])*10000,2)
    else:
        dt=r[0];o,h,l,c=(float(r[x]) for x in (1,3,4,2));v=round(float(r[5])*100);m=None
    if l<=0 or min(o,c)<l or max(o,c)>h or v<0:return
    return datetime.date.fromisoformat(dt),o,h,l,c,int(v),m
def transform():
    for service in ['qq','sohu','sina']:
        evidence={};conflicts=set()
        for base in (p,p/'early',p/'gap',p/'extra',p/'last'):
            for f in sorted((base/service).glob('*.gz')):
                code=f.name[2:8]
                for r in json.loads(gzip.decompress(f.read_bytes())):
                    try:a=parse(service,r)
                    except (KeyError,TypeError,IndexError,ValueError):continue
                    if not a:continue
                    key=code,a[0]
                    if key in evidence and a!=evidence[key]:conflicts.add(key)
                    evidence[key]=a
        t=pa.Table.from_pylist([dict(code=k[0],date=d,o=o,h=h,l=l,c=c,v=v,m=m) for k,(d,o,h,l,c,v,m) in evidence.items() if k not in conflicts])
        if service!='sohu':t=t.set_column(7,'m',pa.nulls(len(t),pa.float64()))
        save(service,t)
        print('inconsistent duplicate keys',service,len(conflicts))
if __name__=='__main__':transform()
