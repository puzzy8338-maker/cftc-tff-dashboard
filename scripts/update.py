import io,json,time,zipfile,os,shutil
from pathlib import Path
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
import pandas as pd
import requests
import yfinance as yf
from plotly.offline import get_plotlyjs
ROOT=Path(__file__).resolve().parents[1]; SITE=ROOT/'site'; OUT=SITE/'data'; OUT.mkdir(exist_ok=True)
END=datetime.now(ZoneInfo('Asia/Taipei')).date(); START=(pd.Timestamp(END)-pd.DateOffset(years=3)).date()
GROUPS={'Dealer':'dealer','Asset Manager':'asset_mgr','Leveraged Funds':'lev_money','Other Reportables':'other_rept'}
FAV={
'13874+':['S&P 500 綜合期貨','^GSPC','SPY'],'20974+':['Nasdaq 100 綜合期貨','^NDX','QQQ'],'124603':['道瓊 DJIA 綜合期貨','^DJI','DIA'],'13874I':['S&P Technology（XAK）','^IXT','XLK'],'239742':['Russell 2000 E-mini','^RUT','IWM'],'13874C':['S&P Financial Sector',None,'XLF'],'13874E':['S&P Health Care Sector',None,'XLV'],'138749':['S&P Energy Sector',None,'XLE'],'13874P':['S&P Communication Sector',None,'XLC'],'1170E1':['VIX Futures','^VIX',None],'099741':['Euro FX','EURUSD=X',None],'097741':['Japanese Yen 日圓期貨','USDJPY=X',None],'232741':['Australian Dollar','AUDUSD=X',None],'098662':['U.S. Dollar Index','DX-Y.NYB',None],'133741':['Bitcoin Futures','BTC-USD',None],'146021':['Ether Futures','ETH-USD',None],'13874U':['Micro E-mini S&P 500','^GSPC',None],'209747':['Micro E-mini Nasdaq 100','^NDX',None],'124608':['Micro E-mini Dow Jones','^DJI',None],'239747':['Micro E-mini Russell 2000','^RUT',None]}
SESSION=requests.Session(); SESSION.headers['User-Agent']='CFTC-TFF-Dashboard/16'
ERRORS=[]
def get(params):
    for attempt in range(3):
        for host in ['publicreporting.cftc.gov','publicreportinghub.cftc.gov']:
            try:
                r=SESSION.get(f'https://{host}/resource/gpe5-46if.json',params=params,timeout=90); r.raise_for_status(); x=r.json()
                if not isinstance(x,list): raise ValueError('non-list response')
                return x
            except Exception as e: last=e
        time.sleep(2**attempt)
    raise RuntimeError(str(last))
def category(n):
    n=n.upper()
    for label,words in [('波動率','VIX,VOLATILITY'),('數位資產','BITCOIN,ETHER,CRYPTO,DOGE,SOLANA,XRP'),('股指／產業','S&P,NASDAQ,RUSSELL,DOW JONES,MSCI,STOCK INDEX,E-MINI,E MINI,SECTOR,FTSE'),('美債／利率','TREASURY,T-NOTE,T-BOND,SOFR,FED FUND,ERIS,BOND,INTEREST,SWAP'),('外匯／美元','EURO FX,YEN,DOLLAR,POUND,FRANC,PESO,CURRENCY,FX,KRONA')]:
        if any(w in n for w in words.split(',')): return label
    return '其他金融期貨'
def position(r,p,s):
    for k in [f'{p}_positions_{s}_all',f'{p}_positions_{s}']:
        if r.get(k) not in (None,''): return float(r[k])
    raise ValueError(f'missing {p} {s}')
def fetch():
    rows=[]; offset=0
    while True:
        page=get({'$where':f"report_date_as_yyyy_mm_dd >= '{START}T00:00:00' AND report_date_as_yyyy_mm_dd <= '{END}T23:59:59'",'$order':'report_date_as_yyyy_mm_dd ASC,cftc_contract_market_code ASC,:id ASC','$limit':5000,'$offset':offset})
        rows.extend(page); print('CFTC',len(rows),flush=True)
        if len(page)<5000: break
        offset+=len(page)
    if not rows: raise RuntimeError('CFTC empty')
    catalog={}; data=[]
    for r in rows:
        c=str(r.get('cftc_contract_market_code','')); d=r['report_date_as_yyyy_mm_dd'][:10]; n=r.get('contract_market_name') or r.get('market_and_exchange_names') or c
        if not c: continue
        if d>=str(END-timedelta(days=90)): catalog[c]={'Code':c,'DisplayName':FAV.get(c,[n])[0],'OfficialName':n,'Category':category(n),'LastReportDate':d}
        try: oi=float(r['open_interest_all'])
        except Exception as e: ERRORS.append({'Code':c,'Date':d,'Error':str(e)}); continue
        for g,p in GROUPS.items():
            try:
                l=position(r,p,'long'); s=position(r,p,'short'); data.append([d,c,n,g,l,s,l-s,oi,100*(l-s)/oi if oi else None])
            except Exception as e: ERRORS.append({'Code':c,'Date':d,'Error':str(e)})
    df=pd.DataFrame(data,columns=['Date','Code','OfficialName','Group','Long','Short','Net','OpenInterest','NetPctOI'])
    if not catalog or df.empty: raise RuntimeError('No current catalog or valid positions')
    df=df[df.Code.isin(catalog)].drop_duplicates(['Date','Code','Group']).sort_values(['Code','Group','Date']); df['WeeklyNetChange']=df.groupby(['Code','Group']).Net.diff(); gaps=pd.to_datetime(df.Date).groupby([df.Code,df.Group]).diff().dt.days; df.loc[gaps.ne(7),'WeeklyNetChange']=None
    return df,pd.DataFrame(catalog.values())
def yahoo(t):
    h=yf.download(t,start=str(START),end=str(END+timedelta(days=1)),auto_adjust=False,progress=False,threads=False,timeout=30)
    if isinstance(h.columns,pd.MultiIndex): h.columns=h.columns.get_level_values(0)
    x=h['Close'].dropna(); x=x[x>0]; x=pd.DataFrame({'Date':pd.to_datetime(x.index).strftime('%Y-%m-%d'),'Close':x.values,'Ticker':t,'Source':f'Yahoo Finance ({t})'})
    if len(x)<5: raise ValueError('insufficient prices')
    return x
def prices():
    blocks={}; errors=[]
    for t in sorted({t for v in FAV.values() for t in v[1:] if t}):
        try: blocks[t]=yahoo(t)
        except Exception as e: errors.append({'Ticker':t,'Error':str(e)})
    yen=[]
    for t in ['USDJPY=X','JPY=X','JPYUSD=X']:
        try:
            x=blocks[t].copy() if t in blocks else yahoo(t)
            x=x[x.Close.between(1/350,1/50) if t=='JPYUSD=X' else x.Close.between(50,350)].copy(); x.Close=x.Close*100 if t=='JPYUSD=X' else 100/x.Close; x['Ticker']='JPY100USD'; x['Source']=f'Yahoo {t} (USD/100 JPY)'; yen.append(x)
            if len(x)>=529 and (END-pd.Timestamp(x.Date.max()).date()).days<=14: break
        except Exception as e: errors.append({'Ticker':t,'Error':str(e)})
    if not any(len(x)>=529 and (END-pd.Timestamp(x.Date.max()).date()).days<=14 for x in yen if len(x)):
        try:
            r=SESSION.get('https://fred.stlouisfed.org/graph/fredgraph.csv',params={'id':'DEXJPUS','cosd':str(START),'coed':str(END)},timeout=40); r.raise_for_status(); x=pd.read_csv(io.StringIO(r.text)); rate=pd.to_numeric(x.DEXJPUS,errors='coerce'); x=pd.DataFrame({'Date':x.iloc[:,0],'Close':100/rate,'Ticker':'JPY100USD','Source':'FRED DEXJPUS (100 / USDJPY)'}); yen.append(x[rate.between(50,350)])
        except Exception as e: errors.append({'Ticker':'FRED DEXJPUS','Error':str(e)})
    yen=[x for x in yen if len(x)]
    if yen: blocks['JPY100USD']=max(yen,key=lambda x:((END-pd.Timestamp(x.Date.max()).date()).days<=14,len(x)))
    return blocks,pd.DataFrame(errors,columns=['Ticker','Error'])
def records(df): return json.loads(df.to_json(orient='records',force_ascii=False))
def main():
    cot,cat=fetch(); blocks,pe=prices(); allprices=pd.concat(list(blocks.values()),ignore_index=True) if blocks else pd.DataFrame(columns=['Date','Close','Ticker','Source']); logs=[]; markets={}
    for c,t in cot.groupby('Code'):
        v=FAV.get(c,[c,None,None]); idx='JPY100USD' if c=='097741' else v[1]; etf=v[2]; a=blocks.get(idx,pd.DataFrame()); b=blocks.get(etf,pd.DataFrame()); good=len(a)>=max(20,int(len(b)*.7)) and (END-pd.Timestamp(a.Date.max()).date()).days<=14; ref=a if good or b.empty else b
        source=ref.Source.iloc[0] if len(ref) else '無可用價格'; ticker=ref.Ticker.iloc[0] if len(ref) else '無'; logs.append({'Code':c,'PriceTicker':ticker,'PriceSource':source,'PriceRows':len(ref),'LatestPriceDate':ref.Date.max() if len(ref) else None,'LatestCFTCDate':t.Date.max()}); markets[c]={'positions':records(t),'price':records(ref),'etf':records(b),'source':source,'ticker':ticker,'etfTicker':etf}
    latest=cot[cot.Date.eq(cot.groupby('Code').Date.transform('max'))]; tables={'CFTC_History':cot,'Latest':latest,'MarketCatalog':cat,'Prices':allprices,'PriceSources':pd.DataFrame(logs),'CFTC_Errors':pd.DataFrame(ERRORS,columns=['Code','Date','Error']),'Yahoo_Errors':pe}
    for name,df in tables.items(): df.to_csv(OUT/f'{name}.csv',index=False,encoding='utf-8-sig')
    with pd.ExcelWriter(OUT/'CFTC_TFF.xlsx',engine='openpyxl') as w:
        for name,df in tables.items(): df.to_excel(w,sheet_name=name,index=False)
    (OUT/'markets').mkdir(exist_ok=True)
    for c,m in markets.items(): (OUT/'markets'/f'{c}.json').write_text(json.dumps(m,ensure_ascii=False),encoding='utf-8')
    meta={'updated':datetime.now(ZoneInfo('Asia/Taipei')).isoformat(),'start':str(START),'end':str(END),'latest':cot.Date.max(),'catalog':records(cat),'priceErrors':records(pe),'parseErrors':len(ERRORS)}
    (OUT/'index.json').write_text(json.dumps(meta,ensure_ascii=False),encoding='utf-8'); (SITE/'plotly.min.js').write_text(get_plotlyjs(),encoding='utf-8')
    with zipfile.ZipFile(OUT/'CFTC_TFF.zip','w',zipfile.ZIP_DEFLATED) as z:
        for p in OUT.iterdir():
            if p.suffix in ['.csv','.xlsx','.json']: z.write(p,p.name)
    print('complete',len(cat),len(cot))
if __name__=='__main__': main()
