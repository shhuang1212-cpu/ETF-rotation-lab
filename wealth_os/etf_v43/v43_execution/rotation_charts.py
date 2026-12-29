"""Plotly figure specifications, isolated from Streamlit for offline verification."""
import html
import numpy as np
import pandas as pd
from .history import A, NAMES, TICKERS, MARKET, metrics

BG='#111827';PANEL='#151e2c';GRID='#2a3547';FG='#e4eaf4';UP='#80baff';DOWN='#e7b26c'
COLORS={'0050':'#6e9bfa','00685L':'#ecc16d','00662':'#a58bf3','00670L':'#ed9b6e','00830':'#55c8d2','00865B':'#91a7b8'}
EVENT_STYLE={'債券 → 正二':('triangle-up','#f1ce72'),
             '正二退出 → 原型':('triangle-down','#78b5ff'),
             '正二退出 → 債券':('triangle-down','#c6a2f6'),
             '正二退出 → 原型／債券':('triangle-down','#f48b91'),
             '一般原型／債券輪轉':('diamond','#5dc3d4')}
LINE_COLORS={'v43':'#80ddc2','fixed':'#9da9c0','pure':'#e1b668'}
LINE_DASH={'v43':'solid','fixed':'dash','pure':'dot'}

def ds(index):return [pd.Timestamp(v).strftime('%Y-%m-%d') for v in index]
def vals(s):return [float(v) if pd.notna(v) else None for v in s]
def window(result,period):
    q=result['curves']['v43'];end=q.index[-1]
    return q.index[0] if period=='全部' else max(q.index[0],end-pd.DateOffset(years={'近3年':3,'近1年':1}[period])),end

def annualized(curve):
    elapsed=(curve.index-curve.index[0]).days.to_numpy()
    s=pd.Series(np.nan,index=curve.index)
    i=elapsed>=365;s.iloc[np.flatnonzero(i)]=curve.unit.to_numpy()[i]**(365.25/elapsed[i])-1
    return s

def figure(result,ticker='0050',period='全部',include_monthly=False):
    curve=result['curves']['v43'];start,end=window(result,period);p,is_full=result['prices'][ticker]
    p=p.loc[start:end];sig=result['signals'].loc[start:end];m=MARKET[ticker]
    trades=result['trades'];trades=trades[trades.Date.between(start,end)].copy()
    rt=trades[trades.kind.isin(['正二輪轉','一般輪轉'])]
    ev=result['events'];ev=ev[ev.Date.between(start,end)&ev.Date.isin(p.index)]
    data=[];shapes=[];annotations=[]
    titles=[('週K線｜實際模擬輪轉位置','價格'),('決策時已知價格 S / 量能 S','S'),
            ('輪轉買賣軌跡｜買＋／賣－・占輪動池資產','占資產'),
            ('每次輪轉賣出實現損益｜扣賣出費用','NT$'),
            ('累積含息 TWR｜三策略同等本金','累積報酬'),
            ('年化 TWR｜投資滿一年起','年化報酬'),
            ('資產淨值回撤｜扣除新增本金影響','回撤')]
    heights=[.23,.12,.14,.10,.15,.12,.10];gap=.018
    # Domain boundaries are normalized to [0, 1]. Floating-point subtraction
    # across seven panels used to leave the last lower edge at -1.39e-16,
    # which Plotly rejects even though it is mathematically zero.
    scale=(1-gap*(len(heights)-1))/sum(heights);top=1.;domains=[]
    layout=dict(template='plotly_dark',paper_bgcolor=BG,plot_bgcolor=PANEL,font=dict(color=FG,size=12),
                height=1680,margin=dict(l=75,r=100,t=140,b=55),barmode='overlay',
                hovermode='x unified',legend=dict(orientation='h',x=0,y=1.025,yanchor='bottom',font=dict(size=11)),
                uirevision=f'v431_domainfix_{ticker}_{period}_{include_monthly}')
    for j,((title,unit),hgt) in enumerate(zip(titles,heights),1):
        bottom=top-hgt*scale
        # Clean only the display domain; keep the raw accumulator for the
        # intended layout and force the outer boundaries to exactly 0 and 1.
        lo=0. if j==len(heights) else max(0.,min(1.,round(bottom,12)))
        hi=1. if j==1 else max(0.,min(1.,round(top,12)))
        if not (0. <= lo < hi <= 1.):
            raise ValueError(f'圖表區域高度無效：第 {j} 圖')
        domains.append((lo,hi))
        suffix='' if j==1 else str(j);x='x'+suffix;y='y'+suffix
        xa=dict(domain=[0,1],anchor=y,type='date',showgrid=True,gridcolor=GRID,showticklabels=j==7,showspikes=True,spikemode='across',spikesnap='cursor',spikecolor='#94a3b8',spikethickness=1,
                rangeslider=dict(visible=False),range=[str(start.date()),str((end+pd.Timedelta(days=3)).date())])
        if j!=1:xa['matches']='x'
        layout['xaxis'+suffix]=xa
        ya=dict(domain=[lo,hi],anchor=x,title=dict(text=unit),gridcolor=GRID,zeroline=True,zerolinecolor='#758194')
        if j in (3,5,6,7):ya['tickformat']='.0%'
        if j==4:ya['tickformat']=',.0f'
        layout['yaxis'+suffix]=ya
        annotations.append(dict(text=title,x=0,y=hi+.003,xref='paper',yref='paper',xanchor='left',yanchor='bottom',showarrow=False,font=dict(size=14,color=FG)))
        top=bottom-gap
    def trace(j,**kw):
        suf='' if j==1 else str(j)
        data.append(dict(xaxis='x'+suf,yaxis='y'+suf,**kw))
    if is_full:
        trace(1,type='candlestick',x=ds(p.index),open=vals(p.Open),high=vals(p.High),low=vals(p.Low),close=vals(p.Close),
              name='完整週K',increasing=dict(line=dict(color=UP),fillcolor=UP),decreasing=dict(line=dict(color=DOWN),fillcolor=DOWN),showlegend=False)
    else:
        trace(1,type='bar',x=ds(p.index),y=vals(p.Close-p.Open),base=vals(p.Open),width=4*86400000,
              marker=dict(color=[UP if a>=b else DOWN for a,b in zip(p.Close,p.Open)]),
              customdata=[[float(o),float(c)] for o,c in zip(p.Open,p.Close)],name='週開收實體',
              hovertemplate='%{x|%Y/%m/%d}<br>週開 %{customdata[0]:.2f}<br>週收 %{customdata[1]:.2f}<extra></extra>',showlegend=False)
    trace(1,type='scatter',mode='lines',x=ds(p.index),y=vals(p.MA20),name='前20週MA',
          line=dict(color='#abb9d1',dash='dash',width=1.5),hovertemplate='前20週MA %{y:.2f}<extra></extra>')
    for kind,(sym,color) in EVENT_STYLE.items():
        e=ev[ev.kind==kind]
        if e.empty:continue
        span=max(float(p.Close.max()-p.Close.min()),float(p.Close.max())*.10,1.)
        offset=(-.045 if sym=='triangle-up' else .045 if sym=='triangle-down' else .0)*span
        # The y-position is a reference price (not the price of the traded ETF).
        texts=[f"{html.escape(r.kind)}<br>{r.details}<br>賣出 {r.asset_pct:.2%} · 實現損益 {r.pnl:,.0f} 元" for r in e.itertuples()]
        trace(1,type='scatter',mode='markers',x=ds(e.Date),y=vals(p.Open.reindex(e.Date)+offset),
              name=kind,marker=dict(symbol=sym,color=color,size=11,line=dict(color='#111827',width=1)),
              text=texts,hovertemplate='%{x|%Y/%m/%d}<br>%{text}<extra>歷史模擬輪轉</extra>')
    latest=result['signals'].index[-1]
    if latest>=start and latest<=end:
        shapes.append(dict(type='line',xref='x',yref='y domain',x0=str(latest.date()),x1=str(latest.date()),y0=0,y1=1,line=dict(color='#8695a9',dash='dot',width=1)))
        annotations.append(dict(x=str(latest.date()),y=.97,xref='x',yref='y domain',text='最新週訊號',showarrow=False,xanchor='right',font=dict(color='#aebcd0',size=10)))
    for col,label,color,dash in [('price_s','價格 S','#84b3fa','solid'),('volume_s','量能 S','#b9a1e5','dot')]:
        trace(2,type='scatter',mode='lines',x=ds(sig.index),y=vals(sig[m+'_'+col]),name=label,
              line=dict(color=color,width=1.5,dash=dash),customdata=vals(sig[m+'_delta_ratio']),
              hovertemplate='%{x|%Y/%m/%d}<br>'+label+' %{y:.3f}<br>差量 %{customdata:.3f}<extra></extra>')
    for v,c in [(-1.2,'#cda55c'),(0,'#758194'),(1.8,'#d47b86')]:
        shapes.append(dict(type='line',xref='x2 domain',yref='y2',x0=0,x1=1,y0=v,y1=v,line=dict(color=c,dash='dash',width=1)))
        annotations.append(dict(x=1.005,y=v,xref='paper',yref='y2',text=f'{v:+.1f}',showarrow=False,xanchor='left',font=dict(color=c,size=10)))
    bars=trades if include_monthly else rt
    bars=bars[bars.kind!='初始投入'] # keep the initial capital from flattening the rotation scale
    sell_bars=bars[bars.side=='賣']
    low_roi=min(-.15,float(sell_bars.realized_roi.min())) if len(sell_bars) else -.15
    high_roi=max(.15,float(sell_bars.realized_roi.max())) if len(sell_bars) else .15
    zero=(0-low_roi)/(high_roi-low_roi)
    layout['coloraxis']=dict(colorscale=[[0,'#e7b26c'],[zero,'#666f82'],[1,'#80baff']],cmin=low_roi,cmax=high_roi,colorbar=dict(title=dict(text='賣出ROI'),tickformat='.0%',len=.13,y=sum(domains[2])/2,x=1.03,thickness=12))
    # Explicit stack bases: two separate directions on the same week.
    # Deposits that are not on weekly trading dates remain at their actual date.
    for side,sign in [('買',1),('賣',-1)]:
        stack={}
        for t in A:
            q=bars[(bars.side==side)&(bars.ETF==t)]
            if q.empty:continue
            # A same ETF may have multiple legs on one date: combine them for stack height,
            # retaining the net realized ROI and total fees of those legs.
            rows=[]
            for d,r in q.groupby('Date'):
                pct=r.asset_pct.sum()*sign;base=stack.get(d,0.);stack[d]=base+pct
                pnl=r.realized_pnl.sum() if side=='賣' else None
                roi=pnl/r.basis_released.sum() if side=='賣' and r.basis_released.sum()>0 else None
                rows.append((d,pct,base,r.amount.sum(),r.fee.sum(),pnl,roi,'／'.join(dict.fromkeys(r.kind))))
            a=pd.DataFrame(rows,columns=['Date','pct','base','amount','fee','pnl','roi','kind'])
            custom=[[r.amount,r.fee,r.pnl if pd.notna(r.pnl) else None,r.roi if pd.notna(r.roi) else None,r.kind] for r in a.itertuples()]
            marker=dict(color=COLORS[t]) if side=='買' else dict(color=vals(a.roi),coloraxis='coloraxis')
            hover=('%{x|%Y/%m/%d}<br>'+side+' '+t+' %{y:+.2%}<br>金額 %{customdata[0]:,.0f} 元<br>費用 %{customdata[1]:,.0f} 元<br>%{customdata[4]}')
            if side=='賣':hover+='<br>實現損益 %{customdata[2]:,.0f} 元<br>實現ROI %{customdata[3]:.2%}'
            trace(3,type='bar',x=ds(a.Date),y=vals(a.pct),base=vals(a.base),width=3.8*86400000,
                  name=f'{side} {t}',marker=marker,customdata=custom,hovertemplate=hover+'<extra></extra>',
                  showlegend=side=='買')
    sold=rt[rt.side=='賣']
    if len(sold):
        q=sold.groupby('Date')[['realized_pnl','basis_released','amount','fee']].sum();roi=q.realized_pnl/q.basis_released
        trace(4,type='bar',x=ds(q.index),y=vals(q.realized_pnl),name='輪轉實現損益',width=3.8*86400000,
              marker=dict(color=[UP if x>=0 else DOWN for x in q.realized_pnl]),
              customdata=[[float(r),float(a),float(f)] for r,a,f in zip(roi,q.amount,q.fee)],
              hovertemplate='%{x|%Y/%m/%d}<br>實現損益 %{y:,.0f} 元<br>加權ROI %{customdata[0]:.2%}<br>總賣出 %{customdata[1]:,.0f} 元<br>賣出費用 %{customdata[2]:,.0f} 元<extra></extra>',showlegend=False)
    for model,c in result['curves'].items():
        for j,ser in [(5,c.unit-1),(6,annualized(c)),(7,c.drawdown)]:
            ser=ser.loc[start:end]
            trace(j,type='scatter',mode='lines',x=ds(ser.index),y=vals(ser),name=NAMES[model],legendgroup=model,
                  showlegend=j==5,line=dict(color=LINE_COLORS[model],width=2 if model=='v43' else 1.5,dash=LINE_DASH[model]),
                  hovertemplate='%{x|%Y/%m/%d}<br>%{y:.2%}<extra>'+NAMES[model]+'</extra>')
    layout.update(shapes=shapes,annotations=annotations)
    return {'data':data,'layout':layout}

def allocation_figure(mark,target,post=None):
    mark=np.asarray(mark,float);target=np.asarray(target,float)
    names=['目前持有','策略有效目標'];weights=[mark/mark.sum() if mark.sum()>0 else np.zeros_like(mark),target]
    if post is not None:names.append('預估操作後');weights.append(np.asarray(post)/sum(post) if sum(post)>0 else np.zeros_like(mark))
    a=np.array(weights)
    traces=[dict(type='bar',orientation='h',name=t,y=names,x=vals(a[:,k]),marker=dict(color=COLORS[t]),
                 text=[f'{v:.1%}' if v>=.06 else '' for v in a[:,k]],textposition='inside',
                 hovertemplate='%{y}<br>'+t+' %{x:.2%}<extra></extra>') for k,t in enumerate(A)]
    return dict(data=traces,layout=dict(template='plotly_dark',height=245,paper_bgcolor=BG,plot_bgcolor=PANEL,
                barmode='stack',margin=dict(l=110,r=30,t=15,b=40),legend=dict(orientation='h',y=-.24),
                xaxis=dict(tickformat='.0%',range=[0,1.005],gridcolor=GRID),yaxis=dict(autorange='reversed')))
