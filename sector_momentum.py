import math
import pandas as pd
import yfinance as yf

JP = dict(zip("食品 エネルギー資源 建設資材 素材化学 医薬品 自動車輸送機 機械 電機精密 情報通信サービス 電力ガス 運輸物流 商社卸売 小売 銀行 金融除銀行 不動産 鉄鋼非鉄".split(), [f"{n}.T" for n in [1617,1618,1619,1620,1621,1622,1624,1625,1626,1627,1628,1629,1630,1631,1632,1633,1623]]))
US = dict(zip("情報技術 金融 ヘルスケア 一般消費財 通信サービス 資本財 生活必需品 エネルギー 公益 不動産 素材".split(),"XLK XLF XLV XLY XLC XLI XLP XLE XLU XLRE XLB".split()))

def relative_history(close, benchmark, universe):
    base = close[benchmark]
    prices = close.reindex(index=base.index, columns=list(universe.values()))
    prices.columns = list(universe)
    prices = prices.where(prices > 0)
    return {
        n: prices.div(prices.shift(n)).sub(base / base.shift(n), axis=0).mul(100).tail(60)
        for n in (5, 20, 60)
    }


def ranking(market, with_history=False):
    universe, benchmark = (JP,"1306.T") if market=="日本" else (US,"SPY")
    # v2: align steel (1623) and machinery (1624) with TOPIX-17.
    calendar="^N225" if market=="日本" else "^GSPC"
    raw=yf.download(list(universe.values())+[benchmark,calendar],period="1y",auto_adjust=True,progress=False,threads=False)
    close=raw["Close"]
    today=pd.Timestamp.now(tz="Asia/Tokyo" if market=="日本" else "America/New_York")
    close=close.loc[pd.to_datetime(close.index).date < today.date()]
    # Keep exchange sessions even if all ETFs are missing on an intermediate day.
    if calendar not in close or close[calendar].count()<60:
        raise ValueError("取引日の照合に必要な指数データが不足")
    close=close.loc[close[[calendar,benchmark]].notna().any(axis=1)].sort_index()
    b=close[benchmark]
    if len(b)<26 or b.iloc[[-1,-6,-21]].isna().any(): raise ValueError("ベンチマーク不足")
    date=b.index[-1]
    rows=[]
    for name,ticker in universe.items():
        if ticker not in close: continue
        p=close[ticker].reindex(b.index).tail(26)
        if p.iloc[[-1,-6,-11,-21]].isna().any() or (p<=0).any(): continue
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
        # 2026-12-29: split former semiconductor equipment theme; add cable, steel and resources.
        "半導体前工程": {"8035.T":"東京エレクトロン","7735.T":"SCREEN"},
        "半導体後工程": {"6146.T":"ディスコ","6315.T":"TOWA"},
        "半導体検査": {"6857.T":"アドバンテスト","6920.T":"レーザーテック"},
        "半導体基板": {"4062.T":"イビデン","4004.T":"レゾナック（基板材料）"},
        "光通信・電線": {"5803.T":"フジクラ","5801.T":"古河電工","5802.T":"住友電工"},
        "電力ケーブル": {"5805.T":"SWCC","5802.T":"住友電工","5801.T":"古河電工"},
        "鉄鋼": {"5401.T":"日本製鉄","5411.T":"JFEホールディングス","5406.T":"神戸製鋼所"},
        "非鉄・資源": {"5016.T":"JX金属","5713.T":"住友金属鉱山","5706.T":"三井金属"},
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
    gaps=h.tail(20).index[h.tail(20).isna().all(axis=1)]
    if len(gaps):
        st.caption("RS欠測　"+"、".join(gaps.strftime("%m/%d"))+"　／　営業日は維持し、始点と終点が揃う期間のみ計算")
    def open_per(name,early):
        st.session_state["market_pick"]="3D比較"
        st.session_state["per_target"]=name
        st.session_state["per_return_tab"]=0 if early is None else (1 if early else 2)
    universe=JP if market=="日本" else US
    tabs=[f"全{len(universe)}業種",f"初動・転換 {len(new)}","強さ順"]
    if market=="日本":
        st.caption("業種名をタップすると、個別株のPER比較が開きます。")
        st.html("""<style>
        div[class*="st-key-jprank_"]{gap:0!important;border-radius:14px;overflow:hidden;background:#0e1c28}
        div[class*="st-key-jprow_"]{display:grid!important;grid-template-columns:39% 61%;gap:0!important;align-items:center;border-bottom:1px solid #28394a;min-height:46px}
        div[class*="st-key-jprow_"] [data-testid=stButton]{width:100%!important}
        div[class*="st-key-jprow_"] button{width:100%!important;background:transparent!important;border:0!important;box-shadow:none!important;padding:5px 0 5px 8px!important;justify-content:flex-start!important;min-height:46px!important;text-align:left!important}
        div[class*="st-key-jprow_"] button p{white-space:normal;color:#91ceff!important;font-size:clamp(12px,3.25vw,15px)!important;text-align:left;line-height:1.35}
        div[class*="st-key-jprow_"]:hover{background:#19344b}
        .jpcols{display:grid;grid-template-columns:33% 32% 35%;text-align:center;align-items:center;font-size:clamp(11px,3.1vw,15px);font-variant-numeric:tabular-nums;color:#ebf2fa}
        .jphead{display:grid;grid-template-columns:39% 61%;background:#172638;padding:11px 0;color:#adc2d7;font-size:12px}
        .jphead .jpcols{color:inherit;font-size:12px}
        </style>""")
    restore=st.session_state.pop("per_restore",0) if market=="日本" else 0
    overview,first,second=st.tabs(tabs,**({"default":tabs[restore]} if restore in (1,2) else {}))
    with overview:
        stages=[
            ("低迷","#aebed4","市場に対して弱い状態"),
            ("初動","#ffda8a","短期が先行して改善"),
            ("上昇転換","#68eed0","20日RSがプラスに転換"),
            ("上昇継続","#8bc9ff","短期・中期とも市場を上回る"),
            ("減速・失速","#ff9989","優位が縮小・消失")]
        groups={label:[] for label,_,_ in stages}
        missing=[]
        indexed={r["name"]:r for r in records}
        for name in universe:
            item=indexed.get(name)
            if not item or not item["checks"]:
                missing.append(name)
                continue
            phase=item["phase"]
            groups["減速・失速" if phase in ("減速","失速") else phase].append(item)
        counts="".join(f'<div style="border-top:3px solid {color};padding:7px 0;background:#132233;color:{color}">{label}<div style="font-size:21px;font-weight:700">{len(groups[label])}</div></div>' for label,color,_ in stages)
        st.html(f'<div style="display:grid;grid-template-columns:repeat(5,1fr);gap:3px;text-align:center;font-size:clamp(10px,2.9vw,13px);border-radius:9px;overflow:hidden">{counts}</div>')
        st.caption("RSは市場との騰落率の差（pt）。各局面内は20日RSの高い順。前週差は20日RSの5営業日前との差。")
        st.html("""<style>
        div[class*="st-key-jpphase_"]{gap:0!important;border-radius:13px;background:#101e2b;overflow:hidden}
        .phaseTitle{display:flex;align-items:center;gap:9px;padding:10px 12px;background:#17283a;font-size:15px}
        .phaseTitle small{color:#bacbdd;font-size:12px}
        .phaseRow{display:grid;grid-template-columns:repeat(3,1fr);text-align:right;padding-right:9px;align-items:center;font-size:clamp(11px,3.2vw,14px);font-variant-numeric:tabular-nums}
        .phaseKeys{display:grid;grid-template-columns:39% 61%;padding:7px 0;color:#abc1d5;font-size:12px;border-bottom:1px solid #28394a}
        div[class*="st-key-jprow_phase"] button p{padding:0!important;text-align:left!important}
        </style>""")
        for i,(label,color,hint) in enumerate(stages+[("判定保留","#bec9d7","日足不足")]):
            members=sorted(groups[label],key=lambda x:-x["medium"]) if label in groups else [{"name":n} for n in missing]
            if not members and label=="判定保留": continue
            with st.container(key=f"jpphase_{market}_{i}"):
                st.html(f'<div class="phaseTitle" style="border-left:3px solid {color}"><b style="color:{color}">{label}　{len(members)}業種</b><small>{hint if members else "該当なし"}</small></div>')
                if members:
                    st.html('<div class="phaseKeys"><span style="padding-left:12px">業種</span><div class="phaseRow"><span>5日RS</span><span>20日RS</span><span>前週差</span></div></div>')
                for j,item in enumerate(members):
                    name=item["name"]
                    cells=""
                    for metric in ("short","medium","weekly"):
                        n=item.get(metric)
                        ink="#76e4c8" if n and n>0 else "#ffa794" if n and n<0 else "#bacbdd"
                        num=f"{n:+.2f}" if n is not None else "—"
                        cells+=f'<span style="color:{ink};font-weight:{700 if metric=="medium" else 500}">{num}</span>'
                    if market=="日本":
                        with st.container(key=f"jprow_phase_{i}_{j}"):
                            st.button(name+" ›",key="phase_open_"+name,on_click=open_per,args=(name,None),use_container_width=True)
                            st.html(f'<div class="phaseRow">{cells}</div>')
                    else:
                        st.html(f'<div class="phaseKeys"><b style="padding-left:12px">{name}</b><div class="phaseRow">{cells}</div></div>')
    def listing(items, early):
        if not items:
            st.info("初動・上昇転換の条件に合う業種はありません。")
            return
        if market=="日本":
            metric="前週差" if early else "暫定点"
            with st.container(key=f"jprank_{early}"):
                st.html(f'<div class="jphead"><span style="padding-left:9px">順位・業種</span><div class="jpcols"><span>局面</span><span>{metric}</span><span>優先度</span></div></div>')
                for i,r in enumerate(items,1):
                    name=r["name"]
                    value=f'{r["weekly"]:+.2f}pt' if early else f'{r["score"]:.1f}点'
                    hue={"上昇転換":"#68eed0","上昇継続":"#8bc9ff","初動":"#ffda8a","失速":"#ff9587"}.get(r["phase"],"#b9c5d6")
                    tag="買い検討 5/5" if r["checks"] and all(ok for _,ok in r["checks"]) else r["priority"].split("・")[0]
                    with st.container(key=f"jprow_{early}_{i}"):
                        st.button(f"{i:02}　{name}›",key=f"per_{early}_{name}",on_click=open_per,args=(name,early),use_container_width=True)
                        st.html(f"""<div class="jpcols"><span style="color:{hue}">{r['phase']}</span><b>{value}</b><b style="color:{'#69efd1' if tag.startswith('買い') else '#c3cfdd'}">{tag}</b></div>""")
            return
        rows = []
        for i,r in enumerate(items,1):
            value = f'{r["weekly"]:+.2f}pt' if early else f'{r["score"]:.1f}点'
            hue={"上昇転換":"#68eed0","上昇継続":"#8bc9ff","初動":"#ffda8a","失速":"#ff9587"}.get(r["phase"],"#b9c5d6")
            tag="買い検討 5/5" if r["checks"] and all(ok for _,ok in r["checks"]) else r["priority"].split("・")[0]
            rows.append(f"""<tr><td><span style="color:#8ca4bb;font-size:12px">{i:02}</span>　{r['name']}</td>
              <td style="color:{hue}">{r['phase']}</td><td>{value}</td><td style="color:{'#69efd1' if tag.startswith('買い') else '#c3cfdd'};font-weight:650">{tag}</td></tr>""")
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
        headline="買いを前向きに検討" if count==5 else {"中・押し目待ち":"押し目を待つ","監視":"監視を継続"}.get(r["priority"],"新規買いは見送り")
        color="#64f4ce" if count==5 else "#ffda8a" if r["priority"]!="見送り" else "#c1cddd"
        st.html(f"""<div class="mn-card" style="border-top:3px solid {color}">
        <div class="mn-row"><small>{chosen}　／　{phase}</small><b style="color:{color}">上昇転換　{count} / 5</b></div>
        <div style="font-size:clamp(22px,5.8vw,30px);font-weight:750;color:{color};margin:5px 0">{headline}</div>
        <div style="display:flex;gap:5px">{''.join(f'<span style="flex:1;background:{color if i<count else "#34445b"};height:5px;border-radius:3px"></span>' for i in range(5))}</div>
        <div class="mn-note" style="color:#ffda8a;font-weight:650">{caution}</div>
        <div class="mn-note">{lead}{guidance[phase]}</div>
        <div class="mn-grid">{stats}</div><small style="margin-top:8px">業種の転換条件です。個別株の条件は下で確認。</small></div>""")
        if r["weekly"] > 0 and r["short"] <= 0:
            st.warning("前週差は改善しても、直近5日は市場を上回っていません。比較期間の入れ替わりでも前週差は改善します。")
        if r["gain"] <= 0:
            st.write("業種ETF自体は直近5日で上昇していません。価格の反発を待ちます。")
        try:
            show_leaders(history,market,chosen,r,count)
        except Exception as error:
            st.warning(f"個別株の集計保留　{type(error).__name__}　{str(error)[:120]}")
        with st.expander(f"上昇転換の条件　{count} / 5　・　見送りの目安"):
            st.write(f"20日RS　前週 {r['prev']:+.2f} → 現在 {r['medium']:+.2f} pt（前日差 {r['daily']:+.2f} pt）")
            st.write(f"5日騰落率　{r['gain']:+.2f}%")
            for label,ok in r["checks"]:
                st.write(("✓　" if ok else "未達　")+label)
            st.write("未取得 ｜ 業種内の上昇銘柄比率60%以上・売買代金が20日平均の1.2倍以上。どちらも判定対象外です。")
            st.markdown("**個別株で確認すること**")
            st.write("候補では日足が雲の上にあり、転換線が基準線を上回るか確認。出来高を伴う直近高値の終値突破、または基準線付近からの反発を待ちます。")
            st.write("5日・20日RSがともに0以下、または個別株が直近の押し安値を割れば買いの想定を撤回。事前に損切り位置と次の上値までの値幅を確認します。発注は行いません。")
    st.caption("暫定判定・勝率未検証　／　売買代金と上昇銘柄比率は未反映")
    return {r["name"]:r["phase"] for r in records}

def holdings_url(fund):
    if fund.endswith(".T"):
        return f"https://www.nomura-am.co.jp/fund/monthly_holdings/{fund[:-2]}_brd_data.xlsx"
    return f"https://www.ssga.com/us/en/individual/library-content/products/fund-data/etfs/us/holdings-daily-us-en-{fund.lower()}.xlsx"


def parse_holdings(data, fund):
    from io import BytesIO
    import zipfile, re, unicodedata
    from xml.etree import ElementTree as ET
    jp = fund.endswith(".T")
    with zipfile.ZipFile(BytesIO(data)) as book:
        strings = []
        if "xl/sharedStrings.xml" in book.namelist():
            strings = ["".join(t.text or "" for t in item.iterfind(".//{*}t"))
                       for item in ET.fromstring(book.read("xl/sharedStrings.xml"))]
        rows = []
        sheet = "sheet2" if jp else "sheet1"
        for row in ET.fromstring(book.read(f"xl/worksheets/{sheet}.xml")).iterfind(".//{*}row"):
            cells = {}
            for cell in row.findall("{*}c"):
                value = cell.findtext("{*}v") or ""
                if cell.get("t") == "s" and value:
                    value = strings[int(value)]
                if cell.get("t") == "inlineStr":
                    value = "".join(t.text or "" for t in cell.iterfind(".//{*}t"))
                cells[cell.get("r").rstrip("0123456789")] = value.strip()
            if cells:
                rows.append(cells)
    if jp:
        if rows[0]["A"] != fund[:-2] or "純資産比率" not in rows[2]["H"]:
            raise ValueError("銘柄コードか組入比率の列が不一致")
        date = pd.to_datetime(rows[1]["B"].split("現在")[0], format="%Y年%m月%d日")
    else:
        if rows[1]["B"] != fund or rows[3]["E"] != "Weight":
            raise ValueError("ファンドまたは列が不一致")
        date = pd.to_datetime(rows[2]["B"].split()[-1], format="%d-%b-%Y")
    stocks = []
    for row in rows[3 if jp else 4:]:
        code = row.get("B","").replace(".","-")
        if not re.fullmatch(r"[0-9][0-9A-Z]{3}" if jp else r"[A-Z]{1,5}(-[A-Z])?",code):
            continue
        try:
            weight = float(row["H" if jp else "E"])*(100 if jp else 1)
            name = unicodedata.normalize("NFKC",row["D" if jp else "A"])
        except (KeyError,ValueError):
            continue
        if 0 < weight <= 100 and name and (jp or row.get("H")=="USD"):
            stocks.append((code+".T" if jp else code,name,weight))
    stocks.sort(key=lambda x:x[2],reverse=True)
    if not stocks or sum(s[2] for s in stocks)>102:
        raise ValueError("組入比率を確認できません")
    return date, stocks[:12]


def get_holdings(fund):
    from urllib.request import urlopen
    with urlopen(holdings_url(fund), timeout=10) as response:
        return parse_holdings(response.read(8000000),fund)


def compare_stocks(members, days):
    import pandas as pd
    import yfinance as yf
    days = pd.DatetimeIndex(days)
    data = yf.download([s[0] for s in members],period="6mo",auto_adjust=True,
                       progress=False,threads=4,timeout=10,multi_level_index=True)
    data.index=pd.to_datetime(data.index).tz_localize(None).normalize()
    result=[]
    for code,name,weight in members:
        if code not in data["Close"]:
            continue
        x=data.xs(code,level=1,axis=1).dropna(subset=["Close"]).sort_index().loc[:days[-1]]
        c=x.Close.reindex(days)
        if c.tail(6).isna().any() or c.tail(6).min()<=0:
            continue
        price=c.iloc[-1]
        change=100*(price/c.iloc[-6]-1)
        rec=dict(code=code,name=name,weight=weight,price=price,change=change,
                 impact=weight*change/100,setup=False,trigger=False,reason="日足不足")
        result.append(rec)
        # Use the same prior 20 complete sessions for the displayed level and the signal.
        prior_high = x.High.reindex(days[-21:-1])
        if len(prior_high)==20 and prior_high.notna().all() and prior_high.map(math.isfinite).all() and (prior_high>0).all():
            rec["high20"] = float(prior_high.max())
        if "high20" not in rec or len(x)<78 or x.tail(78)[["Close","High","Low"]].isna().any().any() or c.tail(21).isna().any():
            continue
        def mid(n,offset=0):
            v=x.iloc[len(x)-n-offset:len(x)-offset]
            return (v.High.max()+v.Low.min())/2
        cloud=max((mid(9,26)+mid(26,26))/2,mid(52,26))
        high=rec["high20"]
        volume=x.Volume.iloc[-21:-1].mean()
        vr=x.Volume.iloc[-1]/volume if volume>0 else float("nan")
        setup=price>cloud and mid(9)>mid(26) and price>c.iloc[-21] and change>0
        trigger=setup and price>high and vr>=1.2
        reason=("高値突破・出来高増" if trigger else "出来高の確認待ち" if setup and price>high
                else "高値突破待ち" if setup else "雲の上抜け待ち" if price<=cloud
                else "転換線の上抜け待ち" if mid(9)<=mid(26) else "反発待ち")
        rec.update(setup=setup,trigger=trigger,reason=reason,high=high,base=mid(26),vr=vr)
    return result

def show_leaders(history, market, chosen, r, count):
    import streamlit as st
    from html import escape
    jp = market=="日本"
    from stock_trade_ui import stock_row
    fund=(JP if jp else US)[chosen]
    days=history[20].index.tz_localize(None).normalize()
    date,members=st.cache_data(ttl=21600,show_spinner="公式の組入比率を確認中")(get_holdings)(fund)
    lag=(days[-1]-date).days
    if lag<0 or lag>75:
        st.warning(f"組入基準日 {date:%Y/%m/%d} と株価の時点が合わないため寄与推計は保留。")
        return
    results=st.cache_data(ttl=3600,show_spinner="主要銘柄の株価・出来高を照合中")(compare_stocks)(members,tuple(days.strftime("%Y-%m-%d")))
    if jp and chosen in ("不動産","運輸物流","医薬品","小売") and len(results)<len(members):
        from market_compare import SNAP, refresh
        available=None
        if days[-1]==pd.Timestamp("2026-12-28") and days[-6]==pd.Timestamp("2026-12-21"):
            available=SNAP[chosen]
        elif days[-1]>pd.Timestamp("2026-12-28"):
            try:
                latest=refresh([chosen],pd.Timestamp.now(tz="Asia/Tokyo").date())
                if latest and latest[0]==str(days[-1].date()):available=latest[1]
            except Exception:
                pass
        found={x["code"] for x in results}
        weights={code:w for code,_,w in members}
        for name,symbol,price,pe,change,*_ in available or []:
            code=symbol+".T"
            if code in found or code not in weights:continue
            weight=weights[code]
            results.append(dict(code=code,name=name,weight=weight,price=price,change=change,
                impact=weight*change/100,setup=False,trigger=False,reason="寄与のみ・個別判定保留"))
    if not results:
        st.warning("同じ期間の個別株データがありません。")
        if jp:
            for code,name,_ in members:
                stock_row(code,name,"leader_empty_"+fund+"_"+code,"寄与度未取得 ｜ 直近20営業日高値：未取得")
        return
    for x in results:
        x["label"]=escape(x["name"])+"　"+x["code"].removesuffix(".T")
    leaders=sorted(results,key=lambda x:-x["impact"])
    gainers=sorted(results,key=lambda x:-x["change"])
    watch=sorted([x for x in results if x["setup"] and x["change"]>r["gain"]],
                 key=lambda x:(not x["trigger"],-x["impact"]))
    def money(p):
        return (f"{p:,.2f}".rstrip("0").rstrip(".")+"円") if jp else f"${p:,.2f}"
    def high_text(x):
        h=x.get("high20")
        if h is None:
            return "直近20営業日高値：未取得"
        return f"直近20営業日高値：{money(h)}" + (f"（終値で {money(h)} 超えを確認）" if x["reason"]=="高値突破待ち" else "")
    total=sum(x["weight"] for x in results)
    st.markdown("### 上昇を牽引した銘柄")
    st.caption(f"{days[-6]:%m/%d} → {days[-1]:%m/%d}　組入上位 {len(members)} 銘柄中 {len(results)} 銘柄を集計　純資産の {total:.1f}%")
    if len(days)>=21:
        st.caption(f"高値の集計期間：{days[-21]:%Y/%m/%d}〜{days[-2]:%Y/%m/%d}（判定日を除く20営業日・分割／配当調整後）")
    positive=[x for x in leaders if x["impact"]>0]
    if positive:
        lead=positive[0]
        rows=""
        for i,x in enumerate(positive[:3],1):
            width=x["impact"]/lead["impact"]*100
            rows+=f"""<div style="padding:9px 0"><div class="mn-row"><b>{i}　{x['label']}</b><b style="color:#69efd1">+{x['impact']:.2f} pt</b></div>
            <div style="background:#2c3c51;margin:6px 0;height:5px;border-radius:5px"><div style="background:#52d5b6;height:100%;width:{width:.2f}%;border-radius:5px"></div></div>
            <small>組入 {x['weight']:.2f}%　×　5日騰落 {x['change']:+.2f}%　／　{x['reason']}</small><div style="color:#ffda8a;font-weight:650">{high_text(x)}</div></div>"""
        st.html(f'<div class="mn-card"><small>5日間の推定寄与度　上位{min(3,len(positive))}銘柄</small>{rows}</div>')
        if jp:
            st.caption("上位銘柄の売買分析（タップで展開）")
            for x in positive[:3]:
                stock_row(x["code"],x["name"],"leader_top_"+fund+"_"+x["code"],
                          f"推定寄与 +{x['impact']:.2f} pt ｜ 組入 {x['weight']:.2f}% × 5日 {x['change']:+.2f}% ｜ {x['reason']} ｜ {high_text(x)}")
        if gainers[0]["code"]!=lead["code"]:
            st.write(f"上昇率首位は {gainers[0]['label']}（{gainers[0]['change']:+.2f}%）。推定寄与は {gainers[0]['impact']:+.2f} pt。")
    else:
        st.write("集計した銘柄にプラス寄与はありません。")
    st.caption(f"組入比率は{date:%Y/%m/%d}時点で固定。ETFの実際の寄与度とは差があります。")
    st.markdown("### 買い候補の確認")
    if sum("high" in x for x in results)*2<len(members):
        st.caption("一目均衡表・出来高の履歴が不足しているため個別の買い判定は保留。上の「3D比較」で株価・PER・騰落率を確認できます。" if jp and chosen in ("不動産","運輸物流","医薬品","小売") else "個別の日足履歴不足のため買い判定を保留。")
    elif len(results)*2<len(members):
        st.warning("取得が半数未満のため候補判定を保留。")
    elif r["priority"]=="見送り":
        st.write("業種の勢いが弱く、新規買い候補の選定は見送り。")
    elif not watch:
        st.write("個別条件を満たす銘柄はありません。業種より強く、雲の上で上昇している銘柄を待ちます。")
    else:
        if count<5:
            st.caption("業種の転換条件は未達。以下は監視用です。")
        for x in watch[:3]:
            vr=f"{x['vr']:.2f}倍" if pd.notna(x["vr"]) else "不明"
            badge="押し目待ち" if x["change"]>=5 else x["reason"]
            note=(f"急伸後。基準線 {money(x['base'])} 付近で下げ止まり、反発するか確認。" if x["change"]>=5 else
                  "高値を突破。翌日も突破水準を維持するか確認。" if x["trigger"] else
                  f"終値で {money(x['high'])} を上回り、出来高が20日平均の1.2倍以上になるか確認。")
            if jp:
                stock_row(x["code"],x["name"],"leader_watch_"+fund+"_"+x["code"],
                          f"{badge} ｜ 終値 {money(x['price'])} ｜ 5日 {x['change']:+.2f}% ｜ 業種比 {x['change']-r['gain']:+.2f} pt ｜ 直近20営業日高値 {money(x['high'])} ｜ 出来高 {vr} ｜ {note}")
                continue
            st.html(f"""<div class="mn-card"><div class="mn-row"><b>{x['label']}</b><em>{badge}</em></div>
            <div class="mn-note">終値 {money(x['price'])}　·　5日 {x['change']:+.2f}%　·　業種比 {x['change']-r['gain']:+.2f} pt</div>
            <small>直近20営業日高値 {money(x['high'])}　／　出来高 {vr}</small>
            <div class="mn-note" style="color:#ffda8a">{note}</div></div>""")
    with st.expander("調べた銘柄の一覧・選定ルール"):
        st.write("終値が雲の上、転換線が基準線より上、5日・20日騰落率がプラス、5日騰落率が業種ETFを上回る銘柄。出来高を伴う高値突破を優先し、次に推定寄与順で最大3銘柄を表示。")
        st.write("高値と出来高平均は判定日を除く20営業日。5日で5%以上上昇した銘柄は押し目を優先。基準線は参考値。分割・配当調整後の日足を使用。")
        st.dataframe(pd.DataFrame([{"銘柄":x["name"]+"　"+x["code"].removesuffix(".T"),"5日%":round(x["change"],2),"寄与pt":round(x["impact"],2),"比率%":round(x["weight"],2),"個別条件":x["reason"],"直近20営業日高値":money(x["high20"]) if "high20" in x else "未取得"} for x in leaders]),hide_index=True,use_container_width=True)
        if jp:
            st.caption("調査対象全銘柄（集計欠損も含む）｜銘柄名をタップ")
            by_code={x["code"]:x for x in leaders}
            for code,name,weight in members:
                row=by_code.get(code)
                detail=f"5日 {row['change']:+.2f}% ｜ 寄与 {row['impact']:+.2f} pt ｜ 比率 {weight:.2f}% ｜ {row['reason']} ｜ {high_text(row)}" if row else f"組入 {weight:.2f}% ｜ 寄与データ未取得 ｜ 直近20営業日高値：未取得"
                stock_row(code,name,"leader_all_"+fund+"_"+code,detail)
        missing=[code for code,_,_ in members if code not in {x["code"] for x in results}]
        if missing: st.caption("未取得　"+"、".join(missing))
        st.markdown(f"[{fund} 組入明細（Excel）]({holdings_url(fund)})　／　株価 Yahoo Finance")

