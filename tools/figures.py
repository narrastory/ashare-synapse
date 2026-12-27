"""从本次发布的逐日净值生成论文插图。使用标准库，不调用网络或行情接口。"""
from pathlib import Path
from html import escape
import csv

ROOT = Path(__file__).resolve().parents[1]
INK, SUB, RULE = "#162d3b", "#455969", "#cecabb"
PAPER, WHITE = "#f8f5ed", "#fffef9"
GREEN, LILAC, OCHRE = "#d4e7db", "#e3def1", "#f5e1b9"
FONT = "'Noto Serif CJK SC','Noto Serif SC','Source Han Serif SC','Songti SC','SimSun',serif"


class Figure:
    def __init__(self, height, name):
        self.lines = [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 {height}" width="1280" height="{height}" role="img">',
            f'<title>{name}</title>',
            f'<rect width="1280" height="{height}" rx="9" fill="{PAPER}"/>',
            f'<defs><marker id="arrow" orient="auto" refX="9" refY="4" markerWidth="10" markerHeight="8" markerUnits="userSpaceOnUse"><path d="M0,0 L10,4 L0,8Z" fill="{INK}"/></marker></defs>'
        ]

    def text(self, x, y, s, size=22, anchor="middle", color=INK, bold=False, font=FONT):
        self.lines.append(f'<text x="{x}" y="{y}" font-family="{font}" font-size="{size}" font-weight="{700 if bold else 400}" text-anchor="{anchor}" fill="{color}">{escape(s)}</text>')

    def box(self, x, y, w, h, label, fill=WHITE, size=22):
        self.lines.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="5" fill="{fill}" stroke="{INK}" stroke-width="1.55"/>')
        parts = label.split("|")
        base = y+h/2+size*.33
        if len(parts) == 1:
            self.text(x+w/2, base, label, size)
        else:
            self.text(x+w/2, base-14, parts[0], size, bold=True)
            self.text(x+w/2, base+14, parts[1], size-2, color=SUB)

    def path(self, d, arrow=False, color=INK, width=1.8, dash=""):
        end = ' marker-end="url(#arrow)"' if arrow else ""
        if dash:
            end += f' stroke-dasharray="{dash}"'
        self.lines.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round"{end}/>')

    def save(self, name):
        (ROOT/"docs"/name).write_text("\n".join(self.lines + ["</svg>",""]), encoding="utf-8", newline="\n")


def architecture():
    f = Figure(1024, "A 股 AI 预测系统的整体结构与三个评分分支")
    f.text(42, 54, "(a)  A 股 AI 预测系统", 27, "start", bold=True)
    f.text(1238, 52, "日频输入   /   收盘后评分   /   60 个交易日", 20, "end", SUB)
    f.box(42, 115, 181, 106, "A 股多源数据|120 维特征", size=23)
    f.box(42, 281, 181, 78, "海外市场|主题与宏观", size=22)
    f.path("M223 168 H250 M250 122 V280 Q250 298 270 298 H286", True)
    f.path("M250 123 Q250 119 256 119 H286", True)
    f.path("M250 213 H286", True)
    f.path("M223 332 H286", True)
    for i, (label, step, shade) in enumerate([
        ("基准分支 A|V1 排名与风险", "固定系数 0.70 × A", GREEN),
        ("同类分支 P|波动分组与行业", "固定系数 0.15 × P", LILAC),
        ("专家分支 E|多任务神经网络", "固定系数 0.15 × E", OCHRE)
    ]):
        y = [119, 213, 315][i]
        f.box(288, y-37, 238, 74, label, shade)
        f.path(f"M526 {y} H559", True)
        f.box(561, y-28, 253, 56, step, size=21)
    f.path("M814 119 H853 Q899 119 899 170 V188", True)
    f.path("M814 213 H874", True)
    f.path("M814 315 H853 Q899 315 899 268 V238", True)
    f.lines.append(f'<circle cx="899" cy="213" r="22" fill="{WHITE}" stroke="{INK}" stroke-width="1.7"/>')
    f.path("M888 213 H910 M899 202 V224", width=2.5)
    f.path("M921 213 H970", True)
    f.box(972, 163, 264, 100, "综合分 S|合格股票按分数降序排列", size=22)
    f.text(1104, 305, "分数没有收益率单位", 20, color=SUB)
    f.path("M42 399 H1238", color=RULE, width=1.5)
    panels = [
        ("(b)  基准分支", GREEN, [
            "120 维特征与历史序列", "三种提升树 + 两个神经网络", "多任务融合与概率校准", "收益排名 R 与风险概率 B", "A = [ z(R) − z(B) ] / 2"
        ]),
        ("(c)  同类分支", LILAC, [
            "120 维输入 + 14 维风险特征", "CatBoost 回归 · 155 棵树", "估计同类相对表现", "按当日截面标准化", "P = z(同类预测值)"
        ]),
        ("(d)  专家分支", OCHRE, [
            "个股特征 + 26 个海外主题", "行业聚合与三状态门控", "三个网络 · 各 19 个输出", "结合树模型构造十项信号", "E = Σ wⱼ xⱼ"
        ])
    ]
    for j, (title, shade, blocks) in enumerate(panels):
        x = 42+j*412
        f.text(x, 459, title, 26, "start", bold=True)
        for i, label in enumerate(blocks):
            y = 491 + i*80
            f.box(x, y, 372, 53, label, shade if i in (1, 4) else WHITE, 22 if i != 4 else 23)
            if i != 4:
                f.path(f"M{x+186} {y+53} v25", True)
    f.path("M42 905 H1238", color=RULE, width=1.5)
    f.text(42, 952, "图 1　三个分支分别计算评分。外层系数由研究者设定，专家分支的十项权重通过历史数据训练。", 22, "start", SUB)
    f.text(42, 988, "三项贡献相加得到综合分。个股上涨概率、回撤和收益分位数作为独立的辅助指标输出。", 21, "start", SUB)
    f.save("architecture.svg")


def performance():
    with (ROOT/"results/v2/nav.csv").open(encoding="utf-8-sig") as src:
        rows = list(csv.DictReader(src))
    f = Figure(825, "主起点的逐日净值与历史回撤")
    f.text(42, 56, "(a)  扣费后净值", 27, "start", bold=True)
    f.text(42, 462, "(b)  相对历史峰值的回撤", 27, "start", bold=True)
    series = [("pool", "全池等权", "#858379", "7 6"), ("V1", "V1", "#995728", ""), ("V2", "V2", "#006559", "")]
    for i, (_, title, color, dash) in enumerate(series):
        lx = 725+i*185
        f.path(f"M{lx} 47 h46", color=color, width=3.2, dash=dash)
        f.text(lx+58, 54, title, 23, "start", color, True)
    def x(i):
        return round(120+1090*i/(len(rows)-1), 2)
    for top, bottom, lo, hi, marks, dd in [
        (95, 390, .4, 1.6, [.4, .6, .8, 1, 1.2, 1.4, 1.6], False),
        (502, 704, -.5, 0., [0, -.1, -.2, -.3, -.4, -.5], True)
    ]:
        def y(v):
            return round(top+(hi-v)/(hi-lo)*(bottom-top), 2)
        last_year = ""
        for i, row in enumerate(rows):
            year = row["date"][:4]
            if year != last_year:
                f.path(f"M{x(i)} {top} V{bottom}", color=RULE, width=1)
                if dd:
                    f.text(x(i), 742, year, 20, color=SUB)
                last_year = year
        if dd:
            f.text(1210, 742, rows[-1]["date"], 20, "end", SUB)
        for mark in marks:
            f.path(f"M120 {y(mark)} H1210", color="#9fa29e" if mark==int(not dd) else RULE, width=1.3)
            f.text(96, y(mark)+7, f"{mark:.0%}" if dd else f"{mark:.1f}", 19, "end", SUB)
        for name, _, color, dash in series:
            pts = []
            peak = 1
            for i, row in enumerate(rows):
                v = float(row[name])
                peak = max(peak, v)
                yy = y(v/peak-1 if dd else v)
                pts.append(f"{x(i)},{yy}")
            f.path("M"+" L".join(pts), color=color, width=2.2 if name!="V2" else 2.7, dash=dash)
    f.text(42, 797, "图 2　首个信号日净值归一为 1。每 60 个交易日换仓，买入与卖出各计 0.15% 成本。", 22, "start", SUB)
    f.save("performance.svg")


if __name__ == "__main__":
    architecture()
    performance()
