"""盘中报价只读查询。只向数据方发送所选证券代码，报价不写入日线或模型。"""
import argparse
from datetime import datetime
import math
import re
import time
from urllib.request import Request, urlopen


def symbol(code):
    if not re.fullmatch(r"(?:60|68|00|30|92)[0-9]{4}", code):
        raise ValueError(f"请使用沪深北六位 A 股代码，收到 {code!r}")
    return ("sh" if code.startswith("6") else "bj" if code.startswith("92") else "sz") + code


def parse(payload):
    quotes = {}
    for key, body in re.findall(r'v_((?:sh|sz|bj)\d{6})="([^"]+)"', payload.decode("gb18030", "replace")):
        fields = body.split("~")
        try:
            if fields[2] != key[2:]:
                continue
            stamp = datetime.strptime(fields[30][:14], "%Y%m%d%H%M%S")
            last, prev = float(fields[3]), float(fields[4])
            if not all(math.isfinite(x) and x > 0 for x in (last, prev)):
                continue
            name = "".join(c for c in fields[1] if c.isprintable())
            quotes[key] = (stamp, name, last, last / prev - 1)
        except (ValueError, IndexError):
            continue
    return quotes


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("codes", nargs="+")
    p.add_argument("--count", type=int, default=1, help="查询次数，默认一次，最多 120 次")
    p.add_argument("--interval", type=int, default=30, help="间隔秒数，至少 10 秒")
    a = p.parse_args()
    if not 1 <= a.count <= 120 or a.interval < 10 or len(a.codes) > 50:
        p.error("请检查查询次数、间隔或代码数量（最多 50 个）。")
    try:
        keys = list(dict.fromkeys(map(symbol, a.codes)))
    except ValueError as err:
        p.error(str(err))
    req = Request("https://qt.gtimg.cn/q=" + ",".join(keys), headers={"User-Agent": "Mozilla/5.0"})
    print("腾讯行情 · 来源时间（北京时间）  证券  名称  最新价  较昨收涨跌幅")
    for i in range(a.count):
        if i:
            time.sleep(a.interval)
        try:
            with urlopen(req, timeout=12) as r:
                data = parse(r.read(1 << 20))
        except OSError as err:
            raise SystemExit(f"获取报价失败，{err}") from err
        for key in keys:
            if key in data:
                stamp, name, last, change = data[key]
                print(f"{stamp}  {key}  {name}  {last:.2f}  {change:+.2%}", flush=True)
            else:
                print(key, "缺少有效报价，可能停牌、代码有误或接口已变化。")
        if not any(k in data for k in keys):
            raise SystemExit(1)


if __name__ == "__main__":
    main()
