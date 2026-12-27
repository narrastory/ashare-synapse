"""在具备相应数据使用权限后，自行获取海外研究输入。仅下载至当前项目。"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from pathlib import Path
import subprocess
import sys
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
WORLD = ROOT / "ai_v2"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archive", action="store_true", help="加入美股名录与历史扩展池，涉及数千请求。")
    p.add_argument("--workers", type=int, choices=[1, 2, 3, 4], default=2)
    args = p.parse_args()
    sys.path.insert(0, str(WORLD))
    import collect
    import fred_tables
    from universe import universe

    if "--daily" not in sys.argv:
        sys.argv.append("--daily")
    tasks = list(collect.jobs())
    if args.archive:
        for name, url, field in [
            ("symdir.txt", "https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqtraded.txt", b"Nasdaq Traded"),
            ("sp500.csv", "https://raw.githubusercontent.com/datasets/s-and-p-500-companies/master/data/constituents.csv", b"Symbol"),
        ]:
            path = collect.raw / name
            if not path.exists():
                with urlopen(url, timeout=35) as stream:
                    payload = stream.read()
                if field not in payload[:512] or payload.count(b"\n") < 400:
                    raise ValueError("证券目录异常 " + name)
                path.write_bytes(payload)
        tasks.extend(universe())
    print(f"计划检查 {len(tasks)} 个序列，已有文件将跳过。", flush=True)
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        list(pool.map(collect.get, tasks))
        list(pool.map(fred_tables.fetch, collect.assets["fred"].split()))
    subprocess.run([sys.executable, str(WORLD/"prices.py")], check=True, cwd=ROOT)
    with (WORLD/"reports/inventory.csv").open(encoding="utf-8-sig") as f:
        seen = {(r["source"].lower(), r["ticker"]) for r in csv.DictReader(f)}
    missed = [(s, t) for s, _, t in tasks if (s, t) not in seen]
    print(f"清单中有 {len(seen)} 个序列，本次任务仍缺 {len(missed)} 个。")
    for source, ticker in missed:
        print(source, ticker)
    required = set()
    for filename, col, source in [("macro_inputs", "series", "fred"), ("global_inputs", "ticker", "yahoo")]:
        with (ROOT/f"results/v2/{filename}.csv").open(encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                required.add(("cboe" if r[col] == "VIX" else source, r[col]))
    if required - seen:
        raise SystemExit(f"缺少已发布模型使用的输入 {sorted(required - seen)}")


if __name__ == "__main__":
    main()
