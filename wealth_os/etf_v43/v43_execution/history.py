"""Historical V4.3 visualization: replay the actual planner, never personal orders."""
from pathlib import Path
import numpy as np
import pandas as pd
from ..v42_lab.engine import load_snapshot, SNAPSHOT, weekly_bars
from .planner import A, M, O, L, B, CORE, BUY, SELL, signal_targets, plan, permitted

INITIAL=1_000_000.
MONTHLY=60_000.
NAMES={'v43':'V4.3 動態輪轉','fixed':'固定70/30再平衡','pure':'純0050月存'}
TICKERS={'0050':'0050 台灣50（開收實體）','TWII':'台灣加權指數（完整K線）',
         '00662':'00662 NASDAQ（開收實體）','IXIC':'NASDAQ指數（完整K線）',
         '00830':'00830 費半（開收實體）','SOX':'費城半導體指數（完整K線）'}
MARKET={'0050':'TWII','TWII':'TWII','00662':'IXIC','IXIC':'IXIC','00830':'SOX','SOX':'SOX'}
TRADE_COLS=['Date','kind','side','ETF','amount','fee','asset_pct','adj_open','units','basis_released','realized_pnl','realized_roi','purpose']

def replay(data,model='v43',*,cap=.15,step_cap=.10,confirmation='volume'):
    op,cl,s,ma,freeze=data
    w,g,_=signal_targets(s,ma,cap=cap,confirmation=confirmation)
    if model=='fixed':
        w.loc[:,:]=0.; w.iloc[:,O]=CORE/len(O);w.iloc[:,B]=1-CORE
        g.loc[:,:]=False
    elif model=='pure':
        w.loc[:,:]=0.;w['0050']=1.;g.loc[:,:]=False
    elif model!='v43':raise ValueError('未知比較策略')
    oa=op.to_numpy();ca=cl.to_numpy();dates=op.index
    bins=np.searchsorted(s.index.values,dates.values,side='right')-1
    ws=w.to_numpy()[bins];gs=g.to_numpy()[bins]
    signals=dates.isin(s.index);frozen=dates.isin(freeze)
    h=np.zeros(6);basis=np.zeros(6);cash=INITIAL;principal=INITIAL;unit=1.;prev=INITIAL
    last=None;n=0;yr=None;rows=[];trades=[]
    for i,d in enumerate(dates):
        if d.year!=yr:yr=d.year;n=0
        mark=h*oa[i];pre=mark.sum()+cash
        dep=MONTHLY if i and d.month!=dates[i-1].month else 0.
        principal+=dep;cash+=dep;total=pre+dep;fee=rot=sr=0.
        buys=np.zeros(6);sells=np.zeros(6)
        if not frozen[i]:
            rotate=bool(i and model!='pure' and signals[i] and permitted(last,n,d.date())[0])
            res=plan(mark,mark,cash,ws[i],gs[i],rotate=rotate,step_cap=step_cap)
            # Monthly capital is spent before rotation; rotation denominator excludes deposit fee.
            monthly_fee=sum(x['預估費用'] for x in res['orders'] if x['類型']=='月存')
            denominator=total-monthly_fee
            for r in res['orders']:
                k=A.index(r['ETF']);amount=r['預估成交金額'];f=r['預估費用'];qty=amount/oa[i,k]
                is_month=r['類型']=='月存';kind='初始投入' if is_month and i==0 else r['類型']
                sold_basis=pnl=roi=np.nan
                if r['動作']=='買':
                    h[k]+=qty;basis[k]+=amount+f;buys[k]+=amount
                else:
                    if qty>h[k]+1e-7:raise ArithmeticError('賣出大於持有')
                    sold_basis=basis[k]*min(1.,qty/h[k])
                    basis[k]-=sold_basis;h[k]-=qty;sells[k]+=amount
                    pnl=amount-f-sold_basis;roi=pnl/sold_basis if sold_basis>0 else np.nan
                trades.append([d,kind,r['動作'],r['ETF'],amount,f,amount/(total if is_month else denominator),oa[i,k],qty,sold_basis,pnl,roi,r['資金來源／用途']])
            if not np.allclose(h*oa[i],res['after'],rtol=1e-9,atol=1e-5):
                raise ArithmeticError('歷史成交帳本與策略引擎不符')
            h=np.maximum(h,0.);cash=0.
            fee=res['fee'];rot=float(res['rotation']>1e-6);sr=res['rotation']/denominator if denominator else 0.
            if rot:last=d.date();n+=1
        nav=(h*ca[i]).sum()+cash;unit*=pre/prev*nav/total;prev=nav
        rows.append([nav,unit,principal,rot,fee,sr,*(h*ca[i]/nav),cash/nav,buys[1],buys[3],sells[1],sells[3],dep])
    cols=['nav','unit','principal','rotation','cost','sell_ratio',*A,'cash','buy_00685L','buy_00670L','sell_00685L','sell_00670L','deposit']
    curve=pd.DataFrame(rows,index=dates,columns=cols);curve.index.name='Date'
    curve['drawdown']=curve.unit/curve.unit.cummax().clip(lower=1)-1
    trades=pd.DataFrame(trades,columns=TRADE_COLS)
    if not np.isfinite(curve).all().all() or not np.allclose(curve[A].sum(1)+curve.cash,1) or not np.isclose(trades.fee.sum(),curve.cost.sum(),atol=.0001):
        raise ArithmeticError('歷史帳務對帳失敗')
    return curve,trades

def events(trades):
    """One marker per actual batch/day/category; never invent a pairing of assets."""
    rot=trades[trades.kind.isin(['正二輪轉','一般輪轉'])]
    result=[]
    for (d,kind),q in rot.groupby(['Date','kind'],sort=True):
        buy=q[q.side=='買'];sell=q[q.side=='賣'];sold=set(sell.ETF);bought=set(buy.ETF)
        lever={A[i] for i in L};original={A[i] for i in O}
        if kind=='正二輪轉':label='債券 → 正二'
        elif sold&lever:
            destinations=(['原型'] if bought&original else [])+(['債券'] if A[B] in bought else [])
            label='正二退出 → '+'／'.join(destinations)
        else:label='一般原型／債券輪轉'
        desc='賣 '+ '、'.join(f'{r.ETF} {r.amount:,.0f}元' for r in sell.itertuples())+'<br>買 '+ '、'.join(f'{r.ETF} {r.amount:,.0f}元' for r in buy.itertuples())
        result.append(dict(Date=d,kind=label,details=desc,amount=sell.amount.sum(),asset_pct=sell.asset_pct.sum(),pnl=sell.realized_pnl.sum(),roi=sell.realized_pnl.sum()/sell.basis_released.sum() if sell.basis_released.sum()>0 else np.nan))
    return pd.DataFrame(result,columns=['Date','kind','details','amount','asset_pct','pnl','roi'])

def chart_prices(ticker, data, source=SNAPSHOT):
    """Plot same W-THU bucket at actual Taiwan first session. No synthetic highs/lows."""
    _,cl,s,ma,_=data
    w,true_k=weekly_bars(source,ticker,cl.index[-1])
    w=w.copy();w['period']=w.index.to_period('W-THU')
    date_map=pd.Series(s.index.to_numpy(),index=s.index.to_period('W-THU'))
    w=w[w.period.isin(date_map.index)].copy()
    w.index=pd.DatetimeIndex(w.period.map(date_map));w.index.name='Date'
    # The 20W line uses only previous completed weekly closes, matching time
    # convention of the decision: today's week-close never supplies today's MA.
    # Retrieve warm-up from the whole series, and preserve missing weeks.
    all_w,_=weekly_bars(source,ticker,cl.index[-1])
    prev_ma=all_w.MA20.shift(1);prev_ma.index=prev_ma.index.to_period('W-THU')
    w['MA20']=w.period.map(prev_ma)
    if ticker in ('0050','00662','TWII','IXIC'):
        typ='etf' if ticker in A else 'index'
        w['MA20']=ma[f'{typ}_{MARKET[ticker]}_ma20'].reindex(w.index)
    return w.drop(columns='period'),true_k

def metrics(curve):
    years=(curve.index[-1]-curve.index[0]).days/365.25
    return dict(cagr=curve.unit.iloc[-1]**(1/years)-1,mdd=curve.drawdown.min(),
                cumulative=curve.unit.iloc[-1]-1,nav=curve.nav.iloc[-1],
                principal=curve.principal.iloc[-1],rotations=int(curve.rotation.sum()),
                annual_rot=curve.rotation.sum()/years,fees=curve.cost.sum())

def run(source=SNAPSHOT):
    data=load_snapshot(source)
    curves={};trades=None
    for model in NAMES:
        curve,ledger=replay(data,model);curves[model]=curve
        if model=='v43':trades=ledger
    prices={ticker:chart_prices(ticker,data,source) for ticker in TICKERS}
    return dict(curves=curves,trades=trades,events=events(trades),prices=prices,
                signals=data[2],ma=data[3])
