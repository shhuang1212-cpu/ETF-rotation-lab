"""Display-only calculations for Phase 3.6A. No signal, policy, trade or write changes."""
import numpy as np
from . import smart_rotation as s
from .v43_execution import planner as p

A='僅新增資金'
B='新增資金＋輪轉'
GROUPS=(('原型 ETF',p.O,'#648CCA'),('正二 ETF',p.L,'#DBA657'),('短債 ETF',[p.B],'#43AAAB'))
COLOURS=('#648CCA','#DBA657','#93B4E2','#EAC47D','#6376AE','#43AAAB')
LABELS={'neutral':('中性','未觸發本規則的低位確認或降風險狀態。'),
        'low_unconfirmed':('低位待確認','價格已在低位，價量／守低確認尚未成立。'),
        'low_confirmed':('低位已確認','符合本規則的低位及價量確認，不代表市場已經落底。'),
        'high_trend':('高位趨勢','價格在高位，本規則尚未判為降風險狀態。'),
        'risk_reduce':('降風險狀態','符合本規則的降風險條件，不等於必須賣出全部股票。')}

def market_view(e,raw,gate,states):
    """Interpret the actual returned rules, not a new threshold or NRS prediction."""
    if e.blocks or e.formal:raise ValueError('證據未准入')
    rows=[]
    for i,r in enumerate(e.rows):
        m=r['market'];state=states[m]
        label,why=LABELS[state]
        if i<2:
            pre=bool(raw[p.L[i]]>1e-10)
            ma=bool(gate[i])
            if not pre:
                lever='未觸發正二目標'
                next_= '觀察價格位階、守低及完整週價量確認。'
            elif not ma:
                lever='低位確認，MA 不准新增'
                next_='觀察原型 ETF 的20週均線閘門。'
            else:
                lever='正二研究條件成立'
                next_='仍需核對資金、可用額及風控限制。'
            ma_text='低於20週MA' if ma else '不低於20週MA'
        else:
            lever='無獨立正二標的';ma_text='不適用'
            next_='觀察費半降風險狀態對既有正二目標的限制。'
        rows.append({'market':s.LABELS[m],'price':float(r['price']),'state':label,'why':why,'lever':lever,'ma':ma_text,'next':next_})
    return rows

def mix(mark):
    """Each allocation has its own denominator. An empty pool is not a zero-percent pie."""
    v=np.asarray(mark,float);total=float(v.sum())
    if total<=1e-8:return None
    return [(label,float(v[idx].sum()/total),color) for label,idx,color in GROUPS]

def summary(mark,budget,q,bond_shock=.02):
    """Read only s.compare output. No hypothetical orders, no implicit ranking."""
    if q.get('blocks') or q.get('formal') or A not in q.get('results',{}):
        raise ValueError('情境未准入')
    mark=np.asarray(mark,float);a=q['results'][A];b=q['results'].get(B)
    amount=np.asarray(a['monthly'],float);invested=float(amount.sum())
    cash_fee=float(a['fee'])
    entries=[{'ticker':t,'label':s.TICKERS[t],'amount':float(amount[i]),
              'share':float(amount[i]/invested) if invested>1e-8 else None,'color':COLOURS[i]} for i,t in enumerate(p.A)]
    if invested>1e-8:
        # All equal largest recipients shown; don't invent a tie-breaking winner.
        max_=float(amount.max())
        main_idx=[i for i in range(len(p.A)) if np.isclose(amount[i],max_,rtol=1e-9,atol=1e-6)]
        dest='、'.join(s.TICKERS[p.A[i]] for i in main_idx)
        if mark.sum()<=1e-8:reason='虛構池尚未建倉，新增資金按現有准入目標分配。'
        else:
            adjusted=p.adjusted(q['raw'],q['gate'],mark,mark.sum()+budget)
            gap=np.maximum(adjusted*(mark.sum()+budget)-mark,0)
            gap[p.L]=np.where(q['gate'],gap[p.L],0.)
            reason='依照准入目標與投入後市值缺口分配；優先補足不足部位。' if gap.sum()>1e-8 else '無正向缺口可分配，依准入目標分配。'
            if len(main_idx)<=3:
                details='、'.join(f'{s.TICKERS[p.A[i]]}（目前 {mark[i]/mark.sum():.1%}，均線調整後目標 {adjusted[i]:.1%}）' for i in main_idx)
                reason+='主要流向：'+details+'。'
    else:dest='無新增分配';reason='本次沒有新增資金分配，不繪製資金比例圖。'
    cases=[{'name':'目前虛構池','mix':mix(mark),'after':mark,'res':None}]
    for name,res in q['results'].items():
        cases.append({'name':name,'mix':mix(res['after']),'after':res['after'],'res':res})
    for c in cases:
        c['stress']=s.stress(c['after'],bond_shock)
    if b is None:
        rotation='未進行輪轉比較';rotation_why=q['rotation_reason']
        diff=None
    else:
        rotation='有輪轉差異' if b['rotation']>1e-7 else '沒有輪轉'
        rotation_why=b['reason'] if b['rotation']<=1e-7 else '依既有配置缺口與可用資金、均線、保留額及步長限制調整。'
        diff={'fee':float(b['fee']-a['fee']),'rotation':float(b['rotation']),
              'lever_pp':float((b['lever_weight']-a['lever_weight'])*100),
              'exposure_pp':float((b['exposure']-a['exposure'])*100),'bond_pp':float((b['bond_weight']-a['bond_weight'])*100)}
        loss_a=cases[1]['stress'][1]['loss_pct'];loss_b=cases[2]['stress'][1]['loss_pct']
        diff['shock_pp']=None if loss_a is None or loss_b is None else float((loss_b-loss_a)*100)
    return {'budget':float(budget),'invested':invested,'cash_fee':cash_fee,'dest':dest,'reason':reason,
            'entries':entries,'cases':cases,'rotation':rotation,'rotation_why':rotation_why,'diff':diff}
