"""Weekly archive sampler. Run from any folder: python nrs_news_archive.py.

Retrieves two nondirectional topic samples; no market prices enter sentiment.
Only completed exchange weeks are queried. Existing successful samples are kept
unless --rebuild is explicitly requested. This is retrospective search data,
not a point-in-time news feed.
"""
import argparse
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from difflib import SequenceMatcher
from email.utils import parsedate_to_datetime
import hashlib
import json
import re
import time
import xml.etree.ElementTree as ET

import exchange_calendars as xc
import pandas as pd
import requests

ROOT=Path(__file__).resolve().parent
OUT=ROOT/"data"/"index_research"
SUPPLEMENT={
    "TWII":"(台積電 OR 半導體 OR 聯發科 OR 鴻海) (營收 OR 財測 OR 訂單 OR 需求 OR 獲利)",
    "IXIC":"(Microsoft OR Meta OR Amazon OR Nasdaq) (earnings OR revenue OR demand OR forecast)",
    "SOX":"(NVIDIA OR semiconductor OR Intel) (earnings OR revenue OR demand OR guidance)",
}

QUERIES={
'TWII': ('XTAI','(台積電 OR 半導體 OR 聯發科 OR 鴻海 OR 台灣科技)','zh-TW','TW','TW:zh-Hant'),
'IXIC': ('XNYS','(Nasdaq OR Microsoft OR Apple OR Alphabet OR Amazon OR Meta OR NVIDIA) (earnings OR revenue OR demand OR guidance OR economy)','en-US','US','US:en'),
'SOX': ('XNYS','(semiconductor OR NVIDIA OR TSMC OR AMD OR Intel OR Broadcom OR Micron) (earnings OR revenue OR demand OR supply OR guidance OR chip)','en-US','US','US:en')
}
POS_ZH=r'優於預期|超出預期|超越預期|超乎預期|上調.{0,8}(財測|展望|營收)|調升.{0,8}(財測|展望|營收)|營收.{0,8}(創新高|創高|成長|增加|年增|攀升)|獲利.{0,8}(創新高|創高|成長|增加|年增)|需求.{0,6}(強勁|旺盛|回升|大增|復甦)|訂單.{0,6}(大增|成長|滿載|爆滿)|供不應求|擴大投資|提高資本支出|調高財測|上修財測|業績.{0,8}(亮眼|超預期)'
NEG_ZH=r'不如預期|低於預期|遜於預期|下調.{0,8}(財測|展望|營收)|調降.{0,8}(財測|展望|營收)|營收.{0,8}(衰退|下滑|年減|下降|減少)|獲利.{0,8}(衰退|下滑|年減|下降|減少)|需求.{0,6}(疲弱|疲軟|低迷|下滑|萎縮|放緩)|訂單.{0,6}(縮減|下滑|減少)|庫存.{0,6}(過剩|堆積|積壓)|裁員|出口管制|禁令|下修財測|虧損擴大|取消訂單|資本支出.{0,6}(下修|削減)'
POS_EN=r'\b(beat(s|ing)? (analyst[s\x27 ]* |wall street |market |earnings |revenue )?(expectations|estimates|forecasts)|better.than.expected|raises? (its |full.year |annual |revenue |profit )*(guidance|outlook|forecast)|surging demand|strong demand|robust demand|demand (surges?|rebounds?|recovers?)|record (revenue|profits?|sales|earnings)|(?:revenue|sales|profits?|earnings) (?:grow[s]?|growth|rise[s]?|increas(?:e|es)|jump[s]?|surge[s]?)|wins? (a |major )?(contract|order)|returns? to profit)\b'
NEG_EN=r'\b(miss(es|ed)? (analyst[s\x27 ]* |wall street |market |earnings |revenue )?(expectations|estimates|forecasts)|worse.than.expected|cuts? (its |full.year |annual |revenue |profit )*(guidance|outlook|forecast)|weak demand|slowing demand|soft demand|demand (slows?|falls?|weakens?|slumps?)|(?:revenue|sales|profits?|earnings) (?:fall[s]?|drop[s]?|declin(?:e|es)|slump[s]?|shrink[s]?)|layoffs?|job cuts|export (controls|restrictions|ban)|inventory glut|order cancellations?|widening losses|profit warning)\b'
RULES={'TWII':(re.compile(POS_ZH),re.compile(NEG_ZH)),'IXIC':(re.compile(POS_EN,re.I),re.compile(NEG_EN,re.I)),'SOX':(re.compile(POS_EN,re.I),re.compile(NEG_EN,re.I))}
def norm(title):return re.sub(r'[^\w\u4e00-\u9fff]','',title.lower())

MORE={
'TWII':(
r'財測.{0,10}(上修|調高|調升|優於)|展望.{0,10}(樂觀|上修|調高|優於)|(?:營收|業績|銷售|出貨|獲利|盈餘|毛利率|EPS).{0,10}(年增|季增|倍增|新高|高於預期|大增|翻倍|攀高|轉盈|超標)|(?:營收|業績|獲利|需求|訂單|出貨|銷售).{0,8}(增\s*\d|升\s*\d|增長|雙位數成長|大爆發|回溫)|(?:需求|訂單).{0,12}(成長|增加|爆發|升溫|熱絡|回暖)|(?:取得|拿下|獲得|斬獲|搶下|接獲).{0,12}(訂單|長約|大單)|大單到手|產能滿載|營運回升|轉虧為盈|業績報喜|獲利報喜|超預期|大幅擴產',
r'財測.{0,10}(下修|調低|調降|低於)|展望.{0,10}(下修|調降|悲觀|低於)|(?:營收|業績|銷售|出貨|獲利|盈餘|毛利率|EPS).{0,10}(年減|季減|新低|低於預期|大減|衰減|腰斬|轉虧)|(?:營收|業績|獲利|需求|訂單|出貨|銷售).{0,8}(減\s*\d|降\s*\d|急凍|降溫|大幅下滑|疲弱)|(?:需求|訂單).{0,12}(走弱|減弱|減少|急凍|降溫|不振)|砍單|訂單取消|獲利警訊|營運承壓|停止出貨|暫停出貨|出口限制|限制出口|限制銷售|關稅衝擊|供應鏈中斷|減產|停產|虧損.{0,6}(增加|逾|超過)|盈轉虧'),
'EN':(
r'\b(?:earnings|revenue|sales|profit|results|guidance) (?:top[s]?|exceed[s]?|beat[s]?|surpass(?:es|ed)?|above)\b|\b(?:top[s]?|exceed[s]?|surpass(?:es|ed)?) (?:wall street |analysts\x27? |market )?(?:estimates|expectations|forecasts)\b|\b(?:revenue|profit|sales|earnings|earnings per share) (?:is |are |was |were )?(?:up|rose|grew|grows|climb(?:s|ed)?|soar(?:s|ed)?|surge(?:s|d)?|double(?:s|d)?|hit[s]? (?:a |an )?(?:record|new high))\b|\b(?:record.high|all.time high) (?:revenue|profits?|sales|earnings)\b|\b(?:raises|upgrades|boosts|raises its|lifts) (?:revenue |sales |profit |earnings |annual )?(?:outlook|forecast|guidance)\b|\b(?:strong|healthy|growing|rising|booming|voracious|accelerating) (?:ai |chip |semiconductor |cloud )?demand\b|\b(?:ai |chip |semiconductor )?demand (?:growth|accelerates|booms|increases|grows)\b|\b(?:secures?|lands?|wins?) (?:a |new |major |multiyear )*(?:order|contract|customer)\b|\b(?:turns?|swings?) (?:to|into) (?:a )?profit\b|\b(?:positive|upbeat|buoyant|optimistic) (?:guidance|outlook)\b',
r'\b(?:earnings|revenue|sales|profit|results|guidance) (?:miss(?:es|ed)?|below|falls? short of|lags?)\b|\b(?:revenue|profit|sales|earnings) (?:is |are |was |were )?(?:down|fell|declined|slid|slipped|slumped|drops?|tumbled|plunges?|shrinks?|shrank)\b|\b(?:cuts?|lowers?|slashes?|reduces?) (?:its |annual |full.year |revenue |sales |profit |earnings )*(?:outlook|forecast|guidance)\b|\b(?:sluggish|falling|weakening|shrinking|declining|slowing|weaker|subdued) (?:ai |chip |semiconductor |cloud )?demand\b|\b(?:demand) (?:declines|slumps|weakens|decreases|drops|contracts)\b|\b(?:cancels?|loses?) (?:major |key |a )*(?:orders?|contracts?|customers?)\b|\b(?:export curbs|export rules|chip ban|trade restrictions|restricts? exports?|limits? sales of|supply disruption|production cuts|cut[s]? production|lay[s]? off|laying off|job losses|antitrust lawsuit|profit declines|net loss widens|missed estimates|negative guidance|weaker outlook)\b')
}
COMPILED={}
for sym,(p,n) in RULES.items():
 additional=MORE["TWII" if sym=="TWII" else "EN"]
 COMPILED[sym]=[re.compile(base.pattern+"|"+extra,base.flags) for base,extra in zip((p,n),additional)]

def classify(title,symbol):
 p,n=(pat.search(title) for pat in COMPILED[symbol])
 return (1,p.group()) if p and not n else (-1,n.group()) if n and not p else (0,'mixed' if p and n else '')


def collect(symbol,date,prev,close,query):
 _,_,hl,gl,ceid=QUERIES[symbol]
 # Window padding ensures a full prior-close/current-close range after conservative lag.
 start=(prev-pd.Timedelta(days=2)).strftime('%Y-%m-%d')
 end=(close+pd.Timedelta(days=1)).strftime('%Y-%m-%d')
 params={'q':f'{query} after:{start} before:{end}','hl':hl,'gl':gl,'ceid':ceid}
 out={'symbol':symbol,'date':date.strftime('%Y-%m-%d'),'query':params['q'],'ok':False,'returned':0,'items':[]}
 for attempt in range(2):
  try:
   r=requests.get('https://news.google.com/rss/search',params=params,timeout=12)
   r.raise_for_status()
   doc=ET.fromstring(r.content)
   if doc.tag!='rss':raise ValueError('not RSS')
   candidates=doc.findall('./channel/item')
   out['returned']=len(candidates)
   seen=set(); dedup=[]
   for it in candidates:
    p=it.findtext('pubDate')
    if not p:continue
    try:pub=pd.Timestamp(parsedate_to_datetime(p)).tz_convert('UTC')
    except (ValueError,TypeError):continue
    available=pub+pd.Timedelta(days=1)
    if not (prev<available<=close):continue
    title=it.findtext('title') or ''
    url=it.findtext('link') or ''
    source=it.findtext('source') or ''
    clean=re.sub(r'\s+-\s+[^-]+$','',title)
    nt=norm(clean)
    if not nt or nt in seen or any(SequenceMatcher(None,nt,v).ratio()>=.86 for v in dedup):continue
    seen.add(nt);dedup.append(nt)
    direction,rule=classify(clean,symbol)
    out['items'].append({'published':pub.isoformat(),'available':available.isoformat(),'source':source,'id':hashlib.sha256(nt.encode()).hexdigest()[:20],'direction':direction,'rule':rule,'title':title,'url':url})
   out['ok']=True
   break
  except Exception as e:
   out['error']=str(e)[:140]
   time.sleep(.5)
 return out



def windows(symbol,start,now):
    exchange=QUERIES[symbol][0]
    sess=xc.get_calendar(exchange).schedule.loc[start-pd.Timedelta(days=14):now.tz_localize(None).normalize()+pd.Timedelta(days=7)]
    if symbol=="TWII":
        cfg=json.loads((ROOT/"nrs_config.json").read_text())
        closures=cfg["targets"]["0050.TW"].get("closed_sessions",[])+["2022-02-04"]
        sess=sess.drop(pd.to_datetime(closures),errors="ignore")
    latest=sess.groupby(sess.index.to_period("W-THU")).tail(1)
    return [(symbol,d,prev,c) for (_,prev),(d,c) in zip(latest.close.items(),list(latest.close.items())[1:])
            if d>=start and c<=now]


def collect_week(task):
    symbol,date,prev,close=task
    p=collect(symbol,date,prev,close,QUERIES[symbol][1])
    s=collect(symbol,date,prev,close,SUPPLEMENT[symbol])
    unique=set();norms=[];evidence=[]
    for rec in p["items"]+s["items"]:
        title=re.sub(r"\s+-\s+[^-]+$","",rec["title"])
        key=norm(title)
        if key in unique or any(2*min(len(key),len(n))/(len(key)+len(n))>=.86
                               and SequenceMatcher(None,key,n).quick_ratio()>=.86
                               and SequenceMatcher(None,key,n).ratio()>=.86 for n in norms):
            continue
        unique.add(key);norms.append(key)
        direction,rule=classify(title,symbol)
        evidence.append({"symbol":symbol,"date":date.strftime("%Y-%m-%d"),"published":rec["published"],
                         "available":rec["available"],"source":rec["source"],"id":rec["id"],
                         "direction":direction,"rule":rule})
    signs=[r["direction"] for r in evidence]
    row={"symbol":symbol,"date":date.strftime("%Y-%m-%d"),"ok":p["ok"] and s["ok"] and bool(signs),
         "primary_ok":p["ok"],"supplement_ok":s["ok"],"returned":p["returned"]+s["returned"],
         "sample_count":len(signs),"pos":signs.count(1),"neg":signs.count(-1),"neutral":signs.count(0),
         "capped":p["returned"]>=100 or s["returned"]>=100,
         "primary_query":p["query"],"targeted_query":s["query"]}
    return row,evidence


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--start",default="2021-08-01")
    parser.add_argument("--rebuild",action="store_true")
    args=parser.parse_args()
    OUT.mkdir(parents=True,exist_ok=True)
    path=OUT/"weekly_news.csv"
    evidence_path=OUT/"news_evidence.csv.gz"
    rows=pd.read_csv(path) if path.exists() else pd.DataFrame()
    evidence=pd.read_csv(evidence_path) if evidence_path.exists() else pd.DataFrame()
    existing=set(zip(rows.loc[rows.ok.eq(True),"symbol"],rows.loc[rows.ok.eq(True),"date"])) if len(rows) else set()
    now=pd.Timestamp.now(tz="UTC")
    tasks=[t for sym in QUERIES for t in windows(sym,pd.Timestamp(args.start),now)
           if args.rebuild or (sym,t[1].strftime("%Y-%m-%d")) not in existing]
    print(f"待抓取 {len(tasks)} 個市場週")
    for batch_start in range(0,len(tasks),24):
        with ThreadPoolExecutor(max_workers=6) as pool:
            for row,items in pool.map(collect_week,tasks[batch_start:batch_start+24]):
                if len(rows):
                    old=rows.symbol.eq(row["symbol"]) & rows.date.eq(row["date"])
                    if not row["ok"] and (old & rows.ok.eq(True)).any():continue
                    rows=rows.loc[~old]
                rows=pd.concat([rows,pd.DataFrame([row])],ignore_index=True)
                if len(evidence):
                    evidence=evidence.loc[~(evidence.symbol.eq(row["symbol"]) & evidence.date.eq(row["date"]))]
                evidence=pd.concat([evidence,pd.DataFrame(items)],ignore_index=True)
        # Write after each batch so interruptions are recoverable.
        rows.sort_values(["symbol","date"]).to_csv(path,index=False)
        if len(evidence):evidence.to_csv(evidence_path,index=False,compression={"method":"gzip","mtime":0})
        print(f"完成 {min(batch_start+24,len(tasks))}/{len(tasks)}")
if __name__=="__main__":
    main()
