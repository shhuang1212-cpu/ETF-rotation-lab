"""V4.3 DOE weekly-confirm/bond-funded decision engine, with operational safety overlay.
All currency values are TWD, never adjusted-price share counts. Pure computation."""
from dataclasses import dataclass
import numpy as np
import pandas as pd
from ..v42_lab.legacy_optimize import A,M,O,L,B,targets
CORE=.70; CAP=.15; STEP=.10; BAND=.025; COOLDOWN=28; ANNUAL=15
BUY=.0015; SELL=.0025
PROFILE="V4.3 70/30 · 正二15%目標 · 每週確認"

def signal_targets(s,ma,*,cap=CAP,confirmation="volume"):
    """Exact V4.3 weekly / bond / C70 L15 target calculation."""
    if cap not in (.05,.10,.15,.20) or confirmation not in ('price','volume','full'):raise ValueError('不支援研究參數')
    base,states=targets(s,CORE,0,.15,-1.2,1.8,confirmation,True)
    g=pd.DataFrame({m:ma[f'etf_{m}_gap'].lt(0) for m in M[:2]},index=s.index)
    w=base.copy()
    q=(states.iloc[:,:2]=='low_confirmed').to_numpy(float)*cap*.75
    q*=np.where(states.iloc[:,2].eq('risk_reduce').to_numpy(),.75,1.)[:,None]
    factor=np.minimum(1,np.divide(cap,q.sum(1),out=np.ones(len(s)),where=q.sum(1)>0))
    q*=factor[:,None];w.iloc[:,L]=q;w.iloc[:,B]=1-CORE-q.sum(1)
    assert np.allclose(w.sum(1),1) and (w>=-1e-10).all().all()
    return w,g,states

def adjusted(raw,gate,mark,total):
    q=np.asarray(raw,float).copy()
    for k,a in zip(L,gate):
        if not a:
            missing=q[k]-min(q[k],mark[k]/total if total>0 else 0.)
            q[k]-=missing;q[B]+=missing
    return q

def exposure(mark):
    mark=np.asarray(mark,float);return float(mark[O].sum()+2*mark[L].sum())

def rotation_history(journal,asof):
    dates=set()
    for r in journal:
        if r.get('資金來源')!='輪動換倉':continue
        d=pd.to_datetime(r.get('日期'),errors='coerce')
        if pd.isna(d):return None,None,'輪動日誌日期缺失'
        if d.date()>asof:return None,None,'輪動日誌含未來日期'
        dates.add(d.date())
    return max(dates,default=None),sum(d.year==asof.year for d in dates),''

def permitted(last,n,asof):
    if n is None:return False,'輪動紀錄需核對'
    if n>=ANNUAL:return False,'已達每年15次輪轉上限'
    if last is not None and (asof-last).days<COOLDOWN:return False,f'未滿28天冷卻期（距上次{(asof-last).days}天）'
    return True,'已通過輪動頻率檢查'


def personal_blocks(context, snapshot_date, week_date, today, *, complete, frozen, scope_ok, checked):
    # Fail closed for actionable personal preview; no reliance on UI labels.
    blocks=list(context.get('blocks',[]))
    if not context.get('personal'):blocks.append('目前是範例資料或回測資產，請建立個人資料。')
    if any(v>1e-7 for k,v in context.get('held',{}).items() if k not in A) and not scope_ok:
        blocks.append('另有池外部位，尚未確認六檔獨立輪動池範圍。')
    if sum(context.get('held',{}).get(t,0) for t in A)<=0:blocks.append('六檔輪動池無有效市值，尚未建立個人輪動池。')
    dates=[]
    for d in context.get('quote_dates',[]):
        try:
            parsed=pd.Timestamp(d)
            if pd.isna(parsed):raise ValueError()
            dates.append(parsed.date())
        except Exception:blocks.append('個人報價日期無效。')
    if not dates:blocks.append('缺少個人持股報價。')
    if any(not 0<=(today-d).days<=4 for d in dates):blocks.append('個人持股報價未通過4日新鮮度檢查。')
    if not 0<=(today-snapshot_date).days<=4 or not 0<=(today-week_date).days<=7:
        blocks.append('V4.3 全量價／週訊號快照已過期，需由行情Agent更新驗證快照。')
    if any(d>snapshot_date for d in dates):blocks.append('個人報價較策略快照更新，需同步刷新完整訊號。')
    if not complete:blocks.append('價量／MA資料不完整，暫停個人操作。')
    if frozen:blocks.append('休市／停牌／分割凍結日，暫停。')
    if not checked:blocks.append('尚未完成人工持倉、日誌及可用資金核對。')
    return list(dict.fromkeys(blocks))

def plan(mark,free,budget,raw,gate,rotate=True,*,operational=False,bond_floor=0.,buy=BUY,sell=SELL,extra_block_lev=False,step_cap=STEP):
    """Strict bond-source planner. 'operational' applies extra free/reserve limits not
    in historical research. All legs remain estimates, never brokerage orders."""
    if step_cap not in (.05,.075,.10):raise ValueError("不支援研究輪轉步長")
    m=np.asarray(mark,float).copy();f=np.asarray(free,float).copy()
    q0=np.asarray(raw,float);a=np.asarray(gate,bool).copy()
    if m.shape!=(6,) or f.shape!=(6,) or q0.shape!=(6,) or a.shape!=(2,):raise ValueError('資產數量錯誤')
    if not np.isfinite(np.r_[m,f,q0,budget,bond_floor,buy,sell]).all() or min(m.min(),f.min(),q0.min(),budget,bond_floor,buy,sell)<0 or np.any(f>m+1e-6) or abs(q0.sum()-1)>1e-10 or max(buy,sell)>=.05:raise ValueError('資產／預算／目標輸入無效')
    if extra_block_lev:a[:]=False
    original=m.copy();cash=float(budget);fees=0.;ledger=[]
    def entry(kind,side,amounts,source):
        nonlocal fees
        rate=buy if side=='買' else sell
        for k,x in enumerate(amounts):
            if x>1e-7:
                ledger.append({'類型':kind,'動作':side,'ETF':A[k],'預估成交金額':float(x),'預估費用':float(x*rate),'資金來源／用途':source})
                fees+=float(x*rate)
    total=m.sum()+cash; q=adjusted(q0,a,m,total)
    if cash>0:
        if m.sum()<=1e-8:frac=q.copy()
        else:
            gap=np.maximum(q*total-m,0)
            gap[L]=np.where(a,gap[L],0.)
            frac=gap/gap.sum() if gap.sum()>1e-8 else q.copy()
        for k,g in zip(L,a):
            if not g:frac[B]+=frac[k];frac[k]=0.
        added=cash/(1+buy)*frac
        entry('月存','買',added,'本月新增資金')
        m+=added
        # No fresh purchase is available to sell in the same live review.
        if not operational:f+=added
    tot=m.sum()
    q=adjusted(q0,a,m,tot);diff=q-m/tot if tot>0 else np.zeros(6)
    deviation=float(np.max(np.abs(diff)));rotated=0.;trade_reason='未達2.5個百分點偏離門檻'
    if not rotate:trade_reason='輪轉時間或次數未通過'
    elif deviation>=BAND and tot>0:
        neg=np.maximum(-diff,0)*tot;pos=np.maximum(diff,0)*tot;pos[L]=np.where(a,pos[L],0.)
        if operational:
            neg=np.minimum(neg,f);neg[B]=min(neg[B],max(0.,m[B]-bond_floor))
        gross_budget=min(step_cap*tot,neg.sum())
        if gross_budget>1e-7 and pos.sum()>1e-7:
            want=gross_budget*pos[L]/pos.sum()
            scale=min(1.,neg[B]/want.sum()) if want.sum()>0 else 1.
            actual=want*scale;gross=actual.sum()
            if gross>1e-7:
                removed=np.zeros(6);removed[B]=gross
                added=np.zeros(6);added[L]=actual*(1-sell)/(1+buy)
                m+=added-removed;f[B]-=gross
                entry('正二輪轉','賣',removed,'債券 → 正二')
                entry('正二輪轉','買',added,'債券 → 正二');rotated+=gross
            left=gross_budget-gross;delta=q*tot-m
            n2=np.maximum(-delta,0.);p2=np.maximum(delta,0.);p2[L]=0.
            if operational:
                n2=np.minimum(n2,np.maximum(f,0.));n2[B]=min(n2[B],max(0.,m[B]-bond_floor))
            amt=min(left,n2.sum(),p2.sum())
            if amt>1e-7 and n2.sum()>0 and p2.sum()>0:
                rem=amt*n2/n2.sum();add=amt*(1-sell)/(1+buy)*p2/p2.sum()
                m+=add-rem
                entry('一般輪轉','賣',rem,'降低超配（正二退出／其他超配）')
                entry('一般輪轉','買',add,'依原型／債券缺口補回')
                rotated+=amt
            trade_reason='產生輪轉預案' if rotated>1e-7 else '資金來源或未設質可用額不足'
        else:trade_reason='資金來源或未設質可用額不足'
    assert (m>=-1e-5).all()
    assert abs(original.sum()+budget-m.sum()-fees)<1e-5
    assert rotated<=step_cap*tot+1e-5
    assert all(a[L.index(A.index(r['ETF']))] for r in ledger if r['動作']=='買' and A.index(r['ETF']) in L)
    return {'before':original,'after':m,'target':q,'gate':a,'orders':ledger,'fee':fees,'rotation':rotated,'deviation':deviation,'reason':trade_reason,'before_exposure':exposure(original),'after_exposure':exposure(m)}
