import unittest
import pandas as pd
from data_platform import Request, Batch, acquire

class TestContract(unittest.TestCase):
    def test_independent_intervals(self):
        for market in ("JP","US","GOLD"):
            for interval,freq in (("1d","D"),("1m","min"),("5m","5min"),("15m","15min")):
                with self.subTest(market=market,interval=interval):
                    idx=pd.date_range("2026-12-10",periods=2,freq=freq,tz="UTC")
                    req=Request(market,"synthetic",interval,idx,"raw")
                    bars=pd.DataFrame({"Open":[10,11],"High":[12,13],"Low":[9,10],"Close":[11,12]},index=idx)
                    batch=Batch(bars,"synthetic",idx[-1]+pd.Timedelta(days=1),idx[-1],"raw")
                    class Fake:
                        def daily(self,r):
                            assert r.interval=="1d"
                            return batch
                        def intraday(self,r):
                            assert r.interval!="1d"
                            return batch
                    self.assertIs(acquire(req,Fake()),batch)
                    batch.bars=bars.iloc[:1]
                    with self.assertRaises(ValueError): acquire(req,Fake())
                    batch.bars=bars.copy()
                    batch.bars.iloc[0,1]=1
                    with self.assertRaises(ValueError): acquire(req,Fake())

if __name__=="__main__":
    unittest.main()
