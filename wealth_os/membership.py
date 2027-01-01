"""Phase 7: fictional membership, scoped data projection and private LINE binding sandbox.

This is an in-process test service, NOT production authentication, authorization,
a persistent RLS store or a LINE endpoint. Never supply real customer data.
All household projections are from fresh independent demo models.
"""
from copy import deepcopy
from datetime import timedelta
from hashlib import sha256
from hmac import compare_digest
import secrets
from . import governance as policy, family_governance as gov, committee as c, checkup
from .ledger import demo_model, day

VERSION = "membership-sandbox-v1"
# Instance marker changes when session objects cannot safely survive a code update.
SESSION_SCHEMA = "membership-sandbox-state-v2"
TENANTS = policy.TENANTS
NAMES = {"SIM-A": "示範家庭 A", "SIM-B": "示範家庭 B"}
ROLES = policy.ROLES
DEMO_USERS = tuple(policy.USERS)
IDENTITIES = tuple(f"DEMO-LINE-{i}" for i in range(1, 7))
FOCUS = ("家庭現金流", "長期存股研究", "退休與財富自由", "保障與家庭風險", "子女教育")
STYLE = ("白話摘要", "逐步說明", "進階數據")
RISK = ("尚未決定", "優先保留緩衝", "希望理解波動風險")
GOALS = ("緊急預備金", "退休", "子女教育", "購屋", "家庭體驗", "財富自由")
QUESTIONS = {"我的目標準備進度？": "goal", "本月家庭財務有什麼重點？": "summary",
             "我的顧問偏好是什麼？": "preferences"}
SESSION_TTL = timedelta(minutes=30)
BIND_TTL = timedelta(minutes=5)
MAX_ATTEMPTS = 5
MAX_LOGS = 200


def _hash(value):
    return sha256(value.encode("utf-8")).hexdigest()


def _confirm(value):
    if value is not True:
        raise ValueError("請先確認僅進行虛構模擬。")


def _safe_int(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError("金額或期限超出示範範圍。")
    return value


def _demo_model_for(tenant, today):
    return gov.demo(today) if tenant == "SIM-A" else demo_model()


def _starter(actor):
    t, r = policy.USERS[actor]
    return dict(focus=FOCUS[0] if t == "SIM-A" else FOCUS[2],
                style=STYLE[0], risk=RISK[0], goal=GOALS[0] if r == "戶長" else GOALS[2],
                target=300000 if t == "SIM-A" else 150000, saved=30000 if t == "SIM-A" else 10000,
                months=24)


def _validate_profile(profile):
    if type(profile) is not dict or set(profile) != set(_starter(DEMO_USERS[0])):
        raise ValueError("個人化欄位不符。")
    for key, allowed in (("focus", FOCUS), ("style", STYLE), ("risk", RISK), ("goal", GOALS)):
        if type(profile[key]) is not str or profile[key] not in allowed:
            raise ValueError("未知的個人化選項。")
    _safe_int(profile["target"], 1, 100_000_000)
    _safe_int(profile["saved"], 0, 100_000_000)
    _safe_int(profile["months"], 1, 360)
    return deepcopy(profile)


def _goal(p):
    gap = max(0, p["target"] - p["saved"])
    return dict(goal=p["goal"], target=p["target"], saved=p["saved"], gap=gap,
                percent=min(100., p["saved"] / p["target"] * 100),
                months=p["months"], monthly=(gap + p["months"] - 1) // p["months"])


class Sandbox:
    """Trusted only within this demo process; UI never accepts user-supplied household data or IDs."""
    def __init__(self, today):
        self._session_schema = SESSION_SCHEMA
        self.today = day(today)
        self._policy = policy.default_state(self.today)
        self._profiles = {actor: _starter(actor) for actor in DEMO_USERS}
        self._sessions = {}  # hashed session token -> actor, expiration
        self._bindings = {}  # known fictitious identity -> actor
        self._challenges = {}  # actor -> expiring hashed challenge; token-bound
        self._audit = []
        self._snapshots = {}

    def __repr__(self):
        return "<Fictional membership sandbox>"

    def _log(self, actor, event, now):
        self._audit.append(dict(actor=actor, event=event, time=c.stamp(now)))
        self._audit = self._audit[-MAX_LOGS:]

    def _purge(self, now):
        self._sessions = {k: v for k, v in self._sessions.items() if v["expires"] > now}
        self._challenges = {k: v for k, v in self._challenges.items()
                            if v["expires"] > now and v["session"] in self._sessions}

    def _revoke_sessions(self, actor):
        self._sessions = {k: v for k, v in self._sessions.items() if v["actor"] != actor}
        self._challenges.pop(actor, None)

    def _unlink(self, actor):
        self._bindings = {k: v for k, v in self._bindings.items() if v != actor}
        self._challenges.pop(actor, None)

    def sign_in(self, actor, now=None, *, confirmed=False):
        _confirm(confirmed)
        now = c.utc(now)
        self._purge(now)
        if type(actor) is not str or actor not in policy.USERS:
            raise ValueError("僅限已知虛構成員。")
        tenant, _ = policy.USERS[actor]
        if not policy.role(self._policy, actor, tenant):
            raise ValueError("此虛構成員尚未啟用。")
        self._revoke_sessions(actor)
        token = secrets.token_urlsafe(32)
        self._sessions[_hash(token)] = dict(actor=actor, expires=now + SESSION_TTL)
        self._log(actor, "進入示範空間", now)
        return token

    def _auth(self, token, now=None, target=None):
        now = c.utc(now)
        self._purge(now)
        if type(token) is not str or len(token) > 128:
            raise ValueError("示範工作階段已失效，請重新進入。")
        session = self._sessions.get(_hash(token))
        if not session:
            raise ValueError("示範工作階段已失效，請重新進入。")
        actor = session["actor"]
        tenant, _ = policy.USERS[actor]
        if target is not None and (type(target) is not str or target != tenant):
            raise ValueError("不可跨家庭存取。")
        role = policy.role(self._policy, actor, tenant)
        if role is None:
            raise ValueError("成員已停用。")
        return actor, tenant, role, now

    def sign_out(self, token, now=None):
        actor, _, _, now = self._auth(token, now)
        self._revoke_sessions(actor)
        self._log(actor, "離開示範空間", now)

    def whoami(self, token, now=None):
        actor, tenant, role, _ = self._auth(token, now)
        return dict(actor=actor, tenant=tenant, family=NAMES[tenant], role=role,
                    plan=self._policy["tenants"][tenant]["plan"],
                    expires=c.stamp(self._sessions[_hash(token)]["expires"]))

    def profile(self, token, now=None, *, target=None):
        actor, _, role, _ = self._auth(token, now, target)
        if role == "子女":
            raise ValueError("子女示範角色僅有教育唯讀權限。")
        return deepcopy(self._profiles[actor])

    def save_profile(self, token, profile, now=None, *, confirmed=False, target=None):
        _confirm(confirmed)
        actor, _, role, now = self._auth(token, now, target)
        if role == "子女":
            raise ValueError("子女示範角色僅有教育唯讀權限。")
        self._profiles[actor] = _validate_profile(profile)
        self._log(actor, "更新自己的虛構偏好與目標", now)
        return self.profile(token, now)

    def goal(self, token, now=None, *, target=None):
        return _goal(self.profile(token, now, target=target))

    def summary(self, token, now=None, *, target=None):
        actor, tenant, role, now = self._auth(token, now, target)
        if not policy.allows(self._policy, actor, tenant, "白話總覽"):
            raise ValueError("此角色不提供家庭財務摘要。")
        date = c.local_day(now)
        key = (tenant, date)
        if key not in self._snapshots:
            model = _demo_model_for(tenant, date)
            ctx = gov.build(model, date, gov.LINKED, tenant, True)
            # Retain only projected data; never return a raw ledger or facts.
            self._snapshots = {k: v for k, v in self._snapshots.items() if k[1] == date}
            self._snapshots[key] = deepcopy(ctx["snapshot"])
        s = self._snapshots[key]
        result = dict(family=NAMES[tenant], as_of=date, quality=s["quality"], snapshot=s["fingerprint"],
                      counts=deepcopy(s["counts"]),
                      topics=[{"label": x["label"], "status": x["status"]} for x in s["tasks"][:3]])
        # Spouse sees only coarse status, not dollar amounts, accounts or private goals.
        if role == "戶長" and policy.allows(self._policy, actor, tenant, "財務明細"):
            result["headline"] = deepcopy(s["headline"])
        return result

    def advisor_checkup(self, token, now=None, *, target=None):
        """Owner-only coarse five-dimensional projection for Phase 8 consent.
        Same deterministic tenant/date demo source as summary; no detail rows or amounts.
        """
        actor, tenant, role, now = self._auth(token, now, target)
        if role != "戶長":
            raise ValueError("僅示範戶長能建立顧問健檢摘要。")
        summary = self.summary(token, now, target=tenant)
        report = checkup.build_checkup(_demo_model_for(tenant, summary["as_of"]), summary["as_of"])
        return dict(snapshot=summary["snapshot"], as_of=summary["as_of"],
                    overall=report["overall_label"], assessed=report["assessed"],
                    aspects=[dict(name=q["name"], status=q["status_label"]) for q in report["sections"]])

    def members(self, token, now=None, *, target=None):
        actor, tenant, _, _ = self._auth(token, now, target)
        if not policy.allows(self._policy, actor, tenant, "設定成員"):
            raise ValueError("僅家庭方案戶長可調整成員。")
        return [{"role": r, "active": r in self._policy["tenants"][tenant]["active"]} for r in ROLES]

    def set_member(self, token, role, enabled, now=None, *, confirmed=False, target=None):
        _confirm(confirmed)
        actor, tenant, _, now = self._auth(token, now, target)
        new = policy.change_member(self._policy, actor, tenant, role, enabled, c.local_day(now), True)
        if new["tenants"][tenant]["active"] == self._policy["tenants"][tenant]["active"]:
            return self.members(token, now)
        self._policy = new
        member = f"{tenant}-{role}"
        if not enabled:
            self._revoke_sessions(member)
            self._unlink(member)
        self._log(actor, "啟用／停用示範成員："+role, now)
        return self.members(token, now)

    def _line_actor(self, token, now=None, target=None):
        actor, tenant, role, now = self._auth(token, now, target)
        plan = self._policy["tenants"][tenant]["plan"]
        if role == "子女" or "LINE 個人" not in self._policy["flags"][plan]:
            raise ValueError("此角色或方案不支援私人 LINE 試用。")
        return actor, tenant, now

    def binding(self, token, now=None, *, target=None):
        actor, _, _ = self._line_actor(token, now, target)
        return next((key for key, v in self._bindings.items() if v == actor), None)

    def issue_binding(self, token, identity, now=None, *, confirmed=False, target=None):
        _confirm(confirmed)
        actor, _, now = self._line_actor(token, now, target)
        if type(identity) is not str or identity not in IDENTITIES:
            raise ValueError("只可使用固定虛構 LINE 身分。")
        if identity in self._bindings or self.binding(token, now):
            raise ValueError("身分或成員已有綁定，請先解除自己的綁定。")
        code = f"{secrets.randbelow(10**8):08d}"
        self._challenges[actor] = dict(code=_hash(code), identity=identity, session=_hash(token),
                                      expires=now + BIND_TTL, attempts=0)
        self._log(actor, "建立虛構綁定挑戰", now)
        return code

    def redeem_binding(self, token, identity, code, now=None, *, channel, confirmed=False, target=None):
        _confirm(confirmed)
        actor, _, now = self._line_actor(token, now, target)
        if channel != "private":
            raise ValueError("群組或未知來源不允許綁定。")
        pending = self._challenges.get(actor)
        if not pending or pending["session"] != _hash(token):
            raise ValueError("綁定碼不存在或已過期。")
        pending["attempts"] += 1
        ok = (type(identity) is str and identity == pending["identity"]
              and type(code) is str and len(code) == 8 and code.isascii() and code.isdigit()
              and compare_digest(_hash(code), pending["code"]))
        if not ok:
            if pending["attempts"] >= MAX_ATTEMPTS:
                self._challenges.pop(actor, None)
            raise ValueError("綁定驗證失敗；次數用盡須重新產生。")
        self._challenges.pop(actor, None)
        if identity in self._bindings or self.binding(token, now):
            raise ValueError("身分已被綁定；不可覆蓋。")
        self._bindings[identity] = actor
        self._log(actor, "完成虛構私人綁定", now)
        return identity

    def unlink(self, token, now=None, *, confirmed=False, target=None):
        _confirm(confirmed)
        actor, _, now = self._line_actor(token, now, target)
        self._unlink(actor)
        self._log(actor, "解除虛構私人綁定", now)

    def line_preview(self, token, identity, question, now=None, *, channel, confirmed=False, target=None):
        _confirm(confirmed)
        actor, tenant, now = self._line_actor(token, now, target)
        if channel != "private" or type(identity) is not str or self._bindings.get(identity) != actor:
            raise ValueError("未驗證的私人對話，拒絕提供資料。")
        if type(question) is not str or question not in QUESTIONS:
            raise ValueError("僅支援固定問句，不執行任意指令。")
        q = QUESTIONS[question]
        if q == "goal":
            data = self.goal(token, now)
        elif q == "preferences":
            p = self.profile(token, now)
            data = {k: p[k] for k in ("focus", "style", "risk")}
        else:
            data = self.summary(token, now)
            # Narrower than website: no financial KPI amounts in any LINE preview.
            data.pop("headline", None)
        self._log(actor, "私人問句預覽", now)
        return dict(version=VERSION, private=True, release=False, family=NAMES[tenant],
                    as_of=c.local_day(now), question=question, data=data)

    def own_audit(self, token, now=None, *, target=None):
        actor, _, _, _ = self._auth(token, now, target)
        return deepcopy([r for r in self._audit if r["actor"] == actor])
