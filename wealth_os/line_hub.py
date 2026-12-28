"""Phase 2.10. Offline notification and conversation pilot, never contacts LINE.
Only fictional IDs, fixed templates and simulated delivery. No business-ledger writes.
"""
from copy import deepcopy
from datetime import date, datetime, time, timedelta
from decimal import Decimal as D
import hashlib, hmac, base64, json, re
from .ledger import ZERO,num,day,commit,uid
from . import committee as c, decision, insurance, rotation
VERSION="line-hub-v1"
OWNER="SIM-OWNER";PARTNER="SIM-PARTNER";GROUP="SIM-FAMILY";BOT="SIM-BOT"
CHANNELS=(OWNER,GROUP)
COMMANDS=("/總覽","/維持率","/額度","/模擬","/理賠","/記憶","/問委員會","/幫助")
INTENTS={"pledge":"券商質押截圖","expense":"帳單／收據","claim":"醫療單據","memory":"人生體驗"}
# Event code -> (Chinese label, source, prescribed schedule, default priority)
CATALOG={
    "PLEDGE":("契約維持率異動","槓桿雷達","score",1),
    "RUNWAY":("護城河異動","家庭總覽","score",1),
    "CRO_VETO":("委員會 CRO 否決","AI 投資委員會","urgent",0),
    "POLICY":("保障到期","保險 OS","score",1),
    "MARKET":("極端市場位階（手動示範）","ETF研究","score",1),
    "RISK":("已知防禦風險","槓桿雷達","urgent",0),
    "DCA":("每月存股規劃核對","ETF輪動","daily",1),
    "ROTATE":("雙週策略草稿檢查","ETF輪動","daily",1),
    "BILL":("年度帳單／繳款提醒","家庭現金流","daily",1),
    "RENT":("租金與租務核對","不動產","daily",1),
    "REVIEW":("資料缺漏待覆核","家庭總覽","daily",1),
    "WEEKLY":("家庭白話週報","家庭總覽／委員會","weekly",2),
    "MONTHLY":("家庭現金流月結","家庭現金流","monthly",2),
    "DWZ":("季度體驗排程","Die With Zero","quarterly",3),
    "RETIRE":("年度退休假設校正","退休自由","yearly",3),
    "STRATEGY":("季度策略研究覆盤","回測實驗室","quarterly",3),
    "TAX":("年底稅務檢核","個人稅務","tax",3),
    "NOISE":("一般市場波動（手動示範）","ETF研究","score",1),
}
STATUSES=("待排程","模擬送達","已降噪","已關閉","未綁定","本週額度暫緩","免打擾暫緩","已過期")
MAX_EVENTS=500;MAX_MESSAGES=300;MAX_INTERACTIONS=300;MAX_DRAFTS=100
def today(now):return c.local_day(now)
def stamp(t):return c.stamp(t)
def local(t):return c.utc(t).astimezone(c.TZ)
def _exact(x,keys):
    if not isinstance(x,dict) or set(x)!=set(keys):raise ValueError("LINE 封測資料結構不符")
def _bool(v):
    if type(v) is not bool:raise ValueError("設定須為布林值")
def _int(v,lo,hi):
    if type(v) is not int or not lo<=v<=hi:raise ValueError("設定超出範圍")
def _sha(v):
    if not isinstance(v,str) or not re.fullmatch("[0-9a-f]{64}",v):raise ValueError("模擬識別碼錯誤")
def _hash(x):return c.digest(x)
def config():
    return dict(enabled={k:True for k in CATALOG},cooldown=48,cap=3,quiet_start=23,quiet_end=7,masked=True,
                owner=True,group=True,partner=True,strategic_owner=False)
def empty():return dict(version=VERSION,config=config(),events=[],messages=[],interactions=[],drafts=[],clock=None)
def state(m):return deepcopy(m.get("line_plan",empty()))
def validate_config(p):
    _exact(p,config().keys());_exact(p["enabled"],CATALOG)
    for v in p["enabled"].values():_bool(v)
    for k in ("masked","owner","group","partner","strategic_owner"):_bool(p[k])
    _int(p["cooldown"],24,72);_int(p["cap"],0,3);_int(p["quiet_start"],0,23);_int(p["quiet_end"],0,23)
    return deepcopy(p)
def save_config(m,p,confirmed=False):
    if confirmed is not True:raise ValueError("需確認虛構規則變更")
    s=state(m);s["config"]=validate_config(p)
    return _save(m,s,"LINE 模擬規則變更")
def score(severity,urgency,impact):
    for v in (severity,urgency,impact):_int(v,0,100)
    return (45*severity+35*urgency+20*impact)/100
def classify(code,s,u,i):
    k=CATALOG[code][2];v=score(s,u,i)
    if k=="urgent":return 0
    if k=="score":return 0 if v>=85 else 1 if v>=60 else -1
    return CATALOG[code][3]
def _time_at(d,h,m=0):return datetime.combine(d,time(h,m),tzinfo=c.TZ)
def scheduled_at(code,priority,t):
    t=local(t);d=t.date();schedule=CATALOG[code][2]
    if priority<=0:return t
    if priority==1:
        a=_time_at(d,8,30)
        return a if t<=a else _time_at(d+timedelta(days=1),8,30)
    if schedule=="weekly":return _time_at(d+timedelta(days=(6-d.weekday())%7),20) if d.weekday()!=6 or t<=_time_at(d,20) else _time_at(d+timedelta(days=7),20)
    return _time_at(d,20) if t<=_time_at(d,20) else _time_at(d+timedelta(days=1),20)
def audience(p,priority):return OWNER if priority in (-1,0,1) or priority==3 and p["strategic_owner"] else GROUP
def is_quiet(p,t):
    h=local(t).hour;a,b=p["quiet_start"],p["quiet_end"]
    return False if a==b else a<=h<b if a<b else h>=a or h<b
def week_key(t):
    d=local(t).date();return (d-timedelta(days=d.weekday())).isoformat()
def event(code,at,severity,urgency,impact,tier,subject="system",occurrence=None):
    if code not in CATALOG:raise ValueError("未知通知事件")
    _int(tier,0,5)
    if not isinstance(subject,str) or len(subject)>200:raise ValueError("事件識別錯誤")
    # Opaque source identity, dedup key not a raw policy/account identifier.
    origin="手動壓力" if subject=="manual" else "帳本快照"
    subject=_hash([code,subject])
    at=stamp(at);priority=classify(code,severity,urgency,impact)
    occ=_hash(occurrence or at)
    return dict(id=_hash([code,subject,occ,tier]),code=code,origin=origin,subject=subject,at=at,severity=severity,urgency=urgency,impact=impact,tier=tier,priority=priority,
                occurrence=occ,status="待排程",due=stamp(scheduled_at(code,priority,at)),message=None)
def snapshot(m,d):
    """No personally identifying names, no raw ledger in output."""
    s=decision.decision_snapshot(m,d);f=c.facts(m,d)
    valid=f["verified"];ri=f["weakest"] if f["pledge_ok"] else None
    w=f["runway"] if valid else None
    dwz=None if not f["dwz_verified"] or f["dwz_target"] is None or f["dwz_target"]<=0 else f["dwz_actual"]/f["dwz_target"]*100
    ips=c.compliance(f);ret=f["retirement_mc"] if f["retirement_verified"] else None
    status=s["status"]
    if f["insurance_gaps"] or f["risk_danger"]:status="danger"
    elif status!="danger" and (not valid or not f["insurance_complete"] or f["risk_unknown"]):status="unknown"
    elif status=="ready" and f["retirement_mc"] is not None and f["retirement_mc"]*100<float(f["policy"]["retirement_min"]):status="warning"
    return dict(verified=valid,status=status,runway=w,weakest=ri,pledge_active=f["pledge_active"],cash=f["free_cash"] if valid else None,
        spend_cap=s["spend_cap"] if valid else None,savings=f["sr"] if valid else None,dwz=dwz,ips=ips["score"] if c.version(m) else None,
        retirement=ret,flags=[x["level"] for x in s["flags"]],insurance_gaps=len(f["insurance_gaps"]),
        floor=f["effective"]["pledge_floor"],runway_floor=f["effective"]["runway_floor"],source_hash=f["source_hash"])
def sources(m,at):
    """Derive read-only events from existing snapshots; schedules have stable occurrences."""
    t=local(at);d=t.date();ds=d.isoformat(); midnight=_time_at(d,0)
    f=c.facts(m,ds);s=decision.decision_snapshot(m,ds);out=[]
    def add(code,a,b,i,tier,subject="system",occ=None,scheduled=False):out.append(event(code,midnight if scheduled else t,a,b,i,tier,subject,occ))
    if f["pledge_ok"] and f["weakest"] is not None:
        r=f["weakest"];floor=f["effective"]["pledge_floor"];target=f["effective"]["pledge_target"]
        if r<floor:add("PLEDGE",100,100,90,3)
        elif r<target:add("PLEDGE",70,65,70,2)
        else:add("PLEDGE",10,10,10,1) # recovery/normal observed; no outgoing alert
    if f["verified"] and f["runway"] is not None:
        r=f["runway"]
        if r<f["effective"]["runway_floor"]:add("RUNWAY",100,100,95,3)
        elif r<f["effective"]["runway_target"]:add("RUNWAY",70,70,60,2)
        else:add("RUNWAY",10,10,10,1)
    if f["risk_danger"]:add("RISK",100,100,95,3,occ=ds)
    if not f["verified"] or f["risk_unknown"]:add("REVIEW",60,65,65,2,occ=ds,scheduled=True)
    for p in insurance.snapshot(m,ds)["expiries"]:
        left=(date.fromisoformat(p["end"])-d).days
        if left<=7:add("POLICY",100,100,80,3,p["id"],ds)
        elif left<=30:add("POLICY",65,75,60,2,p["id"],ds)
    for rec in c.state(m)["meetings"]:
        if rec["day"]==ds and c.utc(rec["at"])<=c.utc(t) and rec["result"]["veto"]:
            add("CRO_VETO",100,100,90,3,rec["id"],rec["id"])
    p=rotation.rotation_state(m)["policy"];sch=rotation.schedule(p,ds)
    if p["pool"] and sch["dca_date"]==ds:add("DCA",65,65,65,1,occ=sch["dca_period"],scheduled=True)
    if p["pool"] and sch["rotation_due"]:add("ROTATE",70,75,65,1,occ=sch["rotation_period"],scheduled=True)
    for item in s["annual"]["items"]:
        if item["status"]=="待支付" and 0<=item["days"]<=7:add("BILL",70,75,65,2,item["id"],ds,True)
    if d.day==5 and s["property"]["configured"]:add("RENT",65,65,55,1,occ=ds[:7],scheduled=True)
    if d.weekday()==6:add("WEEKLY",40,40,45,1,occ=ds,scheduled=True)
    if d.day==1:
        add("MONTHLY",40,40,45,1,occ=ds[:7],scheduled=True)
        if d.month in (1,4,7,10):
            add("DWZ",40,35,50,1,occ=ds,scheduled=True);add("STRATEGY",40,35,50,1,occ=ds,scheduled=True)
        if d.month==1:add("RETIRE",40,40,50,1,occ=ds,scheduled=True)
        if d.month==11:add("TAX",40,40,50,1,occ=ds,scheduled=True)
    return out
def _channel_bound(p,a):return p["owner"] if a==OWNER else p["group"]
def _set_event(s,e,status,message=None):
    e["status"]=status;e["message"]=message
def _number(x,fmt=".1f"):return "待核對" if x is None else format(float(x),fmt)
def _summary(z,a,masked):
    # Renderer constructs group-specific facts; no operator text redaction-by-regex.
    health={"ready":"已登記條件無警示","warning":"有項目待調整","danger":"有已知風險","unknown":"資料待核對"}[z["status"]]
    if not z["verified"] and z["status"]=="ready":health="資料待核對"
    rows=[("家庭狀態",health),("護城河",_number(z["runway"])+" 月" if z["runway"] is not None else "待核對"),
          ("本季體驗執行率",_number(z["dwz"])+"%" if z["dwz"] is not None else "待核對"),
          ("IPS 合規",_number(z["ips"])+"/100" if z["ips"] is not None else "待核對")]
    if a==OWNER:
        rows += [("最弱質押契約",_number(z["weakest"])+"%" if z["weakest"] is not None else "待核對／不適用"),
                 ("已核對可用現金",money(z["cash"])),("消費情境參考",money(z["spend_cap"]))]
    elif not masked:rows += [("已核對可用現金（示範）",money(z["cash"]))]
    return rows
def money(x):return "待核對" if x is None else f"NT$ {float(x):,.0f}"
def card(z,a,priority,codes,masked=True):
    labels=[CATALOG[k][0] for k in dict.fromkeys(codes)]
    rows=_summary(z,a,masked)
    # Group cards show general scheduled topics; private financial/medical events never listed there.
    title="緊急風控情境" if priority==0 else "今日待辦摘要" if priority==1 else "家庭財富簡報" if priority==2 else "季度／年度規劃"
    if priority==0:rows=rows[:2]+[r for r in rows if r[0]=="最弱質押契約"]
    return dict(title=title,subtitle="虛構試算・未傳送",topics=labels,rows=[list(r) for r in rows],action="回網站核對；不執行交易")
def flex(card):
    """Export a local Flex-style bubble payload, not sent or API-validated."""
    def txt(x,size="sm",weight="regular",color="#334155"):
        return dict(type="text",text=str(x)[:180],size=size,weight=weight,color=color,wrap=True)
    contents=[txt(card["title"],"lg","bold"),txt(card["subtitle"],"xs",color="#64748b")]
    contents += [txt("• "+x) for x in card["topics"]]
    for k,v in card["rows"]:contents.append(dict(type="box",layout="horizontal",contents=[txt(k),dict(txt(v,weight="bold"),align="end")]))
    contents.append(txt(card["action"],"xs"))
    return dict(type="flex",altText="家庭財富管理｜虛構預覽",contents=dict(type="bubble",body=dict(type="box",layout="vertical",spacing="md",contents=contents)))
def _save(m,s,action):return commit(m,action,lambda n:n.update(line_plan=s),"僅封測，不傳訊或變更財務資料")
def _advance(s,at):
    t=stamp(at)
    if s["clock"] and c.utc(t)<c.utc(s["clock"]):raise ValueError("模擬時間不得倒退；可重置獨立沙盒")
    s["clock"]=t;return c.utc(t)
def process(m,events,at,z=None,confirmed=False):
    """Simulate enqueue and dispatch: P0 separate; P1–P3 coalesced per destination/priority.
    No live push. Unknown/capped events retain pending state until expiry.
    """
    if confirmed is not True:raise ValueError("須確認僅模擬送達")
    s=state(m);t=_advance(s,at);p=s["config"];existing={e["id"] for e in s["events"]}
    # New observations are appended in time order. Late/unknown events cannot rewind state.
    for e in sorted(deepcopy(events),key=lambda e:e["at"]):
        if e["status"]!="待排程" or e["message"] is not None:raise ValueError("只可排入新觀測事件")
        if e["id"] in existing:continue
        if c.utc(e["at"])>t:raise ValueError("不得處理未來事件")
        previous=next((x for x in reversed(s["events"]) if x["code"]==e["code"] and x["subject"]==e["subject"]),None)
        last=next((x for x in reversed(s["events"]) if x["code"]==e["code"] and x["subject"]==e["subject"] and x["status"]=="模擬送達"),None)
        # For same incident, priority or tier changes can bypass cooldown, not the weekly limit.
        pending=("待排程","本週額度暫緩","免打擾暫緩","未綁定")
        same=bool(previous and (previous["tier"],previous["priority"])==(e["tier"],e["priority"]))
        late=bool(previous and c.utc(e["at"])<c.utc(previous["at"]))
        prior_pending=[x for x in s["events"] if x["code"]==e["code"] and x["subject"]==e["subject"] and x["status"] in pending]
        if late:_set_event(s,e,"已過期")
        elif e["priority"]==-1:_set_event(s,e,"已降噪")
        elif not p["enabled"][e["code"]] and e["priority"]!=0:_set_event(s,e,"已關閉")
        elif last and same and t-c.utc(next(x["at"] for x in s["messages"] if x["id"]==last["message"]))<timedelta(hours=p["cooldown"]):_set_event(s,e,"已降噪")
        elif same and prior_pending:_set_event(s,e,"已降噪")
        if not late and (not same or e["priority"]==-1):
            for old in prior_pending:old["status"]="已降噪"
        s["events"].append(e);existing.add(e["id"])
    if len(s["events"])>MAX_EVENTS:raise ValueError("通知封測紀錄已滿，請先匯出並重置沙盒")
    buckets={}
    for e in s["events"]:
        if e["status"] not in ("待排程","本週額度暫緩","免打擾暫緩","未綁定"):continue
        if not p["enabled"][e["code"]] and e["priority"]!=0:_set_event(s,e,"已關閉");continue
        if e["priority"]!=0 and t-c.utc(e["at"])>timedelta(days=7):_set_event(s,e,"已過期");continue
        if e["priority"]==0 and t-c.utc(e["at"])>timedelta(days=1):_set_event(s,e,"已過期");continue
        if t<c.utc(e["due"]):continue
        a=audience(p,e["priority"])
        if not _channel_bound(p,a):_set_event(s,e,"未綁定");continue
        if e["priority"]!=0 and is_quiet(p,t):_set_event(s,e,"免打擾暫緩");continue
        key=(e["priority"],a,e["id"] if e["priority"]==0 else "digest")
        buckets.setdefault(key,[]).append(e)
    week=week_key(t);used=sum(x["priority"]!=0 and week_key(x["at"])==week for x in s["messages"])
    if z is None:z=snapshot(m,today(t))
    for (pr,a,_),rows in sorted(buckets.items()):
        if pr!=0 and used>=p["cap"]:
            for e in rows:_set_event(s,e,"本週額度暫緩")
            continue
        # Limit to a short message and group remaining topics without exposing raw IDs or amounts.
        codes=list(dict.fromkeys(x["code"] for x in rows))
        ca=card(z,a,pr,codes,p["masked"])
        ca["topics"]=list(dict.fromkeys(("手動示範｜" if x["origin"]=="手動壓力" else "")+CATALOG[x["code"]][0] for x in rows))
        msg=dict(id=uid(),at=stamp(t),priority=pr,audience=a,masked=p["masked"] if a==GROUP else False,
                 events=[x["id"] for x in rows],card=ca,simulated=True)
        s["messages"].append(msg)
        for e in rows:_set_event(s,e,"模擬送達",msg["id"])
        if pr!=0:used+=1
    if len(s["messages"])>MAX_MESSAGES:raise ValueError("模擬訊息紀錄已滿")
    return _save(m,s,"LINE 模擬通知路由")
def stats(m,t):
    s=state(m);wk=week_key(t);ee=[e for e in s["events"] if week_key(e["at"])==wk and c.utc(e["at"])<=c.utc(t)];ms=[x for x in s["messages"] if week_key(x["at"])==wk and c.utc(x["at"])<=c.utc(t)]
    low=sum(e["status"]=="已降噪" for e in ee);ds=s["drafts"]
    week_i=[i for i in s["interactions"] if week_key(i["at"])==wk and c.utc(i["at"])<=c.utc(t) and i["allowed"] and i["status"]!="重複事件"]
    return dict(channels=int(s["config"]["owner"])+int(s["config"]["group"]),interactions=len(week_i),
                filtered=None if not ee else low/len(ee)*100,high_conf=None if not ds else sum(x["high"] for x in ds)/len(ds)*100,
                sent=len(ms),non_p0=sum(x["priority"]!=0 for x in ms),total=len(ee))

def authorized(p,user,channel,command):
    if command not in COMMANDS and command!="OCR":return False
    if channel==OWNER:return bool(p["owner"] and user==OWNER)
    if channel==GROUP:
        if not p["group"] or user not in (OWNER,PARTNER) or user==OWNER and not p["owner"] or user==PARTNER and not p["partner"]:return False
        return command in ("/總覽","/維持率","/額度","/模擬","/問委員會","/幫助")
    return False
def parse_command(text):
    if not isinstance(text,str) or len(text)>200:return None,None
    text=text.strip()
    natural={"家裡安全嗎":"/總覽","今天系統狀況":"/總覽","維持率多少":"/維持率","消費額度":"/額度","幫助":"/幫助"}
    text=natural.get(text,text)
    if not text:return None,None
    parts=text.split(maxsplit=1);cmd=parts[0]
    if cmd not in COMMANDS:return None,None
    if cmd in ("/模擬","/問委員會"):
        match=re.match(r"^([0-9]{1,10})(?:\s+.*)?$",parts[1] if len(parts)>1 else "")
        if not match:return cmd,None
        value=int(match.group(1));return cmd,value if 0<value<=1_000_000_000 else None
    return cmd,None
def command_reply(m,z,p,cmd,amount,channel,t):
    masked=channel==GROUP and p["masked"]
    if cmd=="/總覽":return card(z,channel,2,["WEEKLY"],p["masked"])
    def result(label,rows,action="回網站核對"):
        return dict(title=label,subtitle="虛構指令回覆・未傳送",topics=[],rows=[list(x) for x in rows],action=action)
    if cmd=="/幫助":return result("快捷指令",[(k,"可使用") for k in COMMANDS[:-1] if channel==OWNER or k not in ("/理賠","/記憶")])
    if cmd=="/維持率":return result("維持率與護城河",[("最弱契約",_number(z["weakest"])+"%" if z["weakest"] is not None else "待核對／不適用"),("家庭護城河",_number(z["runway"])+" 月" if z["runway"] is not None else "待核對")])
    if cmd=="/額度":
        if masked:return result("家庭消費情境",[("金額","已脫敏；請在私聊或網站查看"),("護城河",_number(z["runway"])+" 月" if z["runway"] is not None else "待核對"),("參考狀態","需人工核對")])
        return result("家庭消費情境",[("已核對當月參考額度",money(z["spend_cap"])),("狀態","非付款許可")])
    if cmd=="/理賠":return result("保險條款核對入口",[("理賠","需保單條款及人工核對"),("狀態","本版不自動試算或判定理賠")],"轉至 Insurance OS")
    if cmd=="/記憶":return result("體驗紀錄入口",[("體驗","待建立虛構照片草稿"),("狀態","未上傳、未核銷")],"轉至 Die With Zero")
    if amount is None:return result("需要情境金額",[("格式",cmd+" 120000")],"僅輸入虛構整數金額，不輸入真實個資")
    d=today(t);s=decision.decision_snapshot(m,d)
    if cmd=="/模擬":
        q=decision.spend_scenario(s,amount);verified=q["verified"]
        rows=[("試算狀態","資料待核對或現金不足" if not verified else "現金情境已試算；不代表可消費"),
              ("支出後護城河",_number(q["runway_after"])+" 月" if verified and q["runway_after"] is not None else "待核對")]
        if not masked:rows += [("情境支出",money(amount)),("可用現金情境",money(q["free_cash_after"]) if verified else "待核對")]
        return result("大額支出試算",rows)
    # Fixed interpretation: incremental other outflow only, no implicit parsing of arbitrary NLP.
    f=c.facts(m,d);pr=c.proposal(kind="跨模組資金分配",title="LINE 虛構支出預覽",other=str(amount));r,h=c.evaluate(m,f,pr,active=bool(c.version(m)))
    rows=[("裁決預覽",r["status"]),("共識",f"{r['consensus']:+.2f}"),("護城河",_number(r["impact"]["runway_after"])+" 月" if r["impact"]["runway_after"] is not None else "待核對"),
          ("待核對項目",str(len(r["unknown"]))),("冷靜期",f"{h} 小時" if h else "無／需覆核")]
    if not masked:rows.append(("虛構新增支出",money(amount)))
    return result("投資委員會情境預覽",rows,"未保存提案；正式審議回網站")
def verify_signature(raw,signature,secret):
    """LINE raw-body HMAC-SHA256 primitive. No real endpoint/secret handling in demo."""
    if not isinstance(raw,bytes) or not 0<len(raw)<=65536 or not isinstance(signature,str) or not isinstance(secret,bytes) or not secret:return False
    expected=base64.b64encode(hmac.new(secret,raw,hashlib.sha256).digest()).decode("ascii")
    return signature.isascii() and hmac.compare_digest(expected,signature)
def signed_preview(text,user,channel,at,event_id):
    """Synthetic locally signed webhook. Never ask for or store a channel secret."""
    secret=b"fictional-test-key-not-a-real-line-secret"
    source=dict(type="user",userId=user) if channel!=GROUP else dict(type="group",groupId=channel,userId=user)
    raw=json.dumps(dict(destination=BOT,events=[dict(type="message",timestamp=int(c.utc(at).timestamp()*1000),webhookEventId=event_id,source=source,message=dict(type="text",text=text))]),ensure_ascii=False,separators=(",",":")).encode()
    return raw,base64.b64encode(hmac.new(secret,raw,hashlib.sha256).digest()).decode(),secret
def receive(m,raw,signature,secret,at,confirmed=False):
    """Signed local sample; verify before decoding, restrict demo destination and event shape.
    Dedup by event ID. No raw payload, text, tokens or identifiers persisted.
    """
    if confirmed is not True:raise ValueError("需確認虛構 Webhook")
    if not verify_signature(raw,signature,secret):raise ValueError("簽章驗證失敗；不處理內容")
    try:q=json.loads(raw.decode("utf-8"))
    except (UnicodeError,ValueError):raise ValueError("Webhook 格式錯誤") from None
    if not isinstance(q,dict) or q.get("destination")!=BOT or not isinstance(q.get("events"),list) or len(q["events"])!=1:raise ValueError("只接受單一虛構事件")
    e=q["events"][0]
    if not isinstance(e,dict) or e.get("type")!="message" or not isinstance(e.get("message"),dict) or e["message"].get("type")!="text":raise ValueError("目前僅接受虛構文字")
    eid=e.get("webhookEventId")
    if not isinstance(eid,str) or not re.fullmatch(r"SIM-[A-Za-z0-9_-]{1,80}",eid):raise ValueError("不得使用真實 LINE 事件 ID")
    s=state(m);key=_hash(eid)
    if any(x["id"]==key for x in s["interactions"]):return m,None,"重複事件"
    t=_advance(s,at)
    millis=e.get("timestamp")
    if type(millis) is not int or abs(t.timestamp()*1000-millis)>24*3600*1000:raise ValueError("事件時間超出封測接受範圍")
    source=e.get("source")
    if not isinstance(source,dict):raise ValueError("來源格式錯誤")
    user=source.get("userId");channel=OWNER if source.get("type")=="user" and user==OWNER and "groupId" not in source else GROUP if source.get("type")=="group" and source.get("groupId")==GROUP else None
    cmd,amount=parse_command(e["message"].get("text"))
    allowed=authorized(s["config"],user,channel,cmd)
    # Don't persist or echo untrusted texts or any unknown identity.
    r=command_reply(m,snapshot(m,today(t)),s["config"],cmd,amount,channel,t) if allowed else None
    logs=dict(id=key,at=stamp(t),command=cmd if cmd in COMMANDS else "未辨識",channel=channel if channel in CHANNELS else "未授權",
              allowed=allowed,status="模擬回覆" if allowed else "拒絕／未識別")
    s["interactions"].append(logs)
    if len(s["interactions"])>MAX_INTERACTIONS:raise ValueError("互動紀錄已滿")
    return _save(m,s,"LINE 模擬指令互動"),r,logs["status"]
def ocr_draft(m,kind,confidence,at,user=OWNER,channel=OWNER,confirmed=False):
    if confirmed is not True:raise ValueError("需確認虛構 OCR")
    s=state(m);t=_advance(s,at)
    if not authorized(s["config"],user,channel,"OCR"):raise ValueError("無權建立草稿")
    if kind not in INTENTS:raise ValueError("影像類別無效")
    _exact(confidence,("類別","日期","金額"))
    for v in confidence.values():_int(v,0,100)
    high=min(confidence.values())>=90
    row=dict(id=uid(),at=stamp(t),kind=kind,fields=deepcopy(confidence),high=high,owner=OWNER,status="待人工確認" if high else "待修正",reviewed=None,corrected=False)
    s["drafts"].append(row)
    if len(s["drafts"])>MAX_DRAFTS:raise ValueError("草稿已滿")
    return _save(m,s,"LINE 虛構 OCR 草稿")
def review_draft(m,ident,action,at,user=OWNER,channel=OWNER,confirmed=False):
    if confirmed is not True:raise ValueError("須人工核對")
    s=state(m);t=_advance(s,at)
    if not authorized(s["config"],user,channel,"OCR"):raise ValueError("無權核對草稿")
    row=next((x for x in s["drafts"] if x["id"]==ident),None)
    if row is None or row["status"] not in ("待修正","待人工確認"):raise ValueError("草稿不可重複處理")
    if action=="修正" and row["status"]=="待修正":row["status"]="待人工確認";row["corrected"]=True
    elif action=="確認" and row["status"]=="待人工確認":row["status"]="已人工確認（未入帳）";row["reviewed"]=stamp(t)
    elif action=="取消":row["status"]="已取消";row["reviewed"]=stamp(t)
    else:raise ValueError("低信心欄位須先修正，再確認")
    return _save(m,s,"LINE 虛構 OCR 人工核對")
def validate_line(m):
    if "line_plan" not in m:return
    s=m["line_plan"];_exact(s,empty())
    if s["version"]!=VERSION:raise ValueError("LINE 封測版本不符")
    validate_config(s["config"])
    clock=None if s["clock"] is None else c.utc(s["clock"])
    def within(t):
        a=c.utc(t)
        if clock is None or a>clock:raise ValueError("紀錄超出模擬時間")
        return a
    for k,lim in (("events",MAX_EVENTS),("messages",MAX_MESSAGES),("interactions",MAX_INTERACTIONS),("drafts",MAX_DRAFTS)):
        if not isinstance(s[k],list) or len(s[k])>lim:raise ValueError("LINE 封測紀錄超限")
        ids=set()
        for x in s[k]:
            if not isinstance(x,dict) or not isinstance(x.get("id"),str) or not re.fullmatch("[0-9a-f]{32}|[0-9a-f]{64}",x["id"]) or x["id"] in ids:raise ValueError("紀錄 ID 無效或重複")
            ids.add(x["id"]);within(x["at"])
    by={x["id"]:x for x in s["events"]}
    message_ids={x["id"]:x for x in s["messages"]}
    for e in s["events"]:
        _exact(e,("id","code","origin","subject","at","severity","urgency","impact","tier","priority","occurrence","status","due","message"))
        _sha(e["id"]);_sha(e["subject"]);_sha(e["occurrence"]);_int(e["tier"],0,5)
        if e["origin"] not in ("手動壓力","帳本快照") or e["code"] not in CATALOG or e["priority"]!=classify(e["code"],e["severity"],e["urgency"],e["impact"]) or e["status"] not in STATUSES:raise ValueError("事件規則錯誤")
        if e["id"]!=_hash([e["code"],e["subject"],e["occurrence"],e["tier"]]) or e["due"]!=stamp(scheduled_at(e["code"],e["priority"],e["at"])):raise ValueError("事件識別／排程錯誤")
        if e["status"]=="模擬送達":
            x=message_ids.get(e["message"])
            if x is None or e["id"] not in x["events"]:raise ValueError("缺少對應模擬訊息")
        elif e["message"] is not None:raise ValueError("未送達事件不可綁定訊息")
    all_events=set();counts={}
    for x in s["messages"]:
        _exact(x,("id","at","priority","audience","masked","events","card","simulated"))
        _int(x["priority"],0,3);_bool(x["masked"])
        if x["simulated"] is not True or x["audience"] not in CHANNELS or (x["priority"]<=1 and x["audience"]!=OWNER) or (x["priority"]==2 and x["audience"]!=GROUP):raise ValueError("分眾或模擬狀態錯誤")
        if not isinstance(x["events"],list) or not x["events"] or len(set(x["events"]))!=len(x["events"]):raise ValueError("訊息事件不完整")
        for eid in x["events"]:
            e=by.get(eid)
            if e is None or eid in all_events or e["message"]!=x["id"] or e["priority"]!=x["priority"] or e["status"]!="模擬送達" or c.utc(e["due"])>c.utc(x["at"]):raise ValueError("模擬訊息關聯錯誤")
            all_events.add(eid)
        if x["priority"]!=0:
            k=week_key(x["at"]);counts[k]=counts.get(k,0)+1
            if counts[k]>3:raise ValueError("非緊急週額度超過三封")
        card_=x["card"];_exact(card_,("title","subtitle","topics","rows","action"))
        # Persist only fixed template strings and numeric status fields; avoid arbitrary free text.
        if card_["title"] not in ("緊急風控情境","今日待辦摘要","家庭財富簡報","季度／年度規劃") or card_["subtitle"]!="虛構試算・未傳送" or card_["action"]!="回網站核對；不執行交易":raise ValueError("訊息模板不符")
        if card_["topics"]!=list(dict.fromkeys(("手動示範｜" if by[i]["origin"]=="手動壓力" else "")+CATALOG[by[i]["code"]][0] for i in x["events"])):raise ValueError("訊息主題不符")
        permitted={"家庭狀態","護城河","本季體驗執行率","IPS 合規"}|({"最弱質押契約","已核對可用現金","消費情境參考"} if x["audience"]==OWNER else set() if x["masked"] else {"已核對可用現金（示範）"})
        if not isinstance(card_["rows"],list) or not card_["rows"] or len(card_["rows"])>7:raise ValueError("訊息欄位無效")
        seen=set()
        for row in card_["rows"]:
            if not isinstance(row,list) or len(row)!=2 or row[0] not in permitted or row[0] in seen or not isinstance(row[1],str) or not re.fullmatch(r"(?:待核對(?:／不適用)?|資料待核對|已登記條件無警示|有項目待調整|有已知風險|(?:NT\$ )?-?[0-9,.]+(?: 月|%|/100)?)",row[1]):raise ValueError("訊息內容超出固定模板")
            seen.add(row[0])
            if x["audience"]==GROUP and x["masked"] and "NT$" in row[1]:raise ValueError("家庭群組脫敏失敗")
    for x in s["interactions"]:
        _exact(x,("id","at","command","channel","allowed","status"));_sha(x["id"]);_bool(x["allowed"])
        if x["command"] not in (*COMMANDS,"未辨識") or x["channel"] not in (*CHANNELS,"未授權") or x["status"]!=("模擬回覆" if x["allowed"] else "拒絕／未識別"):raise ValueError("指令稽核錯誤")
    for x in s["drafts"]:
        _exact(x,("id","at","kind","fields","high","owner","status","reviewed","corrected"));_bool(x["high"]);_bool(x["corrected"])
        if x["owner"]!=OWNER or x["kind"] not in INTENTS or x["status"] not in ("待人工確認","待修正","已人工確認（未入帳）","已取消"):raise ValueError("草稿格式錯誤")
        _exact(x["fields"],("類別","日期","金額"))
        for v in x["fields"].values():_int(v,0,100)
        if x["high"]!=(min(x["fields"].values())>=90) or x["corrected"] and x["high"]:raise ValueError("信心度不符")
        if x["status"]=="待修正" and (x["high"] or x["corrected"]) or x["status"] in ("待人工確認","已人工確認（未入帳）") and not (x["high"] or x["corrected"]):raise ValueError("未修正低信心欄位不可確認")
        if x["status"] in ("已人工確認（未入帳）","已取消"):
            if x["reviewed"] is None or within(x["reviewed"])<c.utc(x["at"]):raise ValueError("人工確認時間錯誤")
        elif x["reviewed"] is not None:raise ValueError("待處理草稿不可有完成時間")
