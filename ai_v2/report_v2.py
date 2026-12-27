"""Offline Chinese comparison. Every plotted path and metric comes from local paired tests."""
from core import *
from html import escape
import math
def pct(x):return f'{float(x)*100:.2f}%'
def pp(x):return f'{float(x)*100:+.2f}'
def fmt(x):return f'{float(x):.3f}'
def table(head,rows,mode=''):
    def line(r,tag):
        cl=' class="hi"' if str(r[0]).startswith('V2.0') or str(r[0])=='主起点' else ''
        return f'<tr{cl}>'+''.join(f'<{tag}>{s}</{tag}>' for s in r)+'</tr>'
    return f'<table class="{mode}"><thead>'+line(head,'th')+'</thead><tbody>'+''.join(line(r,'td') for r in rows)+'</tbody></table>'
def box(title,body,warn=False):
    return f'<aside class="{"warn" if warn else ""}"><b>{title}</b>{body}</aside>'
def legend(items):
    return '<div class="legend">'+''.join(f'<span><i style="background:{c}"></i>{s}</span>' for s,c in items)+'</div>'
def pathchart():
    rows=read(R/'nav.csv');n=len(rows)-1
    colors=['#345987','#007968','#afb9bf']
    names=['V1','V2','pool']
    v=np.array([[float(r[k]) for r in rows] for k in names])
    left,top,width,height=46,15,610,210
    low=np.floor(v.min()*5)/5;high=np.ceil(v.max()*5)/5
    x=lambda i:left+width*i/n
    y=lambda a:top+height*(high-a)/(high-low)
    a='<svg viewBox="0 0 680 265" role="img" aria-label="按交易日记录的净值">'
    for p in np.linspace(low,high,round((high-low)*5)+1):
        a+=f'<path d="M{left} {y(p)}h{width}" stroke="#c9d5d7" stroke-width="{1.5 if abs(p-1)<.01 else .7}"/><text x="35" y="{y(p)+4}" text-anchor="end">{p:.1f}</text>'
    for j in range(n):
        if j==0 or rows[j]['date'][:4]!=rows[j-1]['date'][:4]:
            a+=f'<text x="{x(j)}" y="248">{rows[j]["date"][:4]}</text>'
    for k in [2,0,1]:
        pts=' '.join(f'{x(j):.2f},{y(b):.2f}' for j,b in enumerate(v[k]))
        a+=f'<polyline points="{pts}" stroke="{colors[k]}" stroke-width="{[1.5,2.0,1.25][k]}" fill="none" stroke-linejoin="round"/>'
        a+=f'<circle cx="{x(n)}" cy="{y(v[k,-1])}" r="3.6" fill="{colors[k]}"/>'
    return legend(list(zip(['V1.0','V2.0','合格股票池等权'],colors)))+a+'</svg>'
def scatter(rows):
    data=np.array([[float(r['difference']),float(r['improvement'])] for r in rows])*100
    def limits(d):
        step=max(1,math.ceil((d.max()-d.min())/6))
        return np.arange(math.floor(min(d.min(),0)/step)*step,math.ceil(max(0,d.max())/step)*step+1,step)
    xs,ys=[limits(col) for col in data.T]
    X=lambda v:54+582*(v-xs[0])/(xs[-1]-xs[0])
    Y=lambda v:228-185*(v-ys[0])/(ys[-1]-ys[0])
    a='<svg viewBox="0 0 680 280" role="img" aria-label="60 种调仓起点的收益和回撤差异">'
    a+=f'<rect x="{X(0)}" y="43" width="{636-X(0)}" height="{Y(0)-43}" fill="#dff4e9"/>'
    for z in xs:
        a+=f'<path d="M{X(z)} 43V228" stroke="{"#82969a" if not z else "#d1dedf"}"/><text x="{X(z)}" y="247" text-anchor="middle">{z}</text>'
    for z in ys:
        a+=f'<path d="M54 {Y(z)}h582" stroke="{"#82969a" if not z else "#d1dedf"}"/><text x="42" y="{Y(z)+4}" text-anchor="end">{z}</text>'
    a+='<text x="6" y="20">回撤缩小幅度 ↑</text><text x="638" y="273" text-anchor="end">累计净收益差 →</text><text x="635" y="20" text-anchor="end" style="fill:#007968">绿色区域内，两项均改善</text>'
    for i,(u,v) in reversed(list(enumerate(data))):
        color='#17344a' if i==0 else '#048071' if u>0 and v>0 else '#be773c'
        a+=f'<circle cx="{X(u)}" cy="{Y(v)}" r="{5.6 if i==0 else 4.2}" fill="{color}" stroke="white" stroke-width=".8" opacity=".90"><title>延后 {i} 日　{u:+.2f} / {v:+.2f}</title></circle>'
    return a+'</svg>'
CSS="""
@page{size:A4;margin:0}*{box-sizing:border-box}body{margin:0;color:#173346;background:#e7eeef;font:14px/1.62 "Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums;print-color-adjust:exact;-webkit-print-color-adjust:exact}
section{background:#fff;width:210mm;height:296.5mm;position:relative;margin:18px auto;padding:12mm 15mm 16mm;break-after:page}section:last-child{break-after:auto}
header,footer,.legend,.metrics{display:flex;align-items:center;justify-content:space-between}
header,footer,.small,.legend{font-size:12px;color:#506970}header{padding-bottom:11px;border-bottom:1px solid #acc5c4}
header b{letter-spacing:1.4px;color:#007766}footer{position:absolute;left:15mm;right:15mm;bottom:9mm;border-top:1px solid #b9cacc;padding-top:9px}
h1,h2,h3,p{margin:0}h1{font-size:30px;line-height:1.35;font-weight:700;letter-spacing:-.6px;margin:22px 0 9px}
h2{font-size:17px;line-height:1.5;margin:18px 0 7px}p{margin:7px 0}.lead{font-size:15px;color:#415b68;line-height:1.8;margin-bottom:15px}
table{border-collapse:collapse;width:100%;font-size:13px;line-height:1.5}th,td{text-align:right;padding:6px 8px;border-bottom:1px solid #d9e3e6}th{background:#eef3f5;color:#405c68}
th:first-child,td:first-child{text-align:left;white-space:nowrap}.txt td,.txt th{text-align:left;vertical-align:top}.hi{color:#03685e;font-weight:bold;background:#e1f6ef}.compact td,.compact th{padding:5px 7px}
aside{background:#edf7f4;border-left:3px solid #138473;padding:12px 15px;margin:13px 0;font-size:13px}aside b{display:block;margin-bottom:3px}.warn{background:#fef4e7;border-color:#bd793c}
.legend{justify-content:flex-start;gap:24px;margin:6px 0}.legend i{display:inline-block;width:18px;height:3px;vertical-align:middle;margin-right:7px}svg{display:block;width:100%}svg text{font:12px 'Microsoft YaHei';fill:#506970}
.metrics{margin:16px 0 14px;background:#103946;color:white}.metrics div{width:33.333%;padding:16px 18px;border-right:1px solid #486472;color:#d8ecea;font-size:12px}.metrics b{display:block;color:#fff;font:600 27px/1.5 Arial}strong,a{color:#00786b}a{text-decoration:none}
pre{background:#eef4f5;padding:12px 16px;font:13px/1.7 Consolas,monospace;white-space:pre-wrap;overflow-wrap:anywhere}code{font:13px Consolas} .small{line-height:1.67}
@media print{body{background:white}section{margin:0}}@media screen and (max-width:800px){section{height:auto;width:100%;padding:19px}footer{position:static;margin-top:25px}h1{font-size:24px}table{font-size:11px}.metrics div{padding:10px}.metrics b{font-size:20px}th,td,.compact th,.compact td{padding:5px 3px}th:first-child,td:first-child{white-space:normal}}
"""
def report():
    q=get(R/'metrics.json');p=q['main'];v1=p['V1'];v2=p['V2'];s=q['ablation'][1]
    a=get(R/'audit.json');e=get(R/'earlier.json');info=get(R/'latest.json')
    globaltest=get(R/'domestic.json') if (R/'domestic.json').exists() else None
    periods=read(R/'paired.csv')
    pages=[]
    def page(name,title,text,body):
        pages.append(f'<section><header><b>沪深北　/　量化研究</b><span>V1.0　与　V2.0　　·　　{name}</span></header><h1>{title}</h1><p class="lead">{text}</p>{body}<footer><span>本地历史回测　 /　数据快照 {q["snapshot"]}　 /　未执行交易</span><b>{len(pages)+1:02d}　/　07</b></footer></section>')
    firstrows=[[name]+[pct(z[k]) for k in ('net','compound','dd','worst','breach')] for name,z in [('V1.0',v1),('V2.0',v2),('排名与低风险各半',p['equal_rs']),('低波动',p['low_vol']),('全池等权',p['pool'])]]
    page('结论','主回测收益提高，最大回撤缩小',
       f'从 {q["first"]} 开始选股，持有至 {q["end"]}。在 {v2["periods"]} 个不重叠的 60 日持有期中，V2.0 有 {v2["beat_v1"]} 期跑赢 V1.0。两个版本均有 {v2["win"]} 期取得正收益。',
       f"""<div class="metrics"><div>V2.0 累计净收益<b>{pct(v2['compound'])}</b></div><div>V2.0 最大回撤<b>{pct(v2['dd'])}</b></div><div>回撤缩小（百分点）<b>{pp(v2['dd']-v1['dd'])}</b></div></div>
       <h2>初始净值为 1，每日按收盘价估值</h2>{pathchart()}
       <p class="small">选取当日合格股票中得分最高的 10%，下一交易日开盘等权买入，单边成本假设为 0.15%。两版最大回撤的低点均为 {v2['trough']}。收益为区间累计值，未作年化。</p>
       {table(['选股依据','每期平均','累计净收益','最大回撤','最差一期','触及亏损线'],firstrows)}
       <p class="small">触及亏损线为入选股票在持有期内至少一次收盘价较入场价下跌 10% 的比例，按各期等权平均。全池基准持有全部合格股票。</p>
       {box('如何使用这项结果',f'累计净收益提高 {pp(v2["compound"]-v1["compound"])} 个百分点。首轮模型在同一时间段表现较差，评分方案随后经过调整。更早时期的主起点没有同时改善。建议与 V1.0 并行跟踪，保留新行情做前向检验。',True)}""")
    rows=[[str(z['offset'])+' 日' if int(z['offset']) else '主起点',z['periods'],*[pct(z[k]) for k in ('v1','v2','old_dd','new_dd')]] for z in periods[::20]]
    early=e['main'];intr=q['interval']
    page('稳健性','换一个起点，结论还成立吗？',
        f'把第一次选股从第 0 日逐日推迟到第 59 日。V2.0 在 {s["win_return"]} 个起点收益更高，在 {s["smaller_dd"]} 个起点回撤更小，二者同时改善的有 {s["both"]} 个。',
        f"""<h2>每个点表示同一起点下的版本差异，单位为百分点</h2>{scatter(periods)}
        <p class="small">深蓝点是主起点。各起点共享大量交易日，不能当作 60 次独立试验。横轴为 V2.0 减 V1.0，纵轴正数表示回撤缩小。累计收益差的中位数为 {pp(s['delta_vs_v1'])}，回撤改善的中位数为 {pp(s['dd_vs_v1'])}。</p>
        {table(['延后天数','期数','V1 收益','V2 收益','V1 回撤','V2 回撤'],rows)}
        <h2>再往前看，2019 至 2021 年</h2>
        {table(['复核起点','期数','V1 收益','V2 收益','V1 回撤','V2 回撤'],[['2019-01-02',early[0]['periods'],pct(early[0]['compound']),pct(early[1]['compound']),pct(early[0]['dd']),pct(early[1]['dd'])]])}
        <p>用 2017 至 2018 年的跨期预测校准两版，只用截至 {e['last_label']} 的训练结果。主起点两项指标均略差。全部起点中收益提高 {e['win'][0]} 次，回撤缩小 {e['win'][1]} 次，同时改善 {e['both']} 次。</p>
        {box('20 期能说明多少',f'对主起点每期的两条持仓路径配对重抽样 10,000 次。每期平均净收益差的 95% 区间为 {pp(intr[0][0])} 至 {pp(intr[1][0])} 个百分点，跨过零。该区间没有校正市场状态持续性和模型选择，不能证明收益优势能持续。',True)}""")
    compare=[]
    for j in [1,2,3,4,5,6,7,12,11]:
        ab=q['ablation'][j];z=p[ab['variant']]
        compare.append([ab['label'],pct(z['compound']),pct(z['dd']),pct(ab['median_return']),pct(ab['median_dd'])])
    page('模块对照','哪些改动值得保留？',
        '在同一组股票、费用与成交假设下，每次只关闭一个评分环节。各起点的中位数用来观察结果对日期的敏感程度。',
        f"""<h2>关闭指定环节后重新排序</h2>
        {table(['方案','主起点收益','主起点回撤','收益中位数','回撤中位数'],compare)}
        <p class="small">前六个开关分别对应六项改动。这里使用已训练权重，关闭指定项时保留其他项，未重训共享网络。多周期和回撤任务仍可能通过共享表示影响其他输出。海外输入另做全程重训，见下一页。</p>
        <h2>第一轮为什么需要调整</h2>
        <p>首轮用历史预测优化全部评分权重。主起点累计净收益为 {pct(p['pilot']['compound'])}，最大回撤为 {pct(p['pilot']['dd'])}。不同阶段学出的权重变化较大，限制权重变化后复测。</p>
        {box('第二轮采用固定的外层权重','70% 来自 V1.0 的收益排名和低风险信号，两者各占一半。15% 来自同类股票比较，另 15% 来自首轮训练出的专家组合。三项都是标准化分数的贡献，不能解释为资金仓位。')}
        <h2>如何理解取舍</h2>
        <p>单独比较同类股票的模块提高了主起点收益，也扩大了回撤。只用内层先验权重时，收益与回撤的跨起点中位数都优于自动优化。海外输入和模型分歧的边际影响较小，仍需继续观察。</p>
        <p class="small">外层结构参考过同区间首轮结果，属于探索性改进。报告保留首轮及更简单的对照，当前结果没有经过全新、未查看过的未来样本验证。</p>""")
    probs={r['name']:r for r in q['probabilities']}
    forecast=[]
    for key,text in [('V1_up','V1 上涨'),('V2_up','新网络上涨'),('V2_dd10','回撤至少 10%'),('V2_dd25','回撤至少 25%'),('V2_joint','同步重挫'),('CN20','市场 20 日 · 国内'),('global20','市场 20 日 · 含海外'),('CN60','市场 60 日 · 国内'),('global60','市场 60 日 · 含海外')]:
        z=probs[key];forecast.append([text,fmt(z['auc']),fmt(z['brier']),pct(z['model']),pct(z['base'])])
    dom=''
    if globaltest:
        y=globaltest;g=y['main']
        dom=f"""<h2>只使用国内输入，从头训练神经网络与融合层</h2>
        {table(['输入范围','主起点收益','主起点回撤'],[['仅国内',pct(g['local_net']),pct(g['local_dd'])],['V2.0 含海外',pct(g['global_net']),pct(g['global_dd'])]])}
        <p>加入海外数据后，{y['win'][0]} 个起点收益提高，{y['win'][1]} 个起点回撤缩小，{y['both']} 个起点同时改善。配对收益差中位数为 {pp(y['median'][0])} 个百分点。保留全部国内分支，使用相同随机种子和时间切分。</p>"""
    quant=q['quantile']
    page('风险与海外数据','海外信息能否改善 A 股预测？',
       f'评估包含 {q["signals"]:,} 个信号日和 {q["tradable"]:,} 条可模拟入场的个股记录。60 日市场回撤的区分能力有所提高，20 日的结果则下降。',
       f"""{table(['任务','AUC','Brier 分数','概率均值','实际比例'],forecast,'compact')}
       <p class="small">AUC 衡量风险或上涨事件的排序能力，0.5 为随机水平。Brier 分数为概率误差的均方值，越小越好。同步重挫指个股回撤至少 25%，且当日可入场股票中至少三分之一也达到此幅度。市场任务看合格股票池等权回撤，20 日阈值为 5%，60 日为 10%。预测窗口重叠。</p>
       {dom}
       {box('上涨概率仍保留 V1.0 的估计值',f'新网络的上涨 AUC 为 {fmt(probs["V2_up"]["auc"])}。评分使用其同日相对信息，不对外发布该分支的绝对上涨概率。同步重挫的平均预测也偏低，不能据此确定仓位。',True)}
       <p class="small">60 日收益的第 5 到第 95 百分位区间覆盖 {pct(quant["observed"])} 的实际样本，平均区间宽度 {pct(quant["width"])}。低于下界的比例为 {pct(quant["lower"])}。模型分歧量化三个随机种子间的排名波动，不等同于置信概率。</p>""")
    splits=read(R/'splits.csv')
    ic=q['ic']
    page('模型与训练','从个股特征到最终排序',
        f'保留 V1.0 的树模型与时序网络。新增三组 CatBoost 回归器和三套不同初始权重的多任务网络。个股综合分的日均秩相关从 {fmt(ic["ic1"])} 提高至 {fmt(ic["ic2"])}。',
        f"""<h2>六个优化方向如何落地</h2>
        {table(['模块','实现和用途'],[
         ['回撤预测','从次日开盘起跟踪净值峰谷，预测 5、20、60 日最大回撤，以及 60 日重挫概率。另设树模型学习持有路径风险。'],
         ['市场状态','三状态高斯隐马尔可夫模型识别偏弱、震荡和偏强环境。只用前向过滤概率调节专家输出，宏观回撤概率调节风险权重。'],
         ['跨市场关联','海外资产构成主题节点，连接到 A 股行业。行业先验结合过去 126 日的相关性确定边权，神经网络聚合主题消息。'],
         ['收益与风险','对历史候选股票做连续权重近似。损失函数含负平均收益、0.32 倍持有期回撤、0.14 倍最差一成情景损失及偏离先验惩罚。正式回测仍按前 10% 等权。'],
         ['多周期预测','共享网络同步学习 5、10、20、60、120、250 日收益排序。各标签分别到期后才参与损失，最近记录保留辅助学习任务。'],
         ['不确定性','估计收益分位数和下尾均值，惩罚预测区间过宽和专家分歧。用较早样本外结果校准概率及区间。']
         ],'txt')}
        <h2>先训练，再预测</h2>
        {table(['信息截止','60 日信号截止','预测开始','个股监督样本','融合样本'],[[a['end'],a['last60'],a['forecast'],f"{int(a['labelled']):,}",f"{int(a['blend']):,}"] for a in splits],'compact')}
        <p class="small">每段开始前重训。三套多任务网络各训练 5 轮，部署权重复用全部已知结果。前一段未到期的标签严格排除。2019 至 2021 年产生最早一批跨期预测。计算使用本机 RTX 5070 Ti。</p>
        {box('如何解读多周期信号','各期信号是同日相对强弱分数。依次对应的日均秩相关为 '+ '、'.join(fmt(ic['ic'+str(h)]) for h in [5,10,20,60,120,250])+'。长期标签到期较慢，各期限的可验证天数不同。')}""")
    categories=get(R/'archive.json')
    groups=[('美股目录与代表性公司',['archive','company']),('港股及其他海外公司',['hk','overseas']),('股指、利率与交易型基金',['indices','rates','fund']),('汇率、商品及数字资产',['fx','commodity','crypto']),('FRED 与 Cboe 序列',['indicator'])]
    assets=[[title,*[f"{sum(categories[k][field] for k in keys):,}" for field in ('series','valid','flagged')]] for title,keys in groups]
    page('数据覆盖','收集范围和入模范围分开记录',
        f'本地 A 股共 {a["assets"]:,} 只，1990-12-19 起有 {a["signals"]:,} 条日线。其中 2022 年以来 {a["recent"]:,} 条。海外存档包含 {a["archive"]:,} 条序列，保留 {a["valid"]:,} 条通过基础检查的观测。',
        f"""<h2>海外行情和宏观序列</h2>
        {table(['类别','序列数','有效观测','异常或空行'],assets)}
        <p class="small">按供应商和代码分别计数，跨源核对序列存在重叠。按供应商的股票类、美元和纽约时区筛选，美股相关序列共 {a['us']:,} 条、{a['usrows']:,} 条有效观测。当前名录不覆盖全部历史退市证券。缺失或无效的 {a['missing']} 个请求见 missing.csv。</p>
        <h2>进入预测的海外信息</h2>
        <p>用 {a['graph_series']} 条价格与波动率序列构建 {a['themes']} 个主题，另用 {a['macro']} 条联储序列和已计入主题的 VIX 训练市场风险模型。包括半导体、消费、能源、美债、人民币汇率及信用利差等。宏观修订值如 GDP 和非农仅存档。</p>
        <p>以北京时间 A 股收盘为信号时点，海外只取日期更早的交易日。利率延迟 5 个自然日，汇率、信用利差和布伦特油价的联储序列延迟 15 日。训练期不足 250 个有效样本的宏观项停用。选取的代表公司仍有事后选择偏差。</p>
        {box('九组行情跨源复核',f'同日收盘价的相对差超过 1% 共 {a["discrepancies"]} 次，其中费城半导体指数 257 次，集中在 2004 至 2008 年。差异未按事后效果择优替换。主题使用 Yahoo 收盘或复权比率，VIX 使用 Cboe，差异明细见 conflicts.csv。',True)}
        <h2>数据来源与局限</h2>
        <p class="small">美股范围参考 <a href="https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqtraded.txt">Nasdaq Trader 目录</a>和标普 500 成分表。价格来自 <a href="https://finance.yahoo.com/">Yahoo Finance</a>，宏观和波动率来自 <a href="https://fred.stlouisfed.org/">FRED</a> 与 <a href="https://www.cboe.com/tradable-products/vix/vix-historical-data">Cboe</a>。海外行情从 1990 年或各自上市日以后开始，部分宏观序列更早。研究使用今天可获得的历史版本，无法还原全部历史修订与精确发布时间。完整来源和校验值在 inventory.csv。</p>""")
    cost=[]
    for j in range(0,len(q['cost']),2):
        c,u=q['cost'][j:j+2]
        cost.append([pct(c['fee_one_side']),pct(c['compound']),pct(u['compound']),pct(c['dd']),pct(u['dd'])])
    page('交易假设与使用','如何复查和使用两版评分',
       f'截至 {info["date"]}，{info["listed"]:,} 只在市证券中有 {info["quoted"]:,} 只获得评分，{info["eligible"]:,} 只入池。两版前 10% 各有 {info["eligible"]//10} 只，其中 {info["overlap_top10"]} 只重合。',
       f"""<h2>交易成本敏感性</h2>
       {table(['单边成本','V1 收益','V2 收益','V1 回撤','V2 回撤'],cost)}
       <p class="small">历史至少 120 个市场日，近 121 日至少 110 日有日线，20 日均成交额达 1 亿元，信号日成交且无行情警报。未预先排除 ST 和北交所。成本按初始名义本金计，未买入部分不收取。</p>
       {box('成交和退市仍有不确定性',f'下一交易日全天一价或无成交时留现金，全天一价只能事后判断。停牌按最近有效价估值。V2.0 有 {v2["uncertain"]} 条退出存疑，假设对应持仓归零，平均每期净收益为 {pct(v2["stress"])}。未模拟排队、冲击、退市结算和实际费率。',True)}
       <h2>在工作区运行</h2>
       <pre>cd ashare-synapse
python ai_v2\\system.py query 600519
python ai_v2\\system.py sync
python ai_v2\\system.py refresh
python ai_v2\\system.py check</pre>
       <p>依次为切换目录、查单股、联网更新海外输入、在本地行情更新后重新评分、验证固定快照。刷新只更新独立目录，未启用自动下单或新定时任务。</p>
       <h2>复核文件</h2>
       <p class="small">ai_v2/reports/latest.csv 为训练快照。live/reports/latest.csv 为刷新结果。两者都含两版排名、三项贡献、风险概率和六个周期信号。行业分类只更新至 {info['sector_end']}，最多沿用 125 个交易日，当前有 {info['first_industry_unavailable']} 只未匹配。</p>
       <p class="small">ai_v2/README.md 记录运行与复现方法。nav.csv 为每日净值，paired.csv 为 60 个起点的配对结果。冻结的 {a['v1_assets']} 个 V1.0 对照文件均通过校验。推理结果和历史表现仅供研究。</p>""")
    html='<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>A 股多模型预测系统 · V1.0 与 V2.0 对比研究</title><style>'+CSS+'</style></head><body>'+''.join(pages)+'</body></html>'
    (R/'model_report.html').write_text(html,encoding='utf8');log('pages',len(pages))
if __name__=='__main__':report()
