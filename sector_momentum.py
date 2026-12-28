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
    with st.expander("全業種のRS比較・並べ替え"):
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
    name = st.session_state.get("momentum_detail_"+market)
    if name not in names:
        name = st.selectbox("推移を見る業種", names, index=names.index(table.index[0]),
                            key="rs_sector_" + market)
    st.markdown(f"**{name} ｜ 相対強度の推移**")
    st.caption(f"対 {base}　·　直近60営業日　·　0より上で市場を上回る")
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


def assess_momentum(short, medium, long, yesterday, week_ago, gain):
    if any(pd.isna(x) for x in (short, medium, long, yesterday, week_ago, gain)):
        return "データ不足", "判定保留", [], False
    daily, weekly = medium - yesterday, medium - week_ago
    checks = [
        ("5日RSが＋2pt以上", short >= 2),
        ("20日RSが5営業日前の0以下からプラスへ", week_ago <= 0 < medium),
        ("20日RSの前週差が＋2pt以上", weekly >= 2),
        ("20日RSが前日より改善", daily > 0),
        ("業種ETFの5日騰落率がプラス", gain > 0),
    ]
    if short > 0 and medium > 0:
        if week_ago <= 0:
            phase = "上昇転換"
        elif weekly >= 0:
            phase = "上昇継続"
        else:
            phase = "減速"
    elif medium > 0:
        phase = "減速"
    elif short > 0 and weekly > 0:
        phase = "初動"
    elif week_ago > 0 or yesterday > 0 or (long > 0 and short <= 0):
        phase = "失速"
    else:
        phase = "低迷"
    emerging = phase in ("初動", "上昇転換") and daily > 0 and gain > 0
    priority = "高・個別株を確認" if all(ok for _, ok in checks) else (
        "中・押し目待ち" if phase == "上昇継続" and gain > 0 and daily >= 0
        else "監視" if phase in ("初動", "上昇転換", "上昇継続") else "見送り")
    return phase, priority, checks, emerging


def show_momentum(z, history, market):
    import streamlit as st
    records = []
    h = history[20]
    for v in z.itertuples():
        name = v.sector
        short, medium, long = [history[n][name].iloc[-1] for n in (5, 20, 60)]
        daily_base, weekly_base = h[name].iloc[-2], h[name].iloc[-6]
        gain = float(v.return_5d.rstrip("%"))
        phase, priority, checks, emerging = assess_momentum(
            short, medium, long, daily_base, weekly_base, gain)
        records.append(dict(name=name, phase=phase, priority=priority, checks=checks,
                            emerging=emerging, short=short, medium=medium, long=long,
                            prev=weekly_base, daily=medium-daily_base, weekly=medium-weekly_base,
                            gain=gain, score=v.score))
    if not records:
        return {}
    new = sorted([r for r in records if r["emerging"]],
                 key=lambda r: (all(ok for _,ok in r["checks"]), r["weekly"], r["short"]),
                 reverse=True)
    benchmark = "TOPIX" if market=="日本" else "S&P 500"
    st.caption(f"{h.index[-1]:%Y.%m.%d} 終値　／　{market} {len(records)}業種ETF　／　対 {benchmark}連動ETF")
    first, second = st.tabs([f"勢いが出始めた業種  {len(new)}", "今強い業種"])
    def listing(items, early):
        if not items:
            st.info("初動・上昇転換の条件に合う業種はありません。")
            return
        rows = []
        for i,r in enumerate(items,1):
            value = f'{r["weekly"]:+.2f}pt' if early else f'{r["score"]:.1f}点'
            hue={"上昇転換":"#68eed0","上昇継続":"#8bc9ff","初動":"#ffda8a","失速":"#ff9587"}.get(r["phase"],"#b9c5d6")
            rows.append(f"""<tr><td><span style="color:#8ca4bb;font-size:12px">{i:02}</span>　{r['name']}</td>
              <td style="color:{hue}">{r['phase']}</td><td>{value}</td><td>{r['priority'].split('・')[0]}</td></tr>""")
        metric = "前週差" if early else "暫定点"
        st.html(f"""<style>.momentum-list{{color:#edf4fc;background:#101b29;width:100%;border-collapse:separate;border-spacing:0;font-size:clamp(12px,3.4vw,15px);border-radius:14px;overflow:hidden;font-variant-numeric:tabular-nums}}
        .momentum-list td,.momentum-list th{{padding:11px 5px;text-align:center;border:none;border-bottom:1px solid #233344}}
        .momentum-list th{{color:#afc2d7;font-size:12px;background:#172638;font-weight:500}}.momentum-list td:first-child,.momentum-list th:first-child{{text-align:left;padding-left:10px;width:39%}}
        .momentum-list td:nth-child(3){{font-weight:650;white-space:nowrap}}</style>
        <table class="momentum-list"><thead><tr><th>順位・業種</th><th>局面</th><th>{metric}</th><th>優先度</th></tr></thead>
        <tbody>{''.join(rows)}</tbody></table>""")
    with first:
        listing(new, True)
        st.caption("前週差は20日RSの変化。優先度は個別株を調べる順番です。")
    with second:
        listing(records, False)
        st.caption("騰落率・20日RS・加速で集計。売買代金と上昇銘柄比率は未取得。")
    by_name = {r["name"]:r for r in records}
    names = list(dict.fromkeys([r["name"] for r in new]+list(by_name)))
    detail_key = "momentum_detail_"+market
    chosen=st.selectbox("業種の詳細",names,key=detail_key)
    r = by_name[chosen]
    phase = r["phase"]
    if not r["checks"]:
        st.info("履歴不足のため判定保留")
    else:
        guidance = {
            "上昇転換": "20日RSがプラスに転換。5日RSがプラスを保つ間に、個別株の高値突破か押し目からの反発を確認。",
            "初動": "短期は市場を上回る一方、20日RSはまだ0以下。5日RSを維持し、20日RSが0を超えるまで監視。",
            "上昇継続": "5日・20日とも市場を上回っています。個別株の押し目で安値が切り上がるか確認。",
            "減速": "20日RSはプラスでも、短期の優位か週単位の改善が弱まっています。5日RSと20日RS前週差がともにプラスになるまで待機。",
            "失速": "20日RSは0以下。新規買いを見送り、保有中は直近の押し安値と撤退条件を再確認。",
            "低迷": "20日RSは0以下。5日RSと20日RS前週差がともにプラスになるまで見送り。",
        }
        lead = "60日でも市場を上回る上昇再開候補。" if phase=="上昇転換" and r["long"]>0 else ""
        stats="".join(f"""<div><small>{n}日RS · pt</small><b style="color:{'#68e2bf' if v>=0 else '#ff997c'}">{v:+.2f}</b></div>""" for n,v in [(5,r["short"]),(20,r["medium"]),(60,r["long"])])
        count=sum(bool(ok) for _,ok in r["checks"])
        caution=f"5日で{r['gain']:+.2f}%の急伸。追い買いを避け、押し目を優先。" if r["gain"]>=5 else ""
        st.html(f"""<div class="mn-card"><div class="mn-row"><strong>{phase}</strong><em>{r['priority']}</em></div>
        <div class="mn-note">{lead}{guidance[phase]}</div>
        <div class="mn-note" style="color:#ffda8a">{caution}</div>
        <div class="mn-grid">{stats}</div></div>""")
        if r["weekly"] > 0 and r["short"] <= 0:
            st.warning("前週差は改善しても、直近5日は市場を上回っていません。比較期間の入れ替わりでも前週差は改善します。")
        if r["gain"] <= 0:
            st.write("業種ETF自体は直近5日で上昇していません。価格の反発を待ちます。")
        with st.expander(f"上昇転換の条件　{count} / 5　・　見送りの目安"):
            st.write(f"20日RS　前週 {r['prev']:+.2f} → 現在 {r['medium']:+.2f} pt（前日差 {r['daily']:+.2f} pt）")
            st.write(f"5日騰落率　{r['gain']:+.2f}%")
            for label,ok in r["checks"]:
                st.write(("✓　" if ok else "未達　")+label)
            st.write("未取得 ｜ 業種内の上昇銘柄比率60%以上・売買代金が20日平均の1.2倍以上。どちらも判定対象外です。")
            st.markdown("**個別株で確認すること**")
            st.write("候補では日足が雲の上にあり、転換線が基準線を上回るか確認。出来高を伴う直近高値の終値突破、または基準線付近からの反発を待ちます。")
            st.write("5日・20日RSがともに0以下、または個別株が直近の押し安値を割れば買いの想定を撤回。事前に損切り位置と次の上値までの値幅を確認します。個別株は自動判定していません。")
    st.caption("暫定判定・勝率未検証　／　売買代金と上昇銘柄比率は未反映")
    return {r["name"]:r["phase"] for r in records}
