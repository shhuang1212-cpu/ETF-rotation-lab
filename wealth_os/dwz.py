"""Fictional life-experience planning; read-only retirement scenarios, no payments."""
from copy import deepcopy
from datetime import date,timedelta
from decimal import Decimal as D
import calendar
from .ledger import ZERO,num,day,clean_text,commit,uid
from . import retirement as ret
from .tax import GIFT_EXEMPT,gift
from .cashflow import state as cf_state

VERSION="dwz-v1"
KINDS=("親子","陪伴父母","體能探索","夫妻／個人","學習／其他")
STATES=("願望","已排程","已完成","取消")
GIFT_STATES=("計畫中","已完成","取消")
DONORS=("贈與人 A","贈與人 B")
EKEYS={"id","name","kind","open","close","scheduled","status","cost","completed","actual","physical","companion","utility","note"}
GKEYS={"id","donor","recipient","date","status","amount","recipient_age","tax_buffer","note"}
PKEYS={"version","as_of","anchor_year","reference_age","horizon_age","peak_age","floor","fade","discount","health_now","health_end","confirmed","experiences","quarters","gifts","other_gifts"}

def dt(s):
    day(s);d=date.fromisoformat(s)
    if not 1900<=d.year<=2200:raise ValueError("日期超出支援範圍")
    return d
def quarter(d):
    d=dt(d) if isinstance(d,str) else d
    return f"{d.year}-Q{(d.month-1)//3+1}"
def qend(q):
    if not isinstance(q,str) or len(q)!=7 or q[4:6]!="-Q" or q[6] not in "1234" or not q[:4].isdigit():raise ValueError("季度格式應為 YYYY-Q1~Q4")
    y=int(q[:4]);m=int(q[6])*3
    if not 1900<=y<=2200:raise ValueError("季度超出支援範圍")
    return date(y,m,calendar.monthrange(y,m)[1])
def qshift(q,n):
    d=qend(q);v=d.year*4+(d.month-1)//3+n
    return f"{v//4}-Q{v%4+1}"
def age_at(p,d):
    return p["reference_age"]+dt(d).year-p["anchor_year"]
def amount(v,label="金額"):
    a=num(v,label)
    if a>D("1e12"):raise ValueError(label+"超過情境上限")
    return a
def integer(x,a,b):
    if type(x) is not int or not a<=x<=b:raise ValueError("年齡／評分超出情境範圍")
    return x
def rate(v,label,maxi):
    x=num(v,label)
    if x>maxi:raise ValueError(label+"超出範圍")
    return float(x)
def blank(today,retirement=None):
    birth_ref=retirement["current_age"]-dt(retirement["as_of"]).year if retirement else 43-dt(today).year
    a=dt(today).year+birth_ref
    if not 18<=a<=109:raise ValueError("人生參考年齡超出範圍")
    h=retirement["end_age"] if retirement else 90
    return dict(version=VERSION,as_of=today,anchor_year=dt(today).year,reference_age=a,horizon_age=max(a,h),peak_age=max(a,retirement["retire_age"]) if retirement else max(a,52),
                floor=str(retirement["terminal_floor"] if retirement else 3000000),fade="5",discount="2",health_now=90,health_end=40,confirmed=False,
                experiences=[],quarters=[],gifts=[],other_gifts=[])
def validate(p, today=None):
    if not isinstance(p,dict) or set(p)!=PKEYS or p.get("version")!=VERSION:raise ValueError("人生規劃欄位或版本不符")
    asof=dt(p["as_of"]);integer(p["anchor_year"],1900,2200)
    a=integer(p["reference_age"],18,109);h=integer(p["horizon_age"],a,110)
    if not 18<=age_at(p,p["as_of"])<=h:raise ValueError("目前參考年齡須位於人生規劃期限")
    integer(p["peak_age"],a,h);amount(p["floor"],"期末醫療長照底線")
    rate(p["fade"],"記憶淡化率",100);rate(p["discount"],"效用折現率",100)
    integer(p["health_now"],0,100);integer(p["health_end"],0,p["health_now"])
    if type(p["confirmed"]) is not bool:raise ValueError("核對狀態錯誤")
    for k in ("experiences","quarters","gifts","other_gifts"):
        if not isinstance(p[k],list) or len(p[k])>200:raise ValueError("人生清單最多200筆／類")
    seen=set()
    for x in p["experiences"]:
        if not isinstance(x,dict) or set(x)!=EKEYS:raise ValueError("體驗欄位不完整")
        ident=clean_text(x["id"],"體驗 ID")
        if ident in seen:raise ValueError("體驗 ID 重複")
        seen.add(ident);clean_text(x["name"],"體驗名稱");clean_text(x["note"],"記憶心得",False,500)
        if x["kind"] not in KINDS or x["status"] not in STATES:raise ValueError("體驗分類或狀態錯誤")
        start,end=dt(x["open"]),dt(x["close"])
        if start>end:raise ValueError("體驗最佳窗口起日不得晚於截止日")
        if not 18<=age_at(p,x["open"])<=h or not 18<=age_at(p,x["close"])<=h:raise ValueError("體驗窗口須位於參考人生期限")
        cost=amount(x["cost"]);actual=amount(x["actual"])
        for k in ("physical","companion","utility"):integer(x[k],1,5)
        sch=x["scheduled"];done=x["completed"]
        if sch and not 18<=age_at(p,sch)<=h:raise ValueError("排程不在人生期限")
        if x["status"]=="已排程" and not sch:raise ValueError("排程狀態須有日期")
        if x["status"]=="願望" and sch:raise ValueError("願望尚未排程")
        if x["status"]=="已完成":
            if not done or dt(done)>asof or not 18<=age_at(p,done)<=h:raise ValueError("完成日期不得在未來或超出期限")
        elif done or actual:raise ValueError("只有已完成體驗可登記實際花費與完成日")
    seen=set();linked=set()
    for q in p["quarters"]:
        if not isinstance(q,dict) or set(q)!={"quarter","target","reserve_id"}:raise ValueError("季度預算欄位錯誤")
        name=q["quarter"];qend(name)
        if name in seen:raise ValueError("重複季度")
        seen.add(name);amount(q["target"])
        k=clean_text(q["reserve_id"],"專款ID",False)
        if k and k in linked:raise ValueError("年度專款不得重複連結")
        if k:linked.add(k)
    seen=set()
    for x in p["gifts"]:
        if not isinstance(x,dict) or set(x)!=GKEYS:raise ValueError("贈與欄位錯誤")
        ident=clean_text(x["id"],"贈與ID")
        if ident in seen:raise ValueError("贈與ID重複")
        seen.add(ident);clean_text(x["recipient"],"受贈人代號");clean_text(x["note"],"備註",False,500)
        if x["donor"] not in DONORS or x["status"] not in GIFT_STATES:raise ValueError("贈與人或狀態錯誤")
        d=dt(x["date"]);integer(x["recipient_age"],0,120)
        if not 18<=age_at(p,x["date"])<=h:raise ValueError("贈與日期超出人生期限")
        if x["status"]=="已完成" and d>asof:raise ValueError("贈與完成日期不得在未來")
        if not amount(x["amount"]):raise ValueError("贈與金額須大於0")
        amount(x["tax_buffer"],"稅費預留")
    seen=set()
    for x in p["other_gifts"]:
        if not isinstance(x,dict) or set(x)!={"year","donor","amount","confirmed"}:raise ValueError("其他贈與資料格式錯誤")
        y=integer(x["year"],1900,2200);k=(y,x["donor"])
        if x["donor"] not in DONORS or k in seen or type(x["confirmed"]) is not bool:raise ValueError("年度贈與基礎重複或未核對")
        seen.add(k);amount(x["amount"])
    return p
def validate_dwz(m):
    if "dwz_plan" not in m:return
    p=validate(m["dwz_plan"]);funds={x["id"]:x for x in cf_state(m)["items"]}
    for q in p["quarters"]:
        k=q["reserve_id"]
        if k and (k not in funds or funds[k]["kind"]!="家庭活動" or quarter(funds[k]["due"])!=q["quarter"]):
            raise ValueError("連結的體驗專款不存在／不是同季度家庭活動，請先解除連結")
def save(m,p,today):
    z=deepcopy(p);z["as_of"]=day(today);validate(z)
    return commit(m,"儲存人生體驗及傳承情境（未扣款）",lambda n:n.update(dwz_plan=z),{"version":VERSION,"as_of":today})
def remove(m):
    return commit(m,"移除人生規劃（不刪既有專款或帳務）",lambda n:n.pop("dwz_plan",None))
def demo(today):
    p=blank(today);y=dt(today).year;t=dt(today)
    # Fixed synthetic values; adjust relative dates to current scenario year.
    def exp(i,name,kind,op,cl,sch,st,cost,done,actual,h,c,u,note=""):
        return dict(id=i,name=name,kind=kind,open=op,close=cl,scheduled=sch,status=st,cost=str(cost),completed=done,actual=str(actual),physical=h,companion=c,utility=u,note=note)
    old=(t-timedelta(days=10)).isoformat();nowq=quarter(t);nq=qshift(nowq,1)
    d1=(t+timedelta(days=90)).isoformat();d2=(t+timedelta(days=180)).isoformat();d3=(t+timedelta(days=900)).isoformat()
    p["experiences"]=[
        exp("dwz-demo-1","示範：家庭週末旅行","親子",old,today,old,"已完成",60000,old,60000,2,4,5,"虛構心得：一起準備行程、留下家庭回憶。"),
        exp("dwz-demo-2","示範：陪長輩海外旅行","陪伴父母",today,d2,"","願望",180000,"",0,3,5,5),
        exp("dwz-demo-3","示範：家庭單車行","體能探索",today,d2,d1,"已排程",85000,"",0,5,4,5),
        exp("dwz-demo-4","示範：親子長途旅行","親子",today,d3,d3,"已排程",220000,"",0,3,5,5),
        exp("dwz-demo-5","示範：慢活旅居","夫妻／個人",f"{y+20}-01-01",f"{y+26}-12-31","","願望",300000,"",0,1,2,4)]
    p["quarters"]=[dict(quarter=quarter(dt(old)),target="100000",reserve_id="")]
    if quarter(dt(old))!=nowq:p["quarters"].append(dict(quarter=nowq,target="100000",reserve_id=""))
    q=quarter(d1)
    if not any(x["quarter"]==q for x in p["quarters"]):p["quarters"].append(dict(quarter=q,target="150000",reserve_id=""))
    gdate=f"{y+1}-06-01"
    p["gifts"]=[dict(id="dwz-demo-g1",donor=DONORS[0],recipient="示範子女 A",date=gdate,status="計畫中",amount="1000000",recipient_age=28,tax_buffer="0",note="虛構成家準備"),
                dict(id="dwz-demo-g2",donor=DONORS[1],recipient="示範子女 B",date=f"{y+8}-06-01",status="計畫中",amount="1500000",recipient_age=30,tax_buffer="150000",note="遠期稅制未確認，自訂預留")]
    p["other_gifts"]=[dict(year=y+1,donor=DONORS[0],amount="0",confirmed=True)]
    return validate(p)

def memory_pv(utility,years,fade,discount):
    u=float(num(utility));integer(years,0,110);f=rate(fade,"記憶淡化率",100)/100;r=rate(discount,"效用折現率",100)/100
    return sum(u*((1-f)/(1+r))**t for t in range(years+1))
def experience_rows(p,today):
    t=dt(today);out=[]
    for x in p["experiences"]:
        d=dt(x["close"]);days=(d-t).days;years=max(1.,days/365.2425);urg=x["physical"]*x["companion"]/years
        active=x["status"] in ("願望","已排程");scheduled=x["scheduled"]
        late=bool(active and scheduled and not x["open"]<=scheduled<=x["close"])
        expired=active and days<0
        urgent=bool(active and urg>=3.5 and days<=365 and (not scheduled or late or scheduled<today or expired))
        anchor=x["completed"] if x["status"]=="已完成" else (scheduled or x["close"])
        a=age_at(p,anchor);pv=memory_pv(x["utility"],max(0,min(110,p["horizon_age"]-a)),p["fade"],p["discount"])
        out.append(dict(x,age=a,days=days,urgency=urg,urgent=urgent,late=late,expired=expired,missed=bool(active and scheduled and scheduled<today),memory=pv,active=active))
    return sorted(out,key=lambda x:(not x["active"],-x["urgency"],x["close"],x["id"]))

def quarter_summary(p,q):
    qend(q);row=next((x for x in p["quarters"] if x["quarter"]==q),None)
    actual=sum((amount(x["actual"]) for x in p["experiences"] if x["status"]=="已完成" and quarter(x["completed"])==q),ZERO)
    booked=sum((amount(x["cost"]) for x in p["experiences"] if x["status"]=="已排程" and quarter(x["scheduled"])==q),ZERO)
    target=amount(row["target"]) if row else None
    return dict(quarter=q,target=target,actual=actual,booked=booked,remaining=max(ZERO,target-actual) if target is not None else None,
                usage=actual/target if target else None,overbook=max(ZERO,actual+booked-target) if target is not None else None,reserve_id=row["reserve_id"] if row else "")
def reserve_credit(p,m,s,q):
    """Only an explicitly linked, still matching reserved balance may offset extra expenses.
    Existing reserves have already been excluded from the retirement starting capital."""
    z=quarter_summary(p,q);k=z["reserve_id"]
    if not k:return ZERO,"未連結現金流水庫"
    x=next((x for x in cf_state(m)["items"] if x["id"]==k),None)
    if not x or x["kind"]!="家庭活動" or quarter(x["due"])!=q or x["status"]!="待支付":return ZERO,"專款狀態待核對"
    if z["remaining"] is None or amount(x["amount"])!=z["remaining"]:return ZERO,"預算與專款目標不符；先對帳"
    if s is None or not s["all_fresh"] or s["stale_cash"] or s["goal_overallocated"] or s["annual"]["bank_issues"]:return ZERO,"專款資產資格／時效待核對"
    return min(amount(x["reserved"]),z["booked"]),"已連結同季度已保留現金（最多沖抵已排程費用）"
def sync_reserve(m,q,today,confirmed=False,existing_id=""):
    """Explicitly connect/create a cashflow planning item, never raise reserved cash automatically."""
    if confirmed is not True:raise ValueError("須確認未重複計入既有里程碑、年度專款及月度支出")
    p=deepcopy(m.get("dwz_plan"))
    if not p:raise ValueError("請先儲存人生規劃")
    z=quarter_summary(p,q)
    if qend(q)<dt(today):raise ValueError("過去季度須先人工對帳，不能新建過期水庫")
    if z["remaining"] is None or z["remaining"]<=0:raise ValueError("無剩餘預算可建立水庫；已付款請於現金流頁對帳")
    items=cf_state(m)["items"];old_id=z["reserve_id"];k=existing_id or old_id
    if old_id and existing_id and existing_id!=old_id:raise ValueError("請先解除舊連結")
    if k:
        x=next((x for x in items if x["id"]==k),None)
        if not x or x["kind"]!="家庭活動" or quarter(x["due"])!=q or x["status"]!="待支付":raise ValueError("只能連結同季度待支付家庭活動專款")
        if amount(x["amount"])!=z["remaining"]:raise ValueError("既有專款金額須與尚餘預算一致，先至現金流頁核對")
    else:
        if any(x["kind"]=="家庭活動" and quarter(x["due"])==q and x["status"]=="待支付" for x in items):
            raise ValueError("已有同季度家庭活動水庫；請先核對並明確連結，避免重複")
        k=uid();x=dict(id=k,name="DWZ 體驗專款 "+q,kind="家庭活動",due=qend(q).isoformat(),amount=str(z["remaining"]),reserved="0",bank_id="",status="待支付",note="人生體驗預算，尚未撥款；請至現金流頁核對並手動保留")
        items.append(x)
    for x in p["quarters"]:
        if x["quarter"]==q:x["reserve_id"]=k
    p["as_of"]=today
    return commit(m,"連結季度體驗水庫（不轉帳）",lambda n:n.update(dwz_plan=p,cashflow_plan={"items":items}),q)
def unlink_reserve(m,q,today):
    p=deepcopy(m["dwz_plan"])
    for x in p["quarters"]:
        if x["quarter"]==q:x["reserve_id"]=""
    p["as_of"]=today
    return commit(m,"解除體驗專款連結（保留現金流水庫）",lambda n:n.update(dwz_plan=p),q)

def gift_rows(p,m=None,today=None):
    cy=dt(today or p["as_of"]).year
    def gift_year(x):return max(cy,dt(x["date"]).year) if x["status"]=="計畫中" else dt(x["date"]).year
    other={(x["year"],x["donor"]):x for x in p["other_gifts"]}
    active=[x for x in p["gifts"] if x["status"]!="取消"]
    pairs=set(other)|{(gift_year(x),x["donor"]) for x in active}
    ref={r["year"]+1911:r for r in (m or {}).get("tax_plan",{}).get("records",[])}
    rows=[]
    for y,donor in sorted(pairs):
        items=[x for x in active if gift_year(x)==y and x["donor"]==donor]
        done=sum((amount(x["amount"]) for x in items if x["status"]=="已完成"),ZERO)
        planned=sum((amount(x["amount"]) for x in items if x["status"]=="計畫中"),ZERO)
        buffer=sum((amount(x["tax_buffer"]) for x in items if x["status"]=="計畫中"),ZERO)
        o=other.get((y,donor));base=amount(o["amount"]) if o and o["confirmed"] else None
        reference=amount(ref[y]["gift_a" if donor==DONORS[0] else "gift_b"]) if y in ref else None
        # Tax snapshot is a reference only; if present, require reconciliation with all completed gifts.
        conflict=bool(reference is not None and base is not None and base+done!=reference)
        limit=GIFT_EXEMPT.get(y-1911);valid=limit is not None and base is not None and not conflict
        used=base+done if base is not None else None
        extra=gift(y-1911,used+planned)["tax"]-gift(y-1911,used)["tax"] if valid else None
        remain=max(ZERO,D(limit)-used) if valid else None
        rows.append(dict(year=y,donor=donor,completed=done,planned=planned,other=base,reference=reference,conflict=conflict,limit=limit,
                         used=used,remaining=remain,after_remaining=max(ZERO,remain-planned) if remain is not None else None,
                         incremental_tax=extra,tax_budget=max(buffer,extra) if extra is not None else buffer,uncertain=extra is None and planned>0))
    return rows

def schedule(p,today,m=None,s=None):
    """Future scheduled outflows (nominal calendar-year TWD), past unexecuted
    items remain due immediately for conservative stress, wishes unscheduled not committed."""
    t=dt(today);costs={};experience={};credits={};warnings=[]
    for x in p["experiences"]:
        if x["status"]!="已排程":continue
        k=quarter(x["scheduled"]);experience[k]=experience.get(k,ZERO)+amount(x["cost"])
    for q,v in experience.items():
        credit,note=reserve_credit(p,m,s,q) if m is not None else (ZERO,"")
        # An earmark is only credited at the same original quarter and at most spend.
        credit=min(v,credit);credits[q]=credit
        year=max(t.year,qend(q).year);costs[year]=costs.get(year,ZERO)+v-credit
        if qend(q)<t:warnings.append("有過期未執行體驗；假設本年補付")
        if m is not None and quarter_summary(p,q)["reserve_id"] and credit==0:warnings.append(q+" 專款未確認可沖抵："+note)
    for x in p["gifts"]:
        if x["status"]=="計畫中":
            y=max(t.year,dt(x["date"]).year);costs[y]=costs.get(y,ZERO)+amount(x["amount"])
            if dt(x["date"])<t:warnings.append("有過期未完成贈與；假設本年補付，稅制另待核對")
    for row in gift_rows(p,m,today):
        if row["planned"]:
            y=max(t.year,row["year"]);costs[y]=costs.get(y,ZERO)+row["tax_budget"]
            if row["uncertain"]:warnings.append(f"{row['year']} {row['donor']} 贈與稅待核對；僅計手動稅費預留")
    return dict(costs=costs,credits=credits,warnings=list(dict.fromkeys(warnings)))

def snapshot(m,today,s):
    if "dwz_plan" not in m:return dict(configured=False)
    p=m["dwz_plan"];z=summary(p,today)
    q=z["quarter"];credit,note=reserve_credit(p,m,s,q["quarter"])
    # Conservative addition only if current household rules show green; no assumption of future monthly income.
    room=None
    if s["status"]=="ready" and s["basis"]=="budget" and s["month"]==today[:7] and s["expense"] and s["flow"] is not None:
        room=max(ZERO,min(s["flow"]["remaining"]-s["funding_gap"],s["free_cash"]-s["expense"]*num(s["policy"]["runway_green"])))
    z.update(configured=True,credit=credit,reserve_note=note,additional_room=room,
             verified=bool(p["confirmed"] and s["reviewed"] and s["all_fresh"] and 0<=(dt(today)-dt(p["as_of"])).days<=365))
    return z
def summary(p,today):
    t=dt(today);rows=experience_rows(p,today);cur=quarter(today);q=quarter_summary(p,cur)
    yearqs=[quarter_summary(p,f"{t.year}-Q{i}") for i in range(1,int(cur[-1])+1)]
    denom=sum((v["target"] for v in yearqs if v["target"] is not None),ZERO)
    annual=sum((v["actual"] for v in yearqs),ZERO)/denom if denom and all(v["target"] is not None for v in yearqs) else None
    prior=[quarter_summary(p,qshift(cur,-i))["usage"] for i in (1,2)]
    low_usage=all(v is not None and v<D(".5") for v in prior)
    urgent=sum(x["urgent"] for x in rows)
    high_unscheduled=sum(x["active"] and x["urgency"]>=3.5 and (not x["scheduled"] or x["late"] or x["missed"] or x["expired"]) for x in rows)
    completed=[x for x in rows if x["status"]=="已完成"]
    milestone=[dict(name=x["name"],date=x["scheduled"],amount=amount(x["cost"]),kind="體驗") for x in rows if x["status"]=="已排程" and today<=x["scheduled"]<=(t+timedelta(days=1095)).isoformat()]
    milestone += [dict(name=x["recipient"]+"（贈與情境）",date=x["date"],amount=amount(x["amount"]),kind="贈與") for x in p["gifts"] if x["status"]=="計畫中" and today<=x["date"]<=(t+timedelta(days=1095)).isoformat()]
    return dict(configured=True,age=age_at(p,today),quarter=q,annual_usage=annual,low_usage=low_usage,urgent=urgent,high_unscheduled=high_unscheduled,
        completed=len(completed),annual_completed=sum(dt(x["completed"]).year==t.year for x in completed),memory=sum(x["memory"] for x in completed),
        peak_age=p["peak_age"],peak_year=p["anchor_year"]+p["peak_age"]-p["reference_age"],milestones=sorted(milestone,key=lambda x:x["date"]),rows=rows)
def facts(z):
    if not z["configured"]:return dict(configured=False)
    q=z["quarter"];return dict(configured=True,verified=z.get("verified",False),urgent=z["urgent"],completed=z["completed"],quarter=q["quarter"],
        target=None if q["target"] is None else str(q["target"]),actual=str(q["actual"]),booked=str(q["booked"]),peak_age=z["peak_age"],annual_usage=None if z["annual_usage"] is None else str(z["annual_usage"]),
        confirmed_reserve=str(z.get("credit",ZERO)),additional_room=None if z.get("additional_room") is None else str(z["additional_room"]),monte_carlo=None)

def scenario_inputs(p,r,today,m=None,s=None):
    """Align year-level nominal expenses to the retirement plan's current real TWD."""
    validate(p);ret.validate(r);year=dt(r["as_of"]).year
    if year!=dt(today).year or age_at(p,today)!=r["current_age"]:
        raise ValueError("退休與人生規劃的參考年度／年齡不一致，請先更新退休參數")
    if p["horizon_age"]!=r["end_age"]:raise ValueError("人生規劃期限須與退休模擬末歲一致")
    if p["peak_age"]<r["current_age"]:raise ValueError("設定的停止新增投資歲數已過，請先更新")
    z=schedule(p,today,m,s);out={}
    for y,v in z["costs"].items():
        age=r["current_age"]+y-year
        if age>r["end_age"]:raise ValueError("有排程超出退休模擬期限，請調整期限或排程")
        out[age]=float(v)/(1+ret.f(r["inflation"])/100)**(y-year)
    # Never reduce existing medical/legacy floor implicitly.
    rp=deepcopy(r);rp["terminal_floor"]=max(float(p["floor"]),float(r["terminal_floor"]))
    return rp,out,z
def deterministic(r,capital,costs,stop):
    """Fixed real growth and scheduled spend, no forced borrowing. Annual beginning flows."""
    g=1+ret.f(r["real_growth"])/100;b=capital;rows=[];ok=True;rstart=None
    for age in range(r["current_age"],r["end_age"]+1):
        if age==r["retire_age"]:rstart=b
        if age<r["retire_age"]:b+=ret.f(r["annual_contribution"]) if age<stop else 0.
        else:b+=sum(ret.income_at(r,age).values())-sum(ret.spending_at(r,age))
        b+=ret.lump_at(r,age);b-=costs.get(age,0.)
        if b<-.01:ok=False
        b=max(0.,b)*g
        rows.append(dict(age=age,capital=b))
    # A full-horizon PV incl. optional expenses is compared separately against conservative baseline threshold.
    req=ret.f(r["terminal_floor"])
    for a in range(r["end_age"],r["retire_age"]-1,-1):
        req=max(0.,sum(ret.spending_at(r,a))-sum(ret.income_at(r,a).values())+costs.get(a,0.)-ret.lump_at(r,a)+req/g)
    target=max(req,ret.target_at(r,r["retire_age"])["target"])
    return dict(rows=rows,terminal=b,funded=ok and b>=ret.f(r["terminal_floor"])-.01 and rstart>=target-.01,start=rstart,target=target,
                peak_age=max(rows,key=lambda q:q["capital"])["age"])
def simulate(p,r,capital,today,m=None,s=None,paths=ret.PATHS):
    rp,out,z=scenario_inputs(p,r,today,m,s);capital=ret.f(capital)
    d=ret.returns(rp,paths)
    baseline=ret.run(rp,capital,d,paths=paths)
    planned=ret.run(rp,capital,d,paths=paths,extra_outflows=out)
    glide=ret.run(rp,capital,d,paths=paths,extra_outflows=out,stop_contributions_age=min(p["peak_age"],rp["retire_age"]))
    det=deterministic(rp,capital,out,min(p["peak_age"],rp["retire_age"]))
    candidate=next((a for a in range(rp["current_age"],rp["retire_age"]+1) if deterministic(rp,capital,out,a)["funded"]),None)
    return dict(baseline=baseline,planned=planned,glide=glide,det=det,candidate=candidate,floor=rp["terminal_floor"],schedule=z,
                outflows=out,goal=float(rp["survival_goal"])/100)
