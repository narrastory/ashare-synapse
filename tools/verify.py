"""仅用 Python 标准库，复核发布权重和历史回测。无需行情库、联网或 GPU。"""
import csv
import hashlib
import json
import math
import statistics
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
R = ROOT / "results/v2"


def read(file):
    with file.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def check(flag, label):
    if not flag:
        raise ValueError(f"未通过核查，{label}")


def close(actual, expected, label, tolerance=1e-7):
    check(math.isclose(float(actual), float(expected), abs_tol=tolerance), label)


def verify_weights():
    manifest = load(ROOT / "ai_v2/manifest.json")
    base = ROOT / "ai/models/final"
    v1 = load(base / "manifest.json")
    hashes = {base / k: v for k, v in v1["hashes"].items()}
    hashes.update({ROOT / k: v for k, v in manifest["weights"].items()})
    check(v1["source"] == manifest["snapshot"], "两版数据快照")
    for p, h in hashes.items():
        check(p.resolve().is_relative_to(ROOT) and hashlib.sha256(p.read_bytes()).hexdigest() == h, p.name)
    size = load(ROOT / "results/model_size.json")
    check(size["deployment_files"] == len(manifest["weights"]), "部署文件数")
    check(size["deployment_bytes"] == sum((ROOT/k).stat().st_size for k in manifest["weights"]), "部署体积")
    print(f"已核验 V1 清单的 {len(v1['hashes'])} 项及 V2 部署清单的 {len(manifest['weights'])} 项。")


def drawdown(nav):
    peak = nav[0]
    worst = 0.
    for v in nav:
        peak = max(peak, v)
        worst = min(worst, v / peak - 1)
    return worst


def annual(data):
    years = {}
    for i, row in enumerate(data[1:], 1):
        years.setdefault(row["date"][:4], [i - 1, i])[1] = i
    for y, (a, b) in years.items():
        result = [y, data[a]["date"], data[b]["date"]]
        for name in ("V1", "V2", "pool"):
            nav = [float(r[name]) for r in data[a:b+1]]
            result += [nav[-1]/nav[0] - 1, drawdown(nav)]
        yield result


def hac(diff, lag):
    """Bartlett 核，分母为样本数。仅作为重叠信号相关性下的描述性近似。"""
    n = len(diff)
    mean = statistics.mean(diff)
    u = [x - mean for x in diff]
    variance = sum(x*x for x in u)
    for k in range(1, lag+1):
        cov = sum(a*b for a, b in zip(u[k:], u))
        variance += 2*(1 - k/(lag+1))*cov
    se = math.sqrt(max(variance, 0))/n
    return mean, se, mean-1.96*se, mean+1.96*se


def verify_results():
    report = load(R / "metrics.json")
    nav = read(R / "nav.csv")
    pairs = read(R / "paired.csv")
    daily = read(R / "daily.csv")
    ledger = defaultdict(list)
    for row in read(R / "ledger.csv"):
        ledger[int(row["offset"]), row["variant"]].append(row)
    strategies = read(R / "strategies.csv")
    check(len(ledger) == len(strategies) == 13*60, "策略与起点组合")
    check(len(daily) == report["signals"], "信号日数量")
    check([r["date"] for r in nav] == sorted(set(r["date"] for r in nav)), "净值日期")
    check(nav[0]["date"] == report["first"] and nav[-1]["date"] == report["end"], "起止日期")
    for row in strategies:
        key = (int(row["offset"]), row["variant"])
        periods = ledger[key]
        check(len(periods) == int(row["periods"]), key)
        check(all(r["signal"] < r["entry"] < r["end"] for r in periods), key)
        check(all(a["end"] == b["signal"] for a, b in zip(periods, periods[1:])), key)
        net = [float(p["net"]) for p in periods]
        close(math.prod(1+r for r in net)-1, row["compound"], key)
        close(min(net), row["worst"], key)
        if key[0] == 0 and key[1] in nav[0]:
            curve = [float(r[key[1]]) for r in nav]
            check(len(curve) == len(net)*60+1, key)
            close(drawdown(curve), row["dd"], key)
            close(drawdown(curve), report["main"][key[1]]["dd"], key)
            close(curve[-1]/curve[0]-1, report["main"][key[1]]["compound"], key)
            for j, pnl in enumerate(net):
                close(curve[60*(j+1)]/curve[60*j]-1, pnl, key)
            print(f"{key[1]:10} 累计 {curve[-1]/curve[0]-1:+.2%}  最大回撤 {drawdown(curve):.2%}")
    check([int(p["offset"]) for p in pairs] == list(range(60)), "起点序号")
    strat = {(int(x["offset"]), x["variant"]): x for x in strategies}
    for i, pair in enumerate(pairs):
        for k, name in [("V1", "v1"), ("V2", "v2")]:
            close(pair[name], strat[i, k]["compound"], (i, k))
            close(pair["old_dd" if k == "V1" else "new_dd"], strat[i, k]["dd"], (i, k))
        close(float(pair["v2"])-float(pair["v1"]), pair["difference"], i)
        close(float(pair["new_dd"])-float(pair["old_dd"]), pair["improvement"], i)
    changes = [(float(p["difference"]) > 0, float(p["improvement"]) > 0) for p in pairs]
    counts = [sum(x for x, _ in changes), sum(y for _, y in changes), sum(x and y for x, y in changes)]
    robust = next(r for r in read(R / "robustness.csv") if r["variant"] == "V2")
    check(counts == [int(robust[k]) for k in ("win_return", "smaller_dd", "both")], "稳健性统计")
    print(f"已复核 {len(strategies)} 组逐期复利。60 个起点中收益、回撤及两者均改善的次数为 {counts}。")
    for a in annual(nav):
        print(a[0], a[2], *(f"{x:.2%}" for x in a[3:]))
    for k in ["ic1", "ic2"]:
        close(statistics.mean(float(r[k]) for r in daily), report["ic"][k], k)
    delta = [float(r["ic2"])-float(r["ic1"]) for r in daily]
    mean, se, lo, hi = hac(delta, 59)
    print(f"每日秩相关差值 {mean:.6f}，HAC 标准误 {se:.6f}，近似 95% 区间 [{lo:.6f}, {hi:.6f}]。")
    print(f"配对区间（每期平均收益差，百分点）{[round(100*r[0], 4) for r in report['interval']]}。")


if __name__ == "__main__":
    verify_weights()
    verify_results()
