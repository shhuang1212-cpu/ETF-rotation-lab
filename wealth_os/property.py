"""Phase 2.4 property operations. TWD household shares only; no bank or tax API.
The central assets/loans/monthly ledger remains the sole accounting authority.
"""
from copy import deepcopy
from datetime import date,timedelta
from decimal import Decimal as D
from .ledger import ZERO,num,day,clean_text,commit,uid
from .cashflow import month_shift,state as cashflow_state,row_for

ASSET_KINDS=("自住房產","出租不動產","土地")
USES=("自住","住宅／套房出租","店面／廠房出租","土地／停車場","閒置")
STAGES=("規劃","設計","結構","水電","設備","驗收","完工","取消")
FIELDS=("tax","insurance","management","maintenance","other")
MONTH_FIELDS=("rent_received",*FIELDS,"capex_paid","debt_paid","principal_paid")
def state(m):return deepcopy(m.get("property_plan",{"properties":[],"units":[],"months":[],"projects":[],"receipts":[]}))
def _date(x):
    day(x)
    if not "1900-01-01"<=x<="2200-12-31":raise ValueError("日期超出支援範圍")
    return x
def _row(x,fields):
    if not isinstance(x,dict) or set(x)!=set(fields.split()):raise ValueError("物業資料欄位格式錯誤")
def _text(x,required=True):return clean_text(x,"物業文字欄位",required,200)
def _unique(rows,k):
    if len({x[k] for x in rows})!=len(rows):raise ValueError("物業識別碼或連結重複")

def validate_property(m):
    if "property_plan" not in m:return
    p=m["property_plan"]
    if not isinstance(p,dict) or set(p)!={"properties","units","months","projects","receipts"}:raise ValueError("物業規劃格式錯誤")
    bounds={"properties":100,"units":500,"months":3600,"projects":200,"receipts":3600}
    for k,n in bounds.items():
        if not isinstance(p[k],list) or len(p[k])>n or any(not isinstance(x,dict) for x in p[k]):raise ValueError("物業資料格式或筆數超限")
    assets={a["id"]:a for a in m["assets"] if a["kind"] in ASSET_KINDS}
    loans={l["id"]:l for l in m["loans"] if l["kind"]=="房貸"}
    used=set();funds={x["id"]:x for x in cashflow_state(m)["items"]};seen_funds=set()
    for x in p["properties"]:
        _row(x,"asset_id use loan_ids verified as_of initial_equity tax insurance management maintenance other vacancy_pct reserve_pct appreciation_pct repair_fund_id note")
        if _text(x["asset_id"]) not in assets:raise ValueError("物業須指向既有不動產資產；有連結時不可刪除／改類別")
        if x["use"] not in USES:raise ValueError("物業用途錯誤")
        if assets[x["asset_id"]]["kind"]=="自住房產" and x["use"]!="自住":raise ValueError("自住房產用途與總帳分類不符")
        if x["use"]=="自住" and assets[x["asset_id"]]["kind"]!="自住房產":raise ValueError("自住用途須連結自住房產類別")
        if type(x["verified"]) is not bool:raise ValueError("需人工確認資料完整性")
        if not isinstance(x["loan_ids"],list) or any(not isinstance(l,str) or l not in loans or l in used for l in x["loan_ids"]):raise ValueError("房貸須存在且不可跨物業重複歸屬")
        if len(set(x["loan_ids"]))!=len(x["loan_ids"]):raise ValueError("同物業房貸重複")
        used.update(x["loan_ids"])
        if x["repair_fund_id"]:
            if x["repair_fund_id"] not in funds or x["repair_fund_id"] in seen_funds or funds[x["repair_fund_id"]]["kind"]!="房屋維修":raise ValueError("修繕水庫須連結獨立房屋維修年度專款")
            seen_funds.add(x["repair_fund_id"])
        _date(x["as_of"]);_text(x["note"],False)
        for k in ("initial_equity",*FIELDS):num(x[k],k)
        for k in ("vacancy_pct","reserve_pct"):
            if num(x[k],k)>100:raise ValueError("空置率／修繕提撥率須為 0–100%")
        if num(x["appreciation_pct"],minimum=D("-99"))>100:raise ValueError("增值假設超出範圍")
    _unique(p["properties"],"asset_id")
    props={x["asset_id"]:x for x in p["properties"]}
    for x in p["units"]:
        _row(x,"id asset_id name potential_rent start end contract_rent due_day")
        _text(x["id"]);_text(x["name"])
        if x["asset_id"] not in props or props[x["asset_id"]]["use"] in ("自住","閒置"):raise ValueError("出租單位須歸屬已設定的出租物業")
        num(x["potential_rent"],positive=True);n=num(x["contract_rent"])
        if type(x["due_day"]) is not int or not 1<=x["due_day"]<=28:raise ValueError("約定繳租日須為 1–28")
        if bool(x["start"])!=bool(x["end"]):raise ValueError("租期開始及結束須同時登記")
        if x["start"]:
            if _date(x["start"])>_date(x["end"]) or n<=0:raise ValueError("租期或租金錯誤")
        elif n:raise ValueError("未有租約不得填合約租金")
    _unique(p["units"],"id")
    if len({(x["asset_id"],x["name"].strip()) for x in p["units"]})!=len(p["units"]):raise ValueError("同物業單位名稱重複")
    for x in p["months"]:
        _row(x,"asset_id month rent_received tax insurance management maintenance other capex_paid debt_paid principal_paid")
        if x["asset_id"] not in props:raise ValueError("月結須連結物業")
        _date(x["month"]+"-01")
        for k in MONTH_FIELDS:num(x[k],k)
        if num(x["principal_paid"])>num(x["debt_paid"]):raise ValueError("本金不可超過本息支出")
        if props[x["asset_id"]]["use"] in ("自住","閒置") and num(x["rent_received"]):raise ValueError("非出租用途不可登記租金；請保留出租物業歷史")
    if len({(x["asset_id"],x["month"]) for x in p["months"]})!=len(p["months"]):raise ValueError("物業同月月結重複")
    unit_ids={u["id"] for u in p["units"]}
    for x in p["receipts"]:
        _row(x,"unit_id month amount")
        if x["unit_id"] not in unit_ids:raise ValueError("收租對帳須連結出租單位")
        _date(x["month"]+"-01");num(x["amount"])
    if len({(x["unit_id"],x["month"]) for x in p["receipts"]})!=len(p["receipts"]):raise ValueError("同單位同月收租重複")
    for x in p["projects"]:
        _row(x,"id asset_id name budget due stage fund_id lines incremental_noi note")
        _text(x["id"]);_text(x["name"]);_text(x["note"],False)
        if x["asset_id"] not in props:raise ValueError("專案須指向已設定物業")
        num(x["budget"],positive=True);num(x["incremental_noi"],minimum=D("-1e15"));_date(x["due"])
        if x["stage"] not in STAGES:raise ValueError("工程節點錯誤")
        if x["fund_id"]:
            if x["fund_id"] not in funds or x["fund_id"] in seen_funds:raise ValueError("工程專款須存在且不可跨專案重複認領")
            if funds[x["fund_id"]]["kind"]!="房屋維修":raise ValueError("工程專案須連結房屋維修類年度專款")
            seen_funds.add(x["fund_id"])
        if not isinstance(x["lines"],list) or len(x["lines"])>200:raise ValueError("工程明細格式或筆數超限")
        names=set()
        for y in x["lines"]:
            _row(y,"name estimate spent")
            n=_text(y["name"])
            if n in names:raise ValueError("同專案工項重複")
            names.add(n);num(y["estimate"]);num(y["spent"])
    _unique(p["projects"],"id")

def save(m,kind,row,confirmed=False):
    if confirmed is not True:raise ValueError("須核對虛構資料及總帳一致性")
    keys={"properties":("asset_id",),"units":("id",),"months":("asset_id","month"),"projects":("id",),"receipts":("unit_id","month")}
    if kind not in keys:raise ValueError("不支援的物業記錄")
    p=state(m);x=deepcopy(row)
    if kind in ("units","projects"):x.setdefault("id",uid())
    ks=keys[kind]
    p[kind]=[r for r in p[kind] if tuple(r[k] for k in ks)!=tuple(x[k] for k in ks)]+[x]
    return commit(m,"更新物業規劃／營運記錄（非銀行交易）",lambda n:n.update(property_plan=p),str(tuple(x[k] for k in ks)))

def remove(m,kind,key,confirmed=False):
    if confirmed is not True:raise ValueError("須確認刪除")
    keys={"properties":("asset_id",),"units":("id",),"months":("asset_id","month"),"projects":("id",),"receipts":("unit_id","month")}
    if kind not in keys:raise ValueError("不支援的物業記錄")
    p=state(m);old=len(p[kind]);p[kind]=[x for x in p[kind] if tuple(x[k] for k in keys[kind])!=tuple(key)]
    if len(p[kind])==old:raise ValueError("資料不存在")
    return commit(m,"移除物業記錄（保留總帳）",lambda n:n.update(property_plan=p),str(key))

def _fresh(today,when,days):return 0<=(date.fromisoformat(today)-date.fromisoformat(when)).days<=days
def monthly(row):
    rent=num(row["rent_received"]);op=sum((num(row[k]) for k in FIELDS),ZERO);debt=num(row["debt_paid"]);capex=num(row["capex_paid"])
    return dict(month=row["month"],rent=rent,opex=op,noi=rent-op,capex=capex,debt=debt,principal=num(row["principal_paid"]),net=rent-op-capex-debt)

def project_calc(x,funds,today):
    budget=num(x["budget"]);spent=sum((num(y["spent"]) for y in x["lines"]),ZERO)
    forecast=sum((max(num(y["spent"]),num(y["estimate"])) for y in x["lines"]),ZERO) if x["lines"] else None
    active=x["stage"] not in ("完工","取消")
    remaining=max(ZERO,forecast-spent) if forecast is not None else None
    # Unallocated budget stays committed until user confirms completion/cancellation.
    obligation=max(ZERO,max(budget,forecast or ZERO)-spent) if active else ZERO
    item=funds.get(x["fund_id"]);reserved=num(item["reserved"]) if item and item["status"]=="待支付" else ZERO
    gap=max(ZERO,obligation-reserved)
    # Only the annual plan's near-term unpaid amount is already captured by global risk reserve.
    near_fund_gap=max(ZERO,num(item["amount"])-reserved) if item and item["status"]=="待支付" and item["due"]<=(date.fromisoformat(today)+timedelta(days=365)).isoformat() else ZERO
    extra_gap=max(ZERO,gap-near_fund_gap)
    days=(date.fromisoformat(x["due"])-date.fromisoformat(today)).days
    return dict(id=x["id"],name=x["name"],asset_id=x["asset_id"],stage=x["stage"],due=x["due"],days=days,budget=budget,spent=spent,
                forecast=forecast,remaining=remaining,obligation=obligation,reserved=reserved,gap=gap,extra_gap=extra_gap,active=active,
                overspend=None if forecast is None else (forecast-budget)/budget,
                progress=spent/budget,incremental_noi=num(x["incremental_noi"],minimum=D("-1e15")),fund_id=x["fund_id"])

def snapshot(m,today,month=None,fresh_days=30,basis="budget"):
    """Only registered gross property shares and mortgages. Unknown never treated as verified zero."""
    day(today);month=month or today[:7];day(month+"-01")
    p=state(m);props={x["asset_id"]:x for x in p["properties"]};loans={l["id"]:l for l in m["loans"]}
    assets=[a for a in m["assets"] if a["kind"] in ASSET_KINDS]
    funds={x["id"]:x for x in cashflow_state(m)["items"]}
    projects=[project_calc(x,funds,today) for x in p["projects"]]
    rows=[];flags=[];leases=[]
    def flag(level,message):flags.append(dict(level=level,message=message))
    for a in assets:
        ident=a["id"];x=props.get(ident);value=num(a["value"])
        if x is None:
            rows.append(dict(id=ident,name=a["name"],kind=a["kind"],value=value,configured=False,verified=False,use=None,equity=None,debt=None))
            if "property_plan" in m:flag("unknown",f'{a["name"]} 尚未設定用途與房貸歸屬')
            continue
        ll=[loans[k] for k in x["loan_ids"]];debt=sum((num(l["balance"]) for l in ll),ZERO);annual_debt=sum((num(l["monthly"])*12 for l in ll),ZERO)
        interest=sum((num(l["balance"])*num(l["rate"])/100 for l in ll),ZERO)
        unit=[u for u in p["units"] if u["asset_id"]==ident];rental=x["use"] not in ("自住","閒置")
        verified=x["verified"] and _fresh(today,x["as_of"],fresh_days) and _fresh(today,a["date"],fresh_days) and all(_fresh(today,l["date"],fresh_days) for l in ll)
        if rental and not unit:verified=False
        if not verified:flag("unknown",f'{a["name"]} 估值／貸款／營運完整性待核對')
        active=[u for u in unit if u["start"] and u["start"]<=today<=u["end"]]
        for u in unit:
            until=(date.fromisoformat(u["end"])-date.fromisoformat(today)).days if u["end"] else None
            leases.append(dict(u,property=a["name"],active=u in active,days=until))
            if until is not None and 0<=until<=60:flag("warning",f'{a["name"]}／{u["name"]} 租約 {until} 天內到期')
            if until is not None and until < -45:flag("warning",f'{a["name"]}／{u["name"]} 已登記租約逾期超過 45 天；核對空置或續約')
        gpr=sum((num(u["potential_rent"])*12 for u in unit),ZERO)
        occupancy=D(len(active))/len(unit) if unit else None
        rent=gpr*(1-num(x["vacancy_pct"])/100)
        op=sum((num(x[k]) for k in FIELDS),ZERO);noi=rent-op;reserve=rent*num(x["reserve_pct"])/100
        adjusted=noi-reserve;net=adjusted-annual_debt;equity=value-debt
        # Approximate current annual interest, principal paid inferred only if service covers it.
        principal=min(debt,max(ZERO,annual_debt-interest))
        initial=num(x["initial_equity"])
        cap=noi/value if rental and value>0 else None
        coc=net/initial if rental and initial>0 else None
        roe=(net+principal+value*num(x["appreciation_pct"],minimum=D("-99"))/100)/equity if rental and equity>0 else None
        if rental and verified and net<0:flag("warning",f'{a["name"]} 預留後年度現金流為負')
        if rental and occupancy is not None and occupancy<D(".9"):flag("warning",f'{a["name"]} 登記單位出租率未達 90%')
        if equity<=0:flag("danger",f'{a["name"]} 登記權益為零或負值')
        repair=funds.get(x["repair_fund_id"])
        repair_reserved=num(repair["reserved"]) if repair and repair["status"]=="待支付" else None
        repair_target=(op+annual_debt)/2
        if rental and repair_target>0 and repair_reserved is None:flag("unknown",f'{a["name"]} 尚未核對修繕專款水位')
        if rental and repair_target>0 and repair_reserved is not None and repair_reserved<repair_target:flag("warning",f'{a["name"]} 修繕水庫未達六個月營運及房貸示範目標')
        rows.append(dict(id=ident,name=a["name"],kind=a["kind"],repair_reserved=repair_reserved,repair_target=repair_target,configured=True,verified=verified,use=x["use"],value=value,debt=debt,equity=equity,annual_debt=annual_debt,
                         interest=interest,principal=principal,units=len(unit),occupied=len(active),occupancy=occupancy,rental=rental,
                         gpr=gpr,rent=rent,opex=op,noi=noi,reserve=reserve,adjusted_noi=adjusted,net=net,cap=cap,coc=coc,roe=roe))
    for x in projects:
        if not x["active"]:continue
        if x["forecast"] is None:flag("unknown",x["name"]+" 尚無工程明細")
        if x["overspend"] is not None and x["overspend"]>D(".15"):flag("danger",x["name"]+" 預估超支超過 15%")
        elif x["overspend"] is not None and x["overspend"]>D(".05"):flag("warning",x["name"]+" 預估超支超過 5%")
        if x["gap"]>0 and x["days"]<=365:flag("danger" if x["days"]<=60 else "warning",x["name"]+" 一年內工程承諾尚有專款缺口")
        item=funds.get(x["fund_id"])
        if item and item["status"]=="待支付" and item["due"]>x["due"] and x["gap"]>0:flag("warning",x["name"]+" 專款到期日晚於工程資金需求日")
        if x["days"]<0:flag("warning",x["name"]+" 預計完工日已過")
        if x["budget"]>=1000000:flag("warning",x["name"]+" 百萬元以上專案，列入未來委員會審議")
    registered=sum((r["value"] for r in rows),ZERO);mapped=all(r["configured"] and r["verified"] for r in rows)
    used_loans={k for x in p["properties"] for k in x["loan_ids"]}
    unmapped=[l["name"] for l in m["loans"] if l["kind"]=="房貸" and num(l["balance"])>0 and l["id"] not in used_loans]
    if unmapped:
        mapped=False
        if "property_plan" in m:flag("unknown","仍有房貸未歸屬物業，無法確認合計權益")
    # No claim of total equity if mortgage attribution incomplete or stale.
    equity=sum((r["equity"] for r in rows),ZERO) if mapped else None
    rentals=[r for r in rows if r.get("rental")];units=sum(r["units"] for r in rentals)
    net=sum((r["net"] for r in rentals),ZERO) if mapped else None
    initial=sum((num(props[r["id"]]["initial_equity"]) for r in rentals),ZERO)
    coc=net/initial if net is not None and initial>0 and all(num(props[r["id"]]["initial_equity"])>0 for r in rentals) else None
    expected=sum((r["adjusted_noi"] for r in rentals),ZERO)/12 if mapped else None
    # Household rent is net of operating expenses, before loan service and separate reserves.
    pre_reserve=sum((r["noi"] for r in rentals),ZERO)/12 if mapped else None
    reserve=sum((r["reserve"] for r in rentals),ZERO)/12 if mapped else None
    records={ (x["asset_id"],x["month"]):monthly(x) for x in p["months"]}
    history=[]
    for i in range(12,0,-1):
        mo=month_shift(today[:7],-i)
        vals=[records.get((r["id"],mo)) for r in rentals]
        complete=bool(rentals) and all(v is not None for v in vals)
        history.append(dict(month=mo,complete=complete,**{k:sum((v[k] for v in vals),ZERO) if complete else None for k in ("rent","opex","noi","capex","debt","net")}))
    actual=next((x for x in history if x["month"]==month),None)
    if actual is None and month<=today[:7]:
        vals=[records.get((r["id"],month)) for r in rentals]
        actual={"complete":bool(rentals) and all(v is not None for v in vals)}
        actual["noi"]=sum((v["noi"] for v in vals),ZERO) if actual["complete"] else None
    household=row_for(m,month,basis)
    household_rent=num(household["rent"]) if household else None
    reference=pre_reserve if basis=="budget" and month==today[:7] else actual["noi"] if basis=="actual" and mapped and actual and actual["complete"] else None
    # Don't infer a mismatch from a forecast; compare actual before debt/CapEx only.
    if "property_plan" in m and basis=="actual" and reference is not None and household_rent is not None and reference!=household_rent:
        flag("warning","所選月租金營運淨額與家庭月結不同，需人工核對修繕及租金口徑")
    collected={(x["unit_id"],x["month"]):num(x["amount"]) for x in p["receipts"]}
    t=date.fromisoformat(today);last=month_shift(month,1)+"-01";end=(date.fromisoformat(last)-timedelta(days=1)).isoformat()
    for u in leases:
        whole=bool(u["start"] and u["start"]<=month+"-01" and u["end"]>=end)
        received=collected.get((u["id"],month))
        due=month+f'-{u["due_day"]:02d}'
        u["received"]=received;u["expected"]=num(u["contract_rent"]) if whole else None
        u["payment_status"]=("待核對" if received is None or not whole else "已登記足額" if received>=u["expected"] else "已核對未足額" if today>due else "未到期／部分收款")
        if whole and month==today[:7] and today>due and received is not None and received<u["expected"]:flag("warning",u["property"]+"／"+u["name"]+" 當月已核對收款不足")
    for r in rentals:
        u=[x for x in leases if x["asset_id"]==r["id"]]
        booked=records.get((r["id"],month))
        if booked is not None and u and all(x["received"] is not None for x in u):
            if sum((x["received"] for x in u),ZERO)!=booked["rent"]:
                flag("warning",r["name"]+" 單位收款合計與物業月結不同，須核對")
    return dict(configured="property_plan" in m,rows=rows,projects=projects,leases=leases,flags=flags,mapped=mapped,
                gross=registered,equity=equity,annual_net=net,coc=coc,occupancy=D(sum(r["occupied"] for r in rentals))/units if units else None,
                expected_rent=pre_reserve,monthly_reserve=reserve,after_reserve_rent=expected,history=history,reference=reference,household_rent=household_rent,
                project_budget=sum((x["budget"] for x in projects if x["active"]),ZERO),
                project_spent=sum((x["spent"] for x in projects if x["active"]),ZERO),
                project_gap=sum((x["gap"] for x in projects if x["active"] and x["days"]<=365),ZERO),
                project_extra_gap=sum((x["extra_gap"] for x in projects if x["active"] and x["days"]<=365),ZERO))

def project_scenario(cost,incremental_noi,years,overrun=0,delay=0,utilization=100):
    cost=num(cost,positive=True);income=num(incremental_noi,minimum=D("-1e15"));over=num(overrun);util=num(utilization)
    if type(years) is not int or not 1<=years<=40 or type(delay) is not int or not 0<=delay<=12 or over>100 or util>100:raise ValueError("專案情境參數超出範圍")
    cost*=1+over/100;flow=income*util/100
    flows=[-cost]+[flow*(D(12-delay)/12 if i==1 else 1) for i in range(1,years+1)]
    def npv(r):return sum((v/(1+r)**i for i,v in enumerate(flows)),ZERO)
    irr=None
    if flow>0:
        lo,hi=D("-.999"),D("100")
        if npv(lo)>=0>=npv(hi):
            for _ in range(100):
                mid=(lo+hi)/2
                if npv(mid)>0:lo=mid
                else:hi=mid
            irr=(lo+hi)/2
    return dict(cost=cost,income=flow,payback=cost/flow+D(delay)/12 if flow>0 else None,irr=irr,net=sum(flows,ZERO))

def compare_hold(value,debt,annual_noi,annual_interest,annual_principal,sell_cost_now,sell_cost_future_pct,annual_growth,etf_return,years):
    """Same initial property: sell now versus hold and sell at horizon. No tax-rate inference."""
    v=num(value,positive=True);d=num(debt);noi=num(annual_noi,minimum=D("-1e15"));interest=num(annual_interest);principal=num(annual_principal)
    costs=num(sell_cost_now);future=num(sell_cost_future_pct);g=num(annual_growth,minimum=D("-99"))/100;r=num(etf_return,minimum=D("-99"))/100
    if future>100 or g>1 or r>1 or type(years) is not int or not 1<=years<=40 or costs+d>v:raise ValueError("出售淨額或情境參數無效")
    if d==0 and (interest or principal):raise ValueError("無房貸時不能設定利息或本金支出")
    initial=v-d-costs;hold_cash=ZERO;lines=[]
    # Interest proportional to beginning-year unpaid debt; end-year principal capped.
    current=d
    for y in range(1,years+1):
        i=interest*current/d if d else ZERO;p=min(current,principal);current-=p
        hold_cash=hold_cash*(1+r)+noi-i-p
        hold_value=v*(1+g)**y
        hold=hold_value*(1-future/100)-current+hold_cash
        sell=initial*(1+r)**y
        lines.append(dict(year=y,hold=hold,sell=sell,debt=current,hold_cash=hold_cash,difference=hold-sell))
    return dict(initial=initial,rows=lines,**lines[-1])

def facts(s):
    return {k:None if s[k] is None else str(s[k]) for k in ("gross","equity","annual_net","coc","occupancy","expected_rent","monthly_reserve","project_gap","project_extra_gap")}|{"flags":s["flags"],"mapped":s["mapped"],"configured":s["configured"]}

def demo_case(today):
    """Isolated, fictional examples for rental units, parking land and home."""
    from .ledger import base_model
    t=date.fromisoformat(day(today));m=base_model(today)
    m["assets"]=[dict(id=i,name=n,kind=k,value=str(v),date=today,source="虛構估值") for i,n,k,v in [
       ("REHOME","示範自住房","自住房產",6000000),("RERENT","示範收租住宅","出租不動產",8000000),
       ("RELAND","示範土地停車場","土地",3000000),("REBANK","示範現金","銀行活存",2000000)]]
    m["loans"]=[dict(id=i,name=n,kind="房貸",balance=str(v),rate=r,monthly=str(pay),date=today,collateral=str(c)) for i,n,v,r,pay,c in [
       ("REHLOAN","示範自住房貸",2000000,"2.2",18000,6000000),("RERLOAN","示範出租房貸",3000000,"2.5",24000,8000000)]]
    def prop(i,use,loan,initial,tax,ins,mgmt,maint,other,vac,res,repair=""):
        return dict(asset_id=i,use=use,loan_ids=loan,verified=True,as_of=today,initial_equity=str(initial),tax=str(tax),
                    insurance=str(ins),management=str(mgmt),maintenance=str(maint),other=str(other),vacancy_pct=str(vac),
                    reserve_pct=str(res),appreciation_pct="2",repair_fund_id=repair,note="虛構測試")
    def unit(i,aid,name,potential,occupied,remaining):
        return dict(id=i,asset_id=aid,name=name,potential_rent=str(potential),contract_rent=str(potential if occupied else 0),
                    start=(t-timedelta(days=365)).isoformat() if occupied else "",end=(t+timedelta(days=remaining)).isoformat() if occupied else "",due_day=5)
    props=[prop("REHOME","自住",["REHLOAN"],3000000,15000,5000,0,20000,0,0,0),
           prop("RERENT","住宅／套房出租",["RERLOAN"],3000000,24000,6000,36000,18000,6000,10,8,"REREPAIR"),
           prop("RELAND","土地／停車場",[],1500000,10000,3000,12000,6000,3000,15,10)]
    units=[unit("U"+str(i),"RERENT",f"套房 {i}",15000,i<=3,35 if i==1 else 180) for i in range(1,5)]
    units += [unit("P"+str(i),"RELAND",f"車位 {i}",2500,i<=6,180) for i in range(1,8)]
    mo=today[:7]
    months=[]
    for i in range(12,0,-1):
        for aid,rent,tax,ins,mgmt,maint,other,capex,debt,principal in [
          ("RERENT",45000 if i%3 else 60000,2000,500,3000,1500,500,15000 if i==4 else 0,24000,18000),
          ("RELAND",15000,800,250,1000,500,250,0,0,0)]:
            months.append(dict(asset_id=aid,month=month_shift(mo,-i),rent_received=str(rent),tax=str(tax),insurance=str(ins),management=str(mgmt),
                   maintenance=str(maint),other=str(other),capex_paid=str(capex),debt_paid=str(debt),principal_paid=str(principal)))
    m["cashflow_plan"]={"items":[dict(id="REREPAIR",name="示範套房修繕水庫",kind="房屋維修",due=(t+timedelta(days=300)).isoformat(),amount="250000",reserved="200000",bank_id="REBANK",status="待支付",note="虛構"),
      dict(id="REFUND",name="示範停車場設備專款",kind="房屋維修",due=(t+timedelta(days=120)).isoformat(),amount="450000",reserved="300000",bank_id="REBANK",status="待支付",note="虛構")]}
    projects=[dict(id="REPROJECT",asset_id="RELAND",name="示範停車場活化",budget="600000",due=(t+timedelta(days=120)).isoformat(),stage="設備",fund_id="REFUND",
                   lines=[dict(name="場地工程",estimate="300000",spent="150000"),dict(name="門禁設備",estimate="250000",spent="0"),dict(name="給排水與標線",estimate="85000",spent="0")],incremental_noi="120000",note="虛構報價假設")]
    m["property_plan"]=dict(properties=props,units=units,months=months,projects=projects,receipts=[dict(unit_id="U1",month=mo,amount="15000")])
    m["budgets"]=[dict(month=mo,salary="100000",rent="60000",other_income="0",living="40000",other_expense="10000",debt_service="42000",annual_reserve="20000")]
    from .decision import mark_review
    return mark_review(m,today,True)
