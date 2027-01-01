"""Phase 9B closed-pilot cloud client. SQL RPCs are the authorization boundary.
No shared cache, legacy ledger, direct table access, secret/service-role key or caller identity input.
"""
from datetime import date
from decimal import Decimal
from hashlib import sha256
from uuid import UUID
from .cloud_store import CloudStore, StoreError, Login, Conflict, SessionExpired, validate_config

ROLES = {"owner": "戶長（管理）", "editor": "成員（可編輯）", "viewer": "成員（僅檢視）"}
FIELDS = {
    "cash": "可動用現金",
    "investments": "投資市值（不含現金）",
    "other_assets": "其他資產市值（不含前兩項）",
    "debt": "負債未償本金",
    "monthly_income": "每月收入",
    "monthly_expenses": "每月生活及必要支出（不含還款及下項）",
    "monthly_debt": "每月還款",
    "monthly_reserve": "每月其他預留款",
}
LIMIT = 10**12

def uid(value):
    try:
        if not isinstance(value,str): raise ValueError()
        return str(UUID(value))
    except (ValueError,TypeError,AttributeError):
        raise StoreError("識別資料不符，已停止操作") from None

def _record(obj, keys):
    if not isinstance(obj,dict) or set(obj)!=set(keys):
        raise StoreError("雲端回應格式不符，已停止操作")
    return obj

def _label(value):
    if not isinstance(value,str) or not 1<=len(value.strip())<=40 or any(ord(c)<32 or ord(c)==127 for c in value):
        raise StoreError("請輸入 1–40 字的虛構家庭名稱")
    return value.strip()

def _role(value,member_only=False):
    if not isinstance(value,str) or value not in ROLES or (member_only and value=="owner"):
        raise StoreError("成員權限不符")
    return value

def _revision(value, zero=False):
    if type(value) is not int or value < (0 if zero else 1) or value>=2**63-1:
        raise StoreError("雲端版本不符")
    return value

def validate_amounts(values):
    _record(values,FIELDS)
    for k,v in values.items():
        if v is not None and (type(v) is not int or not 0<=v<=LIMIT):
            raise StoreError(f"{FIELDS[k]}：請填入 0 至 1 兆的整數，未知請留白")
    return dict(values)

def parse_amounts(values):
    _record(values,FIELDS)
    result={}
    for k,v in values.items():
        if not isinstance(v,str): raise StoreError("金額欄位不符")
        v=v.strip()
        if not v: result[k]=None
        elif len(v)<=13 and v.isascii() and v.isdecimal(): result[k]=int(v)
        else: raise StoreError(f"{FIELDS[k]}：請使用整數（不加逗號），未知留白")
    return validate_amounts(result)

def _day(value,today=None):
    try:
        if not isinstance(value,str): raise ValueError()
        d=date.fromisoformat(value)
        if d.isoformat()!=value or d<date(2000,1,1) or (today and d>today):
            raise ValueError()
        return value
    except (ValueError,TypeError): raise StoreError("資料日期不符") from None

def summary(values):
    v=validate_amounts(values)
    def combine(keys,calc):
        return calc(*[v[k] for k in keys]) if all(v[k] is not None for k in keys) else None
    net=combine(("cash","investments","other_assets","debt"),lambda a,b,c,d:a+b+c-d)
    surplus=combine(("monthly_income","monthly_expenses","monthly_debt","monthly_reserve"),lambda a,b,c,d:a-b-c-d)
    expense=combine(("monthly_expenses","monthly_debt","monthly_reserve"),lambda a,b,c:a+b+c)
    months=Decimal(v["cash"])/Decimal(expense) if v["cash"] is not None and expense is not None and expense>0 else None
    return {"net":net,"surplus":surplus,"months":months,"filled":sum(x is not None for x in v.values())}

def _snapshot(obj):
    if obj is None: return None
    _record(obj, {*FIELDS,"revision","as_of","updated_at"})
    _revision(obj["revision"]);_day(obj["as_of"])
    if not isinstance(obj["updated_at"],str) or not obj["updated_at"]: raise StoreError("雲端時間不符")
    validate_amounts({k:obj[k] for k in FIELDS})
    return dict(obj)

def _rows(value,keys):
    if not isinstance(value,list): raise StoreError("雲端清單不符")
    seen=set()
    for row in value:
        _record(row,keys); rowid=uid(row["id"])
        if rowid in seen: raise StoreError("雲端清單重複")
        seen.add(rowid)
        _role(row["role"],"expires_at" in keys or "email" in keys)
        if "label" in keys: _label(row["label"])
        if "email" in keys and (not isinstance(row["email"],str) or len(row["email"])>254):
            raise StoreError("帳號資料不符")
        if "expires_at" in keys and not isinstance(row["expires_at"],str):
            raise StoreError("邀請資料不符")
    return value

def config_mode(family,legacy):
    """Disabled by default; malformed or simultaneous enablement is fail-closed."""
    from collections.abc import Mapping
    for cfg in (family,legacy):
        if not isinstance(cfg,Mapping) or type(cfg.get("enabled",False)) is not bool:
            raise StoreError("雲端模式設定不符")
    if family.get("enabled",False):
        if legacy.get("enabled",False): raise StoreError("家庭封測與舊個人封測不可同時啟用")
        if family.get("test_only") is not True: raise StoreError("家庭封測必須明確設定 test_only = true")
        validate_config(family.get("url"),family.get("publishable_key"))
        return "family"
    return "legacy" if legacy.get("enabled",False) else "demo"

class FamilyStore:
    def __init__(self,url,key,transport=None):
        self._client=CloudStore(url,key,transport)
        self.binding=sha256((self._client.url+"\n"+key).encode()).hexdigest()

    def signin(self,email,password):
        return self._client.signin(email,password)

    def logout(self,login):
        self._client._request("POST","/auth/v1/logout?scope=local",login)

    def _rpc(self,login,name,body):
        if type(login) is not Login: raise SessionExpired("請先登入")
        return self._client._request("POST","/rest/v1/rpc/wo9b_"+name,login,body)

    def list(self,login):
        obj=_record(self._rpc(login,"list",{}),{"families","invitations"})
        _rows(obj["families"],{"id","label","role"})
        _rows(obj["invitations"],{"id","label","role","expires_at"})
        return obj

    def create(self,login,label):
        return uid(self._rpc(login,"create",{"p_label":_label(label)}))

    def get(self,login,family):
        family=uid(family)
        obj=_record(self._rpc(login,"get",{"p_family":family}),{"id","label","role","snapshot"})
        if uid(obj["id"])!=family: raise StoreError("家庭身分不符，已停止顯示")
        _label(obj["label"]);_role(obj["role"]);_snapshot(obj["snapshot"])
        return obj

    def save(self,login,family,revision,as_of,values,today=None):
        family=uid(family);_revision(revision,True);_day(as_of,today)
        body={"p_family":family,"p_revision":revision,"p_as_of":as_of}
        body.update({"p_"+k:v for k,v in validate_amounts(values).items()})
        rev=_revision(self._rpc(login,"save",body))
        if rev!=revision+1: raise StoreError("儲存版本不一致，請重新讀取")
        return rev

    def members(self,login,family):
        obj=_record(self._rpc(login,"members",{"p_family":uid(family)}),{"members","invitations"})
        _rows(obj["members"],{"id","email","role"})
        _rows(obj["invitations"],{"id","email","role","expires_at"})
        return obj

    def invite(self,login,family,email,role):
        if not isinstance(email,str) or not 3<=len(email.strip())<=254 or "@" not in email:
            raise StoreError("請輸入已建立的封測帳號 Email")
        return uid(self._rpc(login,"invite",{"p_family":uid(family),"p_email":email.strip(),"p_role":_role(role,True)}))

    def respond(self,login,invite,accept):
        if type(accept) is not bool: raise StoreError("需明確接受或拒絕")
        self._ok(self._rpc(login,"respond",{"p_invite":uid(invite),"p_accept":accept}))

    def revoke(self,login,family,target,kind):
        if kind not in ("member","invite"): raise StoreError("撤銷類型不符")
        self._ok(self._rpc(login,"revoke",{"p_family":uid(family),"p_target":uid(target),"p_kind":kind}))

    def leave(self,login,family):
        self._ok(self._rpc(login,"leave",{"p_family":uid(family)}))

    @staticmethod
    def _ok(value):
        if value is not True: raise StoreError("操作結果未確認，請重新讀取")
