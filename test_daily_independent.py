"""Regression tests run without Streamlit initialization or network access."""
import ast
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import pandas as pd


class DailyTest(unittest.TestCase):
    def setUp(self):
        tree = ast.parse(Path(__file__).with_name("app.py").read_text(encoding="utf8"))
        tree.body = [f for f in tree.body if isinstance(f, ast.FunctionDef)
                     and f.name in ("normalize_jp_daily", "swing_daily")]
        for f in tree.body:
            f.decorator_list = []
        self.ticker = Mock()
        clock = Mock()
        clock.now.return_value = pd.Timestamp("2026-12-18 08:00", tz="Asia/Tokyo")
        env = dict(pd=SimpleNamespace(**{**vars(pd), "Timestamp": clock}),
                   yf=SimpleNamespace(Ticker=lambda s: self.ticker))
        exec(compile(tree, "app.py", "exec"), env)
        self.daily = env["swing_daily"]
        self.old = pd.DataFrame(dict(Open=10, High=12, Low=9, Close=11),
                                index=pd.bdate_range(end="2026-12-16", periods=65))
        self.exact = self.old.tail(1).shift(1, freq="D")
        self.ticker.history.side_effect = lambda **kw: self.exact if "start" in kw else self.old
        self.ticker.history_metadata = dict(regularMarketTime=int(pd.Timestamp(
            "2026-12-17 15:30", tz="Asia/Tokyo").timestamp()), regularMarketPrice=11)

    def tearDown(self):
        for call in self.ticker.history.call_args_list:
            self.assertEqual(call.kwargs["interval"], "1d")

    def test_exact_daily(self):
        self.assertEqual(str(self.daily("^N225").index[-1].date()), "2026-12-17")

    def test_unconfirmed(self):
        self.ticker.history_metadata["regularMarketTime"] += 86400
        with self.assertRaisesRegex(ValueError, "日足未更新"):
            self.daily("^N225")

    def test_invalid_range(self):
        self.exact["High"] = 8
        with self.assertRaisesRegex(ValueError, "日足未更新"):
            self.daily("^N225")


    def test_single_day_unconfirmed(self):
        self.ticker.history.side_effect = lambda **kw: self.exact if kw.get("period") == "1d" else self.old
        self.ticker.history_metadata["regularMarketTime"] += 86400
        with self.assertRaisesRegex(ValueError, "日足未更新"):
            self.daily("^N225")


if __name__ == "__main__":
    unittest.main()
