"""Opt-in Supabase demo storage. No shared cache, no service role, no secrets in backups.
Uses HTTPS Auth and PostgREST with the signed-in user's token and optimistic locking.
The server configuration must be supplied by the operator; never accept an arbitrary URL from UI.
"""
from dataclasses import dataclass,field
from urllib.parse import urlencode,urlsplit
from urllib.request import Request,build_opener,HTTPRedirectHandler
from urllib.error import HTTPError,URLError
import base64,json,re,time,uuid
from .ledger import export_model,import_model

class StoreError(ValueError): pass
class Conflict(StoreError): pass
class SessionExpired(StoreError): pass
class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

def validate_config(url,key):
    if not isinstance(url,str):raise StoreError("請設定官方 Supabase HTTPS 專案網址")
    u=urlsplit(url)
    if u.scheme!="https" or not re.fullmatch(r"[a-z0-9-]+\.supabase\.co",u.netloc) or u.path not in ("","/") or u.query or u.fragment:
        raise StoreError("請設定官方 Supabase HTTPS 專案網址")
    if not isinstance(key,str): raise StoreError("需設定公開客戶端金鑰")
    if key.startswith("sb_publishable_") and len(key)>20: return url.rstrip("/")
    try:
        parts=key.split(".")
        if len(parts)!=3: raise ValueError()
        prefix=parts[1]; payload=json.loads(base64.urlsafe_b64decode(prefix+"="*((-len(prefix))%4)))
        if payload.get("role")!="anon": raise ValueError()
    except Exception:
        raise StoreError("只允許 publishable／anon key；禁止 service_role 或 secret key") from None
    return url.rstrip("/")

@dataclass(frozen=True)
class Login:
    user_id:str
    token:str=field(repr=False)
    expires_at:float

class CloudStore:
    def __init__(self,url,key,transport=None):
        self.url=validate_config(url,key)
        self.key=key
        self.transport=transport or self._https

    def _https(self,method,path,headers,body):
        req=Request(self.url+path, data=None if body is None else json.dumps(body,ensure_ascii=False,allow_nan=False).encode(),
                    headers=headers,method=method)
        try:
            with build_opener(_NoRedirect()).open(req,timeout=15) as res:
                raw=res.read(15_000_001)
                if len(raw)>15_000_000: raise StoreError("回應過大")
                return json.loads(raw) if raw else None
        except HTTPError as exc:
            if exc.code==401: raise SessionExpired("登入失效或憑證無效，請重新登入") from None
            if exc.code==409: raise Conflict("儲存版本衝突，請重新載入雲端帳本") from None
            raise StoreError(f"雲端服務拒絕操作（HTTP {exc.code}），請檢查專案設定") from None
        except (URLError,OSError,TimeoutError,ValueError) as exc:
            if isinstance(exc,StoreError): raise
            raise StoreError("雲端服務連線或回應異常；未確認儲存，請重新載入雲端帳本") from None

    def _request(self,method,path,login=None,body=None,write=False):
        headers={"apikey":self.key,"Content-Type":"application/json","Accept":"application/json"}
        if login:
            if time.time()>=login.expires_at: raise SessionExpired("登入已逾時，請重新登入")
            headers["Authorization"]="Bearer "+login.token
        if write:headers["Prefer"]="return=representation"
        return self.transport(method,path,headers,body)

    def signin(self,email,password):
        if not email or not password:raise StoreError("請填入測試帳號與密碼")
        result=self._request("POST","/auth/v1/token?grant_type=password",body={"email":email,"password":password})
        try:
            token=result["access_token"]; seconds=float(result["expires_in"])
            if not isinstance(token,str) or not token or not 0<seconds<=86400:raise ValueError()
            login=Login(str(uuid.UUID(result["user"]["id"])),token,time.time()+seconds-5)
            # Verify identity by querying Auth using the issued bearer, not a user-entered id.
            user=self._request("GET","/auth/v1/user",login)
            if str(uuid.UUID(user["id"]))!=login.user_id:raise ValueError()
            return login
        except (KeyError,TypeError,ValueError) as exc:
            if isinstance(exc,StoreError):raise
            raise StoreError("登入資訊格式異常") from None

    def _path(self,login,revision=None):
        q={"owner_id":"eq."+login.user_id,"select":"owner_id,revision,ledger"}
        if revision is not None:q["revision"]="eq."+str(revision)
        return "/rest/v1/wealth_os_demo_ledgers?"+urlencode(q)

    def _one(self,rows,login):
        if not isinstance(rows,list) or len(rows)>1:raise StoreError("帳本回應格式異常")
        if not rows:return None
        row=rows[0]
        if not isinstance(row,dict) or row.get("owner_id")!=login.user_id or type(row.get("revision")) is not int or row["revision"]<1:
            raise StoreError("帳本身份／版本不符，已停止讀寫")
        try:
            return import_model(json.dumps(row["ledger"],ensure_ascii=False).encode()),row["revision"]
        except (ValueError,KeyError,TypeError,ArithmeticError):
            raise StoreError("雲端帳本驗證失敗，未覆蓋目前資料") from None

    def load(self,login):
        return self._one(self._request("GET",self._path(login),login),login)

    def save(self,login,model,expected_revision):
        raw=export_model(model)
        if len(raw)>5_000_000:raise StoreError("帳本超過 5 MB")
        ledger=json.loads(raw)
        if expected_revision is None:
            rows=self._request("POST","/rest/v1/wealth_os_demo_ledgers",login,
                    {"owner_id":login.user_id,"revision":1,"ledger":ledger},write=True)
            next_rev=1
        else:
            if type(expected_revision) is not int or expected_revision<1:raise StoreError("儲存版本無效")
            next_rev=expected_revision+1
            rows=self._request("PATCH",self._path(login,expected_revision),login,{"revision":next_rev,"ledger":ledger},write=True)
        res=self._one(rows,login)
        if res is None:raise Conflict("另一工作階段已更新；請重新載入，避免覆寫")
        saved,rev=res
        if rev!=next_rev or saved!=model:raise StoreError("雲端寫入回讀不一致，請重新載入確認")
        return rev
