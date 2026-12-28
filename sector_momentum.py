import pandas as pd
import yfinance as yf

JP = dict(zip("食品 エネルギー資源 建設資材 素材化学 医薬品 自動車輸送機 機械 電機精密 情報通信サービス 電力ガス 運輸物流 商社卸売 小売 銀行 金融除銀行 不動産 鉄鋼非鉄".split(), [f"{n}.T" for n in [1617,1618,1619,1620,1621,1622,1623,1625,1626,1627,1628,1629,1630,1631,1632,1633,1624]]))
US = dict(zip("情報技術 金融 ヘルスケア 一般消費財 通信サービス 資本財 生活必需品 エネルギー 公益 不動産 素材".split(),"XLK XLF XLV XLY XLC XLI XLP XLE XLU XLRE XLB".split()))

def relative_history(close, benchmark, universe):
    base = close[benchmark].dropna()
    prices = close.reindex(index=base.index, columns=list(universe.values()))
    prices.columns = list(universe)
    prices = prices.where(prices > 0)
    return {
        n: prices.div(prices.shift(n)).sub(base / base.shift(n), axis=0).mul(100).tail(60)
        for n in (5, 20, 60)
    }


def ranking(market, with_history=False):
    universe, benchmark = (JP,"1306.T") if market=="日本" else (US,"SPY")
    raw=yf.download(list(universe.values())+[benchmark],period="1y",auto_adjust=True,progress=False,threads=False)
    close=raw["Close"]
    today=pd.Timestamp.now(tz="Asia/Tokyo" if market=="日本" else "America/New_York")
    close=close.loc[pd.to_datetime(close.index).date < today.date()]
    b=close[benchmark].dropna()
    if len(b)<26: raise ValueError("ベンチマーク不足")
    date=b.index[-1]
    rows=[]
    for name,ticker in universe.items():
        if ticker not in close: continue
        p=close[ticker].reindex(b.index).tail(26)
        if p.isna().any() or (p<=0).any(): continue
        r5=p.iloc[-1]/p.iloc[-6]-1
        r20=p.iloc[-1]/p.iloc[-21]-1
        rel=r20-(b.iloc[-1]/b.iloc[-21]-1)
        acc=r5-(p.iloc[-6]/p.iloc[-11]-1)
        rows.append(dict(sector=name,code=ticker,return_5d=r5,return_20d=r20,relative_strength=rel,acceleration=acc))
    z=pd.DataFrame(rows)
    if len(z)<max(3,len(universe)*0.8): raise ValueError(f"取得不足 {len(z)}/{len(universe)}")
    z["score"]=sum(z[k].rank(pct=True)*w for k,w in [("return_5d",20),("return_20d",20),("relative_strength",20),("acceleration",10)])/0.7
    z["coverage"]=70
    z["phase"]="未判定"
    z["source"]="Yahoo Finance / 業種ETF代理・暫定"
    z["market"]=market
    z["scope"]="公式業種"
    z["as_of"]=pd.Timestamp(date.date()).tz_localize("Asia/Tokyo" if market=="日本" else "America/New_York")+pd.Timedelta(hours=15,minutes=30 if market=="日本" else 0)+(pd.Timedelta(hours=1) if market=="米国" else pd.Timedelta(0))
    for k in ["return_5d","return_20d","relative_strength","acceleration"]: z[k]=z[k].map(lambda x:f"{x:+.2%}")
    if with_history:
        return z, relative_history(close, benchmark, universe)
    return z


# Fixed illustrative theme membership; equal-weight, not official indices.
THEMES = {
    "日本": {
        "半導体製造装置": {"8035.T":"東京エレクトロン","7735.T":"SCREEN","6146.T":"ディスコ"},
        "半導体検査": {"6857.T":"アドバンテスト","6920.T":"レーザーテック"},
        "半導体基板": {"4062.T":"イビデン","4004.T":"レゾナック（基板材料）"},
        "光通信・電線": {"5803.T":"フジクラ","5801.T":"古河電工","5802.T":"住友電工"},
        "電力設備": {"6501.T":"日立製作所","6508.T":"明電舎","6504.T":"富士電機"},
        "防衛・造船": {"7011.T":"三菱重工","7012.T":"川崎重工","7013.T":"IHI"},
        "FA・ロボット": {"6954.T":"ファナック","6506.T":"安川電機","6861.T":"キーエンス"},
    },
    "米国": {
        "半導体": {"NVDA":"NVIDIA","AMD":"AMD","AVGO":"Broadcom"},
        "半導体製造装置": {"AMAT":"Applied Materials","LRCX":"Lam Research","KLAC":"KLA"},
        "電力・冷却設備": {"VRT":"Vertiv","ETN":"Eaton","GEV":"GE Vernova"},
        "光通信": {"COHR":"Coherent","LITE":"Lumentum","CIEN":"Ciena"},
    },
}


def show_relative_strength(history, market):
    import streamlit as st
    import plotly.graph_objects as go

    base = "TOPIX連動ETF（1306）" if market == "日本" else "S&P 500連動ETF（SPY）"
    st.subheader("相対強度｜市場との差")
    st.write(f"{history[20].index[-1]:%Y/%m/%d} 終値まで ｜ 対 {base}")
    st.caption("業種ETFの騰落率 − 同期間の市場ETFの騰落率（pt）。プラスは市場を上回り、マイナスは下回ります。現地当日を除く調整後終値を使用。")
    period = st.radio("変化を調べる期間", [5, 20, 60], index=1,
                      format_func=lambda n: f"{n}日RS", horizontal=True, key="rs_window")
    selected = history[period]
    table = pd.DataFrame({f"{n}日": h.iloc[-1] for n, h in history.items()})
    for lag, label in [(1, "前日差"), (5, "前週差")]:
        table[label] = selected.diff(lag).iloc[-1]
    order = st.radio("大きい順に表示", [f"{period}日", "前日差", "前週差"],
                     horizontal=True, key=f"rs_sort_{period}")
    table = table.sort_values(order, ascending=False)
    st.caption(f"前日差・前週差は{period}日RSの1・5営業日前からの変化。緑はプラス、橙はマイナス、— はデータ不足。")
    def cell(x):
        if pd.isna(x):
            return '<td style="color:#b1b7c3">—</td>'
        x = round(float(x), 2) + 0.0
        rgb = "63,219,177" if x > 0 else "255,151,94" if x < 0 else "170,180,200"
        return (f'<td style="color:rgb({rgb});background:rgba({rgb},{min(.32, abs(x)*.03):.2f})">'
                f'{x:+.2f}</td>')
    header = "".join(f"<th>{k}</th>" for k in table.columns)
    rows = "".join("<tr><th>" + name + "</th>" + "".join(cell(x) for x in row) + "</tr>"
                   for name, row in table.iterrows())
    st.html(f"""<style>
    #rs-grid {{width:100%;font-variant-numeric:tabular-nums;background:#10141b;color:#f2f5fa}}
    #rs-grid th,#rs-grid td {{font-size:clamp(11px,3vw,15px);padding:6px 2px;text-align:right;
    white-space:nowrap;border:1px solid #28303a}}
    #rs-grid th:first-child {{text-align:left;white-space:normal;width:24%;overflow-wrap:anywhere}}
    #rs-grid thead th {{color:#c2cfde;background:#192430}}
    </style><div style="overflow-x:auto"><table id="rs-grid"><thead><tr><th>業種</th>{header}</tr></thead>
    <tbody>{rows}</tbody></table></div>""")

    names = history[20].columns.tolist()
    name = st.selectbox("推移を見る業種", names, index=names.index(table.index[0]),
                        key="rs_sector_" + market)
    fig = go.Figure()
    for (n, frame), color in zip(history.items(), ["#50d9ce", "#ffce55", "#b79aff"]):
        fig.add_scatter(x=frame.index.strftime("%Y/%m/%d"), y=frame[name], mode="lines",
                        name=f"{n}日RS", line=dict(color=color, width=3 if n == period else 1.6),
                        connectgaps=False, hovertemplate="%{y:+.2f} pt<extra>%{fullData.name}</extra>")
    fig.update_layout(height=310, margin=dict(l=52,r=23,t=42,b=32), hovermode="x unified",
                      paper_bgcolor="#090d13", plot_bgcolor="#090d13", font_color="#e1e7ef",
                      legend=dict(orientation="h",y=1.03,yanchor="bottom"),
                      yaxis=dict(automargin=True,ticksuffix=" pt",gridcolor="#283342",zerolinecolor="#aab6c4"),
                      xaxis=dict(automargin=True,type="category",tickvals=frame.index.strftime("%Y/%m/%d")[::-15][::-1],
                                 ticktext=frame.index.strftime("%m/%d")[::-15][::-1],showgrid=False))
    st.plotly_chart(fig, use_container_width=True, theme=None, config={"displayModeBar":False})
    st.caption("直近最大60営業日。各線はその日までの各期間の市場との差。0より上で市場を上回り、右上がりで相対強度が改善。")
