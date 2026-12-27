"""Offline integration checks, never mutate the published database."""
import sys,datetime as dt,shutil
from pathlib import Path
import update as u
from update import db,run,scalar,increment as inc,require
import pyarrow as pa
from tempfile import TemporaryDirectory
from unittest.mock import patch
day=dt.date(2026,12,25)
def reject(call,why):
    try:call()
    except ValueError as e:
        if why not in str(e):raise
        print('blocked',why)
        return
    raise AssertionError('accepted '+why)
def rollback_test():
    with TemporaryDirectory(dir=u.stage) as directory:
        root=Path(directory)
        pending=root/'pending'
        for base,tag in ((root,b'old'),(pending,b'new')):
            (base/'data').mkdir(parents=True)
            (base/'reports').mkdir()
            (base/u.dbpath).write_bytes(tag)
            (base/'reports/summary.json').write_bytes(tag)
        (pending/'reports/extra.csv').write_bytes(b'new')
        original=Path.replace
        def fail_on_last(self,target):
            if self==pending/u.dbpath:raise PermissionError('simulated lock')
            return original(self,target)
        with patch.object(u,'ROOT',root),patch.object(u,'journal',root/'publish.json'),patch.object(Path,'replace',fail_on_last):
            try:u.publish(pending,False)
            except PermissionError as err:require('simulated lock' in str(err),'wrong failure')
            else:raise AssertionError('missing injected failure')
            require(not u.journal.exists() and not (root/'reports/extra.csv').exists(),'incomplete rollback')
            for f in (u.dbpath,'reports/summary.json'):
                require((root/f).read_bytes()==b'old','rollback mismatch')
    print('verified rollback on failed publication')
def test():
    global day
    day2=dt.date(2026,12,28)
    require(u.due(day,[day],dt.datetime(2026,12,26,20))==[],'weekend')
    require(u.due(day,[day,day2],dt.datetime(2026,12,28,20))==[day2],'next trading day')
    reject(lambda:u.due(day,[day],dt.datetime(2026,12,28,20)),'expected session')
    require(not u.calendar(dt.date(2027,1,1)),'new year')
    day=scalar('select max(date) from daily')
    rows=inc.pack(day)
    def check(t):
        inc.register('packet',pa.Table.from_pylist(t))
        inc.validate_pack(day)
    check(rows)
    reject(lambda:check(rows+[rows[0]]),'duplicate symbol')
    reject(lambda:check(rows[1:]),'ticker missing')
    reject(lambda:check([{**rows[0],'low':-1,'volume':1}]+rows[1:]),'invalid or incomplete')
    reject(lambda:inc.append(day),'date already exists')
    run("begin transaction")
    try:
        run(f"create temp table holdout as select * from daily where date='{day}'")
        for table,col in [('daily','date'),('sessions','date'),('close_snapshot','date'),('spot_quotes','date'),('adjustments','ex_date')]:
            run(f"delete from {table} where {col}='{day}'")
        inc.apply([day])
        require(scalar("select count(*) from holdout")==scalar(f"select count(*) from daily where date='{day}'"),'replay rows')
        mismatch=scalar("""select count(*) from daily d full join holdout h using(code,date) where h.date is not null and
          (d.code is null or d.open<>h.open or d.high<>h.high or d.low<>h.low or d.close<>h.close or
          d.volume<>h.volume or abs(d.amount-h.amount)>greatest(10,h.amount*.00001) or
          abs(d.adj_factor/h.adj_factor-1)>.002)""")
        require(not mismatch,('replay mismatch',mismatch))
        print('verified replay',day,scalar('select count(*) from holdout'))
        reject(lambda:inc.append(day),'date already exists')
    finally:run('rollback')
if __name__=='__main__':
    dest=u.stage/'replay_scratch.duckdb'
    with u.lock():
        rollback_test()
        target=u.ROOT/u.dbpath
        require((u.reports/'deep.json').exists(),'deep release required')
        shutil.copyfile(target,dest)
        try:
            with db(dest):test()
        finally:dest.unlink(missing_ok=True)
    print('PASS')
