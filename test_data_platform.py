import unittest
import pandas as pd
from data_platform import Request, Batch, acquire, expected_from_sessions, expected_from_exchange_calendar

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
                    result=acquire(req,Fake())
                    pd.testing.assert_frame_equal(result.bars,bars)
                    self.assertEqual(result.source,batch.source)
                    batch.bars=bars.astype(str)
                    pd.testing.assert_frame_equal(acquire(req,Fake()).bars,bars)
                    self.assertEqual(batch.bars.iloc[0,0],"10")
                    batch.bars=bars.iloc[:1]
                    with self.assertRaises(ValueError): acquire(req,Fake())
                    batch.bars=bars.copy()
                    batch.bars.iloc[0,1]=1
                    with self.assertRaises(ValueError): acquire(req,Fake())


class TestVolume(unittest.TestCase):
    def test_optional_volume(self):
        idx = pd.date_range("2026-12-11", periods=2, freq="min", tz="UTC")
        req = Request("JP", "synthetic", "1m", idx, "raw")
        bars = pd.DataFrame({"Open":[10,11], "High":[12,13], "Low":[9,10],
                             "Close":[11,12], "Volume":["0","100"]}, index=idx)
        batch = Batch(bars, "synthetic", idx[-1], idx[-1], "raw")
        class Fake:
            def intraday(self, r):
                return batch
        self.assertEqual(acquire(req, Fake()).bars.Volume.tolist(), [0,100])
        for bad in ("-1", "inf", None):
            batch.bars = bars.copy()
            batch.bars.loc[idx[0], "Volume"] = bad
            with self.assertRaises(ValueError):
                acquire(req, Fake())
        batch.bars = bars.drop(columns="Volume")
        self.assertNotIn("Volume", acquire(req, Fake()).bars.columns)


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

class TestCalendarAdapter(unittest.TestCase):
    def test_daily_and_intraday_break(self):
        class Calendar:
            def sessions_in_range(self, first, last):
                return ["2026-12-11"]
            def session_open(self, day):
                return pd.Timestamp(day+" 09:00+09:00")
            def session_close(self, day):
                return pd.Timestamp(day+" 15:30+09:00")
            def session_break_start(self, day):
                return pd.Timestamp(day+" 11:30+09:00")
            def session_break_end(self, day):
                return pd.Timestamp(day+" 12:30+09:00")
        args=(Calendar(),"2026-12-11","2026-12-13")
        daily=expected_from_exchange_calendar(*args,"1d","2026-12-13 12:00Z")
        self.assertEqual(list(daily),[pd.Timestamp("2026-12-11 06:30Z")])
        self.assertEqual(len(expected_from_exchange_calendar(*args,"1m","2026-12-13 12:00Z")),330)

if __name__=="__main__":
    unittest.main()
