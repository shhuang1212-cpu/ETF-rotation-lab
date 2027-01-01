"""Phase 8: consent-scoped fictional advisor workflow and SaaS economics sandbox.

Only known demo identities, Phase 7's trusted in-process membership service and
minimized synthetic snapshots. No genuine authentication, persistent tenant
isolation, professional advice, payments, network or LINE messages.
"""
from copy import deepcopy
from datetime import date, timedelta
from hashlib import sha256
import secrets

from . import committee as c, governance as policy, membership as mem

VERSION = "advisor-service-sandbox-v1"
SESSION_SCHEMA = "advisor-sandbox-state-v2"
ADVISORS = {"SIM-ADVISOR-1": "示範顧問甲", "SIM-ADVISOR-2": "示範顧問乙"}
OPERATOR = "SIM-OPERATOR"
ACTORS = {**ADVISORS, OPERATOR: "示範營運管理者"}
SCOPES = ("僅檢核摘要", "摘要與服務追蹤")
PERIODS = (7, 30)
STATES = ("未安排", "已安排複核", "待專業人士複核", "已完成本次討論")
TRANSITIONS = {
    STATES[0]: (STATES[1], STATES[2]),
    STATES[1]: (STATES[2], STATES[3], STATES[0]),
    STATES[2]: (STATES[1], STATES[3], STATES[0]),
    STATES[3]: (STATES[0],),
}
SESSION_TTL = timedelta(minutes=30)
MAX_LOGS = 240


def _hash(value):
    return sha256(value.encode("utf-8")).hexdigest()


def _confirm(value):
    if value is not True:
        raise ValueError("請確認僅為虛構服務演練。")


def _date(value):
    if type(value) is not str:
        raise ValueError("日期格式錯誤。")
    try:
        d = date.fromisoformat(value)
    except ValueError:
        raise ValueError("日期格式錯誤。") from None
    if d.isoformat() != value:
        raise ValueError("日期格式錯誤。")
    return d


def _projection(summary):
    """Explicit field whitelist; never persist raw member profiles or headline amounts."""
    return dict(family=summary["family"], as_of=summary["as_of"], quality=summary["quality"],
                snapshot=summary["snapshot"],
                counts={k: summary["counts"][k] for k in ("danger","unknown","warning","ready")},
                topics=[dict(label=x["label"],status=x["status"]) for x in summary["topics"]])


def _case_public(grant, include_tasks=True):
    # Caller has verified scope and current authorization before entering here.
    row = {k: deepcopy(grant[k]) for k in ("id", "tenant", "advisor", "scope", "created", "expires", "summary")}
    row["expires"] = c.stamp(row["expires"])
    if include_tasks and grant["scope"] == SCOPES[1]:
        row["tasks"] = deepcopy(grant["tasks"])
    return row


def _reminder(task):
    return dict(version=VERSION, release=False, channel="private",
                title="家庭財務複核提醒（虛構）",
                lines=["已安排一項家庭財務複核。", "預計日期："+task["due"],
                       "請在試用網站核對，不代表已解除風險。"],
                delivery="未送出｜僅本機預覽")


class Sandbox:
    def __init__(self, members):
        if (type(members) is not mem.Sandbox or
                getattr(members, "_session_schema", None) != mem.SESSION_SCHEMA):
            raise ValueError("必須使用 Phase 7 的獨立示範會員服務。")
        self._session_schema = SESSION_SCHEMA
        self._members = members
        self._sessions = {}
        self._grants = {}  # only current scoped projection per tenant/advisor
        self._audit = []

    def __repr__(self):
        return "<Fictional advisor service sandbox>"

    def _log(self, actor, tenant, event, now):
        # No snapshot, money, token, LINE identity, or personal preferences in log.
        self._audit.append(dict(actor=actor, tenant=tenant, event=event, at=c.stamp(now)))
        self._audit = self._audit[-MAX_LOGS:]

    def _purge(self, now):
        self._sessions = {k:v for k,v in self._sessions.items() if v["expires"] > now}
        expired = [(k,v) for k,v in self._grants.items() if v["expires"] <= now]
        for key,grant in expired:
            self._grants.pop(key, None)
            self._log(grant["advisor"],grant["tenant"],"授權到期，移除摘要及任務",now)

    def sign_in(self, actor, now=None, *, confirmed=False):
        _confirm(confirmed)
        now=c.utc(now)
        if type(actor) is not str or actor not in ACTORS:
            raise ValueError("僅限固定虛構顧問或營運角色。")
        self._purge(now)
        self._sessions={k:v for k,v in self._sessions.items() if v["actor"]!=actor}
        token=secrets.token_urlsafe(32)
        self._sessions[_hash(token)] = dict(actor=actor, expires=now+SESSION_TTL)
        self._log(actor,None,"進入示範工作台",now)
        return token

    def _auth(self, token, now=None):
        now=c.utc(now)
        self._purge(now)
        if type(token) is not str or len(token)>128 or _hash(token) not in self._sessions:
            raise ValueError("工作台試用身分失效，請重新進入。")
        return self._sessions[_hash(token)]["actor"],now

    def whoami(self, token, now=None):
        actor,now=self._auth(token,now)
        return dict(actor=actor,name=ACTORS[actor],role="營運" if actor==OPERATOR else "顧問",
                    expires=c.stamp(self._sessions[_hash(token)]["expires"]))

    def sign_out(self, token, now=None):
        actor,now=self._auth(token,now)
        self._sessions.pop(_hash(token),None)
        self._log(actor,None,"離開示範工作台",now)

    def _owner(self, token, now=None, target=None):
        now=c.utc(now)
        self._purge(now)
        user=self._members.whoami(token,now)
        if user["role"]!="戶長":
            raise ValueError("只有目前示範家庭的戶長能管理服務授權。")
        if target is not None and (type(target) is not str or target!=user["tenant"]):
            raise ValueError("不可代理其他示範家庭授權。")
        return user,now

    def grant(self, member_token, advisor, scope, days, now=None, *, confirmed=False, target=None):
        _confirm(confirmed)
        user,now=self._owner(member_token,now,target)
        if type(advisor) is not str or advisor not in ADVISORS or type(scope) is not str or scope not in SCOPES:
            raise ValueError("僅支援固定顧問及授權範圍。")
        if type(days) is not int or days not in PERIODS:
            raise ValueError("僅可選 7 或 30 天的試用授權。")
        tenant=user["tenant"]
        # Capture only the exact Phase 7 owner-scoped projection at authorization time.
        summary=_projection(self._members.summary(member_token,now,target=tenant))
        health=self._members.advisor_checkup(member_token,now,target=tenant)
        if health["snapshot"]!=summary["snapshot"] or health["as_of"]!=summary["as_of"]:
            raise ValueError("家庭快照不一致，請重新核對。")
        summary["checkup"]=dict(overall=health["overall"],assessed=health["assessed"],
                               aspects=[dict(name=x["name"],status=x["status"]) for x in health["aspects"]])
        tasks=[]
        if scope==SCOPES[1]:
            tasks=[dict(id=f"T{i+1}",label=x["label"],source_status=x["status"],state=STATES[0],
                        due=None,revision=0) for i,x in enumerate(summary["topics"])]
        grant=dict(id=secrets.token_hex(12),tenant=tenant,advisor=advisor,scope=scope,
                   created=c.stamp(now),expires=now+timedelta(days=days),summary=summary,tasks=tasks)
        self._grants[tenant,advisor]=grant
        self._log(user["actor"],tenant,"建立／更新虛構顧問授權",now)
        return _case_public(grant)

    def owner_cases(self, member_token, now=None, *, target=None):
        user,now=self._owner(member_token,now,target)
        return [_case_public(v) for (t,a),v in sorted(self._grants.items()) if t==user["tenant"]]

    def revoke(self, member_token, advisor, grant_id, now=None, *, confirmed=False, target=None):
        _confirm(confirmed)
        user,now=self._owner(member_token,now,target)
        if type(advisor) is not str or advisor not in ADVISORS:
            raise ValueError("未知的示範顧問。")
        key=(user["tenant"],advisor); grant=self._grants.get(key)
        if not grant or type(grant_id) is not str or grant["id"]!=grant_id:
            raise ValueError("授權已失效或已更新，請重新檢視。")
        self._grants.pop(key)
        self._log(user["actor"],user["tenant"],"撤銷虛構顧問授權，移除摘要及任務",now)

    def _advisor(self, token, now=None):
        actor,now=self._auth(token,now)
        if actor not in ADVISORS:
            raise ValueError("營運角色不得讀取家庭服務資料。")
        return actor,now

    def advisor_cases(self, token, now=None):
        actor,now=self._advisor(token,now)
        return [_case_public(v) for (t,a),v in sorted(self._grants.items()) if a==actor]

    def _case(self, token, tenant, grant_id, now=None, *, tracking=False):
        actor,now=self._advisor(token,now)
        if type(tenant) is not str or tenant not in mem.TENANTS or type(grant_id) is not str:
            raise ValueError("授權不存在或已失效。")
        grant=self._grants.get((tenant,actor))
        if not grant or grant["id"]!=grant_id:
            raise ValueError("授權不存在或已失效。")
        if tracking and grant["scope"]!=SCOPES[1]:
            raise ValueError("本次授權僅限讀取檢核摘要。")
        return grant,now

    def case(self, token, tenant, grant_id, now=None):
        grant,_=self._case(token,tenant,grant_id,now)
        return _case_public(grant)

    @staticmethod
    def _task(grant, task_id):
        if type(task_id) is not str:
            raise ValueError("未知的服務待辦。")
        task=next((x for x in grant["tasks"] if x["id"]==task_id),None)
        if task is None:
            raise ValueError("未知的服務待辦。")
        return task

    def update_task(self, token, tenant, grant_id, task_id, revision, new_state, due, now=None, *, confirmed=False):
        _confirm(confirmed)
        grant,now=self._case(token,tenant,grant_id,now,tracking=True)
        task=self._task(grant,task_id)
        if type(revision) is not int or task["revision"]!=revision:
            raise ValueError("服務紀錄已更新，請重新核對。")
        if type(new_state) is not str or new_state not in TRANSITIONS[task["state"]]:
            raise ValueError("服務狀態轉換不符；請依序安排或轉交複核。")
        if new_state in (STATES[1],STATES[2]):
            d=_date(due); today=_date(c.local_day(now)); end=_date(c.local_day(grant["expires"]))
            if not today<=d<end:
                raise ValueError("安排日期須在今天至授權到期日前。")
        elif due is not None:
            raise ValueError("此狀態不需填寫日期。")
        # Preserve previous due date for completion; re-open clears it.
        task.update(state=new_state, due=task["due"] if new_state==STATES[3] else due,
                    revision=task["revision"]+1)
        self._log(grant["advisor"],grant["tenant"],"更新虛構服務待辦",now)
        return deepcopy(task)

    def advisor_reminder(self, token, tenant, grant_id, task_id, now=None, *, channel, confirmed=False):
        _confirm(confirmed)
        grant,now=self._case(token,tenant,grant_id,now,tracking=True)
        if channel!="private":
            raise ValueError("不支援群組或未知對話來源。")
        task=self._task(grant,task_id)
        if task["state"]!=STATES[1] or not task["due"] or task["due"]<c.local_day(now):
            raise ValueError("只有尚未逾期的已安排待辦可產生提醒草稿。")
        # Advisor never sees the member LINE identity or token.
        self._log(grant["advisor"],tenant,"建立本機提醒草稿",now)
        return _reminder(task)

    def owner_reminder(self, member_token, advisor, grant_id, task_id, now=None, *, channel, confirmed=False):
        _confirm(confirmed)
        user,now=self._owner(member_token,now)
        if channel!="private":
            raise ValueError("僅支援虛構本人私聊預覽。")
        if type(advisor) is not str or advisor not in ADVISORS:
            raise ValueError("未知的示範顧問。")
        grant=self._grants.get((user["tenant"],advisor))
        if not grant or grant["id"]!=grant_id or grant["scope"]!=SCOPES[1]:
            raise ValueError("授權不存在或不含服務追蹤。")
        if not self._members.binding(member_token,now):
            raise ValueError("請先在 Phase 7 完成本人的虛構 LINE 綁定。")
        task=self._task(grant,task_id)
        if task["state"]!=STATES[1] or not task["due"] or task["due"]<c.local_day(now):
            raise ValueError("沒有有效的已安排待辦。")
        return _reminder(task)

    def owner_audit(self, member_token, now=None):
        user,now=self._owner(member_token,now)
        return deepcopy([x for x in self._audit if x["tenant"]==user["tenant"]])

    def advisor_audit(self, token, now=None):
        actor,now=self._advisor(token,now)
        # Never expose past grant data after revocation, only own non-household login events.
        active={t for (t,a) in self._grants if a==actor}
        return deepcopy([x for x in self._audit if x["actor"]==actor and (x["tenant"] is None or x["tenant"] in active)])

    def economics(self, token, scenario, now=None):
        actor,now=self._auth(token,now)
        if actor!=OPERATOR:
            raise ValueError("營運試算限示範營運角色。")
        # Same validated cohort engine as Phase 2.11, separate from household data.
        # Do not read consent, membership, grants, or actual financial ledger.
        try:
            e=policy.economics(scenario)
        except (TypeError,KeyError,ValueError,ArithmeticError):
            raise ValueError("營運情境欄位或漏斗順序不符。") from None
        direct=scenario["cloud"]+scenario["llm"]+scenario["payment"]
        return dict(**e, direct_cost=direct, acquisition=scenario["acquisition"],
                    contribution=e["mrr"]-direct-scenario["acquisition"],
                    actual=False, payment_enabled=False,
                    launch_allowed=False,
                    blockers=["正式身分驗證與全站資料隔離尚未驗收","正式 LINE／AI 串接尚未驗收",
                              "資料保護、商務及專業審查尚未完成"])
