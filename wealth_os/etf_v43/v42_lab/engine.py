"""Deterministic historical simulator. No trading, API calls, or writes during UI runs."""
from dataclasses import dataclass
from pathlib import Path
import json
import numpy as np
import pandas as pd
from .legacy_optimize import A, M, O, L, B, FROZEN, START, base, targets, metrics
from .legacy_ma import ma_observations, daily
ROOT=Path(__file__).resolve().parent
SNAPSHOT=ROOT/'snapshot'
ASSET_LABELS={'0050':'0050 台灣50','00685L':'00685L 台灣加權正2','00662':'00662 NASDAQ','00670L':'00670L NASDAQ正2','00830':'00830 費城半導體','00865B':'00865B 短天期美債'}
TRADE_COLS=['Date','kind','side','ETF','amount','fee','asset_pct','adj_open','adj_units','realized_pnl','realized_roi']
PAIR_COLS=['Date','source','destination','gross_sell','net_buy','asset_pct']
@dataclass(frozen=True)
class Settings:
    initial:float=1_000_000
    monthly:float=60_000
    core:float=.80
    cap:float=.10
    exit_mode:str='weekly'
    funding:str='bond'
    confirmation:str='volume'
    buy_fee:float=.0015
    sell_fee:float=.0025
    step:float=.05
    cooldown:int=28
    band:float=.025
    annual_limit:int=15
    def validate(self):
        nums=[self.initial,self.monthly,self.core,self.cap,self.buy_fee,self.sell_fee,self.step,self.band]
        if not np.isfinite(nums).all() or self.initial<=0 or self.monthly<0:raise ValueError('資金必須為有效正數；月存可為0')
        if self.core not in (.6,.7,.8) or not 0<=self.cap<=.2:raise ValueError('原型配置或正二上限不合法')
        if self.exit_mode not in ('weekly','s_exit','fixed','0050','00685L') or self.funding not in ('bond','mixed','original') or self.confirmation not in ('volume','full'):raise ValueError('不支援的策略設定')
        if not (0<=self.buy_fee<.05 and 0<=self.sell_fee<.05 and 0<self.step<=.05 and self.cooldown>=28 and self.band>=.025 and 1<=self.annual_limit<=15):raise ValueError('交易紀律限制不合法')
        if self.exit_mode=='weekly' and (self.funding!='bond' or self.cap>1-self.core-.1+1e-9):raise ValueError('週確認方案需短債供資並保留10%債券目標')
        bf={'bond':1.,'mixed':.5,'original':0.}[self.funding]
        if self.exit_mode=='s_exit' and self.cap*bf>1-self.core-.1+1e-9:raise ValueError('短債目標不可低於10%')

def checked_frame(path,cols):
    df=pd.read_csv(path,index_col='Date',parse_dates=True).sort_index()
    if not df.index.is_unique or df.index.hasnans or df.empty or not set(cols).issubset(df):raise ValueError(f'資料格式或日期錯誤：{path.name}')
    return df

def load_snapshot(source=SNAPSHOT):
    source=Path(source)
    frames=[]
    for t in A:
        q=checked_frame(source/'data/index_volume'/f'{t}.TW.csv',['Open','Close'])
        if t=='00662' and pd.Timestamp('2026-11-09') in q.index and pd.Timestamp('2026-11-06') in q.index:
            ratio=q.loc['2026-11-09','Close']/q.loc['2026-11-06','Close']
            if .14<ratio<.28:
                if abs(q.loc['2026-11-10','Close']-23.56)>=.02:raise ValueError('00662 分割尺度尚未確認')
                q.loc[:'2026-11-06',['Open','Close']]/=5
        if not np.isfinite(q[['Open','Close']]).all().all() or not q[['Open','Close']].gt(0).all().all() or q.Close.pct_change().abs().max()>=.45:raise ValueError(f'{t} 行情缺漏或異常跳價，停止回測')
        frames.append(q)
    if not all(q.index.equals(frames[0].index) for q in frames):raise ValueError('六檔ETF交易日期不同步，禁止前填')
    op=pd.concat([q.Open.rename(t) for t,q in zip(A,frames)],axis=1).loc[START:]
    cl=pd.concat([q.Close.rename(t) for t,q in zip(A,frames)],axis=1).reindex(op.index)
    if len(op)<253:raise ValueError('回測期至少需253個交易日')
    cols=[f'{m}_{k}' for m in M for k in ('price_s','volume_s','delta_ratio','speed','ret','news','score_change','held_low','observed_close','decision_open')]
    s=checked_frame(source/'dynamic_research/signals.csv',cols)
    expected=pd.DatetimeIndex(pd.Series(op.index,index=op.index).groupby(op.index.to_period('W-THU')).first())
    if not s.index.equals(expected):raise ValueError('訊號日期需等於所有W-THU首個實際交易日；不可漏週或回填')
    for m in M:
        before=pd.to_datetime(s[m+'_observed_close'],utc=True,errors='raise')
        at=pd.to_datetime(s[m+'_decision_open'],utc=True,errors='raise')
        if at.isna().any() or not (before.dropna()<at[before.notna()]).all() or not (at.dt.tz_convert('Asia/Taipei').dt.tz_localize(None).dt.normalize()==s.index).all():raise ValueError(f'{m} 決策日期／訊號時間錯誤（前視偏差）')
        # Missing/stale observations cannot carry active entry signals.
        informative=s[m+'_price_s'].notna()
        if (informative & (before.isna() | (at-before>pd.Timedelta(days=12)))).any():raise ValueError(f'{m} 價格S有未確認或過期訊號')
    ma,_=ma_observations(source,s)
    extra=source/'frozen_sessions.csv'
    freeze=FROZEN
    if extra.exists():
        t=pd.read_csv(extra)
        if 'Date' not in t:raise ValueError('frozen_sessions.csv 缺 Date 欄')
        freeze=freeze.union(pd.DatetimeIndex(pd.to_datetime(t.Date,errors='raise')))
        # Extended halt dates block entry until 20 actual observations have been
        # recomputed by upstream; fail closed on affected weekly gate.
        halted=pd.DatetimeIndex(pd.to_datetime(t.Date)).to_period('W-THU')
        for m in M[:2]:
            week=pd.to_datetime(ma[f'etf_{m}_price_date']).dt.to_period('W-THU')
            affected=week.isin(halted)
            # Any 20-week window containing a newly flagged stale period must not enter.
            affected=affected.rolling(20,min_periods=1).max().astype(bool)
            ma.loc[affected,f'etf_{m}_gap']=np.nan
    return op,cl,s,ma,freeze

def strategy(s,ma,cfg):
    g=pd.DataFrame({m:ma[f'etf_{m}_gap'].lt(0) for m in M[:2]},index=s.index)
    if cfg.exit_mode=='weekly':
        # The audited winner used 7.5pp single-market tilt, scaled if combined
        # >10pp. Keep signal logic fixed; other caps are scenario tests.
        w,states=targets(s,cfg.core,0,min(.15,cfg.cap*2),-1.2,1.8,cfg.confirmation,True)
        factor=np.minimum(1,np.divide(cfg.cap,w.iloc[:,L].sum(axis=1),out=np.ones(len(w)),where=w.iloc[:,L].sum(axis=1)>0))
        w.iloc[:,L]=w.iloc[:,L].mul(factor,axis=0);w.iloc[:,B]=1-w.iloc[:,:B].sum(axis=1)
        return w,g,states
    if cfg.exit_mode=='s_exit':
        _,states=targets(s,cfg.core,0,.15,-1.2,1.8,cfg.confirmation,False)
        w=np.tile(base(cfg.core,0),(len(s),1));active=np.zeros(2,dtype=bool);bf={'bond':1,'original':0,'mixed':.5}[cfg.funding]
        for i in range(len(s)):
            for j,m in enumerate(M[:2]):
                score=s.iloc[i][m+'_price_s'];state=states.iloc[i,j]
                if not np.isfinite(score) or score>=0 or state=='risk_reduce':active[j]=False
                elif state=='low_confirmed' and g.iloc[i,j]:active[j]=True
                size=cfg.cap/2*active[j];w[i,L[j]]=size;w[i,O[j]]-=size*(1-bf);w[i,B]-=size*bf
        return pd.DataFrame(w,index=s.index,columns=A),g,states
    w=pd.DataFrame(np.tile(base(cfg.core,0),(len(s),1)),index=s.index,columns=A)
    if cfg.exit_mode in ('0050','00685L'):w.loc[:,:]=0.;w[cfg.exit_mode]=1.
    return w,g|True,pd.DataFrame('control',index=s.index,columns=M)

def simulate(data,cfg=Settings()):
    cfg.validate();op,cl,s,ma,freeze=data;w,g,states=strategy(s,ma,cfg)
    assert np.allclose(w.sum(axis=1),1) and (w>=-1e-10).all().all()
    dates=op.index;oa=op.to_numpy();ca=cl.to_numpy();signal=dates.isin(s.index);bins=np.searchsorted(s.index.values,dates.values,side='right')-1
    tm=w.to_numpy()[bins];gs=g.to_numpy()[bins]
    month=np.r_[False,dates[1:].month!=dates[:-1].month];frozen=dates.isin(freeze);day=dates.values.astype('datetime64[D]').astype(int)
    h=np.zeros(6);basis=np.zeros(6);cash=cfg.initial;prev=cfg.initial;unit=1.;last=-100000;last_year=-1;annual=0;principal=cfg.initial
    ledger=[];pairs=[];rows=[]
    buy,sell=cfg.buy_fee,cfg.sell_fee
    def adjust(raw,allow,mark,total):
        q=raw.copy()
        for k,a in zip(L,allow):
            if not a:
                old=q[k];q[k]=min(old,mark[k]/total);q[B]+=old-q[k]
        return q
    def record(i,side,amounts,kind,total):
        for k,amount in enumerate(amounts):
            if amount<=1e-9:continue
            fee=amount*(buy if side=='買' else sell);qty=amount/oa[i,k];roi=np.nan;pnl=np.nan
            if side=='買':basis[k]+=amount+fee;h[k]+=qty
            else:
                if h[k]+1e-7<qty:raise ArithmeticError('賣出超過持倉')
                allocated=basis[k]*min(1,qty/h[k]);basis[k]-=allocated;h[k]-=qty;pnl=amount-fee-allocated;roi=pnl/allocated if allocated>0 else np.nan
            ledger.append(dict(Date=dates[i],kind=kind,side=side,ETF=A[k],amount=amount,fee=fee,asset_pct=amount/total,adj_open=oa[i,k],adj_units=qty,realized_pnl=pnl,realized_roi=roi))
    for i in range(len(dates)):
        mark=h*oa[i];pre=mark.sum()+cash;dep=cfg.monthly if month[i] else 0.;cash+=dep;total=pre+dep;principal+=dep;raw=tm[i];allow=gs[i];cost=0.;rot=0;sr=0.;bb=np.zeros(6);ss=np.zeros(6)
        if dates[i].year!=last_year:annual=0;last_year=dates[i].year
        if not frozen[i]:
            if i==0:
                q=adjust(raw,allow,mark,total);val=cash/(1+buy);added=q*val;mark=added.copy();record(i,'買',added,'初始投入',total);bb+=added;cost=cash-val;cash=0.
            else:
                if cash>0:
                    q=adjust(raw,allow,mark,total);gap=np.maximum(q*total-mark,0.)
                    for k,a in zip(L,allow):
                        if not a:gap[k]=0.
                    frac=gap/gap.sum() if gap.sum()>1e-8 else q.copy()
                    for k,a in zip(L,allow):
                        if not a:frac[B]+=frac[k];frac[k]=0.
                    val=cash/(1+buy);added=frac*val;mark+=added;record(i,'買',added,'月存',total);bb+=added;cost+=cash-val;cash=0.
                tot=mark.sum();q=adjust(raw,allow,mark,tot);diff=q-mark/tot
                if signal[i] and day[i]-last>=cfg.cooldown and annual<cfg.annual_limit and np.max(np.abs(diff))>=cfg.band:
                    neg=np.maximum(-diff,0);pos=np.maximum(diff,0)
                    for k,a in zip(L,allow):
                        if not a:pos[B]+=pos[k];pos[k]=0.
                    size=min(cfg.step,neg.sum())
                    if size>1e-8 and pos.sum()>0:
                        amount=size*tot;removed=amount*neg/neg.sum();mark-=removed;record(i,'賣',removed,'轉換',tot);ss+=removed
                        net=amount*(1-sell)/(1+buy);added=net*pos/pos.sum();mark+=added;record(i,'買',added,'轉換',tot);bb+=added
                        for k in np.flatnonzero(removed>1e-9):
                            for j in np.flatnonzero(added>1e-9):
                                pairs.append(dict(Date=dates[i],source=A[k],destination=A[j],gross_sell=removed[k]*added[j]/net,net_buy=added[j]*removed[k]/amount,asset_pct=added[j]*removed[k]/amount/tot))
                        cost+=amount-net;rot=1;sr=size;last=day[i];annual+=1
        if not np.allclose(h,mark/oa[i],rtol=1e-10,atol=1e-7):raise ArithmeticError('持倉帳務不一致')
        if any(bb[k]>1e-7 and not a for k,a in zip(L,allow)):raise ArithmeticError('均線閘門違規')
        nav=(h*ca[i]).sum()+cash;unit*=pre/prev*nav/total;prev=nav
        rows.append([nav,unit,principal,rot,cost,sr,*((h*ca[i])/nav),cash/nav,bb[1],bb[3],ss[1],ss[3],float(allow[0]),float(allow[1]),raw[1],raw[3],dep])
    cols=['nav','unit','principal','rotation','cost','sell_ratio',*A,'cash','buy_00685L','buy_00670L','sell_00685L','sell_00670L','gate_TWII','gate_IXIC','raw_target_00685L','raw_target_00670L','deposit']
    curve=pd.DataFrame(rows,index=dates,columns=cols);curve.index.name='Date';curve['drawdown']=curve.unit/curve.unit.cummax().clip(lower=1)-1
    trades=pd.DataFrame(ledger,columns=TRADE_COLS);transfers=pd.DataFrame(pairs,columns=PAIR_COLS)
    if not np.isfinite(curve).all().all() or not np.allclose(curve[A].sum(axis=1)+curve.cash,1) or not np.isclose(trades.fee.sum(),curve.cost.sum(),atol=1e-5):raise ArithmeticError('每日淨值／費用對帳失敗')
    assert curve.loc[curve.index.isin(freeze),'cost'].eq(0).all()
    sig=pd.concat([w,g.add_prefix('gate_'),s,ma[[f'etf_{m}_gap' for m in M[:2]]],states.add_prefix('state_')],axis=1)
    return {'curve':curve,'trades':trades,'transfers':transfers,'signals':sig,'metrics':metrics(curve)}

def weekly_bars(source,ticker,end):
    q=daily(Path(source),ticker).loc[:end]
    if ticker in A:
        if 'High' not in q or 'Low' not in q:
            # True O/C bodies only. No fabricated intraperiod highs/lows.
            w=q[['Open','Close']].groupby(q.index.to_period('W-THU')).agg({'Open':'first','Close':'last'})
            w['MA20']=w.Close.rolling(20,min_periods=20).mean()
            w.index=w.index.to_timestamp(how='end').normalize()
            return w,False
    w=q[['Open','High','Low','Close']].groupby(q.index.to_period('W-THU')).agg({'Open':'first','High':'max','Low':'min','Close':'last'})
    w['MA20']=w.Close.rolling(20,min_periods=20).mean();w.index=w.index.to_timestamp(how='end').normalize()
    return w,True
