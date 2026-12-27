"""Generate the offline, print-ready Chinese research report from the audited run."""
from common import *
from html import escape
def read(file):
    with (REP/file).open(encoding='utf-8-sig') as fp:return list(csv.DictReader(fp))
def pct(v):return f"{float(v)*100:.2f}%"
def pp(v):return f"{float(v)*100:+.2f}"
def dec(v):return f"{float(v):.3f}"
def table(head,rows,hi=''):
    a='<table><thead><tr>'+''.join(f'<th>{v}</th>' for v in head)+'</tr></thead><tbody>'
    for r in rows:
        mode=' class="focus"' if r[0]==hi else ''
        a+=f'<tr{mode}>'+''.join(f'<td>{v}</td>' for v in r)+'</tr>'
    return a+'</tbody></table>'
def line(records):
    vals={}
    for key in ['system','pool','low_vol']:
        vals[key]=np.cumprod([1]+[1+float(r['net']) for r in records if r['group']==key])
    n=len(vals['pool'])-1
    low=np.floor(min(z.min() for z in vals.values())*5)/5
    high=np.ceil(max(z.max() for z in vals.values())*5)/5
    def xy(j,v):return 45+598*j/n,12+173*(high-v)/(high-low)
    a='<svg viewBox="0 0 680 218" width="100%" role="img" aria-label="各组每期末净值，起点为一">'
    for k in np.linspace(low,high,round(5*(high-low))+1):
        x,y=xy(0,k)
        a+=f'<path d="M45 {y}h598" stroke="#c7d7da" stroke-width="{1.6 if abs(k-1)<.001 else .7}"/><text x="35" y="{y+4}" text-anchor="end">{k:.1f}</text>'
    for j in list(range(0,n,4))+[n]:
        a+=f'<text x="{xy(j,0)[0]}" y="206" text-anchor="middle">{j}期</text>'
    for name,color,size,style in [('pool','#818b9b',2,''),('low_vol','#ad6524',2.5,'7 4'),('system','#057565',3.5,'')]:
        pts=[xy(j,v) for j,v in enumerate(vals[name])]
        p=' '.join(f'{x:.2f},{y:.2f}' for x,y in pts)
        a+=f'<polyline points="{p}" fill="none" stroke="{color}" stroke-dasharray="{style}" stroke-width="{size}" stroke-linejoin="round"/>'
        for x,y in pts:a+=f'<circle cx="{x}" cy="{y}" r="{size*.85}" fill="{color}"/>'
    return a+'</svg>'
CSS="""
@page{size:A4;margin:0}*{box-sizing:border-box}
body{margin:0;color:#142f39;background:#ebf0f0;font:14px/1.65 "Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums;-webkit-print-color-adjust:exact;print-color-adjust:exact}
section{background:white;margin:20px auto;position:relative;width:210mm;height:296.5mm;padding:12mm 15mm 16mm;break-after:page}section:last-child{break-after:auto}
header,footer,.row,.legend,.metrics{display:flex;align-items:center;justify-content:space-between}
header{font-size:12px;color:#527079;border-bottom:1px solid #b9cccb;padding-bottom:11px}
header b{color:#057565;letter-spacing:2px}
footer{position:absolute;bottom:10mm;left:15mm;right:15mm;border-top:1px solid #bed0cf;padding-top:8px;font-size:11px;color:#536972}
h1,h2,h3,p{margin:0}h1{font-size:32px;line-height:1.25;letter-spacing:-1px}h2{font-size:17px;margin:21px 0 7px}h3{font-size:14px}
.title{margin:22px 0 14px}.lead{font-size:15px;line-height:1.8;color:#385460;margin:9px 0 15px}
h1 i,.green{color:#057565;font-style:normal}.tag{color:#057565;letter-spacing:2px;font-weight:bold;font-size:12px}
.metrics{margin:15px 0;background:#0d3940;color:#e1f6f2;padding:18px 0}
.metrics div{width:33.33%;padding:0 20px;border-left:1px solid #376269;font-size:12px}.metrics div:first-child{border:0}
.metrics strong{display:block;font:600 29px/1.35 Arial;color:white;margin-top:4px}
.legend{justify-content:flex-start;gap:22px;font-size:12px;margin-bottom:7px}
.legend b:before{content:"";display:inline-block;width:19px;height:3px;vertical-align:middle;background:currentColor;margin-right:6px}
svg text{font:12px "Microsoft YaHei";fill:#5e747d}svg{display:block}table{border-collapse:collapse;width:100%;font-size:13px;line-height:1.5}
th,td{text-align:right;padding:7px 8px;border-bottom:1px solid #dbe4e4}th{background:#eff5f4;color:#38555d}
th:first-child,td:first-child{text-align:left}.txt td,.txt th{text-align:left;vertical-align:top}
.focus{background:#e1f5ed;font-weight:bold;color:#065d54}.small{font-size:12px;line-height:1.7;color:#526d75;margin:7px 0}
.note{border-left:3px solid #0c8371;background:#eff7f5;padding:13px 16px;margin:14px 0;font-size:13px}
.warn{border-color:#b36b34;background:#fff5e8}.note b{display:block;margin-bottom:3px}
.flow{display:grid;grid-template-columns:110px 1fr;gap:1px;background:#d3e3df;margin:12px 0}
.flow div{padding:12px;background:#f2f7f6}.flow .k{color:#f2f9f7;background:#145359;font-weight:bold;display:flex;align-items:center;justify-content:center}
p{margin:6px 0}.two{display:grid;grid-template-columns:1fr 1fr;gap:13px}.two p{font-size:13px}
code,pre{font-family:Consolas,monospace}pre{margin:6px 0 10px;padding:10px 16px;background:#eef4f4;font-size:13px;line-height:1.75;white-space:pre-wrap}
.tight td,.tight th{padding:5px 7px}
@media print,screen and (min-width:791px){
.txt td:first-child,.txt th:first-child{white-space:nowrap}
section:nth-child(3) h2,section:nth-child(4) h2{margin:13px 0 5px}
section:nth-child(3) .txt :is(th,td){padding:5px 7px}
section:nth-child(3) .tight :is(th,td){padding:3px 7px}
section:nth-child(3) .small{line-height:1.5;margin:6px 0}
section:nth-child(3) .note,section:nth-child(4) .note{margin:10px 0;padding:10px 14px}
section:nth-child(4) .txt :is(th,td){padding:6px 7px}
}
@media print{body{background:white}section{margin:0}}@media screen and (max-width:790px){section{width:100%;height:auto;padding:20px;margin:10px 0}footer{position:static;margin-top:18px}table{font-size:11px}th,td{padding:5px 3px}.metrics div{padding:5px}.metrics strong{font-size:20px}.two{grid-template-columns:1fr}pre{overflow-wrap:anywhere}}
"""
def report():
    a=get(REP/'audit.json');q=get(REP/'evaluation.json');s=q['primary'];u=s['system'];pool=s['pool'];lv=s['low_vol']
    p=get(MODELS/'final/fusion.json');weights=p['weights']
    info=get(REP/'latest.json');m=get(MODELS/'final/manifest.json')
    periods=[r for r in read('periods.csv') if r['offset']=='0']
    data=read('strategies.csv')
    pages=[]
    def page(label,title,sub,body):
        j=len(pages)+1
        pages.append(f"""<section><header><b>沪深北　/　A 股研究</b><span>多模型预测系统　·　{label}</span></header>
        <div class="title"><h1>{title}</h1><p class="lead">{sub}</p></div>{body}
        <footer><span>本地研究　/　数据截止 {a['snapshot']}　/　模拟业绩，未执行交易</span><b>{j:02d}　/　05</b></footer></section>""")
    def perf(keys):
        return table(['同一选股日','单期净收益','累计净收益','最大回撤','上涨占比','触及亏损线'],[
            [s[k]['label']]+[pct(s[k][v]) for v in ('net','compound','drawdown','win','breach')] for k in keys],'融合系统')
    def ci(k):return ' 至 '.join(pp(v) for v in q['interval_'+k])
    page('研究结论','未来 60 个交易日，<i>哪些股票更值得跟踪？</i>',
       f"在 {u['periods']} 个不重叠的模拟持有期中，融合组有 {u['beat_pool']} 期跑赢全池，{u['beat_lowvol']} 期跑赢低波动组。平均每期相对低波动组的净收益差为 {pp(u['spread_lowvol'])} 个百分点。结果还不足以证明持续优势。",
       f"""<div class="metrics"><div>每期平均净收益<strong>{pct(u['net'])}</strong></div><div>累计净收益<strong>{pct(u['compound'])}</strong></div><div>日度最大回撤<strong>{pct(u['drawdown'])}</strong></div></div>
       <h2>相同投入下的期末净值</h2>
       <div class="legend"><b style="color:#057565">融合系统</b><b style="color:#ad6524">低波动组</b><b style="color:#818b9b">合格股票池</b></div>
       {line(periods)}
       <p class="small">选股始于 {q['signal_start']}，最后一笔组合估值在 {q['primary_last_exit']}。初始净值为 1，滚动等权再平衡。曲线显示各期末，最大回撤基于持有期内每日收盘估值。</p>
       {perf(['system','pool','low_vol','rank'])}
       <div class="note warn"><b>适合筛选和风险排查，尚不宜自动交易</b>
       高分组每期平均 {u['mean_n']:.0f} 只，但有 {pct(u['breach'])} 的入选记录在持有期内至少一次收盘价较入场价下跌 10% 或更多。组合最差一期为 {pct(u['worst'])}。计入单边 0.15% 的假设成本，实际成交与费用可能不同。</div>
       <p class="small">上涨占比是以每期入选证券为分母的正收益比例，再跨期等权平均。触及亏损线按收盘价判定。两项可以同时发生。比较组各取合格池前 10%，全池除外。</p>""")
    page('系统架构','五个任务，共用一套历史信息',
       '每个模块独立给出可检查的信号。融合层保留每个模块的贡献，并随市场状态调整风险惩罚。分数只用于同日排序。',
       f"""<div class="flow"><div class="k">数据对齐</div><div>日线与复权、财务公告、行业区间、估值、重要事件及市场数据<br>120 个个股特征　·　31 个行业特征　·　79 个市场特征</div>
       <div class="k">阶段一</div><div><b>树模型</b>　LightGBM 预测上涨、行业和市场，XGBoost 拟合收益百分位，CatBoost 预测 60 日内是否触及亏损线。</div>
       <div class="k">阶段二</div><div><b>时序与多源网络</b>　LSTM、因果卷积 TCN、Transformer 并行编码。额外的去噪网络学习不齐全的多源特征。两个网络都预测涨跌、收益排序、下行风险，辅以 5 日和 20 日任务。</div>
       <div class="k">阶段三</div><div><b>跨期融合</b>　用更早阶段的样本外输出拟合逻辑校准和岭回归，以非负回归结合预设权重，得到最终排序。只用已经到期的预测训练融合层。</div></div>
       <h2>实际部署的五个信号</h2>
       <div class="txt">{table(['模块','目标及算法','基础权重'],[
         ['上涨','入场至第 60 个交易日收盘的收益为正，按三个分支的历史表现校准。',pct(weights[0])],
         ['收益排名','预测同日可成交股票中的未来收益百分位。连续回归结果允许超出目标范围。',pct(weights[1])],
         ['风险','预测是否至少有一天收盘相对入场亏损 10% 或更多。风险越低，贡献越高。',pct(weights[2])],
         ['行业','冻结信号日申万一级成员，预测各行业未来等权回报的相对排名。','%s'%pct(weights[3])],
         ['市场','预测全市场可入场证券 60 日等权回报为正的概率，调节风险惩罚。','动态调节']])}</div>
       <div class="note"><b>综合分的计算</b>各任务信号在当天有报价的股票中做标准化并截断至正负 3 倍标准差。风险项取负，再乘以 1.5 减去市场上涨概率。行业缺失时该项贡献为零。四项加权相加，市场偏弱时更强调风险控制。</div>
       <p class="small">训练目标为收益排名加 0.25 倍上涨标记，减 0.35 倍风险标记。最终权重采用 70% 非负回归和 30% 先验，先验依表中前四项顺序为 20%、45%、20%、15%。这些系数是建模选择。</p>""")

    page('预测与组合','预测质量与组合表现分开检验',
       f"逐日评估覆盖 {q['signal_start']} 至 {q['signal_end']} 的 {q['overlap_dates']:,} 个信号日，包含 {q['stocks']:,} 只股票和 {q['stock_days']:,} 条可模拟入场的记录。60 日窗口相互重叠，不能视为独立试验。",
       f"""<h2>五个模块的样本外结果</h2>
       <div class="txt">{table(['任务','主要指标','读法'],[
         ['个股上涨',f"AUC {dec(q['up']['auc'])}",f"预测均值 {pct(q['up']['predicted'])}，实际上涨比例 {pct(q['up']['base_rate'])}。"],
         ['收益排名',f"秩相关 {dec(q['rank_ic'])}",f"按预测与实际收益算每日秩相关。最终综合分为 {dec(q['fused_ic'])}。"],
         ['个股风险',f"AUC {dec(q['risk']['auc'])}",f"预测均值 {pct(q['risk']['predicted'])}，实际触线比例 {pct(q['risk']['base_rate'])}。"],
         ['行业轮动',f"秩相关 {dec(q['sector_ic'])}",f"按行业平均收益排序，日均相关较弱。行业需至少 5 个可入场样本。"],
         ['市场环境',f"AUC {dec(q['market']['auc'])}",f"经历史预测校准后，方向正确比例 {pct(q['market']['accuracy'])}。"]])}</div>
       <p class="small">AUC 衡量把正例排在负例之前的能力，0.5 是随机排序水平。秩相关越高，排序越接近实际。个股分类 AUC 汇总全部记录，按日计算再平均则上涨为 {dec(q['up_auc'])}、风险为 {dec(q['risk_auc'])}。</p>
       <h2>使用相同股票池和成本比较</h2>
       <div class="tight">{perf(['system','up','rank','safety','up_tree','rank_tree','risk_tree','temporal_rank','tabular_rank','momentum','bottom'])}</div>
       <p class="small">上涨树、排名树、风险树分别使用 LightGBM、XGBoost、CatBoost。时序网络与多源网络分别按各自的排名输出筛选。末组按综合分最低的 10% 构造，不做空。</p>
       <div class="note warn"><b>市场方向存在不稳定性</b>
       原始市场模型的样本外 AUC 为 {dec(q['market_raw']['auc'])}。各期用于校准的历史样本均学到了负斜率，校准后方向翻转。未来若关系变化，现有校准可能失效。应单独跟踪，不据此直接加减仓。</div>
       <p class="small">市场和行业标签使用信号日成员的未来等权收益，单股回报截断至正负 100%。组合业绩不作该截断。</p>""")
    shifts=[]
    for z in [0,20,40]:
        groups={v['group']:v for v in data if int(v['offset'])==z}
        row=groups['system']
        shifts.append([f'延后 {z} 日' if z else '主起点',row['periods'],pct(row['net']),pct(groups['low_vol']['net']),
                pct(row['compound']),pct(row['drawdown'])])
    prev=HOME/'pilot'/'reports'/'evaluation.json'
    pilot=''
    if prev.exists():
        old=get(prev)['primary']['system']
        pilot=f"""<p>首轮历史训练每 5 个交易日取一次，时序和多源网络分别训练 2 和 4 轮，融合组单期净收益 {pct(old['net'])}。正式版逐日训练，分别为 3 和 5 轮，单期为 {pct(u['net'])}。测试日期相同，但训练频率和轮数均改变，不能把差距归因于单一因素。</p>"""
    page('稳健性','只有 20 个完整持有期，差异有多大？',
        f"主测试累计 {a['holdings']:,} 条入选记录，{u['positive_periods']} 期净收益为正。每期持有 60 个交易日，推迟首次选股日会改变组合表现。",
        f"""<h2>改变起点，模型与股票池规则保持一致</h2>
        {table(['选股起点','期数','融合单期','低波动单期','融合累计','最大回撤'],shifts,'主起点')}
        <p class="small">“延后”按市场交易日计算。三种起点共享大量历史，不能把总期数当成独立样本量。表中的累计和最大回撤均为融合组。</p>
        <div class="note"><b>每期相对收益的 95% 重抽样区间，单位为百分点</b>
        相对全池　{ci('pool')}　　｜　　相对低波动　{ci('low_vol')}<br>
        对 20 期配对差值有放回抽样 10,000 次。区间跨过零。该粗略估计没有处理市场状态持续性，也没有校正多次比较。</div>
        {pilot}
        <h2>从收盘信号到收益</h2>
        <div class="txt">{table(['环节','统一规则'],[
            ['选股日','历史至少 120 个交易日，近 121 日至少 110 天有报价，近 20 日日均成交额达到 1 亿元，当天有成交且无质量警报。未预先剔除 ST 或北交所。'],
            ['第 1 日','按次一交易日开盘价等权进入。全天单一价格或无成交时留存现金，不顺延替补。单一价格需收盘后才能确认，属于成交近似。'],
            ['第 1 至 60 日','按复权收盘价每日估值，停牌沿用最近有效价格。单边扣除 0.15% 的费用假设，完整进入和退出共扣初始资金的 0.30%。'],
            ['第 60 日',f"按期末收盘估值。融合组共 {u['uncertain']} 次退出存疑，含无成交、全天单一价格或退市。对应持仓全部归零时平均单期净收益 {pct(u['mean_stress'])}。"]])}</div>
        <div class="note warn"><b>实际可实现收益仍有不确定性</b>没有模拟开盘排队、逐笔成交、市场冲击、实际费率或退市清算。清洗使用今天保存的历史版本，停牌、财报修订和质量标记可能与当时所见有差异。首轮结果已被查看，正式版属于同区间复核。仍需冻结模型后做新的前向检验。</div>""")

    page('数据与运行','从历史训练到最新评分',
        f"全历史日线 {a['rows']:,} 条，覆盖 {a['securities']:,} 只证券，含退市样本。其中 2022 年至快照日有 {a['last_five_years']:,} 条。已核对 {a['db_tables']} 张主库实体表与补充库 4 张表。详细用途见 sources.csv。",
        f"""<h2>不同任务使用不同截止日期</h2>
        <div class="txt tight">{table(['数据及模型','实际使用范围'],[
        ['时序与多源网络',f"全量 {a['rows']:,} 条日线都进入表征学习。去噪任务可用至 {a['snapshot']}，5 日、20 日标签分别截至 {a['supervised_final_signals']['5']}、{a['supervised_final_signals']['20']}。"],
        ['60 日个股监督',f"{a['mature_STOCK_targets']:,} 条标签完整且可模拟入场的样本，最后信号日 {a['supervised_final_signals']['60']}。行情起于 1990-12-19，保留早期资料，近年权重较高。"],
        ['市场及行业监督',f"{get(MODELS/'final/market.json')['n_train']:,} 个市场日、{get(MODELS/'final/sector.json')['n_train']:,} 个行业日。申万行业有效至 {info['sector_source_through']}，末次分类最多沿用 125 个交易日。"],
        ['融合与验证',f"2019 至 2021 年产生初始样本外分数，随后分 2022 至 2023、2024 至 2025、2026 三段检验。每段开始前重建模型，训练标签严格早于该段。最终融合层使用 {p['rows']:,} 条已到期样本外记录。"],
        ['时间约束',f"财报从公告后的可用日对齐。{a['mature_features']} 项个股特征有成熟的 60 日样本，另 6 项为近期参考前收、换手、估值、概念数、行业分类数和质押率，只能用于较短任务、去噪或当前推理。"]])}</div>
        <h2>在工作区运行</h2>
        <pre>cd ashare-synapse
python ai\\system.py query 600519
python ai\\system.py predict
python ai\\system.py refresh
python ai\\system.py check</pre>
        <p class="small">依次为切换目录、查单股、重载权重并重新评分、行情更新后重建特征并评分、在原训练快照复核。完整重训用 train，会覆盖模型和报告数据。推理可用 --cpu。模型评分未接入行情自动任务。</p>
        <h2>查看结果</h2>
        <p>打开 ai/reports/latest.csv。{info['active']:,} 只在市证券中，{info['quoted']:,} 只有当日报价，{info['eligible']:,} 只入池。未报价的证券保留空值。有报价的证券中有 {info['industry_unmapped']} 只无法匹配行业。综合分越高，排名越靠前。四项贡献之和为综合分。概率为模型估计，不能保证个股表现。</p>
        <p class="small">工程入口 ai/README.md　·　部署权重 ai/models/final　·　模型包 ai/ashare60.zip<br>
        数据依据为本机 data/ashare.duckdb 与 raw/quant.duckdb。运行环境为 Python 3.14、RTX 5070 Ti。报告与历史预测仅供本地研究。行情更新、数据修订和 GPU 并行计算可能带来差异。</p>""")
    html='<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>A 股多模型预测系统 · 模型报告</title><style>'+CSS+'</style></head><body>'+''.join(pages)+'</body></html>'
    (REP/'model_report.html').write_text(html,encoding='utf8')
    log('generated report',len(pages))
if __name__=='__main__':report()
