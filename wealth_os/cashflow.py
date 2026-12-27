"""V0.8.0 Phase 2.3: coarse-grained monthly cash flow and sinking-fund scenarios.
No bank calls, tax calculation, loan execution, or automatic cash bookings.
"""
from copy import deepcopy
from datetime import date,timedelta
from decimal import Decimal as D, ROUND_CEILING
from .ledger import ZERO,num,day,clean_text,commit,uid,budget_summary,replay

DETAIL_KEYS={"fixed_living","fixed_other","dividend","bond","other_passive"}
KINDS=("所得稅／房屋地價稅","保險費","房屋維修","車輛費用","家庭活動","醫療長照","其他")
STATUSES=("待支付","已支付","取消")

def month_shift(month,n):
    d=date.fromisoformat(day(month+"-01"));i=d.year*12+d.month-1+n
    return f"{i//12:04d}-{i%12+1:02d}"

def state(m):
    return deepcopy(m.get("cashflow_plan",{"items":[]}))

def validate_detail(b):
    if "cashflow_detail" not in b:return
    x=b["cashflow_detail"]
    if not isinstance(x,dict) or set(x)!=DETAIL_KEYS:raise ValueError("收支拆分欄位錯誤")
    v={k:num(x[k],k) for k in DETAIL_KEYS}
    if v["fixed_living"]>num(b["living"]) or v["fixed_other"]>num(b["other_expense"]):
        raise ValueError("固定支出拆分不得超過原月度支出")
    if sum((v[k] for k in ("dividend","bond","other_passive")),ZERO)>num(b["other_income"]):
        raise ValueError("被動收入拆分不得超過原其他收入")

def validate_cashflow(m):
    for b in m["budgets"]+m["actuals"]:validate_detail(b)
    if "cashflow_plan" not in m:return
    p=m["cashflow_plan"]
    if not isinstance(p,dict) or set(p)!={"items"} or not isinstance(p["items"],list) or len(p["items"])>200:
        raise ValueError("年度預留清單格式錯誤或超過 200 筆")
    seen=set();names=set()
    for x in p["items"]:
        if not isinstance(x,dict) or set(x)!={"id","name","kind","due","amount","reserved","bank_id","status","note"}:raise ValueError("年度項目欄位錯誤")
        k=clean_text(x["id"],"項目 ID");name=clean_text(x["name"],"項目名稱")
        if k in seen:raise ValueError("重複年度項目 ID")
        seen.add(k);day(x["due"])
        if not "1900-01-01"<=x["due"]<="2200-12-31":raise ValueError("到期日超出支援範圍")
        nk=(name,x["due"])
        if nk in names:raise ValueError("同名同日年度項目重複")
        names.add(nk)
        if x["kind"] not in KINDS or x["status"] not in STATUSES:raise ValueError("年度項目分類或狀態錯誤")
        a=num(x["amount"],positive=True);r=num(x["reserved"])
        clean_text(x["bank_id"],"活存 ID",False);clean_text(x["note"],"備註",False,500)
        if r>a:raise ValueError("預留餘額不可超過帳單金額")
        if r and not x["bank_id"]:raise ValueError("已有專款需連結既有銀行活存")
        if x["status"]!="待支付" and r:raise ValueError("已支付或取消項目須先解除預留（不會自動記帳）")

def save_month(m,basis,row,confirmed=False):
    if confirmed is not True:raise ValueError("須人工核對本月收支及分類不重複")
    if basis not in ("budget","actual"):raise ValueError("不支援的收支基準")
    b=deepcopy(row)
    from .ledger import upsert
    return upsert(m,"budgets" if basis=="budget" else "actuals",b,["month"])

def save_item(m,row,confirmed=False):
    if confirmed is not True:raise ValueError("須確認專款未與里程碑或其他帳單重複")
    p=state(m);x=deepcopy(row);x.setdefault("id",uid())
    p["items"]=[a for a in p["items"] if a["id"]!=x["id"]]+[x]
    # Validate before inspecting data; keep a later bank movement possible, but flag any resulting deficit.
    n=commit(m,"儲存年度大額支出專款（僅規劃）",lambda n:n.update(cashflow_plan=p),x["id"])
    from .household import household_summary
    summary=reserve_summary(n,x["due"],household_summary(n))
    if summary["bank_issues"]:raise ValueError("年度專款超過對應活存餘額或活存不存在")
    return n

def remove_item(m,ident):
    p=state(m)
    if not any(x["id"]==ident for x in p["items"]):raise ValueError("年度項目不存在")
    p["items"]=[x for x in p["items"] if x["id"]!=ident]
    return commit(m,"移除年度專款（不刪現金異動）",lambda n:n.update(cashflow_plan=p),ident)

def reserve_summary(m,today,h):
    t=date.fromisoformat(day(today));until=t+timedelta(days=365)
    bank={a["id"]:a["marked_value"] for a in h["assets"] if a["kind"]=="銀行活存"}
    held={};rows=[];amount=ZERO;reserved=ZERO;gap=ZERO;monthly=ZERO;due60=ZERO;overdue=ZERO
    for x in sorted(state(m)["items"],key=lambda x:x["due"]):
        date_=date.fromisoformat(x["due"]);active=x["status"]=="待支付"
        a=num(x["amount"]);r=num(x["reserved"]) if active else ZERO
        g=a-r if active else ZERO
        days=(date_-t).days
        # Count remaining monthly contribution opportunities, including the current month.
        months=max(1,(date_.year-t.year)*12+date_.month-t.month+1)
        near=active and date_<=until
        need=(g/months).quantize(D("1"),rounding=ROUND_CEILING) if near else ZERO
        rows.append(dict(x,days=days,gap=g,monthly_need=need,progress=r/a,near=near))
        if not active:continue
        reserved+=r
        if r:held[x["bank_id"]]=held.get(x["bank_id"],ZERO)+r
        if near:amount+=a;gap+=g;monthly+=need
        if days<=60:due60+=g
        if days<0:overdue+=g
    issues=[k for k,v in held.items() if k not in bank or v>bank[k]]
    return dict(items=rows,reserved=reserved,amount=amount,gap=gap,monthly=monthly,annual_average=amount/12,
                due60=due60,overdue=overdue,bank_issues=issues,configured="cashflow_plan" in m)

def monthly_metrics(b):
    """Raw enrolled month only. Never adds projected dividends, premiums or current loans to past month."""
    if b is None:return None
    s=budget_summary(b);x=b.get("cashflow_detail")
    salary=num(b["salary"]);rent=num(b["rent"]);other=num(b["other_income"])
    living=num(b["living"]);other_expense=num(b["other_expense"]);debt=num(b["debt_service"]);reserve=num(b["annual_reserve"])
    cash_net=s["remaining"]+reserve
    # Absent split is unknown, not permission to invent dividends or fixed spend.
    passive=(rent+sum((num(x[k]) for k in ("dividend","bond","other_passive")),ZERO)) if x is not None else (rent if other==0 else None)
    fixed=(num(x["fixed_living"])+num(x["fixed_other"])) if x is not None else None
    variable=living+other_expense-fixed if fixed is not None else None
    essential=None if fixed is None else fixed+debt+reserve
    return dict(month=b["month"],income=s["income"],salary=salary,rent=rent,other_income=other,
                living=living,other_expense=other_expense,debt=debt,reserve=reserve,expense=s["expense"],
                cash_net=cash_net,remaining=s["remaining"],sr=s["savings_rate"],
                dti=debt/s["income"] if s["income"]>0 else None,
                passive=passive,fixed=fixed,variable=variable,essential=essential,
                pcr=passive/essential if passive is not None and essential else None,
                detail=x is not None)

def row_for(m,month,basis):
    if basis not in ("budget","actual"):raise ValueError("收支基準無效")
    day(month+"-01")
    return next((b for b in m["budgets" if basis=="budget" else "actuals"] if b["month"]==month),None)

def trend(m,today):
    cur=day(today)[:7];months=[month_shift(cur,-i) for i in range(12,0,-1)]
    rows=[dict(month=mo,actual=monthly_metrics(row_for(m,mo,"actual")),budget=monthly_metrics(row_for(m,mo,"budget"))) for mo in months]
    actual=[r["actual"] for r in rows if r["actual"] is not None]
    inc=sum((x["income"] for x in actual),ZERO);remaining=sum((x["remaining"] for x in actual),ZERO)
    debt=sum((x["debt"] for x in actual),ZERO)
    full=len(actual)==12
    # trailing coverage, not arithmetic mean of ratios. Missing details are never interpolated.
    pcr=None
    if full and all(x["passive"] is not None and x["essential"] is not None for x in actual):
        den=sum((x["essential"] for x in actual),ZERO)
        if den>0:pcr=sum((x["passive"] for x in actual),ZERO)/den
    return dict(rows=rows,n=len(actual),full=full,mean_income=inc/12 if full else None,
                mean_remaining=remaining/12 if full else None,sr=remaining/inc if full and inc>0 else None,
                dti=debt/inc if full and inc>0 else None,pcr=pcr)

def gate(m,today,basis,month,flow,debt_gap,annual_gap):
    """Current-period policy rules and last two completed actual months only."""
    flags=[]
    def add(level,message):flags.append(dict(level=level,message=message))
    cur=day(today)[:7];latest=monthly_metrics(row_for(m,month_shift(cur,-1),"actual"))
    prior=monthly_metrics(row_for(m,month_shift(cur,-2),"actual"))
    if latest and prior and latest["remaining"]<0 and prior["remaining"]<0:
        add("danger","最近連續兩個完整月的預留後餘裕為負")
    # Current/last complete period only; don't apply a historical month to today's eligibility.
    current=(basis=="budget" and month==cur) or (basis=="actual" and month==month_shift(cur,-1))
    if current and flow:
        inc=flow["income"];debt=flow["debt"]+(debt_gap or ZERO)
        remain=flow["remaining"]-(debt_gap or ZERO)-(annual_gap or ZERO)
        if inc>0:
            ratio=debt/inc;sr=remain/inc
            if ratio>D(".4"):add("danger","本期負債收支比高於 40% 示範門檻")
            elif ratio>D(".3"):add("warning","本期負債收支比高於 30% 示範門檻")
            if sr<D(".2"):add("warning","本期預留後儲蓄率低於 20% 示範門檻")
            elif sr<D(".3"):add("warning","本期預留後儲蓄率介於 20% 與 30% 之間，未達綠燈目標")
        else:add("unknown","本期收入為零，無法計算比率")
    return flags

def debt_summary(m,today,fresh_days=30):
    t=date.fromisoformat(day(today));rows=[]
    for l in m["loans"]:
        b=num(l["balance"]);rate=num(l["rate"])
        if not b:continue
        due=l.get("maturity")
        delta=(date.fromisoformat(due)-t).days if due else None
        rows.append(dict(id=l["id"],name=l["name"],kind=l["kind"],balance=b,rate=rate,monthly=num(l["monthly"]),
                         annual_interest=b*rate/100,days_left=delta,maturity=due,
                         fresh=0<=(t-date.fromisoformat(l["date"])).days<=fresh_days,
                         band="高利率帶" if rate>=D("3.5") else "低利率帶" if rate<D("2.5") else "中利率帶"))
    principal=sum((l["balance"] for l in rows),ZERO)
    interest=sum((l["annual_interest"] for l in rows),ZERO)
    return dict(rows=sorted(rows,key=lambda x:-x["rate"]),principal=principal,annual_interest=interest,
                monthly=sum((l["monthly"] for l in rows),ZERO),wacd=interest/principal if principal else None,fresh=all(x["fresh"] for x in rows))

def _amortize(principal,rate,term,style,horizon):
    b=principal;rows=[];i=rate/1200
    payment=(b/term if not i else b*i/(1-(1+i)**(-term))) if style=="本息平均攤還" else None
    for month in range(1,horizon+1):
        interest=b*i if month<=term else ZERO
        if month>=term:pay=b+interest
        elif style=="到期還本／按月付息":pay=interest
        else:pay=min(b+interest,payment)
        b=max(ZERO,b+interest-pay)
        rows.append(dict(month=month,interest=interest,payment=pay,balance=b))
    return rows

def compare_debt(principal,annual_rate,term,style,prepay,fee,horizon,net_return):
    """Equal initial outlay and monthly cash budget. Net wealth difference, not recommendation."""
    p=num(principal,positive=True);rate=num(annual_rate);a=num(prepay);f=num(fee)
    if rate>100 or a>p:raise ValueError("利率或提前還本金額超出範圍")
    if type(term) is not int or type(horizon) is not int or not 1<=term<=600 or not 1<=horizon<=600:raise ValueError("月數須介於 1–600")
    if style not in ("本息平均攤還","到期還本／按月付息"):raise ValueError("貸款模型不支援")
    ret=num(net_return,"假設投資年報酬",minimum=D("-99"))
    if ret>100:raise ValueError("假設年報酬超出範圍")
    growth=(1+ret/100)**(D(1)/12)
    normal=_amortize(p,rate,term,style,horizon);paid=_amortize(p-a,rate,term,style,horizon)
    inv_b=a+f;inv_a=ZERO;out=[]
    for b,c in zip(normal,paid):
        inv_b*=growth;inv_a=inv_a*growth+b["payment"]-c["payment"]
        nw_a=inv_a-c["balance"];nw_b=inv_b-b["balance"]
        out.append(dict(month=b["month"],balance_a=c["balance"],balance_b=b["balance"],investment_a=inv_a,investment_b=inv_b,
                        difference=nw_a-nw_b,payment_a=c["payment"],payment_b=b["payment"]))
    savings=sum((b["interest"]-c["interest"] for b,c in zip(normal,paid)),ZERO)
    return dict(rows=out,interest_saved=savings,fee=f,first_month_relief=normal[0]["payment"]-paid[0]["payment"],**out[-1])

def facts(s):
    return {k:(str(s[k]) if isinstance(s[k],D) else s[k]) for k in ("reserved","amount","gap","monthly","due60","overdue")}

def lifestyle(m,today):
    """Compare each latest 3 completed month to previous 6-month variable-expense average."""
    cur=day(today)[:7]
    data=[monthly_metrics(row_for(m,month_shift(cur,-i),"actual")) for i in range(9,0,-1)]
    if any(x is None or x["variable"] is None for x in data):return dict(available=False,trigger=None)
    base=sum((x["variable"] for x in data[:6]),ZERO)/6
    if base<=0:return dict(available=False,trigger=None)
    changes=[x["variable"]/base-1 for x in data[6:]]
    return dict(available=True,trigger=all(x>=D(".15") for x in changes),base=base,changes=changes)

def demo_case(today):
    """Standalone data, never merges into household ledger."""
    from .ledger import base_model
    t=date.fromisoformat(day(today));cur=t.strftime("%Y-%m")
    m=base_model(today)
    m["assets"]=[dict(id="CFBANK",name="示範家庭活存",kind="銀行活存",value="1500000",date=today,source="虛構")]
    m["loans"]=[dict(id="CFHOME",name="示範房貸",kind="房貸",balance="1800000",rate="2.2",monthly="15000",date=today,collateral="5000000",maturity=(t+timedelta(days=3650)).isoformat()),
                dict(id="CFLOAN",name="示範信貸",kind="信貸",balance="400000",rate="4",monthly="8000",date=today,collateral="0",maturity=(t+timedelta(days=1500)).isoformat())]
    def row(mo,extra=0):
        return dict(month=mo,salary="110000",rent="20000",other_income=str(10000+extra),living="48000",other_expense="7000",debt_service="23000",annual_reserve="20000",
                    cashflow_detail=dict(fixed_living="35000",fixed_other="2000",dividend="8000",bond="1000",other_passive="1000"))
    m["budgets"]=[row(month_shift(cur,-i)) for i in range(12,-1,-1)]
    m["actuals"]=[row(month_shift(cur,-i),30000 if i in (3,9) else 0) for i in range(12,0,-1)]
    m["cashflow_plan"]={"items":[dict(id="CFTAX",name="示範年度稅費",kind=KINDS[0],due=(t+timedelta(days=105)).isoformat(),amount="120000",reserved="70000",bank_id="CFBANK",status="待支付",note="虛構預留，不計算稅額"),
        dict(id="CFINS",name="示範年度保費",kind=KINDS[1],due=(t+timedelta(days=180)).isoformat(),amount="48000",reserved="24000",bank_id="CFBANK",status="待支付",note="虛構保費，不代表保單資料")]}
    from .decision import mark_review
    return mark_review(m,today,True)

def decision_facts(s):
    """Compact deterministic data-only payload (no AI recommendation)."""
    a=facts(s["annual"]);f=s["monthly_metrics"]
    a["month"]=s["month"];a["basis"]=s["basis"];a["annual_gap"]=str(s["annual_gap"])
    a["current_annual_gap"]=None if s["current_annual_gap"] is None else str(s["current_annual_gap"])
    a["month_metrics"]=None if not f else {k:None if f[k] is None else str(f[k]) for k in ("income","remaining","pcr","dti","sr")}
    a["tax_extra_monthly"]=str(s.get("tax",{}).get("extra_monthly",ZERO))
    a["flags"]=[x for x in s["flags"] if x["code"] in ("CASHFLOW","CASHFLOW_POLICY","DEBT","ANNUAL_GAP","ANNUAL_DUE","ANNUAL_OVERDUE","OVERBOOK","TAX")]
    return a
