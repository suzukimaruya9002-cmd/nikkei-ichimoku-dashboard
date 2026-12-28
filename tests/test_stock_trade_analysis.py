import unittest
import numpy as np
import pandas as pd
from stock_trade_analysis import analyze, closed_bars, risk_plan, n_wave

def bars(index, start=1000, slope=1):
    c=start+np.arange(len(index))*slope+np.sin(np.arange(len(index)))*2
    return pd.DataFrame({"Open":c-1,"High":c+3,"Low":c-3,"Close":c,"Volume":10000+np.arange(len(c))*10},index=index)

class AnalysisTests(unittest.TestCase):
    def setUp(self):
        self.dates=pd.bdate_range(end="2026-12-15", periods=120,tz="Asia/Tokyo")
        self.s=bars(self.dates)
        self.b=bars(self.dates,2000,.1)
        self.now=pd.Timestamp("2026-12-16 10:00",tz="Asia/Tokyo")
    def test_swing(self):
        r=analyze(self.s,self.b,"swing",self.now)
        self.assertIn("高値突破",r["plans"])
        m=r["metrics"]
        self.assertAlmostEqual(m["基準線"],(self.s.High.tail(26).max()+self.s.Low.tail(26).min())/2)
        self.assertAlmostEqual(m["雲下限"],min((self.s.High.iloc[-35:-26].max()+self.s.Low.iloc[-35:-26].min()+self.s.High.iloc[-52:-26].max()+self.s.Low.iloc[-52:-26].min())/4,(self.s.High.iloc[-78:-26].max()+self.s.Low.iloc[-78:-26].min())/2))
        self.assertIsNone(m["PBR"])
        self.assertIsNone(m["信用倍率"])
    def test_unclosed_and_stale(self):
        today=bars(pd.date_range(self.now.normalize(),periods=1))
        self.assertEqual(len(closed_bars(pd.concat([self.s,today]),"swing",self.now)),len(self.s))
        self.assertFalse(analyze(self.s,self.b,"swing",self.now+pd.Timedelta(days=8))["plans"])
        self.assertFalse(analyze(self.s,None,"swing",self.now)["plans"])
    def test_missing(self):
        s=self.s.copy();s.iloc[-8,s.columns.get_loc("High")]=np.nan
        self.assertFalse(analyze(s,self.b,"swing",self.now)["plans"])
        s=self.s.copy();s.iloc[-1,s.columns.get_loc("Volume")]=np.nan
        self.assertFalse(analyze(s,self.b,"swing",self.now)["plans"])
    def test_risk(self):
        self.assertTrue(risk_plan(4900,4830,10)["fit"])
        self.assertFalse(risk_plan(5100,5060,10)["capital_ok"])
        self.assertFalse(risk_plan(1000,900,10)["loss_ok"])
        self.assertIsNone(risk_plan(1000,1100,10))
    def test_n_wave(self):
        idx=pd.bdate_range("2026-10-01",periods=15)
        values=[105,103,100,104,110,120,115,110,106,110,115,119,117,116,115]
        x=pd.DataFrame({"High":np.array(values)+1,"Low":np.array(values)-1},index=idx)
        w=n_wave(x.iloc[:12]);self.assertIsNotNone(w)
        self.assertEqual(w["target"],w["C"]+w["B"]-w["A"])
    def test_day_no_ichimoku(self):
        idx=[]
        for day in ("2026-12-15","2026-12-16"):
            idx.extend(pd.date_range(day+" 09:00",day+" 11:25",freq="5min",tz="Asia/Tokyo"))
            idx.extend(pd.date_range(day+" 12:30",day+" 15:25",freq="5min",tz="Asia/Tokyo"))
        idx=pd.DatetimeIndex(idx)
        s,b=bars(idx),bars(idx,2000,.1)
        now=pd.Timestamp("2026-12-16 10:10",tz="Asia/Tokyo")
        r=analyze(s,b,"day",now)
        self.assertIn("当日VWAP（5分足近似）",r["metrics"])
        self.assertNotIn("基準線",r["metrics"]);self.assertIsNone(r["wave"])
        self.assertIn("高値突破",r["plans"])
        self.assertFalse(analyze(s.drop(pd.Timestamp("2026-12-16 09:10",tz="Asia/Tokyo")),b,"day",now)["plans"])
        self.assertFalse(analyze(s,b,"day",pd.Timestamp("2026-12-16 15:40",tz="Asia/Tokyo"))["plans"])

if __name__ == "__main__": unittest.main()
