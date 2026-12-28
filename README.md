# 日経平均・一目均衡表 Webダッシュボード

Streamlitで動く日経平均の一目均衡表です。日足・週足、雲、遅行スパン、時間論、値幅観測、CSV出力に対応します。

## ローカル起動

```bash
pip install -r requirements.txt
streamlit run app.py
```

## Web公開

1. https://share.streamlit.io/ にGitHubでログイン
2. Create app → Deploy a public app from GitHub
3. Repository: `suzukimaruya9002-cmd/nikkei-ichimoku-dashboard`
4. Branch: `main` / Main file path: `app.py`
5. Deployを押す

## 注意事項

株価はYahoo Finance `^N225` から取得し15分キャッシュ。開いている画面を15分ごとに再読み込みするオプションあり。株価の場中到達時刻は日足からはわかりません。雲の未来日付は祝日未考慮の概算です。既存のChatGPT朝6時通知とは自動連携していません。データ提供元の遅延・欠損・仕様変更に注意してください。


## 日本株・個別売買分析（市場ノート）
3D比較の全銘柄一覧、業種別寄与・買い候補・調査対象、投資テーマの銘柄名をタップ。
日足スイングと5分足デイトレを切替。100株・50万円・損失予算7,500円、買い方向のみ。
確定足、欠測、鮮度を検証し、条件未達・資金超過を表示する。売買執行や注文連携はない。

データ：許諾済みCSVを利用可能。株価CSV列は
`Symbol,Datetime,Interval,Open,High,Low,Close,Volume`（日時JST、Interval=1d/5m、対市場比較用に1306.Tも必要）。
任意の財務CSVは `Symbol,AsOf,Source,予想PER,実績PER,PBR,信用買残,信用売残`（基準日時・出典を明示）。
未取得情報を補完しない。日足は当日分を除外、デイトレは確定5分足のみ・取引時間外は価格判定保留。
Yahoo Finance APIは個人利用を前提とする非公式インターフェース。
新機能の自動取得は既定で無効。運営者が当該環境での利用条件を確認した場合のみ
環境変数 `STOCK_ANALYSIS_YAHOO_ALLOWED=1` を設定する（公開配信許諾を意味しない）。
従来画面のデータ取得は変更していない。分析目的のみ、第三者配布・保存・有料APIの追加なし。
価格は呼値未適用の参考値、利確は1R/2R仮説であり勝率未検証。手数料・滑り等は別途考慮。

計算テスト: `python -m unittest discover -s tests -v`
