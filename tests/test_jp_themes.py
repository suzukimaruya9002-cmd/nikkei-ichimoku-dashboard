"""Synthetic fixtures only. No quotes or deployment credentials required."""
import sys
from unittest.mock import patch, MagicMock
import unittest
import pandas as pd
import jp_themes as jp


class ThemeTest(unittest.TestCase):
    def setUp(self):
        self.close = pd.DataFrame(100., columns=jp.CODES, index=pd.bdate_range("2024-01-02", periods=81).date)
        self.today = pd.Timestamp("2025-01-01").date()

    def evaluate(self):
        _, data, changes = jp.daily(self.close, self.today)
        with patch.dict(sys.modules, {"yfinance": MagicMock()}):
            return jp.analyze_themes(data, changes)

    def test_all_phases(self):
        cases = [("低迷",100,100,100), ("初動",95,99,100), ("上昇転換",98,101,103),
                 ("上昇継続",102,103,105), ("減速",105,104,102), ("失速",104,100,98)]
        for theme, (_,week,day,now) in zip(jp.THEMES,cases):
            for symbol in jp.THEMES[theme]:
                self.close.loc[self.close.index[[-6,-2,-1]],symbol] = [week,day,now]
        rows,rs = self.evaluate()
        self.assertEqual(len(rows),43)
        self.assertEqual(len(rs[20]),60)
        for theme,(phase,*_) in zip(jp.THEMES,cases):
            self.assertEqual(rows[theme]["phase"],phase)
            self.assertEqual(rows[theme]["emerging"],phase in ("初動","上昇転換"))
        self.assertTrue(all(ok for _,ok in rows["検査装置"]["checks"]))

    def test_incomplete_basket(self):
        self.close.loc[self.close.index[-1],"5803.T"] = float("nan")
        rows,_ = self.evaluate()
        self.assertFalse(rows["光通信・電線"]["checks"])
        self.assertTrue(rows["電力ケーブル"]["checks"])
        self.assertTrue(pd.isna(rows["光通信・電線"]["score"]))

    def test_missing_history(self):
        self.close = self.close.tail(60)
        rows,_ = self.evaluate()
        self.assertFalse(any(r["checks"] for r in rows.values()))

    def test_equal_weight_and_benchmark(self):
        self.close.loc[self.close.index[-1],["5801.T","5802.T","5803.T",jp.BENCH]] = [103,106,109,102]
        rows,_ = self.evaluate()
        self.assertAlmostEqual(rows["光通信・電線"]["medium"],4.)
