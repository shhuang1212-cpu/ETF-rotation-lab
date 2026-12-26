"""Read-only preview of main branch JSON. No inferred accounts, dates or costs."""
import json
from .ledger import num
def preview_legacy(raw):
    if len(raw)>5_000_000: raise ValueError("檔案超過 5 MB")
    d=json.loads(raw.decode("utf-8-sig"))
    if not isinstance(d,dict) or not any(k in d for k in ("holdings","investment_journal","salary_monthly")):
        raise ValueError("不是既有 ETF Rotation Lab 財務備份")
    for k in ("holdings","investment_journal","mortgages","personal_loans","policy_loans"):
        if k in d and (not isinstance(d[k],list) or any(not isinstance(x,dict) for x in d[k])): raise ValueError(f"{k} 不是明細表")
    return {"monthly":{key:str(num(d[key],key)*10000) if key in d and d[key] is not None else None for key in ("salary_monthly","rent_monthly","living_expense","cash_reserve","pledge_used")},
            "holdings":d.get("holdings",[]),"journal":d.get("investment_journal",[]),
            "loans":{k:d.get(k,[]) for k in ("mortgages","personal_loans","policy_loans")}}

def migration_checklist(raw):
    """Strict dry run: identify what must be confirmed, never create ledger events."""
    p=preview_legacy(raw)
    d=json.loads(raw.decode("utf-8-sig"))
    holdings=[]
    for i,h in enumerate(p["holdings"],1):
        code=h.get("代號"); lots=h.get("持有張數")
        shares=None
        try:
            if isinstance(code,str) and lots is not None:
                shares=str(num(lots,"持有張數")*1000)
        except ValueError: pass
        holdings.append({"列":i,"原標的":code,"候選股數":shares,
                         "原平均成本":h.get("平均成本"),"待確認":"券商／期初日／每股成本／未還原市價；勿把庫存當成交"})
    loans=[]
    for name,rows in p["loans"].items():
        for i,l in enumerate(rows,1):
            v=l.get("目前已借(萬)") if name=="policy_loans" else None
            try:v=str(num(v)*10000) if v is not None else None
            except ValueError:v=None
            loans.append({"類別":name,"列":i,"名稱":l.get("名稱",l.get("保單名稱")),
                  "候選本金餘額(TWD)":v,"待確認":"最新本金、實際月繳、合約日期；原始貸款不能當剩餘本金"})
    return {"monthly":p["monthly"],"holding_candidates":holdings,"loan_candidates":loans,
            "journal_count":len(p["journal"]),"account_names":d.get("investment_accounts",[]),
            "warnings":["尚未確認原始備份是否完整／帳戶別及現金來源。","舊持股用張數；股價仍為每股，不能乘一萬。基金或特殊單位須核對。",
                        "原日誌可能和庫存重疊，禁止自動將兩者相加。未確認的手續費／稅、流量、日期、價格均不猜測。",
                        "房屋估值須獨立登記家庭持有份額毛額，不得由擔保品快照重複計入。"]}
