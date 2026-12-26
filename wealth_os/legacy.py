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
