import streamlit as st
import pandas as pd

st.set_page_config(page_title="市場ノート｜セクターモメンタム", page_icon="📈", layout="wide", initial_sidebar_state="collapsed")
st.html("""<style>
:root{--ink:#eef4fb;--soft:#afc1d4;--line:#273646;--mint:#58e1bf;--night:#090f18}
[data-testid=stAppViewContainer],[data-testid=stHeader],[data-testid=stSidebar],[data-testid=stApp]{background:var(--night)!important;color:var(--ink)!important}
.block-container{padding:4.1rem 1rem 4rem!important;max-width:940px}
[data-testid=stVerticalBlock]{gap:.72rem}
[data-testid=stMarkdownContainer] p,[data-testid=stWidgetLabel] p,summary p,[role=tab] p,h1,h2,h3{color:var(--ink)!important}
[data-testid=stCaptionContainer] p,[data-testid=stCaptionContainer]{color:var(--soft)!important;font-size:.84rem!important}
[data-testid=stAlert] {background:#182535!important;border-radius:10px}
[data-testid=stAlert] p{color:#ffdc91!important}
[data-testid=stMetric],details{background:#101b29;border:1px solid var(--line)!important;border-radius:12px!important}
[data-testid=stMetric]{padding:10px}
[data-testid=stMetricValue]{font-size:1.3rem;color:var(--ink)}
[data-testid=stExpander] summary:hover{background:#1a2a3e}
[data-testid=stSelectbox] [data-baseweb=select]>div,button[kind=secondary],button[kind=primary]{background:#152234!important;border:1px solid #314458!important;color:var(--ink)!important;border-radius:10px}
[data-testid=stSelectbox] svg{fill:var(--soft)}
[role=tab][aria-selected=true] p{color:var(--mint)!important;font-weight:700}
[data-baseweb=tab-highlight]{background:var(--mint)!important}
[data-testid=stRadio] [role=radiogroup]{display:flex;gap:4px;padding:4px;border-radius:13px;background:#101b29}
[data-testid=stRadio] [role=radiogroup] label{flex:1 1 auto;justify-content:center;margin:0!important;min-height:34px;padding:4px 6px;border-radius:9px;gap:0}
[data-testid=stRadio] [role=radiogroup] label>div:first-child{position:absolute;opacity:0;width:1px}
[data-testid=stRadio] [role=radiogroup] label>div:last-child{padding:0!important}
[data-testid=stRadio] [role=radiogroup] label p{font-size:14px;color:var(--soft)!important}
[data-testid=stRadio] label:has(input:checked){background:#24443f}
[data-testid=stRadio] label:has(input:checked) p{color:#84f2d6!important;font-weight:700}
[data-testid=stRadio] label:focus-within{outline:1px solid #57c8b5}
h1,h2,h3{font-size:1.14rem!important;padding:.45rem 0!important}
.mn-top,.mn-row{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}
.mn-top{font-weight:750;font-size:21px;letter-spacing:.03em;color:var(--ink)}
.mn-top small,.mn-card small,.mn-grid small{display:block;color:#b5c6d9;font-size:12px;font-weight:500}
.mn-top i{display:inline-block;width:17px;height:17px;background:linear-gradient(135deg,#52dfc1 47%,transparent 47% 57%,#52dfc1 57%);margin-right:9px;border-radius:4px}
.mn-card{padding:16px;border-radius:16px;border:1px solid #304253;background:linear-gradient(120deg,#142a34,#101a2b 80%);font-variant-numeric:tabular-nums;color:var(--ink);line-height:1.6}
.mn-card strong{font-size:21px;color:#f6fbff}
.mn-card em{font-style:normal;font-size:13px;font-weight:650;color:var(--mint);background:#143936;border-radius:7px;padding:3px 8px}
.mn-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:6px;border-top:1px solid #314453;padding-top:10px;margin-top:12px}
.mn-grid b{font-size:clamp(15px,4.2vw,21px);font-weight:650;letter-spacing:-.02em}
.mn-note{font-size:14px;color:#d6e5ef;margin-top:8px}
@media(max-width:600px){.block-container{padding:3.8rem .7rem 3rem!important}.mn-card{padding:12px}[data-testid=stRadio] [role=radiogroup] label p{font-size:13px}[data-testid=stRadio] [role=radiogroup] label{padding:4px}}
[data-testid=stRadioOption]>div>div:first-child:not([data-testid]){display:none!important}
[data-testid=stRadioOption]>div{justify-content:center;gap:0!important}
[data-testid=stRadio] [role=radiogroup]{width:100%!important}
[data-testid=stSelectbox] [role=group]{background:#152234!important;border:1px solid #314458!important;border-radius:10px!important}
[data-testid=stSelectbox] [role=group] input,[data-testid=stSelectbox] [role=group] button{background:transparent!important;color:#edf6ff!important}
[data-testid=stCaptionContainer],[data-testid=stCaptionContainer] p,[data-testid=stMarkdownContainer] [data-testid=stCaptionContainer]{opacity:1!important;color:#c2d2e0!important}
[data-testid=stTabs] [role=tablist]{border-bottom:1px solid #314458!important}
[data-testid=stTabs] [role=tab][aria-selected=true]{box-shadow:inset 0 -3px #54dabb!important}
[data-testid=stRadioOption] [data-testid=stMarkdownContainer]{display:block!important}
@media(max-width:480px){[data-testid=stRadio] [role=radiogroup] label p{font-size:12px!important}[data-testid=stRadio] [role=radiogroup] label{padding-inline:3px!important}}
</style>""")
st.html(f"""<div class="mn-top"><span><i></i>市場ノート</span><small>{pd.Timestamp.now(tz='Asia/Tokyo'):%Y.%m.%d}　JST</small></div>""")


def render_market():
    pick=st.radio("市場・分類",["日本株","米国株","投資テーマ","3D比較"],horizontal=True,key="market_pick",label_visibility="collapsed")
    with st.expander("局面早見表 ｜ 5段階と上昇転換の5条件"):
        st.caption("RS ＝ 同じ期間の業種ETF騰落率 − 市場ETF騰落率。単位はポイント。")
        for num,name,desc in [
            ("01","低迷","20日RSは0以下で、初動のサイン待ち。"),
            ("02","初動","5日RSがプラス。20日RSは0以下でも前週から改善。"),
            ("03","上昇転換","5日RSがプラスで、20日RSも前週の0以下からプラスへ。"),
            ("04","上昇継続","5日・20日RSがプラス。20日RSは前週以上。"),
            ("05","減速 ／ 失速","減速は20日RSがプラスでも勢いが鈍化。失速は20日RSが0以下に落ち込み、直近または長期に強さの名残がある状態。")]:
            st.markdown(f"**{num}　{name}**　{desc}")
        st.caption("表示上は減速と失速をまとめた5段階。判定は従来の6局面で、順番に進むとは限りません。")
        st.markdown("**転換条件の達成数　0〜5 / 5**")
        st.write("① 5日RSが＋2pt以上　② 20日RSが5営業日前の0以下からプラスへ　③ 20日RSの前週差が＋2pt以上　④ 20日RSが前日より改善　⑤ 業種ETFが5日で上昇")
        st.caption("5/5は個別株の買いを検討する目安。出来高を伴う高値更新や押し目の反発を確認。継続局面では②が外れるため、点数だけで強弱は決まりません。")
    if pick=="3D比較":
        import runpy
        from pathlib import Path
        runpy.run_path(str(Path(__file__).with_name("market_compare.py")))["render"]()
        st.stop()
    scope="投資テーマ" if pick=="投資テーマ" else "公式業種"
    market=st.radio("対象市場",["日本","米国"],horizontal=True) if scope=="投資テーマ" else pick[:2]
    from pathlib import Path
    if scope=="投資テーマ" and market=="日本":
        from jp_themes import render
        render()
        return
    if scope=="投資テーマ":
        from sector_momentum import THEMES
        st.subheader("投資テーマ・構成企業")
        st.caption("暫定の固定構成。順位ではありません。日本株は銘柄名をタップして売買分析。")
        for theme, members in THEMES[market].items():
            with st.expander(theme):
                if market=="日本":
                    from stock_trade_ui import stock_row
                    for code,name in members.items():
                        stock_row(code,name,"theme_"+theme+"_"+code)
                else:
                    st.dataframe(pd.DataFrame([{"企業名":name,"証券コード":code.removesuffix(".T")} for code,name in members.items()]),hide_index=True,use_container_width=True)
    try:
        path=Path(__file__).resolve().parent/"data"/"sector_momentum.csv"
        rs_history=None
        if path.exists():
            m=pd.read_csv(path)
        elif scope=="公式業種":
            # Load both functions from the same deployed source on each Streamlit rerun.
            import runpy
            sector_api=runpy.run_path(str(Path(__file__).resolve().with_name("sector_momentum.py")))
            ranking=sector_api["ranking"]
            cached_ranking=st.cache_data(ttl=3600,show_spinner="直近確定日足を取得・計算中")(ranking)
            m,rs_history=cached_ranking(market,with_history=True)
        else:
            raise FileNotFoundError("テーマ構成・保存データ未連携")
        required=["as_of","market","scope","sector","score","coverage","phase","return_5d","return_20d","relative_strength","source"]
        if not set(required).issubset(m.columns): raise ValueError("必要列が不足")
        m=m[m.market.eq(market)&m.scope.eq(scope)].copy()
        m["as_of"]=pd.to_datetime(m.as_of,utc=True,errors="coerce")
        m=m.dropna(subset=["as_of"])
        if m.empty:
            st.info("この分類の分析結果はまだ保存されていません。")
        else:
            times=sorted(m.as_of.unique(),reverse=True)
            z=m[m.as_of.eq(times[0])].copy()
            z["score"]=pd.to_numeric(z.score,errors="coerce")
            z["coverage"]=pd.to_numeric(z.coverage,errors="coerce")
            z=z[z.score.between(0,100)&z.coverage.between(0,100)].sort_values("score",ascending=False)
            if rs_history is None:
                st.caption("基準時刻："+pd.Timestamp(times[0]).tz_convert("Asia/Tokyo").strftime("%Y/%m/%d %H:%M JST")+"｜リアルタイムではありません。")
            if rs_history is not None:
                try:
                    phases=sector_api["show_momentum"](z,rs_history,market)
                    z["phase"]=z.sector.map(phases).fillna("データ不足")
                except Exception as phase_error:
                    st.warning(f"局面判定を保留：{phase_error}")
                try:
                    sector_api["show_relative_strength"](rs_history, market)
                except Exception as chart_error:
                    st.warning(f"相対強度の描画エラー：{chart_error}")
            if z.empty: st.info("有効なスコアなし")
            if rs_history is None:
                st.dataframe(z,hide_index=True,use_container_width=True)
            else:
                with st.expander("集計データ・出典"):
                    st.dataframe(z,hide_index=True,use_container_width=True)
    except FileNotFoundError:
        st.info("自動分析の保存データがまだ連携されていません。架空のランキングは表示しません。")
    except Exception as e:
        st.warning(f"保存結果の読込保留: {e}")
    with st.expander("判定基準と注意点"):
        st.write("Yahoo Financeの調整後終値を使用。現地当日を除外。日本は東証33業種を17の業種ETFで代用し、米国は11業種ETFを使用。")
        st.write("初動・上昇転換で5日騰落率と20日RS前日差がプラスの業種を抽出。5条件達成を優先し、次に20日RS前週差の降順で表示。5日で5%以上上昇すると注意を表示。")
        st.write("5日騰落率20点、20日騰落率20点、相対強度20点、売買代金増加20点、上昇銘柄比率10点、加速10点（暫定）。")
        st.write("局面は低迷・初動・上昇転換・上昇継続・減速・失速の6分類。前週差は5営業日前と比較し、局面判定には常に20日RSの変化を使用します。")
        st.caption("売買代金の増加は純資金流入を意味しません。配点の有効性は未検証。")


st.navigation([st.Page(render_market, title="市場ノート", default=True)], position="hidden").run()
