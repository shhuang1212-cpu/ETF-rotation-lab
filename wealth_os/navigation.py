"""Phase 9A: navigation and read-only household overview.

No roles, authentication, portfolio rules, ledger mutations or network calls.
Canonical route names are the existing app's dispatch names.
"""
from datetime import date, timedelta
from math import isfinite
from .checkup import build_checkup

HOME = "我的家庭首頁"
OVERVIEW = "家庭財富總覽"
CHECKUP = "家庭財務健檢報告"
EDIT = "編輯財務資料"
ROUTE_KEY = "nav9a_route"
PERIOD_KEY = "nav9a_period"
CAP_KEY = "nav9a_concentration"
GROUPS = (
    ("family", "家庭財務", (
        ("overview", OVERVIEW, "財富總覽與人生目標"),
        ("checkup", CHECKUP, "家庭財務健檢"),
        ("cashflow", "家庭現金流與負債管理", "現金流與負債"),
        ("insurance", "保險與家庭風險", "保險與家庭保障"),
        ("governance", "家庭財富治理中心", "家庭會議與複核"),
    )),
    ("invest", "投資與風險", (
        ("rotation", "每月存股與 ETF 輪動", "ETF 存股與輪動"),
        ("radar", "槓桿風險雷達與防禦緩衝池", "槓桿風險雷達"),
        ("journal", "投資日誌", "投資日誌"),
        ("research", "策略研究與量化回測實驗室", "策略研究與回測"),
        ("cfa", "AI 投資委員會｜CFA Agent", "AI 投資委員會"),
    )),
    ("life", "人生目標", (
        ("retire", "退休現金流與財富自由", "退休與財富自由"),
        ("dwz", "Die With Zero 人生管理", "人生體驗與時間桶"),
        ("property", "不動產資產與經營管理", "不動產管理"),
        ("tax", "個人稅務與節稅", "個人稅務"),
    )),
    ("advisor", "AI 與顧問服務", (
        ("family_advisor", "AI 家庭顧問團", "AI 家庭顧問團"),
        ("line_saving", "LINE 智慧存股管家", "LINE 存股管家"),
        ("line_advisor", "AI 財務顧問與 LINE 整合", "LINE 財務顧問預覽"),
        ("saas_advisor", "SaaS 顧問服務整合中心", "顧問服務工作台"),
    )),
    ("settings", "資料、會員與設定", (
        ("edit", EDIT, "編輯財務資料"),
        ("membership", "多會員與個人化管理", "多會員與個人化"),
        ("saas", "家庭治理與 SaaS 商業化", "家庭權限與 SaaS 營運"),
        ("backup", "匯入與備份", "匯入與備份"),
    )),
)
ROUTES = {route: (ident, group, label) for _, group, entries in GROUPS
          for ident, route, label in entries}
ROUTES[HOME] = ("home", "", HOME)
BASIS_LABELS = {"budget": "月度預算", "actual": "實際月結"}
SECTION_ROUTES = {
    "balance": OVERVIEW,
    "cash": "家庭現金流與負債管理",
    "investment": "AI 投資委員會｜CFA Agent",
    "insurance": "保險與家庭風險",
    "retirement": "退休現金流與財富自由",
}
LEVEL_ORDER = {"danger": 0, "unknown": 1, "warning": 2, "ready": 3, "na": 4}
GUIDE = (
    (EDIT, "整理家庭資料", "先登記每月收支，再核對資產、負債。", "前往填寫資料"),
    (CHECKUP, "找出財務缺口", "從五大財務構面找出需要核對的地方。", "查看健檢"),
    (OVERVIEW, "規劃人生目標", "在財富總覽展開「管理人生里程碑／專款」。", "進入財富總覽"),
)


def current_route(state):
    route = state.get(ROUTE_KEY)
    if type(route) is not str or route not in ROUTES:
        route = HOME
        state[ROUTE_KEY] = route
    return route


def go_to(state, route):
    if type(route) is not str or route not in ROUTES:
        raise ValueError("未知的導覽頁面")
    state[ROUTE_KEY] = route


def expected_month(today, basis):
    d = date.fromisoformat(today)
    if basis == "actual":
        d = d.replace(day=1) - timedelta(days=1)
    return d.strftime("%Y-%m")


def month_options(m, today, basis):
    if basis not in BASIS_LABELS:
        raise ValueError("未知收支基準")
    expected = expected_month(today, basis)
    return sorted({expected, *(r["month"] for r in m["budgets" if basis == "budget" else "actuals"])}, reverse=True)


def normalize_period(m, today, prior=None):
    prior = prior if type(prior) is dict else {}
    basis = prior.get("basis")
    if type(basis) is not str or basis not in BASIS_LABELS:
        basis = "budget"
    month = prior.get("month")
    if month not in month_options(m, today, basis):
        month = expected_month(today, basis)
    return {"basis": basis, "month": month}


def concentration(value):
    try:
        v = float(value)
        if type(value) is bool or not isfinite(v) or not 1 <= v <= 100:
            return 40.0
        return v
    except (ValueError, TypeError, OverflowError):
        return 40.0


def overview(m, today, period, concentration_pct=40):
    """Project the existing checkup report, preserving unknown and severity.

    Each visible task is taken from the actual report and routes to its original
    module. No new risk ranking, threshold, or recommendation is calculated.
    """
    p = normalize_period(m, today, period)
    report = build_checkup(m, today, p["month"], p["basis"], concentration_pct=str(concentration(concentration_pct)))
    sections = []
    for section in report["sections"]:
        route = SECTION_ROUTES.get(section["key"], CHECKUP)
        sections.append({
            "key": section["key"], "name": section["name"],
            "status": section["status"], "label": section["status_label"],
            "action": section["actions"][0] if section["actions"] else "查看此構面的完整檢核。",
            "route": route,
        })
    tasks = sorted((x for x in sections if x["status"] in ("danger", "unknown", "warning")),
                   key=lambda x: LEVEL_ORDER[x["status"]])
    return {"report": report, "period": p, "sections": sections, "tasks": tasks,
            "headline": [(x["項目"], x["數值"]) for x in report["headline"][:3]]}
