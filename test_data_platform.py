import unittest
import pandas as pd
from data_platform import Request, Batch, acquire, expected_from_sessions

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


class TestSessions(unittest.TestCase):
    def test_japan_break_and_delay(self):
        sessions=[("2026-12-11 09:00+09:00","2026-12-11 11:30+09:00"),
                  ("2026-12-11 12:30+09:00","2026-12-11 15:30+09:00")]
        for interval,count in (("1m",330),("5m",66),("15m",22)):
            idx=expected_from_sessions(sessions,interval,"2026-12-13 12:00+09:00")
            self.assertEqual(len(idx),count)
            self.assertEqual(idx[-1],pd.Timestamp("2026-12-11 06:30Z"))
            self.assertFalse(((idx>pd.Timestamp("2026-12-11 02:30Z")) &
                              (idx<=pd.Timestamp("2026-12-11 03:30Z"))).any())
        idx=expected_from_sessions(sessions,"5m","2026-12-11 15:31+09:00","2min")
        self.assertEqual(idx[-1],pd.Timestamp("2026-12-11 06:25Z"))

    def test_daily_holiday_and_short_session(self):
        sessions=[("2026-11-25 09:30-05:00","2026-11-25 16:00-05:00"),
                  ("2026-11-27 09:30-05:00","2026-11-27 13:00-05:00")]
        idx=expected_from_sessions(sessions,"1d","2026-11-29 12:00Z")
        self.assertEqual(list(idx),[pd.Timestamp("2026-11-25 21:00Z"),
                                    pd.Timestamp("2026-11-27 18:00Z")])
        self.assertEqual(len(expected_from_sessions(sessions[1:],"15m","2026-11-29 12:00Z")),14)

    def test_dst(self):
        sessions=[("2026-03-06 09:30-05:00","2026-03-06 16:00-05:00"),
                  ("2026-03-09 09:30-04:00","2026-03-09 16:00-04:00")]
        idx=expected_from_sessions(sessions,"1d","2026-03-10 00:00Z")
        self.assertEqual(list(idx.hour),[21,20])

    def test_invalid_and_empty(self):
        with self.assertRaises(ValueError):
            expected_from_sessions([],"1d","2026-12-11")
        with self.assertRaises(ValueError):
            expected_from_sessions([],"1d","2026-12-11 00:00Z","-1s")
        self.assertEqual(len(expected_from_sessions([],"1m","2026-12-11 00:00Z")),0)

if __name__=="__main__":
    unittest.main()
