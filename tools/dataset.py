"""Verify or install a trusted local snapshot. No downloads or overwrites."""
import argparse
import csv
import hashlib
import io
from pathlib import Path
import re
import shutil
import stat
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
ALLOWED = re.compile(
    r"(?:data/(?:ashare\.duckdb|[a-z_]+\.parquet)|raw/quant\.duckdb|"
    r"(?:ai/|ai_v2/)?reports/[a-z0-9_]+\.(?:csv|json)|"
    r"ai_v2/raw/(?:symdir\.txt|sp500\.csv|(?:yahoo|cboe|fred)_[\w^=.+-]+\.(?:json|csv))|"
    r"ai_v2/global/(?:yahoo|cboe|fred)_[\w^=.+-]+\.parquet|DATASET\.txt)"
)


def validate(z):
    members = z.infolist()
    names = {s.filename for s in members}
    if len(names) != len({k.casefold() for k in names}) or len(names) != len(members):
        raise ValueError("压缩包中有重名文件")
    if not {"DATASET.csv", "data/ashare.duckdb", "raw/quant.duckdb"} <= names:
        raise ValueError("缺少数据清单或主库")
    if z.getinfo("DATASET.csv").file_size > 32 << 20:
        raise ValueError("清单过大")
    rows = list(csv.DictReader(io.StringIO(z.read("DATASET.csv").decode("utf-8-sig"))))
    if len(rows) != len(names) - 1 or {r["relative_path"] for r in rows} != names - {"DATASET.csv"}:
        raise ValueError("文件与清单不匹配")
    for r in rows:
        k = r["relative_path"]
        info = z.getinfo(k)
        if not ALLOWED.fullmatch(k) or stat.S_ISLNK(info.external_attr >> 16):
            raise ValueError("非法路径 " + k)
        if int(r["bytes"]) != info.file_size or not re.fullmatch(r"[a-f0-9]{64}", r["sha256"]):
            raise ValueError("清单格式错误 " + k)
    return rows


def process(archive, install=False, root=ROOT):
    root = root.resolve()
    with zipfile.ZipFile(archive) as z, tempfile.TemporaryDirectory(dir=root if install else None) as tmp:
        rows = validate(z)
        total = sum(int(row["bytes"]) for row in rows)
        if install and shutil.disk_usage(tmp).free <= total:
            raise OSError("磁盘剩余空间不足")
        todo = []
        for row in rows:
            k = row["relative_path"]
            path = root / k
            if install and k != "DATASET.txt":
                if path.resolve() != path or path.is_symlink() or path.exists():
                    raise FileExistsError("请使用干净副本，拒绝覆盖或重定向 " + k)
                todo.append(k)
        for row in rows:
            k = row["relative_path"]
            h = hashlib.sha256()
            with z.open(k) as f:
                if install and k != "DATASET.txt":
                    p = Path(tmp) / k
                    p.parent.mkdir(parents=True, exist_ok=True)
                    with p.open("xb") as out:
                        while b := f.read(4 << 20):
                            h.update(b)
                            out.write(b)
                else:
                    h = hashlib.file_digest(f, "sha256")
            if h.hexdigest() != row["sha256"]:
                raise ValueError("SHA-256 校验失败 " + k)
        for k in todo:
            dest = root / k
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.hardlink_to(Path(tmp) / k)
        print(f"已核验 {len(rows):,} 个清单条目，写入 {len(todo):,} 个文件。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="离线核验或安装受信任的数据包，安装需要支持硬链接的文件系统。")
    parser.add_argument("action", choices=["verify", "install"])
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    process(args.archive, args.action == "install")
