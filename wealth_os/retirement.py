"""Phase 2.6: real-TWD retirement scenarios; no orders, transfers or external data."""
from copy import deepcopy
from datetime import date
from decimal import Decimal
import math
import numpy as np
from .ledger import num,day,commit,ZERO

VERSION="retirement-v1"
PATHS=10000
SOURCES=("rent","labor_insurance","labor_retirement","part_time","other")
LABELS={"rent":"出租淨收入","labor_insurance":"勞保老年年金","labor_retirement":"勞退月退休金","part_time":"半退休工作收入","other":"其他固定收入"}
FIELDS={"start_assets":(0,1e12),"annual_contribution":(0,1e10),"monthly_spend":(1,1e9),"essential_monthly":(1,1e9),"care_monthly":(0,1e9),"terminal_floor":(0,1e12),"inflation":(0,20),"real_growth":(-10,15),"withdraw_rate":(.1,15),"cash_pct":(0,100),"bond_pct":(0,100),"cash_years":(0,5),"bond_years":(0,10),"equity_mean":(-50,50),"equity_vol":(0,80),"bond_mean":(-50,50),"bond_vol":(0,60),"cash_mean":(-10,20),"correlation":(-1,1),"slow_pct":(0,200),"late_pct":(0,200),"survival_goal":(50,100),"lump_amount":(0,1e12)}
def f(v):
    if isinstance(v,bool) or v is None:raise ValueError("退休規劃數字格式錯誤")
    try:x=float(v)
    except (ValueError,TypeError,OverflowError):raise ValueError("退休規劃數字格式錯誤") from None
    if not math.isfinite(x):raise ValueError("退休規劃數字必須有限")
    return x
def integer(v,lo,hi):
    if type(v) is not int or not lo<=v<=hi:raise ValueError("退休規劃整數超出範圍")
    return v
def validate(p):
    if not isinstance(p,dict) or p.get("version")!=VERSION:raise ValueError("不支援的退休規劃版本")
    day(p.get("as_of"))
    expected=set(FIELDS)|{"version","as_of","confirmed","current_age","retire_age","end_age","slow_age","late_age","lump_age","seed","sources"}
    if set(p)!=expected:raise ValueError("退休規劃欄位缺漏或未知")
    a=integer(p.get("current_age"),18,100);r=integer(p.get("retire_age"),a,109);e=integer(p.get("end_age"),r,110)
    for k,(lo,hi) in FIELDS.items():
        if not lo<=f(p.get(k))<=hi:raise ValueError(f"退休參數 {k} 超出範圍")
    if f(p["essential_monthly"])>f(p["monthly_spend"]):raise ValueError("必要生活費不得大於退休基本預算")
    if f(p["cash_pct"])+f(p["bond_pct"])>100:raise ValueError("現金及短債比重合計不得大於100%")
    slow=integer(p.get("slow_age"),18,110);integer(p.get("late_age"),slow,110)
    integer(p.get("lump_age"),18,110);integer(p.get("seed"),0,2**32-1)
    if type(p.get("confirmed")) is not bool:raise ValueError("退休規劃核對狀態錯誤")
    rows=p.get("sources")
    if not isinstance(rows,list) or len(rows)!=len(SOURCES):raise ValueError("退休收入來源不完整")
    seen=set()
    for q in rows:
        if not isinstance(q,dict) or set(q)!={"kind","start","end","monthly","cpi_pct"} or q.get("kind") not in SOURCES or q["kind"] in seen:raise ValueError("退休收入來源重複或未知")
        seen.add(q["kind"]);start=integer(q.get("start"),18,110);integer(q.get("end"),start,110)
        if not 0<=f(q.get("monthly"))<=1e9 or not 0<=f(q.get("cpi_pct"))<=100:raise ValueError("退休收入或通膨連動比例超出範圍")
        if q["kind"]=="labor_retirement" and f(q["monthly"])>0 and f(p["lump_amount"])>0:raise ValueError("同一勞退專戶不得同時計入月退休金及一次退休金")
    if f(p["lump_amount"])>0 and p["lump_age"]<max(a,60):raise ValueError("一般勞退一次退休金情境需在規劃日起且年齡滿60歲")
    for q in rows:
        if q["kind"]=="labor_insurance" and f(q["monthly"])>0 and q["start"]<55:raise ValueError("一般勞保老年年金情境最早55歲，仍須核對法定請領年齡")
        if q["kind"]=="labor_retirement" and f(q["monthly"])>0 and q["start"]<60:raise ValueError("一般勞退月退休金情境年齡需滿60歲")
    return p
def validate_retirement(m):
    if "retirement_plan" in m:
        validate(m["retirement_plan"])
        if f(m["retirement_plan"]["start_assets"])!=0:raise ValueError("連動退休規劃不得夾帶沙盒本金")
def demo(today):
    p=dict(version=VERSION,as_of=today,confirmed=False,current_age=43,retire_age=52,end_age=90,
        start_assets=16000000,annual_contribution=720000,monthly_spend=90000,essential_monthly=60000,
        slow_age=70,late_age=80,slow_pct=65,late_pct=35,care_monthly=25000,terminal_floor=3000000,
        inflation=2,real_growth=3,withdraw_rate=3.5,cash_pct=12,bond_pct=28,cash_years=2,bond_years=3,
        equity_mean=7,equity_vol=18,bond_mean=3,bond_vol=5,cash_mean=1.5,correlation=.1,survival_goal=95,
        lump_age=60,lump_amount=0,seed=20261227)
    p["sources"]=[dict(kind=k,start=start,end=end,monthly=amount,cpi_pct=cpi) for k,start,end,amount,cpi in
        (("rent",52,110,25000,100),("labor_insurance",65,110,25000,0),("labor_retirement",60,79,7000,0),("part_time",52,58,20000,100),("other",65,110,0,100))]
    return validate(p)
def save(m,p,today):
    p=deepcopy(p);p["as_of"]=day(today);validate(p)
    # Sandbox capital must never be saved as a linked household balance.
    p["start_assets"]=0
    return commit(m,"更新退休情境",lambda n:n.update(retirement_plan=p),{"version":VERSION,"as_of":today})
def remove(m):
    return commit(m,"移除退休情境",lambda n:n.pop("retirement_plan",None),{"version":VERSION})

def income_at(p,age):
    """All entered amounts are today's purchasing power; age gates are inclusive.
    CPI linkage controls annual nominal escalation from today, including before first payment."""
    t=age-p["current_age"];infl=f(p["inflation"])/100
    return {q["kind"]:12*f(q["monthly"])*((1+infl*f(q["cpi_pct"])/100)/(1+infl))**t
            if q["start"]<=age<=q["end"] else 0. for q in p["sources"]}
def spending_at(p,age):
    essential=12*f(p["essential_monthly"])
    discretionary=12*(f(p["monthly_spend"])-f(p["essential_monthly"]))
    if age>=p["late_age"]:discretionary*=f(p["late_pct"])/100;essential+=12*f(p["care_monthly"])
    elif age>=p["slow_age"]:discretionary*=f(p["slow_pct"])/100
    return essential,discretionary
def lump_at(p,age):
    # Input is today's purchasing power, not the nominal future account balance.
    return f(p["lump_amount"]) if age==p["lump_age"] else 0.
def target_at(p,retire):
    """First retired year withdrawal-rate reference plus full-horizon deterministic
    funding requirement (cash flows at beginning, returns after spending). A
    conservative max, not a safe withdrawal rate estimate."""
    g=1+f(p["real_growth"])/100
    req=f(p["terminal_floor"])
    for a in range(p["end_age"],retire-1,-1):
        need=sum(spending_at(p,a));income=sum(income_at(p,a).values())
        req=max(0.,need-income-lump_at(p,a)+req/g)
    first_need=sum(spending_at(p,retire));inc=income_at(p,retire)
    # Part-time work and one-time receipts are not permanent income for rate reference.
    ongoing=sum(x for k,x in inc.items() if k!="part_time" and next(q["end"] for q in p["sources"] if q["kind"]==k)>=p["end_age"])
    first_gap=max(0.,first_need-ongoing)
    wr_target=first_gap/(f(p["withdraw_rate"])/100)+f(p["terminal_floor"])
    return dict(target=max(req,wr_target),pv=req,rate_target=wr_target,first_need=first_need,
                first_income=sum(inc.values()),first_gap=max(0.,first_need-sum(inc.values())),durable_gap=first_gap)
def projection(p,capital,today=None):
    validate(p);capital=f(capital)
    if not 0<=capital<=1e12:raise ValueError("起始可投資資產超出範圍")
    a,r,e=p["current_age"],p["retire_age"],p["end_age"];g=1+f(p["real_growth"])/100
    target=target_at(p,r);timeline=[];value=capital;no_contrib=capital;freedom=None
    for age in range(a,e+1):
        q=target_at(p,age)
        timeline.append(dict(age=age,capital=value,target=q["target"]))
        if freedom is None and value>=q["target"]:freedom=age
        if age==r:projected=value;coast_projected=no_contrib
        value=(value+f(p["annual_contribution"])+lump_at(p,age))*g
        no_contrib=(no_contrib+lump_at(p,age))*g
    coast=max(0.,capital+(target["target"]-coast_projected)/(g**(r-a)))
    coast_gap=max(0.,coast-capital)
    # Compare to today's retirement (not just future target).
    label="累積期"
    if capital>=target_at(p,a)["target"]:label="財務自由門檻情境"
    elif coast_projected>=target["target"]:label="Coast FI 門檻情境"
    elif any(q["kind"]=="part_time" and q["start"]<=a<=q["end"] and f(q["monthly"])>0 for q in p["sources"]):label="半退休收入情境（仍有缺口）"
    if a==r and label=="累積期":label="已設定退休起點（仍有缺口）"
    year=(date.fromisoformat(today or p["as_of"]).year+freedom-a) if freedom is not None else None
    return dict(target,projected=projected,coast_target=coast,coast_gap=coast_gap,coast_projected=coast_projected,
        freedom_age=freedom,freedom_year=year,years_to_freedom=None if freedom is None else freedom-a,
        gap=max(0.,target["target"]-projected),status=label,timeline=timeline,
        initial_coverage=None if target["first_need"]==0 else (target["first_income"]+projected*f(p["withdraw_rate"])/100)/target["first_need"])

def linked_capital(s):
    """Conservative hypothetical total payoff; source gross securities counted once.
    Existing reservations excluded. No policy cash values, property or unconfirmed cash."""
    h=s["household"];r=h["investment"]
    if r["nav"] is None or s["goal_overallocated"] or s["goal_unknown"] or s["stale_cash"] or not s["all_fresh"]:
        return None,"估值、現金資格、專款或資料時效待核對"
    v=float(s["free_cash"]+r["nav"]-r["cash"]-s["goal_risk"]-h["registered_debt"])
    return (None,"假設全數清償登記負債後資金不足") if v<0 else (v,"假設先清償全部登記負債；不含處分成本")
def snapshot(m,today,s):
    p=m.get("retirement_plan");capital,note=linked_capital(s)
    if not p:return dict(configured=False,verified=False,capital=capital,note=note,projection=None,as_of=None)
    fresh=0<=(date.fromisoformat(today)-date.fromisoformat(p["as_of"])).days<=365
    verified=bool(p["confirmed"] and fresh and s["reviewed"] and s["all_fresh"] and capital is not None)
    q=projection(p,capital) if capital is not None else None
    return dict(configured=True,verified=verified,capital=capital,note=note,projection=q,as_of=p["as_of"],retire_age=p["retire_age"],end_age=p["end_age"])
def facts(s):
    q=s["projection"]
    return dict(configured=s["configured"],verified=s["verified"],as_of=s["as_of"],capital=s["capital"],note=s["note"],
        retire_age=s.get("retire_age"),end_age=s.get("end_age"),target=None if q is None else q["target"],
        coast_gap=None if q is None else q["coast_gap"],projected_gap=None if q is None else q["gap"],
        freedom_age=None if q is None else q["freedom_age"],monte_carlo=None,model=VERSION)

def labor_insurance(monthly_salary,years,normal_age,claim_age):
    """Illustration for standard old-age monthly annuity, full-year timing only."""
    salary=f(monthly_salary);y=f(years)
    integer(normal_age,60,65);integer(claim_age,55,110)
    if salary<=0 or salary>1e6 or not 15<=y<=80:raise ValueError("一般老年年金情境需已核對投保薪資及至少15年年資")
    if claim_age<normal_age-5:raise ValueError("此一般情境最多提前5年")
    base=max(salary*y*.00775+3000,salary*y*.0155)
    adjust=max(-.2,min(.2,(claim_age-normal_age)*.04))
    return dict(base=base,multiplier=1+adjust,monthly=base*(1+adjust))

def returns(p,n=PATHS):
    """Nominal lognormal simple-return distributions calibrated to entered
    arithmetic mean/std. Correlation belongs to Gaussian log shocks."""
    validate(p);integer(n,1,100000)
    rng=np.random.default_rng(p["seed"])
    z=rng.standard_normal((p["end_age"]-p["current_age"]+1,n,2))
    rho=f(p["correlation"]);z[:,:,1]=rho*z[:,:,0]+math.sqrt(max(0.,1-rho*rho))*z[:,:,1]
    gross=[]
    for j,k in enumerate(("equity","bond")):
        mean=1+f(p[k+"_mean"])/100;std=f(p[k+"_vol"])/100
        sig=math.sqrt(math.log1p((std/mean)**2))
        gross.append(np.exp(math.log(mean)-.5*sig**2+sig*z[:,:,j]))
    return np.stack([np.full_like(gross[0],1+f(p["cash_mean"])/100),gross[1],gross[0]],axis=2)

def allocate(cap,p):
    return np.asarray(cap)[...,None]*np.array([f(p["cash_pct"]),f(p["bond_pct"]),100-f(p["cash_pct"])-f(p["bond_pct"])])/100
def guardrail(total,essential,disc,income,mult,initial,prior_negative,inflation):
    """Vectorized adapted GK: target gap incl. income, discretionary only,
    20% boundaries, ±10% withdrawal, freeze discretionary inflation after losses.
    Essential and care spending never trimmed by guardrail. Ceiling 150% discretionary."""
    desired=np.clip(disc*mult,0,1.5*disc)
    nominal_gap=np.maximum(0.,essential+desired-income)
    rate=np.divide(nominal_gap,total,out=np.full_like(total,np.inf),where=total>0)
    rate=np.where(nominal_gap==0,0,rate)
    frozen=prior_negative & (rate>initial) & (desired>0) & (inflation>0)
    desired=np.where(frozen,desired/(1+inflation),desired)
    gap=np.maximum(0.,essential+desired-income)
    rate=np.divide(gap,total,out=np.full_like(total,np.inf),where=total>0)
    rate=np.where(gap==0,0,rate)
    lower=(rate>initial*1.2)&(gap>0)
    upper=(rate<initial*.8)&(gap>0)&(total>0)
    delta=np.where(lower,-.1*gap,np.where(upper,.1*gap,0.))
    adj=np.clip(desired+delta,0,1.5*disc)
    return adj,adj<disc-1e-7,adj>disc+1e-7,lower,upper,frozen

def deduct(b,need):
    """Pay cash, bond, equity, never borrow. Return actual funded amount."""
    left=need.copy()
    for j in range(3):
        paid=np.minimum(b[:,j],left);b[:,j]-=paid;left-=paid
    return need-left

def run(p,capital,draws=None,*,dynamic=True,shock_years=(),paths=PATHS,extra_outflows=None,stop_contributions_age=None):
    validate(p);capital=f(capital)
    if not 0<=capital<=1e12:raise ValueError("起始資產超出範圍")
    a,r,e=p["current_age"],p["retire_age"],p["end_age"];n=integer(paths,1,100000)
    extra={} if extra_outflows is None else extra_outflows
    if not isinstance(extra,dict) or any(type(k) is not int or not a<=k<=e or not 0<=f(v)<=1e12 for k,v in extra.items()):raise ValueError("額外支出情境超出範圍")
    stop=r if stop_contributions_age is None else integer(stop_contributions_age,a,r)
    if any(type(x) is not int or not 1<=x<=e-r+1 for x in shock_years):raise ValueError("股災情境超過退休年限")
    g=returns(p,n) if draws is None else np.asarray(draws,dtype=float)
    if g.shape!=(e-a+1,n,3) or not np.isfinite(g).all() or (g<0).any():raise ValueError("退休模擬報酬矩陣無效")
    b=allocate(np.full(n,capital),p);infl=f(p["inflation"])/100
    intact=np.ones(n,dtype=bool);essential_ok=intact.copy();mult=np.ones(n)
    prior_negative=np.zeros(n,dtype=bool);rows=[];ret_start=None;success30=None
    total_spend=np.zeros(n);cut_ever=np.zeros(n,dtype=bool);shortfall=np.zeros(n)
    initial=f(p["withdraw_rate"])/100
    extra_ok=np.ones(n,dtype=bool);extra_paid_total=np.zeros(n);extra_shortfall=np.zeros(n)
    for i,age in enumerate(range(a,e+1)):
        retired=age>=r;annual_gross=g[i].copy()
        if retired and age-r+1 in shock_years:annual_gross[:,2]=.65
        real_gross=annual_gross/(1+infl)
        extra_need=np.full(n,f(extra.get(age,0.)));extra_paid=np.zeros(n)
        if not retired:
            # Rebalance only the accumulation portfolio, contribution at start.
            b=allocate(b.sum(axis=1)+(f(p["annual_contribution"]) if age<stop else 0.)+lump_at(p,age),p)
            extra_paid=deduct(b,extra_need)
            b*=real_gross
            pay=np.zeros(n);inc_used=np.zeros(n);gap=np.zeros(n);budget=np.zeros(n);cut=np.zeros(n,dtype=bool);boost=cut.copy()
            inc=0.;source={}
        else:
            if age==r:
                # Hypothetical starting weights, not an actual sale/transfer.
                b=allocate(b.sum(axis=1),p);ret_start=np.quantile(b.sum(axis=1),[.1,.5,.9]).tolist()
                prior_negative=np.zeros(n,dtype=bool)
            b[:,0]+=lump_at(p,age)
            source=income_at(p,age);inc=sum(source.values())
            essential,disc=spending_at(p,age);total=b.sum(axis=1)
            if dynamic:
                d,cut,boost,_,_,_=guardrail(total,essential,disc,inc,mult,initial,prior_negative,infl)
                if disc>0:mult=d/disc
            else:d=np.full(n,disc);cut=np.zeros(n,dtype=bool);boost=cut.copy()
            budget=essential+d;inc_used=np.minimum(inc,budget)
            gap_req=np.maximum(0.,budget-inc)
            pay=deduct(b,gap_req);gap=np.maximum(0.,gap_req-pay)
            # Cash from nonportfolio income left unspent can be saved but does not
            # erase an earlier failure. No dividend distributed separately.
            b[:,0]+=np.maximum(0.,inc-budget)
            # DWZ commitments are paid only after the baseline spending budget.
            extra_paid=deduct(b,extra_need)
            intact&=gap<=.01
            essential_ok&=(inc_used+pay)>=essential-.01
            total_spend+=inc_used+pay;shortfall+=gap;cut_ever|=cut
            before=b.sum(axis=1);b*=real_gross;after=b.sum(axis=1)
            prior_negative=after<before-1e-7
            # Refill cash and then bonds from equity ONLY after positive real equity
            # return; then later draw cash/bond/equity. No forced sale on downturn.
            if age<e:
                nxt=age+1;next_need=max(0.,sum(spending_at(p,nxt))-sum(income_at(p,nxt).values()))
                allowed=real_gross[:,2]>1
                for j,years in ((0,f(p["cash_years"])),(1,f(p["bond_years"]))):
                    refill=np.where(allowed,np.minimum(b[:,2],np.maximum(0.,next_need*years-b[:,j])),0.)
                    b[:,2]-=refill;b[:,j]+=refill
            if age==r+29:success30=float(intact.mean())
        extra_gap=np.maximum(0.,extra_need-extra_paid);extra_ok&=extra_gap<=.01
        extra_paid_total+=extra_paid;extra_shortfall+=extra_gap
        wealth=b.sum(axis=1);q=np.quantile(wealth,[.1,.5,.9])
        rows.append(dict(age=age,retired=retired,p10=float(q[0]),p50=float(q[1]),p90=float(q[2]),
            cash=float(np.median(b[:,0])),bond=float(np.median(b[:,1])),equity=float(np.median(b[:,2])),
            funded=float(intact.mean()),essential=float(essential_ok.mean()),portfolio=float(np.median(pay)),
            income_used=float(np.median(inc_used)),income=inc,sources=source,spend=float(np.median(budget)),
            gap=float(np.median(gap)),cut=float(cut.mean()),boost=float(boost.mean()),
            extra_paid=float(np.median(extra_paid)), extra_gap=float(np.median(extra_gap))))
    end=b.sum(axis=1);floor=f(p["terminal_floor"])
    return dict(paths=n,rows=rows,start=ret_start,survival30=success30,survival=float(intact.mean()),
        essential=float(essential_ok.mean()),floor_success=float((intact&(end>=floor-.01)).mean()),
        terminal_floor_only=float((end>=floor-.01).mean()),cut_ever=float(cut_ever.mean()),
        median_spending=float(np.median(total_spend)),median_shortfall=float(np.median(shortfall)),
        terminal=np.quantile(end,[.1,.5,.9]).tolist(),shock_years=list(shock_years),
        extra_success=float(extra_ok.mean()),plan_success=float((intact&extra_ok).mean()),
        plan_floor_success=float((intact&extra_ok&(end>=floor-.01)).mean()),
        median_extra_paid=float(np.median(extra_paid_total)),median_extra_shortfall=float(np.median(extra_shortfall)))

def buckets(p,capital,age=None,shock=35):
    """Single point mechanical bucket stress; market shock is equity-only."""
    validate(p);age=p["retire_age"] if age is None else age
    if not p["current_age"]<=age<=p["end_age"] or not 0<=f(shock)<=100 or not 0<=f(capital)<=1e12:raise ValueError("桶金試算超出範圍")
    need=max(0.,sum(spending_at(p,age))-sum(income_at(p,age).values()))
    # Exclude temporary/lump money from bucket holdings; one net spend basis.
    cash,bond,equity=allocate(f(capital),p).tolist();targets=[need*f(p["cash_years"]),need*f(p["bond_years"])]
    after=equity*(1-f(shock)/100)
    return dict(annual_need=need,cash=cash,bond=bond,equity=equity,after=cash+bond+after,
        cash_target=targets[0],bond_target=targets[1],cash_gap=max(0.,targets[0]-cash),
        bond_gap=max(0.,targets[1]-bond),buffer_years=(cash+bond)/need if need>0 else None,
        after_rate=need/(cash+bond+after) if cash+bond+after>0 else None)
