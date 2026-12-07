def render():
    import streamlit as st
    import pandas as pd
    import numpy as np
    import yfinance as yf
    import plotly.graph_objects as go
    
    st.title("統合株式分析")
    st.caption("研究用・自動発注なし。Yahoo Financeの遅延・欠損に注意。")
    symbol=st.selectbox("銘柄",["4062.T","5803.T","^N225","任意"])
    if symbol=="任意":
        symbol=st.text_input("Yahoo Finance シンボル","7203.T").strip()
    interval=st.selectbox("足種",["1d","1m","5m","15m","1wk"])
    mode=st.radio("分析方式",["総合","一目均衡表"],horizontal=True)
    if st.button("データ更新"):
        st.cache_data.clear()
    @st.cache_data(ttl=60)
    def load(s,i):
        p={"1m":"7d","5m":"60d","15m":"60d","1d":"5y","1wk":"5y"}[i]
        d=yf.download(s,period=p,interval=i,auto_adjust=True,progress=False,multi_level_index=False)
        if d.empty: raise ValueError("データなし")
        return d.sort_index().dropna(subset=["Open","High","Low","Close"])
    def calc(d):
        d=d.copy()
        for n,k in [(9,"転換線"),(26,"基準線"),(52,"先行B原値")]:
            d[k]=(d.High.rolling(n).max()+d.Low.rolling(n).min())/2
        d["先行A"]=((d["転換線"]+d["基準線"])/2).shift(26)
        d["先行B"]=d["先行B原値"].shift(26)
        d["MACD"]=d.Close.ewm(span=12,adjust=False).mean()-d.Close.ewm(span=26,adjust=False).mean()
        d["Signal"]=d.MACD.ewm(span=9,adjust=False).mean()
        ch=d.Close.diff()
        gain=ch.clip(lower=0).ewm(alpha=1/14,adjust=False,min_periods=14).mean()
        loss=(-ch.clip(upper=0)).ewm(alpha=1/14,adjust=False,min_periods=14).mean()
        d["RSI"]=100-100/(1+gain/loss)
        d["MA20"]=d.Close.rolling(20).mean()
        d["ATR"] = pd.concat([d.High-d.Low,(d.High-d.Close.shift()).abs(),(d.Low-d.Close.shift()).abs()],axis=1).max(axis=1).rolling(14).mean()
        d["ich"]=np.sign(d["転換線"]-d["基準線"])+np.where(d.Close>d[["先行A","先行B"]].max(axis=1),1,np.where(d.Close<d[["先行A","先行B"]].min(axis=1),-1,0))+np.sign(d.Close-d.Close.shift(26))
        d["total"]=d.ich+np.sign(d.MACD-d.Signal)+np.sign(d.Close-d.MA20)
        d.loc[d[["先行A","先行B","基準線"]].isna().any(axis=1),["ich","total"]]=np.nan
        return d
    try:
        d=calc(load(symbol,interval))
    except Exception as e:
        st.error(str(e)); st.stop()
    # Exclude potentially unfinished final bar from research signals.
    q=d.iloc[:-1].copy()
    if len(q)<80: st.warning("履歴不足"); st.stop()
    last=q.iloc[-1]
    st.caption(f"最新取得足: {d.index[-1]} / 判定対象: {q.index[-1]}（末尾足を保守的に除外）")
    a,b,c=st.columns(3)
    a.metric("取得終値（調整後）",f"{d.Close.iloc[-1]:,.2f}")
    b.metric("転換線",f"{last['転換線']:,.2f}")
    c.metric("基準線",f"{last['基準線']:,.2f}")
    key="total" if mode=="総合" else "ich"
    threshold=4 if key=="total" else 3
    st.metric("仮説スコア",f"{last[key]:.0f}", "上昇候補" if last[key]>=threshold else "下落候補" if last[key]<=-threshold else "見送り")
    st.caption("未検証のルールスコア。勝率ではない。信用需給・ニュース等は未接続。")
    from plotly.subplots import make_subplots
    st.caption("株価・RSI・MACD｜共通時間軸")
    count=st.select_slider("表示本数",options=[30,60,100,150,300],value=100)
    z=d.tail(count)
    x=[str(t) for t in z.index]
    fig=make_subplots(rows=3,cols=1,shared_xaxes=True,vertical_spacing=0.025,row_heights=[0.56,0.21,0.23])
    fig.add_trace(go.Candlestick(x=x,open=z.Open,high=z.High,low=z.Low,close=z.Close,name="株価",increasing_line_color="#ff5030",decreasing_line_color="#20c765"),row=1,col=1)
    overlays=st.multiselect("株価に重ねる線",["移動平均","一目均衡表"],default=["移動平均"])
    if "移動平均" in overlays:
        for n,color in [(5,"#eac440"),(20,"#ff7043"),(60,"#45b9c5")]:
            fig.add_trace(go.Scatter(x=x,y=d.Close.rolling(n).mean().tail(count),name=f"MA{n}",line=dict(color=color,width=1.3)),row=1,col=1)
    if "一目均衡表" in overlays:
        for k,color in [("転換線","#eac440"),("基準線","#45b9c5"),("先行A","#74ad86"),("先行B","#aa7585")]:
            fig.add_trace(go.Scatter(x=x,y=z[k],name=k,line=dict(color=color,width=1),fill="tonexty" if k=="先行B" else None,fillcolor="rgba(120,160,140,.15)"),row=1,col=1)
    fig.add_trace(go.Scatter(x=x,y=z.RSI,name="RSI",line=dict(color="#ff7043",width=1.7)),row=2,col=1)
    for level in [30,50,70]:
        fig.add_hline(y=level,line_dash="dot",line_color="#777",row=2,col=1)
    hist=z.MACD-z.Signal
    fig.add_trace(go.Bar(x=x,y=hist,name="ヒストグラム",marker_color=["#f04e65" if v>=0 else "#349bd1" for v in hist]),row=3,col=1)
    for k,color in [("MACD","#44cf80"),("Signal","#eac440")]:
        fig.add_trace(go.Scatter(x=x,y=z[k],name=k,line=dict(color=color,width=1.5)),row=3,col=1)
    fig.add_hline(y=0,line_color="#888",row=3,col=1)
    fig.update_xaxes(type="category",showgrid=True,gridcolor="#303644",rangeslider_visible=False,nticks=5)
    fig.update_xaxes(showticklabels=False,row=1,col=1)
    fig.update_xaxes(showticklabels=False,row=2,col=1)
    fig.update_xaxes(showticklabels=True,tickangle=0,tickfont=dict(size=9),row=3,col=1)
    fig.update_yaxes(side="right",gridcolor="#303644",nticks=5,tickfont=dict(size=10))
    fig.update_yaxes(range=[0,100],tickvals=[0,30,50,70,100],row=2,col=1)
    fig.update_layout(template="plotly_dark",height=680,margin=dict(l=3,r=5,t=15,b=35),showlegend=False,plot_bgcolor="#0b1020",paper_bgcolor="#0b1020",dragmode="pan")
    for label,y in [(f"RSI {z.RSI.iloc[-1]:.1f}",.43),(f"MACD {z.MACD.iloc[-1]:.1f} / Signal {z.Signal.iloc[-1]:.1f}",.20)]:
        fig.add_annotation(x=0,y=y,xref="paper",yref="paper",text=label,showarrow=False,xanchor="left",bgcolor="#0b1020",font=dict(size=11,color="#f5c75b"))
    st.plotly_chart(fig,use_container_width=True,config={"displayModeBar":False,"scrollZoom":True})
    st.caption("赤：上昇足／緑：下落足。RSI 30・70は目安。MACD棒はMACDとシグナルの差。欠損足・休場は横軸から省略。")
    st.subheader("時間論：確定局所極値")
    peaks=[]
    for i in range(5,len(q)-5):
        w=q.iloc[i-5:i+6]
        for k,kind in [("High","高値"),("Low","安値")]:
            v=q[k].iloc[i]
            if (v==w[k].max() if k=="High" else v==w[k].min()) and (w[k]==v).sum()==1:
                peaks.append((i,kind,v))
    rows=[]
    for j,(i,k,v) in enumerate(peaks):
        for p,t,pv in peaks[max(0,j-8):j]:
            rows.append({"起点":str(q.index[p]),"終点":str(q.index[i]),"種類":t+"→"+k,"両端含む本数":i-p+1})
    st.dataframe(pd.DataFrame(rows).tail(100),use_container_width=True)
    candidates={}
    for i,k,v in peaks[-12:]:
        for n in [9,17,26,33,42,65,76,129,172,226]:
            at=i+n-1
            if at>=len(q):
                candidates.setdefault(at-len(q)+1,[]).append(f"{q.index[i]} {k} / {n}")
    st.dataframe(pd.DataFrame([{"今後の取引足":k,"重複数":len(v),"起点":"; ".join(v)} for k,v in sorted(candidates.items())[:30]]))
    st.subheader("固定ルールの過去検証")
    st.caption("次足始値→次足終値の仮想取引。手数料・滑りを往復控除。空売り制約・日跨ぎ制約は未反映。")
    cost=st.number_input("往復コスト（bps）",min_value=0.0,value=10.0)
    split=int(len(q)*0.7)
    for k,t in [("ich",3),("total",4)]:
        pos=np.where(q[k]>=t,1,np.where(q[k]<=-t,-1,0))
        pos=pd.Series(pos,index=q.index).shift(1)
        ret=(pos*(q.Close/q.Open-1)-abs(pos)*cost/10000).iloc[split:]
        trades=ret[pos.iloc[split:]!=0].dropna()
        eq=(1+ret.fillna(0)).cumprod()
        dd=(eq/eq.cummax()-1).min()
        st.write(k,{"後半検証件数":len(trades),"勝率":float((trades>0).mean()) if len(trades) else None,"平均収益率":float(trades.mean()) if len(trades) else None,"最大DD":float(dd)})
    st.subheader("資金管理（現物買い）")
    capital=st.number_input("資金 円",min_value=0,value=450000)
    risk=st.slider("許容損失 %",0.5,3.0,1.0)
    entry=st.number_input("購入価格",min_value=0.01,value=float(last.Close))
    stop=st.number_input("損切り価格",min_value=0.01,value=max(0.01,float(last.Close-last.ATR)))
    qty=int(min(capital/entry,capital*risk/100/(entry-stop))//100*100) if entry>stop else 0
    st.metric("購入可能株数（100株単位）",qty)
    st.download_button("分析CSV",d.to_csv().encode("utf-8-sig"),"analysis.csv")
    
