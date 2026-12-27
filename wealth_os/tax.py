"""Taiwan resident household tax scenario engine. Versioned annual rules; no filing,
real personal data, security sale, automatic payment or investment recommendations."""
from copy import deepcopy
from datetime import date
from decimal import Decimal as D, ROUND_HALF_UP, ROUND_DOWN, ROUND_CEILING
from .ledger import ZERO,num,day,commit
from .cashflow import state as cf_state, KINDS

RULE_VERSION="TW-2026-12-27-v1"
RULES={
  114:dict(exemption=97000,senior=145500,minor=97000,standard=131000,salary=218000,disabled=218000,living=213000,brackets=(590000,1330000,2660000,4980000)),
  115:dict(exemption=101000,senior=151500,minor=151500,standard=136000,salary=227000,disabled=227000,living=220000,brackets=(610000,1380000,2770000,5190000)),
}
RATES=tuple(map(D,(".05",".12",".20",".30",".40")))
AMT_THRESHOLD=D(7500000)
GIFT_EXEMPT={114:2440000,115:2440000,116:2730000}
PERSON_FIELDS=("salary","dividend","interest","rent","other","overseas")
EXEMPT_TYPES=("一般","本人／配偶／直系尊親屬70歲以上","受扶養未成年子女")
ROUTES=("全戶合併","本人薪資分開","配偶薪資分開","本人各類所得分開","配偶各類所得分開")
METHODS=("標準","列舉")
DIVIDENDS=("合併8.5%抵減","分開28%")
# No unsupported retirement/special deductions silently guessed: verified eligible
# education/preschool deductions are supplied separately. LTC/rent special
# deductions and investment credits / property losses / CFC loss not modeled.

def twd(x):return x.quantize(D(1),rounding=ROUND_HALF_UP)
def progressive(net,year):
    n=max(ZERO,D(str(net)));last=ZERO;total=ZERO;rate=RATES[0];next_gap=None
    for i,upper in enumerate((*RULES[year]["brackets"],None)):
        rate=RATES[i]
        if upper is None:
            total+=(n-last)*rate
            break
        u=D(upper)
        total+=max(ZERO,min(n,u)-last)*rate
        if n<=u:
            next_gap=u-n
            break
        last=u
    return dict(tax=total.quantize(D(1),rounding=ROUND_DOWN),rate=rate,next_gap=next_gap,net=n)

def person(kind="一般",**kwargs):
    return dict({k:"0" for k in PERSON_FIELDS},kind=kind,disabled=False,**{}) | kwargs
def blank(year):
    if year not in RULES:raise ValueError("本版只支援114、115所得年度")
    return dict(year=year,married=True,people=[person(),person()],itemized="0",education_preschool="0",
        other_amt="0",foreign_tax="0",withheld="0",gift_a="0",gift_b="0",
        as_of=f"{year+1911}-01-01",reviewed=False,reserve_id="",rule_version=RULE_VERSION)

def validate_record(r):
    if not isinstance(r,dict) or set(r)!=set(blank(115)):raise ValueError("稅務年度欄位不完整")
    if type(r["year"]) is not int or r["year"] not in RULES:raise ValueError("所得年度不支援")
    if r["rule_version"]!=RULE_VERSION:raise ValueError("稅務規則版本需重新核對")
    if type(r["married"]) is not bool or type(r["reviewed"]) is not bool:raise ValueError("申報狀態格式錯誤")
    p=r["people"];adults=2 if r["married"] else 1
    if not isinstance(p,list) or not adults<=len(p)<=12:raise ValueError("申報戶人數超出範圍")
    for i,x in enumerate(p):
        if not isinstance(x,dict) or set(x)!=set(PERSON_FIELDS)|{"kind","disabled"}:raise ValueError("成員所得欄位錯誤")
        if x["kind"] not in EXEMPT_TYPES or i<adults and x["kind"]==EXEMPT_TYPES[2] or type(x["disabled"]) is not bool:raise ValueError("免稅類別或資格錯誤")
        for k in PERSON_FIELDS:num(x[k],k)
    for k in ("itemized","education_preschool","other_amt","foreign_tax","withheld","gift_a","gift_b"):num(r[k],k)
    if not r["married"] and num(r["gift_b"]):raise ValueError("單身情境不應登記配偶贈與")
    day(r["as_of"])
    if r["as_of"]<f"{r['year']+1911}-01-01":raise ValueError("核對日期早於所得年度")
    if not isinstance(r["reserve_id"],str) or len(r["reserve_id"])>200:raise ValueError("專款ID格式錯誤")

def state(m):return deepcopy(m.get("tax_plan",{"records":[]}))
def validate_tax(m):
    if "tax_plan" not in m:return
    p=m["tax_plan"]
    if not isinstance(p,dict) or set(p)!={"records"} or not isinstance(p["records"],list) or len(p["records"])>len(RULES):raise ValueError("稅務規劃格式錯誤")
    funds={x["id"]:x for x in cf_state(m)["items"]};seen=set();linked=set()
    for x in p["records"]:
        validate_record(x)
        if x["year"] in seen:raise ValueError("重複所得年度")
        seen.add(x["year"]);k=x["reserve_id"]
        if k:
            if k in linked or k not in funds or funds[k]["kind"]!=KINDS[0]:raise ValueError("稅務專款不存在、類別錯誤或重複認領")
            if date.fromisoformat(funds[k]["due"]).year!=x["year"]+1912:raise ValueError("連結專款應屬於所得年度次年")
            linked.add(k)
def save(m,r,confirmed=False):
    if confirmed is not True:raise ValueError("請確認僅為虛構已分類所得，未重複扣除")
    p=state(m);p["records"]=[x for x in p["records"] if x["year"]!=r["year"]]+[deepcopy(r)]
    return commit(m,"儲存年度稅務規劃（非正式申報）",lambda n:n.update(tax_plan=p),str(r["year"]))
def remove(m,year,confirmed=False):
    if confirmed is not True:raise ValueError("須確認移除稅務規劃")
    p=state(m);p["records"]=[x for x in p["records"] if x["year"]!=year]
    return commit(m,"移除稅務規劃（不移除年度專款）",lambda n:n.update(tax_plan=p),str(year))

def calculate(r):
    validate_record(r)
    y=r["year"];rules=RULES[y];people=r["people"];married=r["married"]
    def val(p,k):return num(p[k],k)
    def total(k):return sum((val(p,k) for p in people),ZERO)
    ex=[D(rules[("exemption","senior","minor")[EXEMPT_TYPES.index(p["kind"])]]) for p in people]
    sal=[min(val(p,"salary"),D(rules["salary"])) for p in people]
    disabled=[D(rules["disabled"]) if p["disabled"] else ZERO for p in people]
    ins_interest=[val(p,"interest") for p in people];interest=min(D(270000),sum(ins_interest,ZERO))
    div=total("dividend");overseas=total("overseas");overseas_in=overseas if overseas>=1000000 else ZERO
    other_amt=num(r["other_amt"]);foreign_paid=num(r["foreign_tax"]);extra=num(r["education_preschool"])
    standards=D(rules["standard"])*(2 if married else 1)
    options=[]
    for deduction,ordinary in (("標準",standards),("列舉",num(r["itemized"]))):
        living=max(ZERO,D(rules["living"])*len(people)-sum(ex,ZERO)-ordinary-interest-sum(disabled,ZERO)-extra)
        for div_method in DIVIDENDS:
            separate_div=div_method==DIVIDENDS[1]
            gross=[sum((val(p,k) for k in ("salary","interest","rent","other")),ZERO)+(ZERO if separate_div else val(p,"dividend")) for p in people]
            sums=sum(gross,ZERO)
            for i,route in enumerate(ROUTES if married else ROUTES[:1]):
                if i==0:
                    nets=[max(ZERO,sums-sum(ex,ZERO)-sum(sal,ZERO)-sum(disabled,ZERO)-ordinary-interest-extra-living)]
                elif i in (1,2):
                    j=i-1
                    # Salary-only split: allocated personal exemption and salary deduction only.
                    s=val(people[j],"salary")
                    if s==0:continue
                    nets=[max(ZERO,s-ex[j]-sal[j]),max(ZERO,sums-s-(sum(ex,ZERO)-ex[j])-(sum(sal,ZERO)-sal[j])-sum(disabled,ZERO)-ordinary-interest-extra-living)]
                else:
                    j=i-3
                    # Other spouse and dependants have first claim on savings deduction.
                    own_interest=max(ZERO,interest-sum((x for k,x in enumerate(ins_interest) if k!=j),ZERO))
                    nets=[max(ZERO,gross[j]-ex[j]-sal[j]-disabled[j]-own_interest),
                          max(ZERO,sums-gross[j]-(sum(ex,ZERO)-ex[j])-(sum(sal,ZERO)-sal[j])-(sum(disabled,ZERO)-disabled[j])-ordinary-(interest-own_interest)-extra-living)]
                bands=[progressive(n,y) for n in nets]
                normal=sum((x["tax"] for x in bands),ZERO)
                separated=twd(div*D(".28")) if separate_div else ZERO
                credit=ZERO if separate_div else min(D(80000),twd(div*D(".085")))
                general=normal+separated
                household_net=max(ZERO,sums-sum(ex,ZERO)-sum(sal,ZERO)-sum(disabled,ZERO)-ordinary-interest-extra-living)
                base=household_net+(div if separate_div else ZERO)+overseas_in+other_amt
                basic=twd(max(ZERO,base-AMT_THRESHOLD)*D(".20"))
                excess=max(ZERO,basic-general)
                # Official FAQ allocates the tax difference by overseas/additional AMT income.
                additions=overseas_in+other_amt
                fc_cap=twd(excess*overseas_in/additions) if additions else ZERO
                increment_basic=basic-twd(max(ZERO,base-overseas_in-AMT_THRESHOLD)*D(".20"))
                fc=min(fc_cap,foreign_paid,excess,max(ZERO,increment_basic))
                topup=excess-fc
                net_tax=general-credit+topup
                options.append(dict(route=route,deduction=deduction,div_method=div_method,net=sum(nets,ZERO),household_net=household_net,nets=nets,
                    rates=[b["rate"] for b in bands],marginal=max(b["rate"] for b in bands),
                    next_gap=min((b["next_gap"] for b in bands if b["next_gap"] is not None),default=None),
                    normal=normal,separated=separated,credit=credit,general=general,base=base,basic=basic,topup=topup,foreign_credit=fc,
                    tax=net_tax,balance=net_tax-num(r["withheld"]),living=living))
    best=min(options,key=lambda x:x["tax"]);baseline=options[0]
    a=min((x for x in options if x["div_method"]==DIVIDENDS[0]),key=lambda x:x["tax"])
    b=min((x for x in options if x["div_method"]==DIVIDENDS[1]),key=lambda x:x["tax"])
    return dict(best=best,baseline=baseline,options=options,a=a,b=b,saved=baseline["tax"]-best["tax"],income={k:total(k) for k in PERSON_FIELDS},
        overseas_in=overseas_in,amt_space=max(ZERO,AMT_THRESHOLD-best["base"]),due=max(ZERO,best["balance"]),refund=max(ZERO,-best["balance"]),
        overseas_trigger=overseas>=1000000,rule_version=RULE_VERSION)

def nhi(eligible_amount):
    a=num(eligible_amount)
    return twd(min(a,D(10000000))*D(".0211")) if a>=20000 else ZERO

def gift(year,amount):
    limit=D(GIFT_EXEMPT[year]);a=num(amount);net=max(ZERO,a-limit)
    tax=min(net,D(28110000))*D(".1")+min(max(ZERO,net-D(28110000)),D(28100000))*D(".15")+max(ZERO,net-D(56210000))*D(".2")
    return dict(limit=limit,remaining=max(ZERO,limit-a),taxable=net,tax=twd(tax))

def rent_scenario(gross,actual_expenses,house=True):
    g=num(gross);actual=num(actual_expenses)
    return dict(standard=max(ZERO,g*D(".57")) if house else None,actual=max(ZERO,g-actual))

def housing_sale(acquired,sold,taxable_gain,self_home=False):
    a=date.fromisoformat(day(acquired));b=date.fromisoformat(day(sold));gain=num(taxable_gain)
    if a<date(2016,1,1) or b<a:raise ValueError("僅支援2016年起一般取得且出售日在取得日之後的居住者情境")
    def anniversary(n):
        try:return a.replace(year=a.year+n)
        except ValueError:return a.replace(year=a.year+n,day=28)
    if self_home and b<anniversary(6):raise ValueError("自住房地優惠需至少持有六年並符合其他全部條件")
    rate=D(".1") if self_home else D(".45") if b<=anniversary(2) else D(".35") if b<=anniversary(5) else D(".2") if b<=anniversary(10) else D(".15")
    return dict(rate=rate,tax=twd((max(ZERO,gain-D(4000000)) if self_home else gain)*rate),
        next_dates=[(anniversary(n).isoformat(),n) for n in (2,5,10) if b<=anniversary(n)])

def snapshot(m,today):
    day(today);p=state(m);current=date.fromisoformat(today).year-1911
    funds={x["id"]:x for x in cf_state(m)["items"]}
    rows=[];flags=[];extra=ZERO;monthly=ZERO
    for r in sorted(p["records"],key=lambda x:x["year"]):
        z=calculate(r);f=funds.get(r["reserve_id"]);due=z["due"]
        # Tax payment status cannot be deduced from the estimate or other asset balances.
        status=f["status"] if f else "未連結"
        usable=f and status=="待支付"
        amount=num(f["amount"]) if usable else ZERO
        reserved=num(f["reserved"]) if usable else ZERO
        deadline=date.fromisoformat(f["due"]) if f else date(r["year"]+1912,5,31)
        days=(deadline-date.fromisoformat(today)).days
        fresh=0<=(date.fromisoformat(today)-date.fromisoformat(r["as_of"])).days<=90
        verified=r["reviewed"] and fresh
        gap=max(ZERO,due-reserved)
        increment=max(ZERO,due-amount)
        if status=="已支付":
            gap=None;increment=ZERO
        elif status=="取消":
            # Cancellation of reserve is not cancellation of tax.
            gap=due;increment=due
        if r["year"] in (current,current-1):
            ambiguous=not f and any(x["kind"]==KINDS[0] and x["status"]=="待支付" and date.fromisoformat(x["due"]).year==r["year"]+1912 for x in funds.values())
            if ambiguous:flags.append(dict(level="unknown",message=f"{r['year']}年度有未連結的同年稅費水庫，須核對避免重複預留"))
            if not verified and status!="已支付":flags.append(dict(level="unknown",message=f"{r['year']}年度稅務規劃／資料時效待核對"))
            if gap is not None and gap>0:
                # Preserve annual reserve accounting; only unmatched extra is earmarked in rescue capacity.
                flags.append(dict(level="danger" if days<0 and verified else "warning",message=f"{r['year']}年度估計補稅尚有專款缺口；請核對申報與付款"))
            if verified and days<=365 and not ambiguous:
                extra+=increment
                now=date.fromisoformat(today)
                months=max(1,(deadline.year-now.year)*12+deadline.month-now.month+1)
                monthly+=(increment/months).quantize(D(1),rounding=ROUND_CEILING)
        rows.append(dict(year=r["year"],verified=bool(verified),estimate=z,balance=z["best"]["balance"],due=due,refund=z["refund"],linked=bool(f),
            status=status,reserved=reserved,gap=gap,increment=increment,days=days))
    selected=next((x for x in rows if x["year"]==current),None)
    if selected is None:selected=next((x for x in reversed(rows) if x["year"]<=current),None)
    return dict(configured="tax_plan" in m,rows=rows,selected=selected,flags=flags,extra_gap=extra,extra_monthly=monthly)

def facts(s):
    return dict(rule_version=RULE_VERSION,configured=s["configured"],extra_gap=str(s["extra_gap"]),extra_monthly=str(s["extra_monthly"]),flags=deepcopy(s["flags"]),
      years=[dict(year=x["year"],verified=x["verified"],balance=str(x["balance"]),reserved=str(x["reserved"]),gap=None if x["gap"] is None else str(x["gap"]),status=x["status"]) for x in s["rows"]])

def demo(year,today):
    r=blank(year);r.update(people=[person(salary="2600000",dividend="850000",interest="50000",rent="360000",overseas="1400000"),
       person(salary="850000",dividend="180000",interest="80000"),person(EXEMPT_TYPES[2]),person(EXEMPT_TYPES[2])],
       itemized="300000",withheld="220000",gift_a="1500000",gift_b="500000",as_of=today)
    return r

LADDER_CHECKS={
 1:("薪資扣除與扶養資格","確認本年預扣稅款與報稅現金"),
 2:("勞退自提情境與列舉憑證","股利所得成分與合併抵減"),
 3:("夫妻五種計稅路徑與股利雙軌","租賃所得分類及健保給付基礎"),
 4:("海外所得與基本稅額情境","保險、租賃、贈與及售屋分年規劃"),
 5:("跨境所得證明與專業複核","生前贈與、遺產及流動性預留"),
 6:("跨境、信託、CFC、傳承等專業評估","多年度稅後資產與現金流壓力情境")}

def income_scenario(r,index,delta):
    """Incremental hypothetical change in already-classified annual income; no sale."""
    validate_record(r)
    if type(index) is not int or not 0<=index<len(r["people"]):raise ValueError("成員索引錯誤")
    if not isinstance(delta,dict) or not set(delta)<=set(PERSON_FIELDS):raise ValueError("不支援的所得類別")
    changed=deepcopy(r)
    for k,v in delta.items():
        d=num(v,k,minimum=D("-1e15"))
        changed["people"][index][k]=str(num(num(r["people"][index][k])+d,k))
    before=calculate(r);after=calculate(changed)
    return dict(before=before["best"]["tax"],after=after["best"]["tax"],delta=after["best"]["tax"]-before["best"]["tax"],before_base=before["best"]["base"],after_base=after["best"]["base"])

def distribution_scenario(r,index,market_value,domestic,overseas,non_taxable,payout_bases,other_cost=0):
    """Additional distributions beyond base, known category values. No price return assumption."""
    mv=num(market_value,positive=True);g=num(domestic);o=num(overseas);nt=num(non_taxable);cost=num(other_cost)
    if not isinstance(payout_bases,list) or len(payout_bases)>100:raise ValueError("給付清單錯誤")
    bases=[num(x) for x in payout_bases]
    if sum(bases,ZERO)!=g:raise ValueError("本ETF情境僅計境內股利，各次計費基礎合計須等於新增境內股利")
    change=income_scenario(r,index,{"dividend":g,"overseas":o})
    total=g+o+nt;fee=sum((nhi(x) for x in bases),ZERO)
    net=total-change["delta"]-fee-cost
    return dict(gross=total,net=net,nhi=fee,tax_change=change["delta"],yield_gross=total/mv,yield_net=net/mv)

def gift_timing(year,planned,year_used,next_used,next_year_amount):
    """Same donor, two years: compare incremental aggregate gift-tax estimates."""
    if year not in GIFT_EXEMPT or year+1 not in GIFT_EXEMPT:raise ValueError("次年贈與年度未經核對")
    p=num(planned);u=num(year_used);v=num(next_used);n=num(next_year_amount)
    if n>p:raise ValueError("跨年金額不可超過預計總贈與")
    baseline=gift(year,u)["tax"]+gift(year+1,v)["tax"]
    concentrated=gift(year,u+p)["tax"]+gift(year+1,v)["tax"]-baseline
    split=gift(year,u+p-n)["tax"]+gift(year+1,v+n)["tax"]-baseline
    return dict(concentrated=concentrated,split=split,difference=concentrated-split)
