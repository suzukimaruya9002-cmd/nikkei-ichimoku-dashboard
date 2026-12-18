import unittest
import pandas as pd
from data_platform import Request
from daily_date_adapter import acquire_daily

class DailyAdapterTests(unittest.TestCase):
    def setUp(self):
        self.expected = pd.DatetimeIndex(["2026-12-14 06:30"], tz="UTC")
        self.request = Request("JP", "^N225", "1d", self.expected, "raw")
        self.now = pd.Timestamp("2026-12-14 07:00", tz="UTC")
        self.raw = pd.DataFrame({"Open":[100.], "High":[110.], "Low":[90.], "Close":[105.]}, index=pd.DatetimeIndex(["2026-12-14"], tz="Asia/Tokyo"))
        self.calls = []
    def history(self, symbol, **kwargs):
        self.calls.append((symbol, kwargs))
        return self.raw
    def acquire(self, request=None):
        return acquire_daily(request or self.request, self.history, source="synthetic", timezone="Asia/Tokyo", as_of=self.now, publication_delay="15min", clock=lambda:self.now)
    def test_direct_dates(self):
        batch = self.acquire()
        self.assertEqual(self.calls, [("^N225", {"start":"2026-12-14","end":"2026-12-15","adjustment":"raw"})])
        self.assertTrue(batch.bars.index.equals(self.expected))
        self.assertEqual(batch.bars.Close.iloc[0],105.)
    def test_unpublished_no_request(self):
        self.now = self.expected[0]
        with self.assertRaises(ValueError):
            self.acquire()
        self.assertEqual(self.calls, [])
    def test_missing_close(self):
        self.raw.loc[:, "Close"] = float("nan")
        with self.assertRaises(ValueError):
            self.acquire()
    def test_wrong_date(self):
        self.raw.index = self.raw.index - pd.Timedelta(days=1)
        with self.assertRaises(ValueError):
            self.acquire()
    def test_intraday_rejected(self):
        with self.assertRaises(ValueError):
            self.acquire(Request("JP","^N225","1m",self.expected,"raw"))
        self.assertEqual(self.calls, [])

class ConfirmedDailyTests(DailyAdapterTests):
    def confirmed(self, *, official=True, close=105., observed=None):
        from finality_validator import FinalityEvidence
        from daily_date_adapter import acquire_confirmed_daily
        bars = self.raw.copy()
        bars.index = self.expected
        bars["Close"] = close
        evidence = FinalityEvidence("synthetic-authority", "JP", "^N225", "raw",
                                    self.expected[0] + pd.Timedelta("20min"),
                                    observed if observed is not None else self.now,
                                    official, bars)
        return acquire_confirmed_daily(self.request, self.history, evidence=evidence,
                    source="synthetic", timezone="Asia/Tokyo", as_of=self.now,
                    publication_delay="15min", clock=lambda:self.now)
    def test_confirmed(self):
        self.assertEqual(self.confirmed().finalized_at,
                         self.expected[0] + pd.Timedelta("20min"))
    def test_unconfirmed(self):
        with self.assertRaises(ValueError):
            self.confirmed(official=False)
    def test_disagreement(self):
        with self.assertRaises(ValueError):
            self.confirmed(close=106.)
    def test_future_evidence(self):
        with self.assertRaises(ValueError):
            self.confirmed(observed=self.now + pd.Timedelta("1min"))


class SwingDailyIndependenceTests(unittest.TestCase):
    def test_no_intraday_reconstruction_when_daily_missing(self):
        import ast
        from pathlib import Path
        from types import SimpleNamespace
        from unittest.mock import patch
        tree = ast.parse(Path(__file__).with_name("app.py").read_text(encoding="utf-8"))
        selected = [n for n in tree.body if isinstance(n, ast.FunctionDef)
                    and n.name in {"normalize_jp_daily", "swing_daily"}]
        self.assertEqual(len(selected), 2)
        for n in selected:
            n.decorator_list = []
        calls = []
        def history(**kw):
            calls.append(kw)
            return pd.DataFrame()
        env = {"pd": pd, "yf": SimpleNamespace(Ticker=lambda sym: SimpleNamespace(history=history))}
        exec(compile(ast.Module(body=selected, type_ignores=[]), "app.py", "exec"), env)
        with self.assertRaisesRegex(ValueError, "日足未更新"):
            env["swing_daily"]("^N225")
        self.assertTrue(calls)
        self.assertTrue(all(c["interval"] == "1d" and not c.get("repair", False) for c in calls))

    def test_valid_daily_survives_intraday_outage(self):
        import ast
        from pathlib import Path
        from types import SimpleNamespace
        from unittest.mock import patch
        tree = ast.parse(Path(__file__).with_name("app.py").read_text(encoding="utf-8"))
        selected = [n for n in tree.body if isinstance(n, ast.FunctionDef)
                    and n.name in {"normalize_jp_daily", "swing_daily"}]
        self.assertEqual(len(selected), 2)
        for n in selected:
            n.decorator_list = []
        now = pd.Timestamp("2026-12-18 08:00", tz="Asia/Tokyo")
        # Provider history carries explicit session dates, not a BusinessDay frequency promise.
        dates = pd.DatetimeIndex(pd.bdate_range(end="2026-12-17", periods=60).to_numpy())
        raw = pd.DataFrame({"Open":100., "High":110., "Low":90., "Close":105.}, index=dates)
        calls = []
        def history(**kw):
            calls.append(kw)
            if kw.get("interval") != "1d" or kw.get("repair"):
                raise RuntimeError("intraday unavailable")
            return raw.copy()
        env = {"pd": pd, "yf": SimpleNamespace(Ticker=lambda sym: SimpleNamespace(history=history))}
        exec(compile(ast.Module(body=selected, type_ignores=[]), "app.py", "exec"), env)
        with patch.object(pd.Timestamp, "now", return_value=now):
            result = env["swing_daily"]("4062.T")
        pd.testing.assert_frame_equal(result, raw)
        self.assertTrue(calls)
        self.assertTrue(all(c.get("interval") == "1d" and not c.get("repair") for c in calls))


    def test_swing_daily_exchange_holidays(self):
        import ast
        from pathlib import Path
        from types import SimpleNamespace
        from unittest.mock import patch
        tree = ast.parse(Path(__file__).with_name("app.py").read_text(encoding="utf-8"))
        selected = [n for n in tree.body if isinstance(n, ast.FunctionDef)
                    and n.name in {"normalize_jp_daily", "swing_daily"}]
        self.assertEqual(len(selected), 2)
        for n in selected:
            n.decorator_list = []
        for stamp, expected in [
            ("2026-11-23 16:00", "2026-11-20"),
            ("2026-11-24 08:00", "2026-11-20"),
            ("2026-12-18 15:59", "2026-12-17"),
            ("2026-12-18 16:00", "2026-12-18"),
            ("2026-12-31 16:00", "2026-12-30"),
            ("2027-01-04 08:00", "2026-12-30"),
        ]:
            with self.subTest(stamp=stamp):
                now = pd.Timestamp(stamp, tz="Asia/Tokyo")
                dates = pd.DatetimeIndex(pd.bdate_range(end=expected, periods=60).to_numpy())
                raw = pd.DataFrame({"Open":100., "High":110., "Low":90., "Close":105.}, index=dates)
                calls = []
                def history(**kw):
                    calls.append(kw)
                    return raw.copy()
                env = {"pd": pd, "yf": SimpleNamespace(Ticker=lambda sym: SimpleNamespace(history=history))}
                exec(compile(ast.Module(body=selected, type_ignores=[]), "app.py", "exec"), env)
                with patch.object(pd.Timestamp, "now", return_value=now):
                    result = env["swing_daily"]("4062.T")
                pd.testing.assert_frame_equal(result, raw)
                self.assertTrue(all(c.get("interval") == "1d" and not c.get("repair") for c in calls))
                self.assertEqual(len(calls), 2)

if __name__ == "__main__":
    unittest.main()
