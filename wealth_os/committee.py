"""Phase 2.9: fictional household governance, deterministic agents, no transaction API."""
from copy import deepcopy
from datetime import datetime, date, timedelta, timezone
from decimal import Decimal as D
from collections import defaultdict
import hashlib,json,math
from .ledger import ZERO,num,day,clean_text,commit,uid
from . import decision,insurance,risk,rotation,retirement,dwz,cashflow

VERSION="committee-v1"
TZ=timezone(timedelta(hours=8))
ROLES=("CIO","CRO","RECF","DWZ","RED")
ROLE_NAMES=dict(zip(ROLES,("首席投資官 CIO","風控長 CRO","不動產與現金流顧問","行為心理與 DWZ 教練","紅隊審查員 Red Team")))
DIMENSIONS=("配置與紀律","槓桿與生存防線","現金流造血","退休穩健","DWZ 體驗平衡")
KINDS=("跨模組資金分配","ETF 策略變更","質押增額","不動產買賣／開發","提前退休","保險異動","其他")
AMOUNTS=("etf","property","experience","repay","other","pledge_add")
LABELS=dict(etf="ETF 投入",property="修繕／開發",experience="家庭體驗",repay="現金還債",other="其他支出",pledge_add="質押新增本金")
OUTCOMES=("核准情境","附條件核准情境","冷靜期","駁回情境","待資料核對")
MAX_RECORDS=100

def plain(x):
    if isinstance(x,D):return format(x,"f")
    if isinstance(x,dict):return {k:plain(v) for k,v in x.items()}
    if isinstance(x,(list,tuple)):return [plain(v) for v in x]
    if isinstance(x,float) and not math.isfinite(x):raise ValueError("不可記錄非有限數值")
    return x

def digest(x):return hashlib.sha256(json.dumps(plain(x),ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
def utc(now=None):
    if now is None:now=datetime.now(timezone.utc)
    if isinstance(now,str):
        try:now=datetime.fromisoformat(now)
        except ValueError:raise ValueError("時間格式錯誤") from None
    if not isinstance(now,datetime) or now.tzinfo is None or now.utcoffset() is None:raise ValueError("時間須含時區")
    return now.astimezone(timezone.utc)
def stamp(now=None):return utc(now).isoformat(timespec="seconds")
def local_day(now=None):return utc(now).astimezone(TZ).date().isoformat()
def defaults():
    return dict(runway_floor="12",runway_target="24",pledge_floor="250",pledge_target="300",
        stock_min="0",stock_max="80",bond_min="0",bond_max="60",property_min="0",property_max="65",
        leverage_max="1.5",concentration_max="40",drift_max="10",premium_max="10",dti_max="40",savings_min="30",
        retirement_min="95",dwz_min="70",high_interest="3.5",weights=[20]*5,vote_weights=[20]*5)
def validate_policy(p):
    if not isinstance(p,dict) or set(p)!=set(defaults()):raise ValueError("IPS 欄位不完整")
    n={k:num(v,k) for k,v in p.items() if k not in ("weights","vote_weights")}
    if not 12<=n["runway_floor"]<n["runway_target"]<=120 or n["runway_target"]<24:raise ValueError("護城河不得弱於12月底線及24月目標")
    if not 250<=n["pledge_floor"]<n["pledge_target"]<=10000 or n["pledge_target"]<300:raise ValueError("維持率不得弱於250%底線及300%目標")
    for k in ("stock","bond","property"):
        if not 0<=n[k+"_min"]<=n[k+"_max"]<=100:raise ValueError("配置上下限錯誤")
    if sum(n[k+"_min"] for k in ("stock","bond","property"))>100:raise ValueError("最低資產配置加總不得大於100%")
    for k in ("concentration_max","drift_max","premium_max","dti_max","savings_min","dwz_min"):
        if not 0<n[k]<=100:raise ValueError(k+" 必須大於0且不超過100")
    if not 0<n["leverage_max"]<=10 or not 50<=n["retirement_min"]<=100 or not 0<n["high_interest"]<=100:raise ValueError("IPS 數值超出範圍")
    for k in ("weights","vote_weights"):
        if not isinstance(p[k],list) or len(p[k])!=5 or any(type(v)is not int or not 1<=v<=100 for v in p[k]) or sum(p[k])!=100:raise ValueError("五項權重須為正整數且合計100")
    return {**deepcopy(p),**{k:format(v.normalize(),"f") for k,v in n.items()}}

def empty():return dict(version=VERSION,versions=[],pending=None,meetings=[],discipline=[])
def state(m):return deepcopy(m.get("committee_plan",empty()))
def policy(m):
    q=state(m)["versions"]
    return deepcopy(q[-1]["policy"]) if q else defaults()
def version(m):
    q=state(m)["versions"]
    return q[-1]["number"] if q else 0
def _fields(x,keys):
    if not isinstance(x,dict) or set(x)!=set(keys):raise ValueError("委員會資料欄位錯誤")
def _hash(v):
    if not isinstance(v,str) or len(v)!=64 or any(c not in "0123456789abcdef" for c in v):raise ValueError("稽核指紋格式錯誤")
def _sealed(x):
    a=deepcopy(x);a["hash"]=digest(a);return a
def _verify_seal(row):
    _hash(row["hash"])
    if digest({k:v for k,v in row.items() if k!="hash"})!=row["hash"]:raise ValueError("稽核紀錄指紋不符")
def proposal(kind="跨模組資金分配",title="示範：跨模組資金需求",note="",**kw):
    row=dict(kind=kind,title=title,note=note,contract="",unverified=False,hot=False,**{k:"0" for k in AMOUNTS})
    row.update(kw)
    return validate_proposal(row)
def validate_proposal(p):
    _fields(p,("kind","title","note","contract","unverified","hot",*AMOUNTS))
    if p["kind"] not in KINDS:raise ValueError("提案類別無效")
    clean_text(p["title"],"提案名稱",limit=100);clean_text(p["note"],"提案說明",False,500);clean_text(p["contract"],"質押契約",False,200)
    for k in AMOUNTS:
        if num(p[k],LABELS[k])>D("1e12"):raise ValueError("金額超過情境上限")
    if any(type(p[k]) is not bool for k in ("unverified","hot")):raise ValueError("風險選項無效")
    if p["kind"]=="跨模組資金分配" and not any(num(p[k])>0 for k in AMOUNTS):raise ValueError("資金分配提案須填寫至少一筆金額")
    if p["kind"]=="質押增額" and num(p["pledge_add"])<=0:raise ValueError("質押增額須填寫新增本金")
    if not num(p["pledge_add"]) and p["contract"]:raise ValueError("無新增質押不得指定契約")
    return {**deepcopy(p),**{k:format(num(p[k]),"f") for k in AMOUNTS}}
def proposal_key(p):
    return digest({k:format(num(p[k]).normalize(),"f") if k in AMOUNTS else p[k] for k in ("kind","contract",*AMOUNTS)})
def validate_committee(m):
    if "committee_plan" not in m:return
    x=m["committee_plan"];_fields(x,("version","versions","pending","meetings","discipline"))
    if x["version"]!=VERSION:raise ValueError("委員會版本不支援")
    vs=x["versions"]
    if not isinstance(vs,list) or len(vs)>50:raise ValueError("IPS 版本最多50筆")
    last=None
    for i,v in enumerate(vs,1):
        _fields(v,("number","policy","requested","effective","reason","hash"));_verify_seal(v)
        if type(v["number"])is not int or v["number"]!=i:raise ValueError("IPS 版本序號錯誤")
        validate_policy(v["policy"]);a,b=utc(v["requested"]),utc(v["effective"]);clean_text(v["reason"],"變更理由",limit=300)
        if b<a or (i>1 and (a<last or b-a<timedelta(hours=72))):raise ValueError("IPS 冷靜期／時間順序不符")
        last=b
    pending=x["pending"]
    if pending is not None:
        _fields(pending,("policy","requested","eligible","reason","base","hash"));_verify_seal(pending)
        validate_policy(pending["policy"]);a,b=utc(pending["requested"]),utc(pending["eligible"])
        clean_text(pending["reason"],"變更理由",limit=300)
        if not vs or pending["base"]!=len(vs) or a<last or b-a!=timedelta(hours=72):raise ValueError("IPS 待審變更無效")
    ms=x["meetings"]
    if not isinstance(ms,list) or len(ms)>MAX_RECORDS:raise ValueError("委員會審議最多100筆，請先匯出備份")
    ids={};prev=None
    for z in ms:
        _fields(z,("id","at","day","ips","ips_hash","source_hash","proposal","key","result","cool_until","parent","prev","hash"));_verify_seal(z)
        ident=clean_text(z["id"],"提案 ID")
        tm=utc(z["at"]);day(z["day"])
        if z["day"]!=local_day(tm):raise ValueError("審議日與時間不一致")
        if ident in ids or z["prev"]!=prev:raise ValueError("審議鏈結錯誤")
        if prev is not None and tm<last_time:raise ValueError("審議時間不可倒退")
        if type(z["ips"])is not int or not 0<=z["ips"]<=len(vs):raise ValueError("審議 IPS 版本不存在")
        expected=vs[z["ips"]-1]["hash"] if z["ips"] else digest(defaults())
        if z["ips_hash"]!=expected or not sum(utc(v["effective"])<tm for v in vs)<=z["ips"]<=sum(utc(v["effective"])<=tm for v in vs):raise ValueError("審議 IPS 版本指紋錯誤")
        _hash(z["source_hash"]);validate_proposal(z["proposal"])
        if proposal_key(z["proposal"])!=z["key"]:raise ValueError("提案指紋錯誤")
        r=z["result"];_fields(r,("status","consensus","votes","veto","unknown","conditions","impact","facts","waterfall","release"))
        if r["status"] not in OUTCOMES or r["release"] is not False:raise ValueError("裁決狀態錯誤")
        if not isinstance(r["votes"],list) or [v.get("role") for v in r["votes"]]!=list(ROLES):raise ValueError("委員席次錯誤")
        weights=(vs[z["ips"]-1]["policy"] if z["ips"] else defaults())["vote_weights"]
        vscore=0
        for v,w in zip(r["votes"],weights):
            _fields(v,("role","score","reason","source"));clean_text(v["reason"],"委員依據",limit=500);clean_text(v["source"],"來源",limit=150)
            if isinstance(v["score"],bool) or v["score"] not in (-1,-.5,0,.5,1):raise ValueError("投票值無效")
            vscore+=v["score"]*w/100
        if type(r["consensus"]) not in (int,float) or not math.isclose(r["consensus"],vscore,abs_tol=1e-8):raise ValueError("共識分數與投票不符")
        for k in ("veto","unknown","conditions"):
            if not isinstance(r[k],list) or len(r[k])>30:raise ValueError("審議警示欄位錯誤")
            for msg in r[k]:clean_text(msg,"審議警示",limit=400)
        if r["veto"] and r["status"]!="駁回情境":raise ValueError("一票否決不得覆寫")
        if r["status"]=="冷靜期":
            if z["cool_until"] is None or not tm+timedelta(hours=72)<=utc(z["cool_until"])<=tm+timedelta(days=7):raise ValueError("提案冷靜期錯誤")
        elif z["cool_until"] is not None:raise ValueError("非冷靜期不可設定鎖定")
        if z["parent"]:
            old=ids.get(z["parent"])
            if not old or old["key"]!=z["key"] or not old["cool_until"] or tm<utc(old["cool_until"]):raise ValueError("冷靜期覆審引用錯誤")
        if any(q["key"]==z["key"] and q["cool_until"] and tm<utc(q["cool_until"]) for q in ids.values()):raise ValueError("同一提案仍在冷靜期")
        if len(json.dumps(r,ensure_ascii=False,allow_nan=False).encode())>24000:raise ValueError("審議紀錄過大")
        ids[ident]=z;prev=z["hash"];last_time=tm
    ds=x["discipline"]
    if not isinstance(ds,list) or len(ds)>300:raise ValueError("紀律核對最多300筆")
    seen=set()
    for z in ds:
        _fields(z,("draft","review_hash","at","outcome","reason","hash"));_verify_seal(z);utc(z["at"]);_hash(z["review_hash"])
        k=clean_text(z["draft"],"訊號草稿 ID")
        if k in seen or z["outcome"] not in ("有理由覆寫","無合理理由覆寫"):raise ValueError("紀律核對錯誤")
        clean_text(z["reason"],"紀律核對理由",limit=300);seen.add(k)

def _save(m,x,event,detail):
    return commit(m,event,lambda n:n.update(committee_plan=x),detail)
def activate(m,confirmed=False,now=None):
    if confirmed is not True:raise ValueError("須人工確認 IPS 示範政策")
    x=state(m)
    if x["versions"]:raise ValueError("IPS 已啟用")
    t=stamp(now)
    x["versions"]=[_sealed(dict(number=1,policy=defaults(),requested=t,effective=t,reason="人工接受初始示範 IPS"))]
    return _save(m,x,"啟用初始 IPS（封測）",1)
def request_change(m,p,reason,confirmed=False,now=None):
    if confirmed is not True:raise ValueError("須確認變更理由")
    x=state(m);q=validate_policy(p);reason=clean_text(reason,"變更理由",limit=300);t=utc(stamp(now))
    if not x["versions"] or x["pending"] is not None:raise ValueError("須先啟用 IPS，或取消／完成目前變更")
    if q==validate_policy(policy(m)):raise ValueError("未變更 IPS")
    if t<utc(x["versions"][-1]["effective"]):raise ValueError("系統時間早於生效紀錄")
    x["pending"]=_sealed(dict(policy=q,requested=stamp(t),eligible=stamp(t+timedelta(hours=72)),reason=reason,base=version(m)))
    return _save(m,x,"IPS 變更進入72小時冷靜期",x["pending"]["hash"])
def cancel_change(m,reason):
    x=state(m)
    if x["pending"] is None:raise ValueError("無待審 IPS")
    clean_text(reason,"取消理由",limit=300);h=x["pending"]["hash"];x["pending"]=None
    return _save(m,x,"取消待審 IPS",dict(hash=h,reason=reason))
def enact(m,confirmed=False,now=None):
    if confirmed is not True:raise ValueError("須再次人工確認")
    x=state(m);q=x["pending"];t=utc(stamp(now))
    if q is None or t<utc(q["eligible"]):raise ValueError("IPS 72小時冷靜期尚未完成")
    x["versions"].append(_sealed(dict(number=version(m)+1,policy=q["policy"],requested=q["requested"],effective=stamp(t),reason=q["reason"])))
    x["pending"]=None
    return _save(m,x,"IPS 冷靜期後人工生效",len(x["versions"]))

def _pct(a,b):return None if a is None or b is None or b<=0 else a/b*100
def _effective(s,p):
    q=s["policy"]
    return dict(runway_floor=max(num(p["runway_floor"]),num(q["runway_red"])),runway_target=max(num(p["runway_target"]),num(q["runway_green"])),
                pledge_floor=max(num(p["pledge_floor"]),num(q["pledge_red"])),pledge_target=max(num(p["pledge_target"]),num(q["pledge_green"])),
                leverage_max=min(num(p["leverage_max"]),s["risk"]["limit"]))
def _alloc(m,s,p):
    h=s["household"];r=h["investment"];gross=h["registered_gross"];ex={risk.key(x):x for x in risk.state(m)["exposures"]}
    values=dict(stock=ZERO,bond=ZERO,property=sum((a["marked_value"] for a in h["assets"] if a["kind"] in ("自住房產","出租不動產","土地")),ZERO))
    by=defaultdict(lambda:ZERO);complete=gross is not None and gross>0
    for pos in r["positions"]:
        v=pos["market_value"];x=ex.get(risk.key(pos))
        if v is None or x is None or x["kind"]=="其他":complete=False;continue
        by[pos["symbol"]]+=v
        values["stock" if x["kind"]=="股票／ETF" else "bond"]+=v
    securities=sum(by.values(),ZERO);pt=rotation.rotation_state(m)["policy"]
    target={x["symbol"]:num(x["target"]) for x in pt["pool"]}
    drift=None
    if complete and securities>0 and target and set(by)<=set(target):drift=max(abs(by[sy]/securities*100-t) for sy,t in target.items())
    concentration=_pct(max(by.values(),default=ZERO),securities) if complete and securities>0 else None
    ratios={k:_pct(v,gross) if complete else None for k,v in values.items()}
    return dict(values=values,ratios=ratios,gross=gross,complete=bool(complete),drift=drift,concentration=concentration,policy_hash=rotation.policy_hash(pt),pool_configured=bool(target))
def policy_evidence_hash(p):
    """Normalize numeric spellings, but never relax a strategy parameter match."""
    rotation.validate_policy(p)
    a=deepcopy(p)
    for k,v in a.items():
        if k not in ("pool","method","anchor"):
            a[k]=format(D(str(v)).normalize(),"f")
    for row in a["pool"]:
        for k in ("target","floor"):row[k]=format(D(str(row[k])).normalize(),"f")
    return digest(a)
def _research(m,today,evidence):
    # Only consume a frozen, same-policy research summary from session; no cross-family or real data.
    empty=dict(available=False,passed=False,label="尚無相符策略之已揭露研究結果",signature=None)
    if not isinstance(evidence,dict):return empty
    try:
        if evidence["policy_hash"]!=policy_evidence_hash(rotation.rotation_state(m)["policy"]) or evidence["ledger_hash"]!=rotation.ledger_hash(m) or evidence["authoritative_source"] is not True or not 0<=(date.fromisoformat(today)-date.fromisoformat(day(evidence["as_of"]))).days<=30:return empty
        _hash(evidence["signature"]);_hash(evidence["dataset_hash"])
        return dict(available=True,passed=bool(evidence["research_pass"] is True and evidence["fictional"] is False and evidence["verified"] is True),
                    label="已揭露研究綠燈（非實盤放行）" if evidence["research_pass"] is True and not evidence["fictional"] and evidence["verified"] else "已揭露但未通過／虛構",signature=evidence["signature"],dataset_hash=evidence["dataset_hash"],as_of=evidence["as_of"])
    except (KeyError,TypeError,ValueError):return empty
def facts(m,today,evidence=None):
    """Read authoritative linked module snapshots, never use independent sandbox values."""
    day(today);p=policy(m);s=decision.decision_snapshot(m,today);r=s["risk"];ins=insurance.snapshot(m,today);a=_alloc(m,s,p);e=_effective(s,p)
    scope={row["member"] for row in insurance.plan(m)["policies"]+insurance.plan(m)["scenarios"]}
    checked={(x["member"],x["risk"]) for x in ins["scenarios"] if x["quality"]=="已登記情境"}
    ins_complete=bool(scope and not ins["review_due"] and not ins["pending_policies"] and not ins["premium_unknown"] and all((member,rt) in checked for member in scope for rt in ("身故","醫療")))
    core_gap=[x["risk"] for x in ins["scenarios"] if x["risk"] in ("身故","醫療") and x["quality"]=="已登記情境" and x["gap"]>0]
    flow=s["flow"];income=None if flow is None else flow["income"];net_cf=None if flow is None else flow["remaining"]-s["funding_gap"]
    dti=_pct(None if s["monthly_metrics"] is None else s["monthly_metrics"]["debt"]+s["debt_gap"],income);sr=_pct(net_cf,income)
    base_verified=bool(s["reviewed"] and s["all_fresh"] and s["current_basis"])
    runway=None if r["pool"] is None or s["expense"] is None or s["expense"]<=0 else r["pool"]/s["expense"]
    known_ratio=r["weakest"]
    pledge_ok=bool(base_verified and (r["active"]==0 or r["mapped"] and all(x["ratio"] is not None for x in r["contracts"])))
    rest=s["retirement"];mc=None;p_ret=m.get("retirement_plan")
    # No claim of probability when assumptions/capital unknown. Fixed 2k paths for responsive UI.
    if rest["verified"] and p_ret and p_ret["end_age"]>=p_ret["retire_age"]+29 and 0<=rest["capital"]<=1e12:
        mc=retirement.run(p_ret,rest["capital"],paths=2000)["survival30"]
    d=s["dwz"];q=d.get("quarter",{})
    active=sum(1 for x in d.get("rows",[]) if x["active"] and x["urgency"]>=3.5)
    urgent_rate=100 if d.get("verified") and active==0 else None if active==0 else 100*(active-d["high_unscheduled"])/active
    property_ok=bool(base_verified and s["property"]["mapped"] and not any(x["level"]=="unknown" for x in s["property"]["flags"]))
    tax=s["tax"];tax_ok=bool(tax["selected"] and tax["selected"]["verified"] and tax["selected"]["year"]==date.fromisoformat(today).year-1911 and not any(x["level"]=="unknown" for x in tax["flags"]))
    premium_due=sum((num(x["amount"]) for x in cashflow.state(m)["items"] if x["kind"]==cashflow.KINDS[1] and x["status"]=="待支付" and x["due"]<=(date.fromisoformat(today)+timedelta(days=365)).isoformat()),ZERO)
    premium_budget_known=ins_complete and premium_due>=ins["annual_known_premium"]
    # Existing policy fingerprint omits insurance/rotation, include them and active IPS reference.
    fh=digest({k:m.get(k) for k in ("accounts","opening_positions","events","quotes","budgets","actuals","assets","loans","cash_adjustments","decision_plan","risk_plan","cashflow_plan","insurance_plan","rotation_plan","property_plan","tax_plan","retirement_plan","dwz_plan")})
    return dict(today=today,policy=p,ips_version=version(m),source_hash=fh,verified=base_verified,effective=e,alloc=a,
        runway=runway if base_verified else None,pool=r["pool"] if base_verified else None,free_cash=r["layer1"] if base_verified else None,expense=s["expense"],pledge_active=r["active"],pledge_ok=pledge_ok,
        weakest=known_ratio,contracts=r["contracts"],leverage=r["leverage"],risk_unknown=bool(r["unknown"]),risk_danger=bool(r["danger"]),
        insurance_complete=ins_complete,insurance_gaps=core_gap,other_insurance_gaps=ins["positive_gaps"],premium=ins["annual_known_premium"],premium_budget_known=premium_budget_known,premium_ratio=_pct(ins["annual_known_premium"],income*12) if ins_complete and income is not None else None,
        sr=sr,dti=dti,monthly_remaining=net_cf,annual_gap=s["annual"]["gap"]+tax["extra_gap"],annual_configured=s["annual"]["configured"],annual_overdue=s["annual"]["overdue"],
        property_ok=property_ok,property_flags=s["property"]["flags"],project_gap=s["property"]["project_extra_gap"],tax_ok=tax_ok,tax_flags=tax["flags"],
        retirement_verified=rest["verified"],retirement_gap=None if rest["projection"] is None else rest["projection"]["gap"],retirement_mc=mc,retirement_capital=rest["capital"] if mc is not None else None,
        dwz_verified=d.get("verified",False),dwz_target=q.get("target"),dwz_actual=q.get("actual"),dwz_booked=q.get("booked"),dwz_credit=d.get("credit"),dwz_usage=None if q.get("usage") is None else q["usage"]*100,dwz_urgent=d.get("high_unscheduled"),dwz_urgent_rate=urgent_rate,
        gift_pending=sum(1 for x in m.get("dwz_plan",{}).get("gifts",[]) if x["status"]=="計畫中" and today<=x["date"]<=(date.fromisoformat(today)+timedelta(days=365)).isoformat()),
        high_debt=sum((num(l["balance"]) for l in m["loans"] if l["kind"]!="股票質押" and num(l["rate"])>=num(p["high_interest"])),ZERO),
        flags=s["flags"],near_gap=s["near_gap"],goal_overallocated=s["goal_overallocated"],research=_research(m,today,evidence),ladder=s["ladder"]["level"])
def _test(label,value,condition,ready,source,na=False):
    return dict(label=label,value=plain(value),status="不適用" if na else "待核對" if value is None or not ready else "符合" if condition else "未符合",source=source)
def compliance(f):
    p=f["policy"];e=f["effective"];a=f["alloc"];v=f["verified"];z=[]
    one=[]
    for k,label in (("stock","股票／ETF"),("bond","短債／防禦"),("property","不動產")):
        x=a["ratios"][k];one.append(_test(label+"／已登記資產毛額 (%)",x,x is not None and num(p[k+"_min"])<=x<=num(p[k+"_max"]),v and a["complete"],"總覽＋槓桿雷達"))
    x=a["drift"];one.append(_test("最大策略權重偏離 (百分點)",x,x is not None and x<=num(p["drift_max"]),v,"ETF輪動"))
    x=a["concentration"];one.append(_test("最大單一證券占證券市值 (%)",x,x is not None and x<=num(p["concentration_max"]),v,"投資帳本"))
    z.append(one)
    z.append([_test("護城河月數",f["runway"],f["runway"] is not None and f["runway"]>=e["runway_target"],v,"槓桿雷達"),
              _test("最低契約維持率 (%)",f["weakest"],f["weakest"] is not None and f["weakest"]>=e["pledge_target"],f["pledge_ok"],"槓桿雷達",f["pledge_active"]==0 and v),
              _test("實質股票曝險倍數",f["leverage"],f["leverage"] is not None and f["leverage"]<=e["leverage_max"],v,"槓桿雷達"),
              _test("已登記身故／醫療缺口數",len(f["insurance_gaps"]) if f["insurance_complete"] else None,not f["insurance_gaps"],f["insurance_complete"],"保險 OS")])
    z.append([_test("預留後儲蓄率 (%)",f["sr"],f["sr"] is not None and f["sr"]>=num(p["savings_min"]),v,"本月預算"),
              _test("負債收支比 (%)",f["dti"],f["dti"] is not None and f["dti"]<=num(p["dti_max"]),v,"本月預算"),
              _test("已核對年保費／本月收入年化 (%)",f["premium_ratio"],f["premium_ratio"] is not None and f["premium_ratio"]<=num(p["premium_max"]),v and f["insurance_complete"],"保險 OS＋現金流"),
              _test("年度專款缺口 TWD",f["annual_gap"] if f["annual_configured"] and f["tax_ok"] and f["premium_budget_known"] else None,f["annual_gap"]==0,v,"現金流＋個人稅務")])
    z.append([_test("確定性退休預計缺口 TWD",f["retirement_gap"],f["retirement_gap"] is not None and f["retirement_gap"]<=0,f["retirement_verified"],"退休模型"),
              _test("動態護欄30年足額情境比例 (%)",None if f["retirement_mc"] is None else f["retirement_mc"]*100,f["retirement_mc"] is not None and f["retirement_mc"]*100>=float(p["retirement_min"]),f["retirement_verified"],"退休模型｜2,000路徑")])
    z.append([_test("本季體驗執行率 (%)",f["dwz_usage"],f["dwz_usage"] is not None and num(p["dwz_min"])<=f["dwz_usage"]<=100,f["dwz_verified"],"DWZ"),
              _test("高急迫體驗排程率 (%)",f["dwz_urgent_rate"],f["dwz_urgent_rate"] is not None and f["dwz_urgent_rate"]>=100,f["dwz_verified"],"DWZ")])
    rows=[];lower=upper=0.;n_known=n_total=0
    for name,w,checks in zip(DIMENSIONS,p["weights"],z):
        applicable=[c for c in checks if c["status"]!="不適用"];n=len(applicable);ok=sum(c["status"]=="符合" for c in applicable);unknown=sum(c["status"]=="待核對" for c in applicable)
        lo=100*ok/n if n else 0.;hi=100*(ok+unknown)/n if n else 100.
        lower+=lo*w/100;upper+=hi*w/100;n_known+=n-unknown;n_total+=n
        rows.append(dict(name=name,weight=w,checks=checks,lower=lo,upper=hi,complete=bool(n and unknown==0)))
    return dict(rows=rows,lower=lower,upper=upper,score=lower if all(x["complete"] for x in rows) else None,known=n_known,total=n_total)

def waterfall(f,inflow):
    """A new hypothetical *unassigned* receipt, not existing cash or predicted income.
    Missing prerequisite stops release of all remaining tiers. Never books money.
    """
    cash=num(inflow,"假設未分配入帳");left=cash;rows=[];blocked=False
    e=f["effective"]
    def add(tier,label,need):
        nonlocal left,blocked
        if blocked:allocated=ZERO;status="上游尚未確認"
        elif need is None:allocated=ZERO;status="待核對，後續保留";blocked=True
        else:
            need=max(ZERO,need);allocated=min(left,need);left-=allocated;status="已分配情境" if allocated==need else "資金不足，停止後續"
            if allocated<need:blocked=True
        rows.append(dict(tier=tier,label=label,need=need,allocated=allocated,status=status))
    good=f["verified"] and not f["goal_overallocated"]
    add(1,"年度保費／稅費及其他已登記專款缺口",f["annual_gap"] if good and f["annual_configured"] and f["tax_ok"] and f["premium_budget_known"] else None)
    needed=None
    if f["pledge_ok"]:
        needed=sum((max(ZERO,c["debt"]-c["value"]*100/max(e["pledge_target"],c["call"])) for c in f["contracts"]),ZERO)
    add(1,"最低維持率回到家庭目標所需還款（各契約合計）",needed)
    add(1,"補足家庭目標護城河",max(ZERO,e["runway_target"]*f["expense"]-f["pool"]) if good and f["expense"] and f["pool"] is not None else None)
    add(2,"高息非股票質押負債（以已登記本金為上限）",f["high_debt"] if good else None)
    add(2,"一年內工程未納入年度專款的額外缺口",f["project_gap"] if f["property_ok"] else None)
    add(2,"一年內其他里程碑缺口（須排除與工程／年度項目重疊）",ZERO if good and f["near_gap"]==0 else None)
    dw_need=max(ZERO,f["dwz_target"]-f["dwz_actual"]-(f["dwz_credit"] or ZERO)) if f["dwz_verified"] and f["dwz_target"] is not None and f["dwz_credit"] is not None else None
    add(3,"本季體驗預算未支出且未由已連結專款覆蓋",dw_need)
    add(3,"一年內贈與（未核對資金／重複專款前保留）",ZERO if f["dwz_verified"] and f["gift_pending"]==0 else None)
    if blocked or not f["research"]["passed"]:
        rows.append(dict(tier=4,label="保留待分配（未驗證或前序未足）",need=None,allocated=ZERO,status="不送入投資池"))
    else:
        add(4,"核心複利研究剩餘額度（非交易指令）",left)
    return plain(dict(inflow=cash,rows=rows,unassigned=left,release=False))

def evaluate(m,f,pr,*,active=True):
    """Independent deterministic reviewer roles, fixed weighted adjudication.
    All financial numbers are assumptions, no action or data changes.
    """
    pr=validate_proposal(pr);p=f["policy"];e=f["effective"];good=f["verified"];a=f["alloc"]
    amounts={k:num(pr[k]) for k in AMOUNTS};out=sum((amounts[k] for k in AMOUNTS if k!="pledge_add"),ZERO)
    # Treat every requested cash allocation as consumption of the liquid defense pool,
    # including ETF purchases, no assumed sale, tax relief, principal savings or new loan proceeds.
    after_cash=None if f["free_cash"] is None else f["free_cash"]-out
    after_run=None if f["pool"] is None or not f["expense"] else (f["pool"]-out)/f["expense"]
    ratios=[c["ratio"] for c in f["contracts"] if c["ratio"] is not None];added=amounts["pledge_add"];target_contract=None
    if added:
        target_contract=next((c for c in f["contracts"] if c["id"]==pr["contract"]),None)
        if target_contract and target_contract["ratio"] is not None:
            ratios=[c["value"]/(c["debt"]+(added if c["id"]==target_contract["id"] else ZERO))*100 for c in f["contracts"] if c["ratio"] is not None]
    weakest=min(ratios,default=None)
    veto=[];unknown=[];conditions=[];red=[]
    def add(x,msg):
        if msg not in x:x.append(msg)
    if after_cash is not None and after_cash<0:add(veto,"現金支出超過扣除現有專款後的第一層現金；不得借款或賣股補數")
    if after_run is not None and after_run<e["runway_floor"]:add(veto,f"提案後護城河低於有效底線 {e['runway_floor']} 月")
    if weakest is not None and weakest<e["pledge_floor"]:add(veto,f"至少一筆契約維持率低於有效底線 {e['pledge_floor']}%")
    for c in f["contracts"]:
        if c["ratio"] is None:continue
        value=c["value"]/(c["debt"]+(added if target_contract and c["id"]==target_contract["id"] else ZERO))*100
        if value<=c["call"]:add(veto,"至少一筆契約觸及已登記契約警戒線")
    if f["insurance_gaps"]:add(veto,"已核對情境存在身故／醫療缺口（不把不同事件缺口相加）")
    if f["goal_overallocated"]:add(veto,"現有專款超額保留，資金不可重複分配")
    if f["risk_danger"]:add(veto,"既有槓桿雷達有已知危險狀態")
    if not active:add(unknown,"尚未人工啟用 IPS")
    if not good:add(unknown,"全戶盤點、估值時效或當月預算未核對")
    if after_cash is None or after_run is None:add(unknown,"安全現金／防禦池／必要支出未完整核對")
    if not f["pledge_ok"] or f["risk_unknown"]:add(unknown,"契約映射、曝險或防禦資產核對不足")
    if not f["insurance_complete"]:add(unknown,"已登記成員的身故、醫療情境及保費未完整人工核對")
    if f["leverage"] is None:add(unknown,"實質曝險倍數未核對")
    elif f["leverage"]>e["leverage_max"]:add(conditions,"既有實質曝險超過有效上限")
    if after_run is not None and after_run<e["runway_target"]:add(conditions,"護城河未達目標水位")
    if weakest is not None and weakest<e["pledge_target"]:add(conditions,"契約維持率未達目標水位")
    if f["annual_gap"]>0:add(conditions,"年度專款尚有缺口")
    if f["annual_overdue"]>0:add(veto,"年度專款已逾期且不足")
    if f["monthly_remaining"] is None:add(unknown,"本月預留後餘裕未確認")
    elif f["monthly_remaining"]<0:add(conditions,"本月預留後現金流為負")
    if not f["annual_configured"] or not f["tax_ok"] or not f["premium_budget_known"]:add(unknown,"年度專款、保費或稅務核對未完成")
    if f["premium_ratio"] is not None and f["premium_ratio"]>num(p["premium_max"]):add(conditions,"登記保費比高於IPS上限")
    if f["dti"] is not None and f["dti"]>num(p["dti_max"]):add(conditions,"負債收支比高於IPS上限")
    if f["high_debt"]>0 and (amounts["etf"]+amounts["experience"]>0):add(conditions,"存在高息非股票質押債務，須先核對資金順位")
    if f["project_gap"]>0 and amounts["etf"]+amounts["experience"]>0:add(conditions,"一年內工程額外缺口與其他用途爭用資金")
    if f["near_gap"]>0 and out>0:add(conditions,"一年內人生里程碑尚有資金缺口，須排除與本提案重複")
    invest=amounts["etf"]>0 or pr["kind"]=="ETF 策略變更"
    asset_bad=any(a["ratios"][k] is not None and not num(p[k+"_min"])<=a["ratios"][k]<=num(p[k+"_max"]) for k in ("stock","bond","property"))
    if asset_bad:add(conditions,"現有登記股／防禦資產／房產配置超出 IPS 區間")
    if a["concentration"] is not None and a["concentration"]>num(p["concentration_max"]):add(conditions,"單一證券集中度高於 IPS")
    if a["drift"] is not None and a["drift"]>num(p["drift_max"]):add(conditions,"策略權重偏離超過 IPS")
    if not a["complete"]:add(unknown,"資產分類或估值不完整")
    if invest:
        if not f["research"]["passed"]:add(red,"ETF／策略提案缺少同版本且通過研究門檻的 OOS 證據")
        # Proposed ETF not classified; no pretend post-trade weight/exposure computation.
        add(conditions,"須於 ETF 模組依實際標的重算配置、正二限制及成本")
    if pr["hot"]:add(red,"使用者標記追價／情緒或未穩定市場假設")
    if pr["unverified"]:add(red,"使用者標記有未驗證的收益／成本假設")
    if added:
        if target_contract is None or target_contract["ratio"] is None:add(unknown,"新增質押欠缺已核對的承接契約")
        add(red,"新增質押未模擬貸款利率、合約變更及全部貸款現金流")
    if pr["kind"] in ("不動產買賣／開發","提前退休","保險異動","其他") or amounts["property"]>0 or amounts["repay"]>0:
        add(conditions,"本版僅計現金流出；資本利得、出售稅費、債務清償節省、退休或保單變更須回原模組複核")
    if amounts["property"]>0 or pr["kind"]=="不動產買賣／開發":
        if not f["property_ok"]:add(unknown,"物業歸屬／工程資料待核對")
        if any(x["level"]=="danger" for x in f["property_flags"]):add(conditions,"物業模組有已知工程／權益風險")
    if not f["retirement_verified"] or f["retirement_mc"] is None:add(unknown,"退休假設／30年模型未完整核對")
    elif f["retirement_mc"]*100<float(p["retirement_min"]) or f["retirement_gap"] is not None and f["retirement_gap"]>0:add(conditions,"退休基準情境未達 IPS")
    post_mc=f["retirement_mc"]
    cost=amounts["experience"]+amounts["property"]+amounts["other"]
    if post_mc is not None and cost>0:
        # Incremental expense from retirement capital, no project resale or rent.
        post_mc=retirement.run(m["retirement_plan"],max(0.,f["retirement_capital"]-float(cost)),paths=2000)["survival30"]
        if post_mc*100<float(p["retirement_min"]):add(conditions,"新增無回收支出後的退休敏感度情境未達 IPS")
    if not f["dwz_verified"] or f["dwz_target"] is None:add(unknown,"人生體驗預算未核對")
    elif amounts["experience"]>0 and f["dwz_actual"]+f["dwz_booked"]+amounts["experience"]>f["dwz_target"]:add(conditions,"體驗追加與已排程承諾可能超出本季預算")
    if f["dwz_urgent"] and amounts["experience"]==0 and out>0:add(conditions,"有急迫體驗尚未排程，須仲裁時間與資金")
    if any(x["level"]=="danger" for x in f["tax_flags"]):add(conditions,"年度稅務專款存在已知風險")
    # Known danger elsewhere never hidden by neutral vote; only specified CRO conditions are hard veto.
    flag_codes={x["code"] for x in f["flags"] if x["level"]=="danger"}
    if flag_codes-{"RUNWAY","PLEDGE","RISK_CONTRACT","OVERBOOK","ANNUAL_OVERDUE"}:add(conditions,"其他帳本模組存在已知缺口，須逐項排除")
    def vote(role,score,reason,source):return dict(role=role,score=score,reason=reason,source=source)
    cio=vote("CIO",-0.5 if invest and not f["research"]["passed"] else -.5 if asset_bad else .5 if invest else 0,
             f["research"]["label"]+"；不從虛構行情推導績效或交易指令。","ETF輪動／回測實驗室")
    cro=vote("CRO",-1 if veto else 0 if unknown else .5 if conditions else 1,
             "；".join(veto[:3] or unknown[:2] or conditions[:2] or ["已登記生存條件符合情境門檻。"]),"槓桿雷達／保險 OS／家庭總覽")
    recf=vote("RECF",-1 if after_cash is not None and after_cash<0 else -.5 if f["monthly_remaining"] is not None and f["monthly_remaining"]<0 or amounts["property"] and not f["property_ok"] or f["annual_gap"]>0 else .5 if good and f["tax_ok"] else 0,
             "比對現金、年度專款、工程及稅務；僅計現金流出，不假設收益或節稅。","現金流／不動產／個人稅務")
    dv=vote("DWZ",-.5 if post_mc is not None and post_mc*100<float(p["retirement_min"]) else .5 if f["dwz_verified"] and amounts["experience"]>0 else 0,
            "檢查退休基準情境、季度體驗預算及時間桶；用相同路徑測試新增無回收支出；不重設退休年齡或資產配置。","退休自由／Die With Zero")
    rt=vote("RED",-1 if red else -.5 if veto or unknown else .5,
             "；".join(red[:3] or ["檢查資料缺漏、壓力假設與 OOS 污染；無因果或報酬保證。"]),"回測實驗室／各模組核對狀態")
    votes=[cio,cro,recf,dv,rt];consensus=round(sum(w*x["score"]/100 for w,x in zip(p["vote_weights"],votes)),8)
    # Priority: hard veto > explicit RED warning / low consensus > unknown > conditions > simulated approval.
    if veto:status="駁回情境";hours=0
    elif red:status="冷靜期";hours=168
    elif consensus<.3:status="冷靜期";hours=72
    elif unknown:status="待資料核對";hours=0
    elif conditions:status="附條件核准情境";hours=0
    else:status="核准情境";hours=0
    conditions=list(dict.fromkeys(conditions+red))
    summary=community_facts(f)
    impact=dict(cash_cost=out,cash_before=f["free_cash"],cash_after=after_cash,runway_before=f["runway"],runway_after=after_run,
                pledge_before=f["weakest"],pledge_after=weakest,pledge_add=added,retirement_mc_before=f["retirement_mc"],retirement_mc_after=post_mc,mode="現金扣除＋既有契約固定擔保品加本金；不假設借款入帳／還債效益")
    return plain(dict(status=status,consensus=consensus,votes=votes,veto=veto,unknown=unknown,conditions=conditions,impact=impact,
                      facts=summary,waterfall=waterfall(f,ZERO),release=False)),hours

def community_facts(f):
    keys=("today","ips_version","source_hash","verified","effective","runway","pool","free_cash","expense","pledge_active","pledge_ok","weakest","leverage","insurance_complete","insurance_gaps","premium_ratio","sr","dti","monthly_remaining","annual_gap","annual_configured","premium_budget_known","project_gap","tax_ok","retirement_verified","retirement_gap","retirement_mc","dwz_verified","dwz_target","dwz_actual","dwz_booked","dwz_urgent","dwz_urgent_rate","high_debt","near_gap","research","ladder")
    result={k:f[k] for k in keys}
    result["allocation"]={k:f["alloc"][k] for k in ("ratios","drift","concentration","policy_hash")}
    result["compliance"]=compliance(f)
    return plain(result)

def locked(m,pr,now=None):
    k=proposal_key(validate_proposal(pr));t=utc(now)
    return max((utc(x["cool_until"]) for x in state(m)["meetings"] if x["key"]==k and x["cool_until"] and t<utc(x["cool_until"])),default=None)
def convene(m,pr,confirmed=False,now=None,evidence=None,parent=""):
    if confirmed is not True:raise ValueError("請確認僅使用虛構提案")
    t=utc(stamp(now));today=local_day(t);pr=validate_proposal(pr);x=state(m)
    if locked(m,pr,t):raise ValueError("相同資金／契約提案仍在冷靜期，不能重新審議")
    if parent:
        old=next((z for z in x["meetings"] if z["id"]==parent),None)
        if not old or old["key"]!=proposal_key(pr) or not old["cool_until"] or t<utc(old["cool_until"]):raise ValueError("原冷靜期提案未到期或關聯不符")
    f=facts(m,today,evidence);r,h=evaluate(m,f,pr,active=bool(version(m)))
    past=x["meetings"][-1]["hash"] if x["meetings"] else None
    ih=x["versions"][-1]["hash"] if x["versions"] else digest(defaults())
    rec=_sealed(dict(id=uid(),at=stamp(t),day=today,ips=version(m),ips_hash=ih,source_hash=f["source_hash"],proposal=pr,key=proposal_key(pr),result=r,
        cool_until=stamp(t+timedelta(hours=h)) if h else None,parent=parent,prev=past))
    x["meetings"].append(rec)
    return _save(m,x,"委員會審議（情境）",rec["id"])

def discipline(m,today):
    t=date.fromisoformat(day(today));qstart=date(t.year,((t.month-1)//3)*3+1,1).isoformat()
    obs={x["draft"]:x for x in state(m)["discipline"]};rows=[]
    for d in rotation.rotation_state(m)["drafts"]:
        if not qstart<=d["date"]<=today:continue
        manual=obs.get(d["id"]);match=manual and manual["review_hash"]==d["review_hash"]
        outcome="依草稿已核對成交" if d["status"]=="已核對成交" else manual["outcome"] if d["status"]=="已取消" and match else None
        rows.append(dict(id=d["id"],date=d["date"],mode=d["mode"],status=d["status"],outcome=outcome))
    known=sum(x["outcome"] is not None for x in rows);n=len(rows);bad=sum(x["outcome"]=="無合理理由覆寫" for x in rows)
    return dict(rows=rows,observed=known,total=n,bad=bad,score=100*(1-bad/n) if n and known==n else None,provisional=100*(1-bad/known) if known else None)
def record_override(m,draft_id,outcome,reason,confirmed=False,now=None):
    if confirmed is not True:raise ValueError("須人工核對已取消訊號")
    if outcome not in ("有理由覆寫","無合理理由覆寫"):raise ValueError("分類無效")
    reason=clean_text(reason,"原因",limit=300);ds=rotation.rotation_state(m)["drafts"];d=next((x for x in ds if x["id"]==draft_id),None)
    if not d or d["status"]!="已取消" or d["date"]>local_day(now):raise ValueError("僅可核對已取消且非未來的草稿")
    x=state(m)
    if any(z["draft"]==draft_id for z in x["discipline"]):raise ValueError("該草稿已核對")
    x["discipline"].append(_sealed(dict(draft=draft_id,review_hash=d["review_hash"],at=stamp(now),outcome=outcome,reason=reason)))
    return _save(m,x,"人工分類已取消策略草稿（紀律）",draft_id)
def weekly(m,today,now=None):
    d=date.fromisoformat(day(today));start=(d-timedelta(days=d.weekday())).isoformat()
    q=[x for x in state(m)["meetings"] if start<=x["day"]<=today]
    counts={k:sum(x["result"]["status"]==k for x in q) for k in OUTCOMES}
    return dict(total=len(q),counts=counts,locked=sum(x["cool_until"] is not None and utc(x["cool_until"])>utc(now) for x in q))

def demo(today,now=None):
    """Coherent fictional family on one risk ledger. No independent values spliced from other sandboxes."""
    from . import tax
    m=risk.demo_case(today);t=date.fromisoformat(today)
    # Add synthetic policies and reserve against same bank/account; present no claim of sufficient real cover.
    m=insurance.save_policy(m,dict(id="SIM-INS",member="示範成員A",label="虛構保障",status=insurance.STATUSES[0],start=today,end=(t+timedelta(days=730)).isoformat(),
        checked=today,annual_premium="24000",benefits={k:"3000000" if k=="身故" else "500000" for k in insurance.RISKS}))
    for k,need in (("身故","2500000"),("醫療","300000")):
        m=insurance.save_scenario(m,dict(id="SIM-"+k,member="示範成員A",risk=k,monthly_gap="0",months=0,oneoff=need,available="0",other="0",confirmed=True))
    m=insurance.mark_review(m,today,True)
    due=(t+timedelta(days=120)).isoformat()
    m["cashflow_plan"]={"items":[dict(id="SIM-PREM",name="示範保費",kind=cashflow.KINDS[1],due=due,amount="24000",reserved="24000",bank_id="SIMBANK",status="待支付",note="已保留於原活存；未新增資產")]}
    m["budgets"][0]["annual_reserve"]="2000"
    year=t.year-1911
    if year in tax.RULES:
        record=tax.blank(year);record.update(people=[tax.person(salary="1440000"),tax.person()],as_of=today,reviewed=True)
        estimate=tax.calculate(record);record["withheld"]=str(estimate["due"])
        m=tax.save(m,record,True)
    rp=retirement.demo(today);rp["confirmed"]=True
    for item in rp["sources"]:
        if item["kind"]=="rent":item["monthly"]=0
    m=retirement.save(m,rp,today)
    dp=dwz.demo(today);dp["confirmed"]=True
    m=dwz.save(m,dp,today)
    rot=rotation.demo_policy()
    for row in rot["pool"]:
        if row["symbol"]=="MOCK2":row["symbol"]="MOCK3"
    m=rotation.save_rotation_policy(m,rot)
    m=decision.mark_review(m,today,True)
    return activate(m,True,now)
