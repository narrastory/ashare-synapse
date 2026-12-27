"""Collect only public prices and macro observations. No authentication or local uploads."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import json,subprocess,time,sys,os,shutil
from urllib.parse import quote
here=Path(__file__).resolve().parent
raw=here/'raw'
raw.mkdir(exist_ok=True)
assets={
'additional':'PLUG',
'rates':'^IRX ^FVX ^TNX ^TYX ^FVX ^HSCE ^CNXNIFTY ^MERV ^STOXX ^VIX9D ^VIX6M ^XAX ^BFX ^OMX ^OSEAX ^ATX ^SSMI ^STOXX600 ^N100 ^BSESN ^CASE30 ^JKSE ^MXX ^IPSA ^GSPTSE ^HSCEI ^STOXX50E ^FCHI ^FTSE ^KS200 ^N225 ^TASI.SR ^KLSE ^DJUSRE ^TRAN ^SOXX ^SML ^MID ^DJU ^NSEBANK ^N100 ^NDXT CNYHKD=X USDCNH=X NZDUSD=X USDMXN=X USDZAR=X BTC-USD ETH-USD LTC-USD XRP-USD JPYUSD=X EURJPY=X RUB=X BRL=X TRY=X CHFJPY=X BDRY BNO PPLT PALL EMB FXE FXY SOXL CIBR DFEN XHB PICK XSW FDN REMX KRE EWW EZA EIDO EIS ECH EWI EWP EWD TUR THD VNM EPOL EWS EWM EWL ENZL EPU GREK KSA UAE QAT ILF EMXC CWEB YANG AAXJ ASHR CNYA CHIX EWQ USMV VEU EWG SGOV MBB VGK VPL VEA HYEM CQQQ PEJ ICLN PAVE IYT XLU DBB WEAT CORN SOYB CANE BAL DBA CPER TBT PDBC',
'indices':'^GSPC ^DJI ^IXIC ^NDX ^RUT ^SOX ^VIX ^VVIX ^VXN ^MOVE ^HSI ^HSTECH.HK ^N225 ^TOPX ^KS11 ^TWII ^STI ^BSESN ^NSEI ^AXJO ^NZ50 ^JKSE ^KLSE ^SET.BK ^FTSE ^GDAXI ^FCHI ^STOXX50E ^SSMI ^IBEX ^AEX ^GSPTSE ^BVSP ^MXX ^TA125.TA ^VIX3M ^BKX ^DJT ^NYA ^W5000',
'fx':'DX-Y.NYB CNH=X CNY=X JPY=X EURUSD=X GBPUSD=X AUDUSD=X KRW=X HKD=X TWD=X USDSGD=X INR=X CHF=X CAD=X',
'commodity':'GC=F SI=F HG=F CL=F BZ=F NG=F PL=F PA=F ZC=F ZS=F ZW=F CT=F KC=F SB=F RB=F HO=F',
'fund':'SPY QQQ DIA IWM VTI RSP EFA EEM ACWI VT VWO EWJ EWT EWY EWH EWA INDA EWZ EWU EWG EWC FXI MCHI KWEB CQQQ ASHR GXC YINN PGJ KBA CHIQ SPYV SPYG VTV VUG MTUM QUAL USMV ARKK SMH SOXX XSD IGV XLK XLY XLP XLE XLF XLB XLU XLV XLI XLRE XLC KRE XBI IBB ITA XME XRT XOP IYT GDX COPX LIT TAN ICLN BOTZ URA GLD SLV DBC USO UNG HYG JNK LQD TIP IEF TLT SHY BIL EMB UUP VXX',
'company':'NVDA AMD AAPL MSFT GOOG GOOGL AMZN META TSLA AVGO MU QCOM INTC AMAT LRCX KLAC TXN ADI ON NXPI MCHP MRVL ARM SMCI DELL IBM HPQ HPE CSCO ORCL CRM ADBE PLTR SNOW NET AMD ANET NOW PANW CRWD FTNT TSM ASML UMC SONY TM HMC NIO LI XPEV BYDDF BABA JD PDD BIDU NTES TME BILI BEKE YUMC TCOM FUTU TIGR ZTO IQ WB EDU TAL HTHT MNSO VNET GDS DQ JKS NKE LULU SBUX COST WMT TGT HD DIS NFLX KO PEP MCD PG PM V MA JPM GS BAC C MS WFC BLK SCHW AXP BRK-B BRK-A UNH JNJ PFE ABBV LLY MRK MRNA NVO TMO ISRG XOM CVX COP SLB BP SHEL OXY FCX BHP RIO VALE NEM AA NUE CAT DE MMM GE HON BA RTX LMT UPS F GM UBER FDX LIN APD DOW DD ALB SQM ENPH FSLR CEG NEE VZ T TMUS DUK AMT CSX UNP BKNG COIN PYPL ABNB MSTR NEM ETN VRT D GEV WDC STX SNDK GLW CIEN CARR APH TEL TER KEYS CDNS SNPS MP MCHP SHOP SAP DESP YMM ZM SE WDAY JD VST DHI PH PWR',
'hk':'0700.HK 9988.HK 3690.HK 1810.HK 1211.HK 0981.HK 2318.HK 0941.HK 0939.HK 1299.HK 0388.HK 0883.HK 9618.HK 9999.HK 0005.HK 2015.HK 0762.HK 1024.HK 9888.HK 0001.HK 0823.HK 3968.HK 1398.HK 3988.HK 0175.HK 0857.HK 1833.HK 2382.HK 0285.HK 1088.HK 2899.HK 0992.HK 0968.HK 0772.HK 1347.HK 2269.HK 2359.HK',
'overseas':'2330.TW 2317.TW 2454.TW 005930.KS 000660.KS 035420.KS 051910.KS 006400.KS 6758.T 8035.T 9984.T 7203.T 6861.T 6857.T 4063.T 8306.T ASML.AS SAP.DE SIE.DE BMW.DE VOW3.DE MC.PA AIR.PA NESN.SW RIO.L BHP.AX',
'fred':'NASDAQCOM NASDAQ100 NASDAQSOX SP500 DJIA DJTA DJUA VIXCLS VXNCLS VXDCLS OVXCLS GVZCLS RVXCLS VXVCLS VXEWZCLS VXFXICLS VXEEMCLS NIKKEI225 DGS1MO DGS3MO DGS6MO DGS1 DGS2 DGS3 DGS5 DGS7 DGS10 DGS20 DGS30 DFII5 DFII10 DFII30 T5YIE T10YIE T5YIFR T10Y2Y T10Y3M SOFR DFF EFFR DTB3 TEDRATE BAMLC0A0CM BAMLC0A4CBBB BAMLH0A0HYM2 BAMLH0A0HYM2EY DCOILWTICO DCOILBRENTEU DHHNGSP DEXCHUS DEXJPUS DEXKOUS DEXUSEU DEXUSUK DEXUSAL DEXHKUS DEXTAUS DEXINUS DEXCAUS DEXSZUS DTWEXBGS DTWEXAFEGS DTWEXEMEGS DTWEXM STLFSI4 NFCI ANFCI WEI WALCL WRESBAL RRPONTSYD DCPF3M OBFR CPIAUCSL CPILFESL PAYEMS UNRATE INDPRO PCEPI FEDFUNDS M2SL GDP GDPC1 UMCSENT VIX9DCLS DEXSIUS GOLDAMGBD228NLBM',
'cboe':'VIX VVIX VIX9D VIX3M VIX6M VIX1Y VXN VXD RVX VXEEM VXFXI OVX GVZ SKEW VIXEQ VXAPL VXGOG VXAZN VXIBM VXGS VIX1D'}
def jobs():
    seen=set()
    for group,names in assets.items():
        for ticker in names.split():
            src=group if group in ('fred','cboe') else 'yahoo'
            if (src,ticker) in seen:continue
            seen.add((src,ticker))
            yield src,group,ticker
def get(job):
    src,group,t=job
    name=src+'_'+t+('.json' if src=='yahoo' else '.csv')
    out=raw/name
    if out.exists() and '--refresh' not in sys.argv:return
    if src=='yahoo':
        url='https://query1.finance.yahoo.com/v8/finance/chart/'+quote(t,safe='.')+'?range=max&interval=1d&events=div%2Csplits'
        if '--daily' in sys.argv:url=url.replace('range=max','period1=631152000&period2='+str(int(time.time())))
    elif src=='fred':url='https://fred.stlouisfed.org/graph/fredgraph.csv?id='+t
    else:url='https://cdn-api.cboe.com/api/global/us_indices/daily_prices/'+t+'_History.csv'
    p=out.with_suffix('.part.'+str(os.getpid()))
    try:
        q=subprocess.run([shutil.which('curl.exe') or 'curl','-L','-sSf','--connect-timeout','10','--max-time','50','--compressed','-A','Mozilla/5.0 (Windows NT 10.0; Win64; x64) stock-research/2.0','-o',str(p),url],capture_output=True)
        if q.returncode:raise ValueError(q.stderr.decode(errors='replace')[:120])
        b=p.read_bytes()
        if src=='yahoo':
            a=json.loads(b)['chart']['result'][0]
            n=len(a['timestamp'])
            if a['meta']['dataGranularity']!='1d':raise ValueError('interval '+str(a['meta']['dataGranularity']))
        else:
            if b'DATE' not in b[:90].upper() or b',' not in b[:100]:raise ValueError(str(b[:70]))
            n=b.count(b'\n')
        if n<(2 if group=='archive' else 40):raise ValueError(n)
        p.replace(out)
        print('ok',src,t,n,flush=True)
    except Exception as e:
        print('miss',src,t,str(e)[:115],flush=True)
    time.sleep(.55 if src=='yahoo' else .35)
if __name__=='__main__':
    groups=sys.argv[1:]
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(get,[j for j in jobs() if j[1] in groups or j[0] in groups or j[2] in groups]))
