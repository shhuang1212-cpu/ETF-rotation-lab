"""Phase 4: read-only family advisory coordination using existing committee facts.

These are named educational perspectives, not impersonation, professional advice,
independent AI calls, or a new investment strategy. No ledger mutations or network.
"""
from . import committee as c
from .ledger import num, ZERO

VERSION = "family-advisor-v1"
LENSES = (
    ("safety", "芒格式｜先避免重大損失", "槓桿、現金防線、家庭保障"),
    ("capital", "巴菲特式｜長期資本紀律", "集中度、策略證據、配置"),
    ("income", "尼克・馬朱利式｜持續累積", "每月餘裕、債務、必要專款"),
    ("life", "Die With Zero｜人生與時間", "退休、家庭目標、體驗安排"),
)
LEVEL = {"danger": "優先處理", "unknown": "先核對資料", "warning": "安排檢視", "ready": "已登記條件符合"}
ORDER = {"danger": 0, "unknown": 1, "warning": 2, "ready": 3}
RADAR = "槓桿風險雷達與防禦緩衝池"
CASH = "家庭現金流與負債管理"
INS = "保險與家庭風險"
ETF = "每月存股與 ETF 輪動"
CFA = "AI 投資委員會｜CFA Agent"
RET = "退休現金流與財富自由"
DWZ = "Die With Zero 人生管理"
HOME = "家庭財富總覽"
TAX = "個人稅務與節稅"
PROP = "不動產資產與經營管理"

def money(v):
    return "待核對" if v is None else f"NT$ {float(v):,.0f}"

def fmt(v, unit=""):
    return "待核對" if v is None else f"{float(v):,.1f}{unit}"

def _band(value, floor, target, verified):
    # A low known snapshot is still surfaced; unknown is never green.
    if value is not None and value < floor:
        return "danger"
    if value is None or not verified:
        return "unknown"
    return "warning" if value < target else "ready"

def build(m, today, evidence=None):
    """Use one coherent snapshot from the existing committee. No synthetic joins."""
    f = c.facts(m, today, evidence)
    checks = []
    flags = f["flags"]
    e, p, a = f["effective"], f["policy"], f["alloc"]
    verified = f["verified"]
    def add(code, lens, label, level, why, next_step, page):
        checks.append(dict(code=code, lens=lens, label=label, level=level,
                           status=LEVEL[level], evidence=why, action=next_step, page=page))
    def flag_level(codes, fallback="ready"):
        found = [q["level"] for q in flags if q["code"] in codes]
        return min([fallback]+found, key=ORDER.__getitem__)
    def issue(value, known, danger=False):
        if value and danger: return "danger"
        if not known: return "unknown"
        return "warning" if value else "ready"

    add("review", "safety", "全戶資料完整性", "ready" if verified else "unknown",
        "已核對同一帳本、時效與本月預算。" if verified else "帳本完整性、估值時效或本月預算未全部核對。",
        "核對資產、負債、估值日期及當月預算，完成全戶資料確認。", HOME)
    runway_level = _band(f["runway"], e["runway_floor"], e["runway_target"], verified)
    if f["goal_overallocated"]: runway_level = "danger"
    add("runway", "safety", "安全護城河", flag_level({"RUNWAY","BUFFER","OVERBOOK"},runway_level),
        f"登記情境 {fmt(f['runway'],' 月')}；有效底線 {fmt(e['runway_floor'],' 月')}／目標 {fmt(e['runway_target'],' 月')}。"
        + (" 專款有超額保留。" if f["goal_overallocated"] else ""),
        "檢查可動用資產、專款扣除、必要支出與防禦池壓力。", RADAR)
    pledge_level = "ready" if f["pledge_active"]==0 and f["pledge_ok"] else _band(
        f["weakest"], e["pledge_floor"], e["pledge_target"], f["pledge_ok"])
    if f["risk_danger"]: pledge_level = "danger"
    elif f["risk_unknown"] and pledge_level != "danger": pledge_level = "unknown"
    add("pledge", "safety", "質押契約與槓桿風險",
        flag_level({"RISK_CONTRACT","PLEDGE","PLEDGE_DATA"},pledge_level),
        f"已登記有效契約 {f['pledge_active']} 筆；最低維持率 {fmt(f['weakest'],'%')}；"
        f"家庭底線 {fmt(e['pledge_floor'],'%')}／目標 {fmt(e['pledge_target'],'%')}。"
        + (" 雷達有危險項目。" if f["risk_danger"] else " 雷達資料仍待核對。" if f["risk_unknown"] else ""),
        "逐筆核對契約、到期日、認列擔保品、警戒線和壓力測試。", RADAR)
    add("insurance", "safety", "家庭保障缺口",
        issue(bool(f["insurance_gaps"]),f["insurance_complete"],True) if f["insurance_gaps"] or not f["insurance_complete"]
        else issue(bool(f["other_insurance_gaps"]),True),
        f"已知身故／醫療正缺口情境 {len(f['insurance_gaps'])} 項；"
        + ("登記範圍已核對。" if f["insurance_complete"] else "保障情境未完整核對，不能當作沒有缺口。"),
        "逐成員與事件核對保單、保障及保費；不可將不同情境缺口直接相加。", INS)

    exposure_bad=f["leverage"] is not None and f["leverage"]>e["leverage_max"]
    concentration_bad=a["concentration"] is not None and a["concentration"]>num(p["concentration_max"])
    drift_bad=a["drift"] is not None and a["drift"]>num(p["drift_max"])
    allocation_bad=any(v is not None and not num(p[k+"_min"])<=v<=num(p[k+"_max"]) for k,v in a["ratios"].items())
    known_alloc=verified and a["complete"] and all(v is not None for v in (a["concentration"],a["drift"],f["leverage"]))
    add("allocation", "capital", "集中度、配置與曝險",
        issue(exposure_bad or concentration_bad or drift_bad or allocation_bad,known_alloc),
        f"單一代號集中度 {fmt(a['concentration'],'%')}；配置偏離 {fmt(a['drift'],' 個百分點')}；"
        f"實質曝險 {fmt(f['leverage'],' 倍')}。"
        + (" 至少一項已登記數值超出政策區間。" if exposure_bad or concentration_bad or drift_bad or allocation_bad else ""),
        "核對原型、正二、短債與家庭 IPS；基金成分股重疊需另外研究。", CFA)
    add("research", "capital", "策略研究證據", "ready" if f["research"]["passed"] else "unknown",
        f["research"]["label"]+"；即使研究通過也非實盤放行。",
        "查看 Phase 3.5C 前瞻進度及 Phase 3.6 研究比較，不以歷史或 probe 冒充最新週封存。", ETF)
    add("ips", "capital", "投資政策書與決策紀律", "ready" if f["ips_version"] else "unknown",
        f"IPS v{f['ips_version']}。" if f["ips_version"] else "尚未人工啟用 IPS。下列門檻採現有示範規則。",
        "在投資委員會確認 IPS 與研究門檻，必要時按既有冷靜期重審。", CFA)

    remain=f["monthly_remaining"]
    lev=flag_level({"FLOW","DEBT","CASHFLOW","CASHFLOW_POLICY"},
        "danger" if remain is not None and remain<0 else "unknown" if remain is None or not verified else
        "warning" if f["sr"] is None or f["sr"]<num(p["savings_min"]) else "ready")
    add("cashflow","income","每月預留後的餘裕",lev,
        f"登記預算餘裕 {money(remain)}；儲蓄率 {fmt(f['sr'],'%')}。不等於可直接投入金額。",
        "核對收入、必要開支、債務本息與年度提撥；勿重複計入收入。", CASH)
    annual_known=verified and f["annual_configured"] and f["tax_ok"] and f["premium_budget_known"]
    add("annual","income","年度必要支出與保費／稅務",
        flag_level({"ANNUAL_GAP","ANNUAL_DUE","ANNUAL_OVERDUE"},
                   "danger" if f["annual_overdue"]>0 else issue(f["annual_gap"]>0,annual_known)),
        f"已登記專款缺口 {money(f['annual_gap'])}；逾期缺口 {money(f['annual_overdue'])}。"
        + (" 尚未完整核對年度項目、保費或稅務。" if not annual_known else ""),
        "逐筆確認必要年度帳單、專款及到期日，再核對稅務頁。", CASH)
    if not f["tax_ok"] or f["tax_flags"]:
        add("tax","income","稅務資料",flag_level({"TAX"},"unknown" if not f["tax_ok"] else "ready"),
            "對應年度規則或稅務專款需核對。",
            "確認所得年度、已支援規則及稅金預留；未支援年度不套用舊稅制。", TAX)
    add("debt","income","負債負擔",
        issue(f["high_debt"]>0 or f["dti"] is not None and f["dti"]>num(p["dti_max"]),verified and f["dti"] is not None),
        f"負債收支比 {fmt(f['dti'],'%')}；高於或等於自訂高息門檻 {p['high_interest']}% 的非股票質押負債 {money(f['high_debt'])}。",
        "核對各契約利率、月繳及期限；在現金流頁比較還款情境。", CASH)
    prop_lev=flag_level({"PROPERTY"},issue(f["project_gap"]>0,f["property_ok"]))
    add("property","income","物業與工程專款",prop_lev,
        f"已登記工程額外缺口 {money(f['project_gap'])}；"+("物業資料已核對。" if f["property_ok"] else "物業對帳未完成。"),
        "核對租金、營運費、工程專款及同一資產是否重複登記。", PROP)

    mc=f["retirement_mc"]
    add("retirement","life","退休模型",
        issue(f["retirement_gap"] is not None and f["retirement_gap"]>0 or mc is not None and mc*100<float(p["retirement_min"]),
              f["retirement_verified"] and mc is not None and f["retirement_gap"] is not None),
        f"既有確定性情境缺口 {money(f['retirement_gap'])}；30年模型足額情境比例 {fmt(None if mc is None else mc*100,'%')}（2,000路徑，不是保證）。",
        "核對退休年齡、年金、生活費、通膨及報酬順序風險。", RET)
    dwz_bad=bool(f["dwz_urgent"]) or (f["dwz_usage"] is not None and not num(p["dwz_min"])<=f["dwz_usage"]<=100)
    dwz_known=f["dwz_verified"] and f["dwz_target"] is not None and f["dwz_urgent"] is not None and f["dwz_usage"] is not None
    add("experience","life","人生體驗時間窗",issue(dwz_bad,dwz_known),
        f"本季體驗目標 {money(f['dwz_target'])}；高急迫未排程 {'待核對' if f['dwz_urgent'] is None else str(f['dwz_urgent'])+' 項'}。",
        "確認時間桶、家庭共識與預算；先安排而不代表必須立即花費。", DWZ)
    add("goals","life","一年內人生目標",flag_level({"GOAL_URGENT","GOAL_NEAR","GOAL_RISK","GOAL_MARK"},
                                                 issue(f["near_gap"]>0,verified)),
        f"已登記一年內目標（含逾期）資金缺口 {money(f['near_gap'])}。",
        "確認目標日期、專款及金額，避免與工程或年度帳單重複。", HOME)

    # Safety and essential spending come before growth/lifestyle at equal urgency.
    lens_order={"safety":0,"income":1,"life":2,"capital":3}
    checks.sort(key=lambda r: (ORDER[r["level"]],lens_order[r["lens"]]))
    tasks=[r for r in checks if r["level"]!="ready"]
    status=checks[0]["level"] if checks else "unknown"
    # Ready is scoped explicitly: meaningful checks, not global release/approval.
    report=dict(version=VERSION,today=today,month=today[:7],source_hash=f["source_hash"],
                ips_version=f["ips_version"],status=status,checks=checks,tasks=tasks,
                counts={k:sum(r["level"]==k for r in checks) for k in LEVEL},
                headline=[("已登記月餘裕",money(remain)),("安全護城河",fmt(f["runway"]," 月")),
                          ("最低契約維持率",fmt(f["weakest"],"%"))])
    return report,f

def compare(m,f,amount,confirmed=False):
    """Same one-off unassigned existing cash, three independent hypothetical cases.
    In particular ETF allocation and consumption are NOT equivalent retirement effects.
    All rule results use the existing CFA evaluator, never its mutation API.
    """
    if confirmed is not True: raise ValueError("請先確認虛構金額")
    amount=num(amount,"同一筆虛構金額")
    if amount<=ZERO or amount>num("1e12"):raise ValueError("金額須大於0且不超過1兆")
    scenarios=[dict(label="保留現金（比較基準）",key="retain",status="僅基準，不判定安全",
                    impact=c.plain(dict(cash_before=f["free_cash"],cash_after=f["free_cash"],
                        runway_before=f["runway"],runway_after=f["runway"],
                        retirement_mc_before=f["retirement_mc"],retirement_mc_after=f["retirement_mc"])),
                    veto=[],unknown=[],conditions=[])]
    for key,label in (("etf","投入 ETF（研究情境）"),("experience","家庭體驗（支出情境）")):
        pr=c.proposal(title="顧問團｜虛構單筆用途",**{key:str(amount)})
        r,hours=c.evaluate(m,f,pr,active=bool(f["ips_version"]))
        # Use veto and unknown independently of existing consensus ordering.
        status="有已知阻擋" if r["veto"] else "待資料核對" if r["unknown"] else "需冷靜重審" if hours else "需深入複核"
        scenarios.append(dict(label=label,key=key,status=status,impact=r["impact"],
                              veto=r["veto"],unknown=r["unknown"],conditions=r["conditions"],cooling_hours=hours))
    return dict(amount=c.plain(amount),scenarios=scenarios,release=False)

def report_text(r,source,read_ids=()):
    """Plain text summary without raw account identifiers or names; no persistent writes."""
    reviewed=set(read_ids)
    lines=["# 家庭顧問團｜虛構情境複核清單",f"日期：{r['today']}｜資料來源：{source}",
           f"版本：{r['version']}｜IPS v{r['ips_version']}｜快照：{r['source_hash'][:12]}",
           "此為規則式唯讀摘要，不是專業顧問意見或交易／資金執行指令。",
           "", "## 待辦事項（已閱讀不代表缺口解除）"]
    for q in r["tasks"]:
        box="[x]" if q["code"] in reviewed else "[ ]"
        lines.extend([f"- {box} {q['status']}｜{q['label']}：{q['action']}",
                      f"  - 依據：{q['evidence']}",
                      f"  - 原功能：{q['page']}"])
    if not r["tasks"]:lines.append("目前列入的檢核未產生待辦；不代表所有家庭風險均已排除。")
    lines.extend(["","僅限虛構資料；檔案未加密。"])
    return ("\n".join(lines)+"\n").encode("utf-8")
