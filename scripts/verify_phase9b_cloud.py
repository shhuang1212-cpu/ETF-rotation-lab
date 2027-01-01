#!/usr/bin/env python3
"""Opt-in LIVE acceptance for a NEW disposable test Supabase project.

Creates two fictional households, writes fictional snapshots, invites/revokes
members. Never run on production or with real customer accounts. Do not log
passwords, keys, JWTs or raw responses. Run from repository root with PYTHONPATH=.
"""
import getpass
from datetime import datetime,timezone,timedelta
from uuid import uuid4
from wealth_os.family_cloud import FamilyStore,FIELDS,StoreError,Conflict,SessionExpired

def must(value,message):
    if not value: raise RuntimeError(message)

def denied(fn,label,allow_not_found=False):
    try: fn()
    except SessionExpired:
        print("PASS",label,"(HTTP 401)");return
    except StoreError as exc:
        # Only explicit HTTP permission errors, not generic network failure.
        codes=["HTTP 403"]+(["HTTP 404","HTTP 406"] if allow_not_found else [])
        if any(code in str(exc) for code in codes):
            print("PASS",label);return
        raise RuntimeError(label+"：未收到預期的拒絕狀態") from None
    raise RuntimeError(label+"：操作意外成功")

def run():
    print("僅限新建、可丟棄的 Supabase 封測專案；會建立兩戶虛構家庭及邀請。")
    if input("輸入 TEST ONLY 確認：").strip()!="TEST ONLY": return
    url=input("Supabase 專案 HTTPS URL：").strip()
    key=getpass.getpass("Publishable / anon key（不顯示）：")
    store=FamilyStore(url,key)
    accounts=[]
    for label in ("A 戶長","B 戶長","C 成員"):
        email=input(f"{label} 專用封測 Email：").strip()
        pw=getpass.getpass("封測密碼（不顯示）：")
        login=store.signin(email,pw)
        accounts.append((email,login))
        del pw
    (ae,a),(be,b),(ce,c)=accounts
    try:
        must(len({x.user_id for _,x in accounts})==3,"需要三個不同的封測帳號")
        for _,u in accounts:
            obj=store.list(u)
            must(not obj["families"] and not obj["invitations"],"請使用全新且無邀請的封測帳號")
        denied(lambda:store._client._request("POST","/rest/v1/rpc/wo9b_list",body={}),"匿名 RPC 拒絕")
        suffix=uuid4().hex[:8]
        fa=store.create(a,"示範家庭 A "+suffix);fb=store.create(b,"示範家庭 B "+suffix)
        today=datetime.now(timezone(timedelta(hours=8))).date().isoformat()
        vals={k:1000 for k in FIELDS}
        vals["cash"]=500000
        must(store.save(a,fa,0,today,vals)==1,"A 首次儲存")
        must(store.save(b,fb,0,today,{**vals,"cash":123})==1,"B 首次儲存")
        must(store.get(a,fa)["snapshot"]["cash"]==500000,"A 讀回")
        must(store.get(b,fb)["snapshot"]["cash"]==123,"B 讀回")
        denied(lambda:store.get(b,fa),"跨戶讀取拒絕")
        denied(lambda:store.save(b,fa,1,today,vals),"跨戶寫入拒絕")
        denied(lambda:store.members(b,fa),"跨戶成員清單拒絕")
        denied(lambda:store.invite(b,fa,ce,"viewer"),"跨戶邀請拒絕")
        denied(lambda:store.revoke(b,fa,c.user_id,"member"),"跨戶撤權拒絕")
        denied(lambda:store._client._request("GET","/rest/v1/snapshot?select=*",a),"私有表不暴露",True)
        i=store.invite(a,fa,ce,"viewer")
        must(not store.list(c)["families"],"受邀但未接受不得進入")
        denied(lambda:store.get(c,fa),"接受前讀取拒絕")
        denied(lambda:store.respond(b,i,True),"非邀請對象不得接受")
        must(any(x["id"]==i for x in store.list(c)["invitations"]),"C 收到站內邀請")
        store.respond(c,i,True)
        must(store.get(c,fa)["role"]=="viewer","C 唯讀授權")
        denied(lambda:store.save(c,fa,1,today,vals),"唯讀寫入拒絕")
        denied(lambda:store.members(c,fa),"唯讀管理成員拒絕")
        denied(lambda:store.get(c,fb),"C 跨戶讀取拒絕")
        store.revoke(a,fa,c.user_id,"member")
        denied(lambda:store.get(c,fa),"撤權後同一 JWT 讀取拒絕")
        must(not store.list(c)["families"],"撤權後清單清除")
        i=store.invite(a,fa,ce,"editor");store.respond(c,i,True)
        must(store.get(c,fa)["role"]=="editor","C 確認編輯權")
        must(store.save(c,fa,1,today,{**vals,"cash":600000})==2,"編輯者可儲存")
        try: store.save(a,fa,1,today,vals)
        except Conflict: print("PASS 過時版本拒絕")
        else: raise RuntimeError("過時版本竟可覆寫")
        must(store.get(a,fa)["snapshot"]["cash"]==600000,"冲突未覆蓋")
        denied(lambda:store.invite(c,fa,be,"viewer"),"編輯者不得邀請")
        store.leave(c,fa)
        denied(lambda:store.get(c,fa),"離開後拒絕")
        i=store.invite(a,fa,ce,"viewer");store.revoke(a,fa,i,"invite")
        denied(lambda:store.respond(c,i,True),"取消邀請後不可接受")
        must(store.get(b,fb)["snapshot"]["cash"]==123,"B 資料未受影響")
        print("PASS 兩戶隔離、站內邀請、角色、撤權、版本冲突與資料讀回。")
        print("測試資料留在測試專案；測完由管理員刪除專案或測試帳號。勿轉為正式環境。")
    finally:
        for _,u in accounts:
            try: store.logout(u)
            except StoreError: pass

if __name__=="__main__":
    try: run()
    except (StoreError,RuntimeError) as e:
        # Client errors only contain generic status; never echo credentials.
        print("FAIL：",str(e))
        raise SystemExit(1)
