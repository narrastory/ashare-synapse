"""Daily maintenance with pre-publication checks and crash recovery. Run in the workspace."""
import sys,os,datetime as dt,hashlib,json,shutil,csv,argparse,time,contextlib
from pathlib import Path
ROOT=Path(__file__).resolve().parent
sys.path[:0]=[str(ROOT/'src'),str(ROOT/'.packages')]
import deep,build as b,quality,increment,verify,duckdb,dayfeed,vendor
from deep import scalar,run,require,check_zero
dbpath=Path('data/ashare.duckdb')
stage=ROOT/'stage'
reports=ROOT/'reports'
journal=stage/'publish.json'
china=dt.timezone(dt.timedelta(hours=8))
def now():return dt.datetime.now(china)
def save(path,obj):
    payload=json.dumps(obj,default=str,ensure_ascii=False,indent=2)
    tmp=path.with_suffix('.new')
    with tmp.open('w',encoding='utf8') as f:
        f.write(payload);f.flush();os.fsync(f.fileno())
    tmp.replace(path)
def log(status,**details):
    item=dict(time=now().isoformat(timespec='seconds'),status=status,**details)
    save(reports/'quality_latest.json',item)
    with (reports/'quality_history.jsonl').open('a',encoding='utf8') as f:
        f.write(json.dumps(item,ensure_ascii=False,default=str)+'\n')
    print(json.dumps(item,ensure_ascii=False,default=str),flush=True)
@contextlib.contextmanager
def lock():
    stage.mkdir(exist_ok=True)
    with (stage/'maintenance.lock').open('a+b') as f:
        if f.tell()==0:f.write(b'0');f.flush()
        f.seek(0)
        if os.name=='nt':
            import msvcrt
            msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield
@contextlib.contextmanager
def cwd(folder):
    os.chdir(folder)
    try:yield
    finally:os.chdir(ROOT)
@contextlib.contextmanager
def db(path,ro=False):
    con=duckdb.connect(str(path),read_only=ro,config={'threads':5,'memory_limit':'4GB'})
    b.bind(con)
    try:yield con
    finally:con.close()
def digest(p):
    with p.open('rb') as fp:return hashlib.file_digest(fp,'sha256').hexdigest()
def manifest(work):
    with (work/'reports/sha256.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f);w.writerow(['relative_path','bytes','sha256'])
        for base,folder in ((ROOT,'raw'),(work,'data')):
            for p in sorted((base/folder).rglob('*')):
                if p.is_file() and not p.name.endswith(('.part','.tmp')):
                    w.writerow([p.relative_to(base).as_posix(),p.stat().st_size,digest(p)])
def integrity():
    with (reports/'sha256.csv').open(encoding='utf-8-sig') as fp:
        m={row['relative_path']:row for row in csv.DictReader(fp)}
    for name in ['ashare.duckdb']+[x+'.parquet' for x in ('daily','coverage','adjustments','code_changes','distributions','financials','index_daily')]:
        key='data/'+name
        require(key in m and m[key]['sha256']==digest(ROOT/key),'checksum mismatch '+key)
def copy_atomic(src,dest):
    dest.parent.mkdir(parents=True,exist_ok=True)
    tmp=dest.with_suffix(dest.suffix+'.copying')
    shutil.copy2(src,tmp)
    tmp.replace(dest)
def recover():
    if not journal.exists():return
    j=json.loads(journal.read_text(encoding='utf8'))
    require(j['slot'] in ('previous','before_deep'),'unknown backup')
    backup=ROOT/'backups'/j['slot']
    for item in reversed(j['files']):
        rel=Path(item)
        require(len(rel.parts)==2 and rel.parts[0] in ('reports','data') and rel.suffix in ('.csv','.json','.duckdb','.parquet'),'invalid path')
        if (backup/rel).is_file() and item in j['existing']:copy_atomic(backup/rel,ROOT/rel)
        elif item not in j['existing'] and (ROOT/rel).exists():(ROOT/rel).unlink()
    journal.unlink()
    print('restored previous publication')
def publish(work,first):
    slot='before_deep' if first else 'previous'
    backup=ROOT/'backups'/slot
    files=sorted([p.relative_to(work).as_posix() for folder in ('data','reports')
      for p in (work/folder).iterdir() if p.is_file() and p.suffix in ('.csv','.json','.parquet','.duckdb')])
    files.remove(dbpath.as_posix());files.append(dbpath.as_posix())
    existing=[k for k in files if (ROOT/k).is_file()]
    for rel in existing:copy_atomic(ROOT/rel,backup/rel)
    save(journal,dict(files=files,slot=slot,existing=existing))
    try:
        for rel in files:(work/rel).replace(ROOT/rel)
        journal.unlink()
    except BaseException:
        recover()
        raise
    for folder in (work/'data',work/'reports',work):
        if not any(folder.iterdir()):folder.rmdir()
def sandbox():
    work=stage/('publish_'+now().strftime('%Y%m%d_%H%M%S_%f'))
    (work/'data').mkdir(parents=True)
    (work/'reports').mkdir()
    for p in (ROOT/'data').iterdir():
        if p.name=='ashare.duckdb' or p.name in ('financials.parquet','index_daily.parquet','distributions.parquet'):
            shutil.copy2(p,work/'data'/p.name)
    for name in ('financial_fields.csv','financial_duplicates.csv'):
        shutil.copy2(reports/name,work/'reports'/name)
    return work
def prepare(work,first,days):
    with db(work/dbpath):
        if first:
            deep.sources()
            deep.enrichment()
            increment.initial()
        else:
            increment.apply(days)
        quality.gaps()
        quality.diagnostics()
        quality.validate()
        if days:
            check_zero(f"""select count(*) from bar_alerts where date>='{days[0]}' and
               (factor_review or band_review or (weak_bar and exchange<>'BJ'))""","unresolved new severe alert")
        with cwd(work):
            for name in ['daily','coverage','adjustments','code_changes']:b.export(name)
            b.audit()
            quality.reports()
            run('checkpoint')
    with cwd(work):verify.verify()
    manifest(work)
def reconcile():
    """Re-run the audited first release, retaining the original pre-clean backup."""
    recover()
    integrity()
    backup=ROOT/'backups/before_deep'
    with (backup/'reports/sha256.csv').open(encoding='utf-8-sig') as fp:
        hashes={row['relative_path']:row['sha256'] for row in csv.DictReader(fp)}
    require(digest(backup/dbpath)==hashes[dbpath.as_posix()],'original file checksum mismatch')
    with db(dbpath,True):
        require(str(scalar('select max(date) from daily'))=='2026-12-25' and
          scalar("select count(*) from daily where source='tdx_day'")==0,'later sessions would be lost')
    vendor.transform()
    work=sandbox()
    shutil.copy2(backup/dbpath,work/dbpath)
    prepare(work,True,[])
    current=json.loads((work/'reports/summary.json').read_text(encoding='utf8'))
    previous=json.loads((backup/'reports/summary.json').read_text(encoding='utf8'))
    result=json.loads((work/'reports/deep.json').read_text(encoding='utf8'))
    require(current['daily']['rows']==previous['daily']['rows']+result['changes']['insert'],'rebuild row count')
    publish(work,False)
    log('reconciled',as_of=current['daily']['end'],relative_to='before_deep',changes=result['changes'],
         total_rows=current['daily']['rows'],review_bars=result['bar_alerts'])
def calendar(day):
    # SSE annual closure notice issued on 2026-12-23. Later years require the next year's notice.
    if day.weekday()>=5:return False
    if day.year==2026 and day.month==12:return True
    if day.year==2027:
        return not any(a<=day.month*100+day.day<=z for a,z in [
          (101,103),(205,213),(403,405),(501,505),(609,609),(915,915),(1001,1007)])
    return None
def due(latest,listed,current):
    today=current.date()
    require(listed and max(listed)>=latest and max(listed)<=today,'unexpected provider dates')
    require(min(listed)<=latest,'incremental archive window exceeded')
    end=today if current.hour>=19 else today-dt.timedelta(days=1)
    for i in range(1,(end-latest).days+1):
        day=latest+dt.timedelta(days=i)
        if calendar(day) is True:require(day in listed,'expected session missing '+str(day))
        if calendar(day) is None:require(day in listed,'unknown calendar or overdue quotes '+str(day))
    new=sorted({day for day in listed if day>latest and (day<today or current.hour>=16)})
    require(all(calendar(d) is not False for d in new),'unexpected weekend/holiday')
    return new
def quick():
    with db(dbpath,True):
        stats=json.loads((reports/'summary.json').read_text(encoding='utf8'))
        require(stats['daily']['rows']==scalar('select count(*) from daily'),'bar count drift')
        check_zero("""select count(*) from daily where date=(select max(date) from daily) and
           (volume<=0 or amount<=0 or adj_factor is null or low<=0 or open not between low and high
           or close not between low and high)""",'invalid latest session')
        latest=scalar('select max(date) from daily')
        require(str(latest)==stats['daily']['end'],'latest date mismatch')
        require(scalar(f"select count(*) from daily where date='{latest}'")==stats['latest_bars'],'latest count mismatch')
        increment.validate_quotes(latest)
        return latest
def maintenance(first,offline):
    recover()
    integrity()
    if first:
        require(not (reports/'deep.json').exists(),'deep release already installed')
        vendor.transform()
        days=[]
    else:
        require((reports/'deep.json').exists(),'run --install-deep once')
        latest=quick()
        if offline:
            with db(dbpath,True):quality.validate()
            verify.verify()
            log('verified',as_of=latest)
            return
        dates=dayfeed.listed()
        days=due(latest,dates,now())
        if not days:
            log('up_to_date',as_of=latest,added_bars=0,checks='hashes, coverage, latest prices and volumes, two market feeds',
                review_bars=json.loads((reports/'deep.json').read_text(encoding='utf8'))['bar_alerts'])
            return
        increment.acquire(days)
    work=sandbox()
    before=json.loads((reports/'summary.json').read_text(encoding='utf8'))['daily']['rows']
    prepare(work,first,days)
    stats=json.loads((work/'reports/summary.json').read_text(encoding='utf8'))
    alerts=json.loads((work/'reports/deep.json').read_text(encoding='utf8'))
    require(stats['daily']['rows']>=before and (not days or str(days[-1])==stats['daily']['end']),'unexpected release size/date')
    publish(work,first)
    log('published',as_of=stats['daily']['end'],new_sessions=days,added_bars=stats['daily']['rows']-before,
        total_rows=stats['daily']['rows'],review_bars=alerts['bar_alerts'],spot_disagreements=alerts['spot_disagreements'])
def main():
    if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf8')
    p=argparse.ArgumentParser(description='A股日线增量与质量检查')
    group=p.add_mutually_exclusive_group()
    group.add_argument('--install-deep',action='store_true',help='仅在原版快照上首次安装')
    group.add_argument('--check',action='store_true',help='离线复核数据库和导出文件')
    group.add_argument('--reconcile',action='store_true',help='仅在首次增量前从初版备份重做清洗')
    args=p.parse_args()
    with lock():
        try:
            if args.reconcile:reconcile()
            else:maintenance(args.install_deep,args.check)
        except Exception as exc:
            log('failed',error=str(exc)[:1000],recovery_pending=journal.exists())
            raise
if __name__=='__main__':main()
