"""Read-only household financial checkup. Deterministic, fictional data only.
No risk-suitability verdict, no portfolio recommendation, no duplicate booking.
"""
from collections import defaultdict
from datetime import date,timedelta
from decimal import Decimal as D
from html import escape
from .ledger import ZERO,num,day
from .decision import decision_snapshot
from .insurance import snapshot as insurance_snapshot

RISK_QUESTIONS={
    "horizon":("預計動用投資資金的時間",("尚未回答","2年內","2–5年","5–10年","10年以上","依目標分開")),
    "drawdown":("假設帳面下跌30%，自述可能反應",("尚未回答","希望先降低波動","需要討論現金需要","可依既定規則等待","不確定")),
    "dependence":("生活費是否依賴投資提款",("尚未回答","高度依賴","部分依賴","暫不依賴","不確定")),
    "comfort":("自述可接受的資產波動",("尚未回答","低","中","高","不確定")),
}
STATUS={"danger":"已知缺口","warning":"需要檢視","unknown":"待核對","ready":"已登記條件符合","na":"尚無適用資料"}
ORDER={"danger":0,"unknown":1,"warning":2,"ready":3,"na":4}

def _fmt_money(x):return "待確認" if x is None else f"NT$ {x:,.0f}"
def _fmt_pct(x):return "待確認" if x is None else f"{x*100:.1f}%"
def _fmt_months(x):return "待確認" if x is None else f"{x:.1f} 月"
def _div(a,b):return None if a is None or b is None or b<=0 else a/b
def _row(label,value,note=""):return {"項目":label,"數值":value,"口徑":note}
def _section(key,name,rows,status,complete,actions,detail=None):
    return dict(key=key,name=name,rows=rows,status=status,status_label=STATUS[status],complete=bool(complete),
                actions=actions,detail=detail or [])
def _state(complete,danger=False,warning=False,na=False):
    if danger:return "danger"
    if not complete:return "unknown"
    if warning:return "warning"
    return "na" if na else "ready"

def build_checkup(m,today,month=None,basis="budget",answers=None,concentration_pct="40"):
    day(today)
    cap=num(concentration_pct,"單一標的集中度參考",positive=True)/100
    if cap>1:raise ValueError("集中度參考須在 0–100%")
    answers=answers or {}
    if not isinstance(answers,dict) or not set(answers)<=set(RISK_QUESTIONS):raise ValueError("風險問卷欄位錯誤")
    risk=[]
    for k,(label,options) in RISK_QUESTIONS.items():
        v=answers.get(k,options[0])
        if v not in options:raise ValueError("風險自述選項錯誤")
        risk.append({"問題":label,"自述":v})
    # This intentionally never queries real accounts, forecasts or mutates the ledger.
    s=decision_snapshot(m,today,month,basis);h=s["household"];r=h["investment"];ins=insurance_snapshot(m,today)
    current=bool(s["reviewed"] and s["all_fresh"] and s["current_basis"])
    net=h["registered_net"];gross=h["registered_gross"];debt=h["registered_debt"]
    debt_ratio=_div(debt,gross);wacd=_div(sum((num(l["balance"])*num(l["rate"])/100 for l in m["loans"]),ZERO),debt)
    balance_complete=bool(current and net is not None and gross is not None and gross>0 and s["runway"] is not None and not any(f["code"] in ("PLEDGE_DATA","GOAL_MARK","BUFFER","PROPERTY") and f["level"]=="unknown" for f in s["flags"]))
    asset_items=defaultdict(lambda:ZERO)
    for a in h["assets"]:asset_items[a["kind"]]+=a["marked_value"]
    asset_rows=[{"資產類別":k,"已登記毛額":_fmt_money(v)} for k,v in sorted(asset_items.items())]
    if m["accounts"]:asset_rows.append({"資產類別":"券商投資帳戶（含現金）","已登記毛額":_fmt_money(r["nav"])})
    balance_actions=[]
    if not balance_complete:balance_actions.append("核對家庭資產、借款及緩衝池的完整性與估值日。")
    if s["runway"] is not None and s["runway"]<num(s["policy"]["runway_green"]):balance_actions.append("盤點可動用現金、目標專款及必要支出，重算護城河缺口。")
    if net is not None and gross>0 and net<=0:balance_actions.append("逐筆核對已登記負債與資產價值，確認淨值缺口。")
    if s["pledge"]>0:
        balance_actions.append("請至槓桿風險雷達核對契約、擔保品、壓力情境及補救容量。")
        balance_complete=balance_complete and s["risk"]["mapped"] and not s["risk"]["unknown"]
    if s["property"]["configured"]:
        if s["property"]["flags"]:balance_actions.append("核對不動產營運、租約與工程專款；請勿重複計入總帳。")
    # Known exceptions appear even if review/freshness is missing, marked as snapshots.
    bd=(net is not None and gross>0 and net<=0) or any(f["level"]=="danger" for f in s["flags"] if f["code"] in ("RUNWAY","PLEDGE","OVERBOOK","RISK_CONTRACT","PROPERTY"))
    bw=any(f["level"]=="warning" for f in s["flags"] if f["code"] in ("RUNWAY","PLEDGE","RISK_CONTRACT","PROPERTY")) or s["pledge"]>0
    balance=_section("balance","資產負債與安全準備",[
        _row("已登記資產毛額",_fmt_money(gross),"含券商現金；不追加擔保品或保險保額"),
        _row("已登記負債本金",_fmt_money(debt)),_row("已登記家庭淨資產",_fmt_money(net)),
        _row("財富階梯", "待估值" if s["ladder"]["level"] is None or not h["oldest"] else f"Level {s['ladder']['level']}｜{s['ladder']['focus']}", "依自訂台幣分界，不是官方財富分級"),
        _row("負債／資產比",_fmt_pct(debt_ratio)),_row("借款加權年利率",_fmt_pct(wacd),"依已登記本金與年利率"),
        _row("合格防禦池（扣現金專款）",_fmt_money(s["pool"]),"登記情境；待核對資格不代表可立即變現"),
        _row("護城河",_fmt_months(s["runway"]),f"自訂底線 {s['policy']['runway_red']} 月／目標 {s['policy']['runway_green']} 月"),
        _row("股票質押本金",_fmt_money(s["pledge"])),_row("最低單筆質押快照",_fmt_pct(None if s["weakest"] is None else s["weakest"]/100),"不是券商追繳認定"),
        _row("契約級最低維持率",_fmt_pct(None if s["risk"]["weakest"] is None else s["risk"]["weakest"]/100),"含登記應計利息及擔保品認列率"),
        _row("實質股票曝險倍數","待確認" if s["risk"]["leverage"] is None else f'{s["risk"]["leverage"]:.2f}x',"依人工輸入係數；未配置的標的不視為零")],
        _state(balance_complete,bd,bw),balance_complete,balance_actions,asset_rows)
    # Use the identical monthly budget or actual basis; adjust known omitted debt service only.
    f=s["flow"];b=next((x for x in m["budgets" if basis=="budget" else "actuals"] if x["month"]==s["month"]),None)
    income=f["income"] if f else None
    net_cf=f["remaining"]-s["funding_gap"] if f is not None else None
    debt_service=None if b is None else num(b["debt_service"])+s["debt_gap"]
    dti=_div(debt_service,income);sr=_div(net_cf,income)
    cash_complete=bool(current and income is not None and income>0 and s["expense"] is not None and s["expense"]>0)
    cd=(net_cf is not None and net_cf<0) or (dti is not None and dti>D(".4")) or any(f["code"] in ("CASHFLOW_POLICY","ANNUAL_OVERDUE","TAX") and f["level"]=="danger" for f in s["flags"])
    cw=(dti is not None and dti>D(".3")) or (sr is not None and sr<D(".3")) or bool(s["debt_gap"]) or bool(s["annual_gap"]) or any(f["code"] in ("CASHFLOW_POLICY","ANNUAL_GAP","ANNUAL_DUE","TAX") and f["level"]=="warning" for f in s["flags"])
    cash_actions=[]
    if not cash_complete:cash_actions.append("核對當月預算或上個完整月的實際月結；確認收入、支出和債務月繳完整。")
    if cd or cw:cash_actions.append("檢查家庭開支、年度大額預留與債務月繳，建立可核對的月度資金缺口。")
    cash_actions.append("確認保費是否已列入收支，不重複扣款。") if ins["policies"] else None
    tax=s["tax"]["selected"]
    if tax is not None:
        cash_complete=cash_complete and tax["verified"]
        if s["tax"]["flags"]:cash_actions.append("核對年度稅務估計與報稅專款，避免重複預留；正式稅額仍須另行複核。")
    cashflow=_section("cash","家庭現金流與負債負擔",[
        _row("家庭月收入",_fmt_money(income)),_row("月度必要支出（含預留）",_fmt_money(s["expense"]),"缺列債務月繳已保守補入"),
        _row("預留後月餘裕",_fmt_money(net_cf),"當月預算含必要追加預留；不等於實際投資入金"),
        _row("年度專款已保留",_fmt_money(s["annual"]["reserved"]),"只扣可動用現金，不新增資產"),_row("年度當月提撥缺口",_fmt_money(s["current_annual_gap"]),"依目前預算估算"),_row("負債收支比 DTI",_fmt_pct(dti),"月度本息／登記收入；30%、40%示範檢核線"),
        _row("預留後儲蓄率",_fmt_pct(sr),"餘裕／收入；30%示範檢核線"),
        _row("被動息收覆蓋率（規劃）",_fmt_pct(s["income_cover"]),"不含提領情境；息收未核對則未知"),
        _row("月度被動收入覆蓋率（收支拆分）",_fmt_pct(s["monthly_metrics"]["pcr"] if s["monthly_metrics"] else None),"使用所選月已登記分類，不重複加股息／債息"),
        _row("已知年保費小計",_fmt_money(ins["annual_known_premium"] if ins["eligible"] else None),"不另行自動扣除")]+([_row("所得年度估計補退稅（負為退）",_fmt_money(tax["balance"]),str(tax["year"])+"年度有限範圍試算"),_row("報稅專款估計未備金額",_fmt_money(tax["gap"]),"僅與既有專款核對，未自動記帳")] if tax is not None else []),
        _state(cash_complete,cd,cw),cash_complete,cash_actions)
    # Aggregate repeated security codes across brokers. No fund constituent look-through.
    by_symbol=defaultdict(lambda:ZERO)
    valid_marks=all(p["market_value"] is not None for p in r["positions"]) and r["nav"] is not None
    if valid_marks:
        for p in r["positions"]:by_symbol[p["symbol"]]+=p["market_value"]
    securities=sum(by_symbol.values(),ZERO) if valid_marks else None
    rank=sorted(by_symbol.items(),key=lambda x:(-x[1],x[0]))
    largest=(rank[0][1]/securities if rank and securities and securities>0 else None)
    inv_complete=bool(current and valid_marks and m["accounts"])
    concentration=largest is not None and largest>cap
    inv_actions=[]
    if not inv_complete:inv_actions.append("核對券商持股、價格日期及入出金；缺價時不計算集中度。")
    if concentration:inv_actions.append("檢視同一代號集中度，並另外研究 ETF 底層重疊曝險。")
    if r["positions"]:inv_actions.append("確認策略與家庭風險限制一致；完整槓桿曝險與策略回測尚待實作。")
    investment=_section("investment","投資組合與集中度",[
        _row("券商含現金投資淨值",_fmt_money(r["nav"])),_row("已登記證券市值",_fmt_money(securities)),
        _row("估計時間加權報酬",_fmt_pct(r["twr"]),"依已登記歷史序列；非年化"),
        _row("最大歷史回撤",_fmt_pct(r["mdd"]),"依已登記序列；非極端風險預測"),
        _row("最大單一代號集中度",_fmt_pct(largest),f"分母為所有已核價證券市值，排除現金；參考 {cap*100:.1f}%，不含成分股穿透")],
        _state(inv_complete,False,concentration,not r["positions"]),inv_complete,inv_actions,
        [{"證券代號":k,"市值":_fmt_money(v),"證券市值占比":_fmt_pct(_div(v,securities))} for k,v in rank])
    # A complete current set of checked assumptions is not the same as full risk coverage.
    ins_complete=bool(ins["policies"] and ins["scenarios"] and not ins["pending_policies"] and
                      not ins["pending_scenarios"] and not ins["premium_unknown"] and not ins["review_due"] and ins["eligible"])
    ins_actions=[]
    if not ins_complete:ins_actions.append("至保單清冊核對有效期間、保障條件、保費與未填情境；空白不代表零保障。")
    if ins["positive_gaps"]:ins_actions.append("逐成員、逐事件核對已知保障情境缺口；缺口不能相加，也不是建議投保額。")
    if ins["expiries"]:ins_actions.append("確認90日內保障截止契約的實際續保或到期條件。")
    insurance=_section("insurance","家庭保險與保障情境",[
        _row("已登記保單",f"{ins['policies']} 筆"),_row("已知年保費小計",_fmt_money(ins["annual_known_premium"] if ins["eligible"] else None)),
        _row("有正缺口的情境",f"{ins['positive_gaps']} 筆","依已登記資料，不是應購保額"),
        _row("待核對保單／情境",f"{ins['pending_policies']}／{ins['pending_scenarios']} 筆"),
        _row("90日內保障截止",f"{len(ins['expiries'])} 筆")],
        _state(ins_complete,False,bool(ins["positive_gaps"] or ins["expiries"])),ins_complete,ins_actions,
        [{"成員代號":q["member"],"事件":q["risk"],"假設需求":_fmt_money(q["need"]),"依已知資源試算缺口":_fmt_money(q["gap"]),"資料狀態":q["quality"]} for q in ins["scenarios"]])
    # Existing FI snapshot; not a retirement forecast. Show goals separately.
    fi_complete=bool(current and s["fi_gap"] is not None and s["expense"] is not None and s["expense"]>0)
    goals=[g for g in s["goal_rows"] if g["status"]=="計畫中"]
    retire_actions=[]
    if not fi_complete:retire_actions.append("核對退休基本支出、被動收入與可投資資產。")
    if s["fi_gap"] is not None and s["fi_gap"]>0:retire_actions.append("建立退休年齡與支出情境，待完整退休模擬驗證資金缺口。")
    if s["near_gap"]>0:retire_actions.append("核對未來一年（含逾期）人生里程碑的資金安排。")
    ret=s["retirement"];rq=ret["projection"]
    if ret["configured"]:
        if not ret["verified"]:retire_actions.append("核對退休假設、估值、負債清償及年金／支出來源。")
        retire_actions.append("退休頁提供有限蒙地卡羅與提領護欄；本報告僅呈現確定性情境，沒有保證成功率。")
    else:retire_actions.append("至退休現金流與財富自由建立退休年齡、通膨、年金及報酬順序情境。")
    extra_ret=[_row("計畫退休年齡",str(ret["retire_age"])+" 歲"),_row("退休規劃情境所需本金",_fmt_money(rq["target"] if rq else None),"已假設清償全部登記負債"),_row("Coast FI 尚需本金",_fmt_money(rq["coast_gap"] if rq else None),"不再新增投資的確定性門檻")] if ret["configured"] else []

    dwz=s["dwz"]
    if dwz["configured"]:
        extra_ret += [_row("DWZ 當季體驗預算",_fmt_money(dwz["quarter"]["target"]),"規劃金額，非已扣款"),
                      _row("DWZ 急迫待安排體驗",str(dwz["urgent"])+" 項","自訂窗口，不代表健康預測")]
        retire_actions.append("至人生管理頁核對時間桶、贈與及退休安全底線；不重複登記專款。")
    retirement=_section("retirement","財務自由與人生目標",[
        _row("扣目標專款後 FI 資產基礎",_fmt_money(s["fi_base"]),"情境基礎，不等於可立即變現金額"),
        _row("FI 目標資產情境",_fmt_money(s["fi_need"]),f"假設總報酬提領率 {s['withdraw_rate']*100:.2f}%；不另加股債息"),
        _row("FI 情境缺口",_fmt_money(s["fi_gap"])),_row("FI 總報酬情境覆蓋率",_fmt_pct(s["fi_cover"])),
        _row("待執行人生目標",f"{len(goals)} 項"),_row("一年內目標資金缺口（含逾期）",_fmt_money(s["near_gap"]))]+extra_ret,
        _state(fi_complete,bool(s["urgent_gap"]),bool(s["fi_gap"] and s["fi_gap"]>0 or s["near_gap"]>0)),fi_complete,retire_actions,
        [{"目標":g["name"],"日期":g["date"],"目標金額":_fmt_money(num(g["target"])),"未備資金":_fmt_money(g["gap"])} for g in goals])
    sections=[balance,cashflow,investment,insurance,retirement]
    actions=[dict(area=q["name"],status=q["status_label"],priority=ORDER[q["status"]],task=a) for q in sections for a in q["actions"]]
    actions.sort(key=lambda x:x["priority"])
    assessed=sum(q["complete"] for q in sections)
    # Known problems are not erased by incomplete data; missing information precludes a green aggregate.
    statuses={q["status"] for q in sections}
    overall="danger" if "danger" in statuses or s["status"]=="danger" else "unknown" if assessed<5 or s["status"]=="unknown" else "warning" if "warning" in statuses or s["status"]=="warning" else "ready"
    return dict(version="checkup-v1",today=today,month=s["month"],basis="月度預算" if basis=="budget" else "實際月結",
        oldest=h["oldest"],newest=h["newest"],reviewed=s["reviewed"],current=s["current_basis"],overall=overall,
        overall_label=STATUS[overall],assessed=assessed,sections=sections,actions=actions,risk=risk,
        risk_note="風險意願為本人自述，客觀承擔能力須另看護城河、負債、現金流與保障。這不是正式適合度評估，不推導配置比例。",
        headline=[_row("已登記家庭淨資產",_fmt_money(net)),_row("預留後月餘裕",_fmt_money(net_cf)),
                  _row("安全護城河",_fmt_months(s["runway"])),_row("FI 情境缺口",_fmt_money(s["fi_gap"]))])

def render_html(report):
    """Self-contained, escaped, offline printable report; no scripts, tracking or remote assets."""
    esc=lambda x:escape(str(x),quote=True)
    def table(rows):
        if not rows:return "<p>未登記適用資料。</p>"
        keys=list(rows[0]);return "<table><thead><tr>"+"".join("<th>"+esc(k)+"</th>" for k in keys)+"</tr></thead><tbody>"+"".join("<tr>"+"".join("<td>"+esc(row.get(k,""))+"</td>" for k in keys)+"</tr>" for row in rows)+"</tbody></table>"
    style="""<style>*{box-sizing:border-box}body{margin:32px auto;max-width:1000px;padding:0 24px;color:#182839;background:#fff;font-family:Arial,'Microsoft JhengHei','Noto Sans TC',sans-serif;line-height:1.55}h1{margin:0;font-size:30px}h2{font-size:20px;border-bottom:2px solid #167267;padding-bottom:6px;margin:24px 0 10px}p{margin:6px 0}small{color:#42566a}.kpis{display:grid;grid-template-columns:repeat(2,1fr);gap:10px;margin:20px 0}.kpi{padding:14px;border:1px solid #c8d6d8;border-radius:8px}.kpi b{display:block;font-size:24px}table{border-collapse:collapse;width:100%;margin:10px 0;font-size:14px}th,td{text-align:left;padding:8px;border-bottom:1px solid #d9e1e5;vertical-align:top;overflow-wrap:anywhere}th{background:#eaf1f2}.status{font-size:13px;border:1px solid #aaa;border-radius:6px;padding:3px 8px;white-space:nowrap}.danger{color:#a42532}.warning{color:#79510a}.unknown{color:#495b70}.ready{color:#12655b}.notice{background:#eef4f5;border-left:4px solid #167267;padding:12px}footer{margin:24px 0;border-top:1px solid #ccc;padding-top:10px;font-size:12px}@page{size:A4;margin:12mm}@media print{body{margin:0;padding:0;max-width:none}h2{break-after:avoid}tr,.kpi{break-inside:avoid}.notice{background:#fff}thead{display:table-header-group}}@media(max-width:540px){.kpis{grid-template-columns:1fr}body{margin:16px auto;padding:0 14px}}</style>"""
    html=["<!doctype html><html lang='zh-Hant'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'><title>家庭財務健檢報告</title>",style,"</head><body><small>FAMILY WEALTH OS｜家庭財務健檢 · 情境試算</small><h1>家庭財務健檢報告</h1>"]
    html.append("<p>報告日 "+esc(report["today"])+" ｜ 收支 "+esc(report["month"])+" · "+esc(report["basis"])+" ｜ 估值 "+esc(report["oldest"] or "未登記")+" ～ "+esc(report["newest"] or "未登記")+"</p>")
    html.append("<div class='notice'><b>整體檢核："+esc(report["overall_label"])+"</b>　符合本版資料盤點條件的構面 "+str(report["assessed"])+"/5。僅為虛構帳本快照，不代表實際財務、保障或投資安全認證。</div>")
    html.append("<div class='kpis'>"+"".join("<div class='kpi'>"+esc(x["項目"])+"<b>"+esc(x["數值"])+"</b></div>" for x in report["headline"])+"</div>")
    for q in report["sections"]:
        html.append("<section><h2>"+esc(q["name"])+" <span class='status "+esc(q["status"])+"'>"+esc(q["status_label"])+"</span></h2>"+table(q["rows"]))
        if q["detail"]:html.append(table(q["detail"]))
        html.append("</section>")
    html.append("<h2>風險意願與承擔能力</h2>"+table(report["risk"])+"<p>"+esc(report["risk_note"])+"</p>")
    html.append("<h2>年度改善與核對清單</h2>"+table([{"構面":a["area"],"狀態":a["status"],"待辦事項":a["task"]} for a in report["actions"]]))
    html.append("<footer>資料來自本次已登記家庭帳本、投資日誌、保單及既有 FI 情境。未知不視為零，未完成完整退休／曝險／保單理賠模型。此報告為虛構情境工具，不代替正式適合度、投資、保險、稅務或退休專業評估。<br>匯出不加密，禁止加入真實個人資料。</footer></body></html>")
    return "".join(html).encode("utf-8")
