"""直接查询工作区日线。示例：python query.py 600519 --start 2024-01-01 --csv maotai.csv"""
from pathlib import Path
import argparse, csv, sys
from datetime import date
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'.packages'))
import duckdb
if not sys.stdout.isatty() and hasattr(sys.stdout,'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

def main():
    p=argparse.ArgumentParser(description='查询沪深北 A 股历史行情，显示末尾若干行或导出指定区间内的完整 CSV。')
    p.add_argument('code',nargs='?',help='六位代码、旧代码或股票简称，如 000001、贵州茅台')
    p.add_argument('--date',type=date.fromisoformat,help='单日全市场行情，格式 YYYY-MM-DD')
    p.add_argument('--start',type=date.fromisoformat,help='起始日，含当日')
    p.add_argument('--end',type=date.fromisoformat,help='结束日，含当日')
    p.add_argument('--limit',type=int,default=10,help='屏幕显示行数，默认 10，CSV 不受此限制')
    p.add_argument('--csv',type=Path,help='导出 UTF-8 带 BOM 的 CSV。为避免覆盖已有文件，请给出新文件名')
    p.add_argument('--adjusted',action='store_true',help='附加前复权与后复权开高低收列')
    p.add_argument('--clean',action='store_true',help='排除所有尚有质量警报的日线，观察样本可能不连续')
    args=p.parse_args()
    if args.date and (args.start or args.end):p.error('--date 不能和 --start、--end 一起使用')
    if args.limit<1:p.error('--limit 至少为 1')
    if args.start and args.end and args.start>args.end:p.error('开始日期晚于结束日期')
    if args.csv and args.csv.exists():p.error('文件已存在，请选择新的文件名')
    con=duckdb.connect(str(ROOT/'data/ashare.duckdb'),read_only=True)
    if not args.code and not args.date and not args.start and not args.end and not args.csv:
        for line in con.execute("""select exchange,count(*),countif(is_delisted),sum(bars),min(first_date),max(last_date)
          from coverage group by 1 order by 1""").fetchall():
            print(f'{line[0]}  {line[1]} 只（含退市 {line[2]} 只）  {line[3]:,} 行  {line[4]} 至 {line[5]}')
        print('例  python query.py 000001 --adjusted\n    python query.py --help')
        return
    params=[]
    conditions=[]
    if args.code:
        s=args.code.strip()
        if s.isdigit():s=s.zfill(6)
        found=con.execute("""select code,name from coverage where code=? or name=? or code in
              (select code from code_changes where old_code=?) order by code""",[s,s,s]).fetchall()
        if not found:
            found=con.execute('select code,name from coverage where contains(name,?) order by code',[s]).fetchall()
        if len(found)!=1:
            print('请使用六位 A 股代码。匹配结果',found[:30],file=sys.stderr)
            return 2
        conditions.append('d.code=?')
        params.append(found[0][0])
    for op,value in [('=',args.date),('>=',args.start),('<=',args.end)]:
        if value:conditions.append('d.date'+op+'?');params.append(value)
    table='adjusted_daily' if args.adjusted else 'daily'
    if args.clean:table='research_adjusted' if args.adjusted else 'research_daily'
    query=f"""select d.code,d.date,c.name as snapshot_name,d.* exclude(code,date)
          from {table} d join coverage c using(code) where {' and '.join(conditions) or 'true'}"""
    if args.csv:
        if args.code or args.date: query+=' order by d.code,d.date'
        cur=con.execute(query,params)
        total=0
        with args.csv.open('x',encoding='utf-8-sig',newline='') as f:
            writer=csv.writer(f)
            writer.writerow([x[0] for x in cur.description])
            while rows:=cur.fetchmany(8192):
                writer.writerows(rows)
                total+=len(rows)
        print(f'共导出 {total:,} 行至 {args.csv.resolve()}')
    else:
        cur=con.execute(query+' order by d.date desc,d.code limit ?',params+[args.limit])
        print('\t'.join(x[0] for x in cur.description))
        for row in cur.fetchall():print('\t'.join('' if v is None else str(round(v,6) if isinstance(v,float) else v) for v in row))
if __name__=='__main__':sys.exit(main())
