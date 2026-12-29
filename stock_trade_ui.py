"""Lazy Streamlit panels for each Japanese stock, with permission-gated inputs."""
import os
import re
from io import BytesIO
import pandas as pd
import streamlit as st
from stock_trade_analysis import analyze, finite, OHLCV

BENCHMARK="1306.T"

def _permitted():
    # The server operator must have rights for the intended deployment; default OFF.
    return os.environ.get("STOCK_ANALYSIS_YAHOO_ALLOWED","").strip()=="1"

@st.cache_data(ttl=300, show_spinner=False, max_entries=32)
def _history(code, mode):
    import yfinance as yf
    q=yf.Ticker(code)
    return q.history(period="1y" if mode=="swing" else "5d",
                     interval="1d" if mode=="swing" else "5m",
                     auto_adjust=False, actions=False, keepna=True, timeout=10)

@st.cache_data(ttl=21600, show_spinner=False, max_entries=64)
def _fundamentals(code):
    import yfinance as yf
    info=yf.Ticker(code).get_info()
    return {"予想PER":info.get("forwardPE"),"実績PER":info.get("trailingPE"),"PBR":info.get("priceToBook")}

def read_csv(blob, code, mode):
    frame=pd.read_csv(BytesIO(blob))
    required={"Symbol","Datetime",*OHLCV}
    if not required.issubset(frame): raise ValueError("CSVに必要な列がありません")
    frame.Symbol=frame.Symbol.astype(str).str.upper()
    if "Interval" not in frame or not frame.Interval.astype(str).eq("1d" if mode=="swing" else "5m").all():
        raise ValueError("Interval列を1dまたは5mで指定してください")
    # ISO dates with JST or no timezone (JST). Parse each to avoid mixed-offset ambiguity.
    dates=[]
    for value in frame.Datetime:
        d=pd.Timestamp(value)
        if pd.isna(d): raise ValueError("日時欠損")
        dates.append(d.tz_localize("Asia/Tokyo") if d.tzinfo is None else d.tz_convert("Asia/Tokyo"))
    frame.index=pd.DatetimeIndex(dates)
    stock=frame[frame.Symbol==code].sort_index()
    bench=frame[frame.Symbol==BENCHMARK].sort_index()
    if stock.empty: raise ValueError("選択銘柄がCSVに存在しません")
    return stock,bench if len(bench) else None

def _fmt(n, suffix="", decimals=2):
    n=finite(n)
    return "未取得" if n is None else f"{n:,.{decimals}f}{suffix}"

def price_chart(stock, mode, now, result, key):
    from stock_trade_analysis import closed_bars
    import plotly.graph_objects as go
    metrics = result["metrics"]
    high = metrics.get("直近高値（判定足除外）")
    if high is None:
        st.caption("抵抗線は確定足の検証後に表示します。")
        return
    bars = closed_bars(stock, mode, now)
    swing = mode == "swing"
    bars = bars.tail(60) if swing else bars[bars.index.date == bars.index[-1].date()]
    window = bars.iloc[-21:-1] if swing else bars.iloc[:-1]
    fmt = "%m/%d" if swing else "%H:%M"
    when = window.High.idxmax().strftime(fmt)
    label = "直前20営業日" if swing else "当日・判定足の前まで"
    st.html(f'<div style="background:#101927;color:#ffe479;padding:10px">抵抗線候補　{high:,.2f}円（{label}の高値・{when}）</div>')
    fig = go.Figure(go.Candlestick(x=bars.index.strftime(fmt), open=bars.Open, high=bars.High,
                    low=bars.Low, close=bars.Close, showlegend=False,
                    increasing_line_color="#4ad4b2", decreasing_line_color="#ff8787"))
    levels = [("高値", high, "#ffe479")]
    monitor = metrics["突破監視水準"]
    if monitor != high:
        levels.append(("雲上限" if swing else "VWAP", monitor, "#caa6ff"))
    for name, title, color in [("高値突破","買い検討","#82cbff"),("押し目反発","押し目","#68e6be")]:
        if result["plans"].get(name):
            levels.append((title, result["plans"][name]["entry"], color))
    for title, value, color in levels:
        fig.add_scatter(x=[bars.index[0].strftime(fmt),bars.index[-1].strftime(fmt)],
                        y=[value,value], mode="lines", line=dict(color=color,dash="dash"),
                        name=f"{title} {value:,.2f}円")
    fig.update_layout(height=350, margin=dict(l=5,r=5,t=5,b=5), paper_bgcolor="#101927",
                      plot_bgcolor="#101927", font_color="#eff6ff", legend_orientation="h",
                      xaxis=dict(type="category",rangeslider_visible=False,nticks=6),
                      yaxis=dict(side="right",gridcolor="#28394e"))
    st.plotly_chart(fig, key="levels_"+key, theme=None, use_container_width=True)
    st.caption("破線は最終確定足時点の水準。買い検討価格は高値・終値・"+("雲上限" if swing else "VWAP")+"の最大値に0.1ATRを加算。")


def render_panel(code, name, key):
    st.markdown(f"**{name}（{code.removesuffix('.T')}）｜売買分析**")
    mode=st.radio("分析方式",["スイング（日足）","デイトレ（5分足）"],key=key+"_mode",horizontal=True)
    mode="swing" if mode.startswith("スイング") else "day"
    st.caption("買い方向の条件分析・100株・資金50万円・損失予算7,500円。実注文なし。")
    choices=["許諾済みCSV"]+(["Yahoo Finance（許諾済み環境）"] if _permitted() else [])
    source=st.radio("データ",choices,index=len(choices)-1,key=key+"_source")
    now=pd.Timestamp.now(tz="Asia/Tokyo")
    fundamentals={}; fundamental_source="未取得"
    try:
        if source=="許諾済みCSV":
            if not _permitted():
                st.html('<div style="color:#91ceff;font-weight:650">自動取得は公開環境での利用許諾が未確認のため停止中です。利用可能なデータをアップロードしてください。</div>')
            st.caption("CSV: Symbol,Datetime,Interval,Open,High,Low,Close,Volume。銘柄と1306.Tを同一ファイルに収録。DatetimeはJST、Intervalは1dまたは5m。未確定足は除外します。")
            upload=st.file_uploader("利用許諾のある株価CSV",type=["csv"],key=key+"_csv_"+mode)
            if upload is None: return
            if not st.checkbox("このデータの利用・分析が許諾されています",key=key+"_rights"): return
            stock,bench=read_csv(upload.getvalue(),code,mode)
            # Optional separate source: dated values, not guessed or carried from another stock.
            extra=st.file_uploader("任意：PER/PBR・信用残 CSV",type=["csv"],key=key+"_fund")
            if extra is not None:
                f=pd.read_csv(extra)
                if not {"Symbol","AsOf","Source"}.issubset(f): raise ValueError("財務CSVにSymbol,AsOf,Source列が必要")
                f=f[f.Symbol.astype(str).str.upper()==code].copy()
                f["AsOf"]=pd.to_datetime(f.AsOf,errors="coerce",utc=True)
                f=f[f.AsOf.notna() & (f.AsOf<=now) & f.Source.notna() & f.Source.astype(str).str.strip().ne("")].sort_values("AsOf")
                if len(f):
                    row=f.iloc[-1]
                    fundamentals={k:row.get(k) for k in ("予想PER","実績PER","PBR","信用買残","信用売残")}
                    fundamental_source=f"ユーザー提供・{row.AsOf.tz_convert('Asia/Tokyo'):%Y/%m/%d %H:%M} JST｜{row.Source}"
            provenance="ユーザー提供CSV（利用者が許諾確認）"
        else:
            with st.spinner("選択銘柄・市場ETFの確定足を確認中"):
                stock=_history(code,mode)
                try: bench=_history(BENCHMARK,mode)
                except Exception: bench=None
                if len(stock):
                    try:
                        fundamentals=_fundamentals(code)
                        fundamental_source="Yahoo Finance｜取得時点（最大6時間キャッシュ）・財務基準日未提供"
                    except Exception: pass
            provenance="Yahoo Finance / yfinance（非公式、遅延あり、配当調整なし）"
        result=analyze(stock,bench,mode,now,fundamentals)
    except Exception as exc:
        st.warning("データ取得／検証に失敗したため分析保留："+str(exc)[:160])
        return
    st.caption(f"出典：{provenance}｜最終確定足：{result['as_of'] or '未取得'}")
    st.caption("財務・信用残："+fundamental_source)
    if result["warnings"]:
        for warning in result["warnings"]: st.warning(warning)
    st.html('<div style="font-weight:700;color:#ffda8a;background:#172638;padding:10px;border-radius:8px">'+result["status"]+'</div>')
    price_chart(stock, mode, now, result, key)
    for label in ("高値突破","押し目反発"):
        p=result["plans"].get(label)
        st.markdown("**"+label+"**")
        if not p:
            st.caption("条件価格は未算出（データ・支持水準不足、または鮮度不適合）")
            continue
        st.html(f'<div class="mn-card"><div style="color:#ffda8a;font-size:20px;font-weight:700">{p["entry"]:,.1f}円 {"超え" if label=="高値突破" else "付近からの反発確認"}</div><div class="mn-grid"><div><small>損切り目安</small><b>{p["stop"]:,.1f}</b></div><div><small>利確1（1R）</small><b>{p["tp1"]:,.1f}</b></div><div><small>利確2（2R）</small><b>{p["tp2"]:,.1f}</b></div></div></div>')
        st.write(f"100株必要額 {_fmt(p['cost'],'円',0)} ／ 想定損失 {_fmt(p['loss'],'円',0)}")
        st.write(("✓ 資金内" if p["capital_ok"] else "⚠ 資金超過")+" ／ "+("✓ 損失予算内" if p["loss_ok"] else "⚠ 損失予算超過"))
        if "n_target" in p:
            st.write(f"N波動目標 {_fmt(p['n_target'],'円')} ｜ 目標までの損益比 {p['n_rr']:.2f}R")
        if not p["fit"]: st.warning("見送り：100株条件に不適合。損切りを無理に狭めません。")
    if result["checks"]:
        st.markdown("**判断根拠（価格条件とは別）**")
        for label,ok in result["checks"]: st.write(("✓ 達成" if ok is not None and bool(ok) else "未取得" if ok is None else "未達")+" ｜ "+label)
    if result["wave"]:
        w=result["wave"]
        st.write(f"N波動（確定した高安の2本左右ピボット）：A {_fmt(w['A'],'円')} → B {_fmt(w['B'],'円')} → C {_fmt(w['C'],'円')} → N {_fmt(w['target'],'円')}")
        st.caption("A/B/Cの確定足："+ " ／ ".join(w["dates"])+"。目標はC+B−A。到達保証なし。")
    elif mode=="swing": st.caption("N波動：成立を確認できず、目標未算出。")
    metrics=result["metrics"]
    if metrics:
        st.dataframe(pd.DataFrame([{"指標":k,"値":_fmt(v)} for k,v in metrics.items()]),hide_index=True,use_container_width=True)
    if mode=="swing":
        st.caption("予想PER（なければ実績PER）から益回りを算出。PBRと合わせて同業・業績・ROEで判断する補助情報であり、絶対値のみで割安と判定しません。信用残は公表基準日の実測値だけを使用します。")
    st.caption("出来高・陽線出来高比率は需給の代理で、信用残や注文板を推定しません。PER/PBR・信用残は取得できた値を表示し、欠測で割安や需給良好とは判定しません。")
    st.caption("突破は直近高値・現在値・抵抗線＋0.1ATR、押し目は支持線＋0.1ATR、損切りは支持水準−0.25ATR。日足は終値確定、デイトレは5分足確定と出来高を確認。利確はリスク幅の1倍・2倍の仮説、勝率未検証。")
    st.caption("価格は分析上の目安（取引所の呼値未適用）。手数料・滑り・窓開け等により損失予算を超える場合があります。デイトレは当日中に判断終了。")

def stock_row(code, name, key, detail=""):
    """One native button per stock. Only selected row loads data."""
    if not re.fullmatch(r"[0-9][0-9A-Z]{3}\.T",code):
        return
    st.html('<style>div[class*="st-key-stockrow_"] > div [data-testid="stButton"] button p{color:#91ceff!important;white-space:normal;text-align:left}div[class*="st-key-stockrow_"] [data-testid="stButton"] button{justify-content:flex-start}</style>')
    state="stock_open_"+key
    with st.container(key="stockrow_"+key):
        opened=st.session_state.get(state,False)
        if st.button(f"{'▾' if opened else '›'} {name}　{code.removesuffix('.T')}",key="stock_btn_"+key,use_container_width=True):
            st.session_state[state]=not opened
            opened=not opened
        if detail: st.caption(detail)
        if opened:
            render_panel(code,name,key)
