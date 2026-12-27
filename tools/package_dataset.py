"""Build a private, allow-listed snapshot. Never include user files, credentials or dependencies."""
import argparse, csv, hashlib, io, json, os, zipfile
from pathlib import Path

def records(p):
    with p.open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))
def digest(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()
def selection(root):
    files={}
    def add(rel,sha=None):
        p=root/rel
        if not p.is_file() or not p.resolve().is_relative_to(root) or p.is_symlink():
            raise ValueError(rel)
        files[rel]=sha
    for row in records(root/'reports/sha256.csv'):
        name=row['relative_path']
        if name=='raw/quant.duckdb' or name in {'data/ashare.duckdb',*['data/'+k+'.parquet' for k in
                ('adjustments','code_changes','coverage','daily','distributions','financials','index_daily')]}:
            add(name,row['sha256'])
    if len(files)!=9:raise ValueError('请核对两座数据库和七张 Parquet 表')
    for name in 'summary.json deep.json financial_fields.csv financial_duplicates.csv schema.csv tables.csv bar_alerts.csv gaps.csv coverage.csv code_changes.csv factor_audit.csv gap_audit.csv latest_absences.csv disagreements.csv cleaning_changes.csv cross_check.csv review.csv by_market.csv by_year.csv'.split():
        add('reports/'+name)
    for filename in ['symdir.txt','sp500.csv']:add('ai_v2/raw/'+filename)
    for r in records(root/'ai_v2/reports/inventory.csv'):
        stem=r['source'].lower()+'_'+r['ticker']
        if Path(stem).name!=stem or ':' in stem:raise ValueError(stem)
        add('ai_v2/raw/'+stem+('.json' if r['source']=='Yahoo' else '.csv'),r['sha256'])
        add('ai_v2/global/'+stem+'.parquet')
    for k in ['ai/reports/latest.csv','ai/reports/latest.json','ai/reports/positions.csv',
              'ai_v2/reports/latest.csv','ai_v2/reports/latest.json','ai_v2/reports/conflicts.csv',
              'ai_v2/reports/selections.csv','ai_v2/reports/inventory.csv']:
        add(k)
    return files
def build(root,target):
    root=root.resolve()
    if (root/'stage/publish.json').exists() or any(root.glob('*/*.duckdb.wal')):
        raise RuntimeError('请等待数据库发布完成并关闭写连接')
    files=selection(root)
    stamp={k:((root/k).stat().st_size,(root/k).stat().st_mtime_ns) for k in files}
    out=target.with_suffix('.zip.part')
    if target.exists() or out.exists():raise FileExistsError(target)
    rows=[]
    print('packing',len(files),sum(v[0] for v in stamp.values()),flush=True)
    with zipfile.ZipFile(out,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=1,allowZip64=True) as z:
        for i,(k,expected) in enumerate(files.items()):
            src=root/k;h=hashlib.sha256()
            with src.open('rb') as srcfile,z.open(k,'w',force_zip64=stamp[k][0]>=2**31-1) as dst:
                while data:=srcfile.read(4<<20):
                    h.update(data);dst.write(data)
            if expected and expected!=h.hexdigest():raise ValueError('源文件摘要不符 '+k)
            rows.append([k,stamp[k][0],h.hexdigest()])
            if i<10 or i%1500==0:print(i,k,flush=True)
        def manifest(rows):
            s=io.StringIO();w=csv.writer(s);w.writerow(['relative_path','bytes','sha256']);w.writerows(rows)
            return s.getvalue().encode('utf-8-sig')
        checks=manifest(rows[:9]);z.writestr('reports/sha256.csv',checks)
        rows.append(['reports/sha256.csv',len(checks),hashlib.sha256(checks).hexdigest()])
        note=('A 股研究数据集 · 2026-12-25 模型快照\n仅供本地留存和有权使用者研究。第三方数据不适用代码和权重的 MIT 许可。未经各来源授权请勿对外分发。\n'
              '在独立的 ashare-synapse 仓库根目录执行 python tools/dataset.py verify 压缩包路径，随后使用 install 安装。\n'
              'data 为主库及七张导出表，raw/quant.duckdb 为补充库。ai_v2/raw 是海外输入，ai_v2/global 为规范化 Parquet。'
              '不同序列日期不一，海外文件可能含晚于训练快照的行。按可得时间筛选，不能直接同日拼接。'
              'reports、ai/reports 与 ai_v2/reports 是数据字典、质量统计与已保存的研究输出。清单在 DATASET.csv。\n').encode('utf-8')
        z.writestr('DATASET.txt',note)
        rows.append(['DATASET.txt',len(note),hashlib.sha256(note).hexdigest()])
        z.writestr('DATASET.csv',manifest(rows))
    if (root/'stage/publish.json').exists() or any(((root/k).stat().st_size,(root/k).stat().st_mtime_ns)!=v for k,v in stamp.items()):
        raise ValueError('打包期间输入发生变化')
    print('checking every member',flush=True)
    with zipfile.ZipFile(out) as z:
        if len(z.infolist())!=len(rows)+1:raise ValueError('文件计数不符')
        for k,size,h in rows:
            with z.open(k) as fp:
                if z.getinfo(k).file_size!=size or hashlib.file_digest(fp,'sha256').hexdigest()!=h:raise ValueError(k)
    checksum=digest(out)
    if target.exists():raise FileExistsError(target)
    out.rename(target)
    print(json.dumps(dict(name=target.name,bytes=target.stat().st_size,sha256=checksum,files=len(rows)+1,uncompressed=sum(x[1] for x in rows)),ensure_ascii=False))
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('output',type=Path);parser.add_argument('--source',type=Path,default=Path(__file__).resolve().parents[1])
    a=parser.parse_args();build(a.source,a.output)
