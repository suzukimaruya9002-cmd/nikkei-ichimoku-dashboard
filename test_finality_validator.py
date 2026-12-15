from dataclasses import replace
from types import SimpleNamespace
import unittest
import pandas as pd
from finality_validator import FinalityEvidence, require_finality

class FinalityTests(unittest.TestCase):
    def setUp(self):
        idx = pd.DatetimeIndex(["2026-01-05 06:30"], tz="UTC")
        self.cutoff = idx[0] + pd.Timedelta(hours=2)
        self.request = SimpleNamespace(interval="1d", expected=idx,
            market="JP", symbol="SYNTHETIC", adjustment="raw")
        bars = pd.DataFrame([[10., 12., 9., 11.]], index=idx,
            columns=["Open", "High", "Low", "Close"])
        self.batch = SimpleNamespace(bars=bars, fetched_at=self.cutoff)
        self.evidence = FinalityEvidence("synthetic", "JP", "SYNTHETIC",
            "raw", idx[0], self.cutoff, True, bars.copy())

    def check(self, evidence=None, batch=None, request=None):
        return require_finality(request or self.request, batch or self.batch,
            evidence or self.evidence, self.cutoff)

    def test_valid(self):
        self.assertEqual(self.check(), self.evidence.confirmed_at)

    def test_unconfirmed(self):
        with self.assertRaises(ValueError):
            self.check(replace(self.evidence, official_final=False))

    def test_close_mismatch(self):
        bars = self.evidence.bars.copy()
        bars["Close"] = 10.
        with self.assertRaises(ValueError):
            self.check(replace(self.evidence, bars=bars))

    def test_future_observation(self):
        with self.assertRaises(ValueError):
            self.check(replace(self.evidence, observed_at=self.cutoff + pd.Timedelta(seconds=1)))

    def test_future_fetch(self):
        with self.assertRaises(ValueError):
            self.check(batch=SimpleNamespace(bars=self.batch.bars,
                fetched_at=self.cutoff + pd.Timedelta(seconds=1)))

    def test_identity_mismatch(self):
        with self.assertRaises(ValueError):
            self.check(replace(self.evidence, adjustment="adjusted"))

    def test_missing_close(self):
        bars = self.evidence.bars.copy()
        bars["Close"] = float("nan")
        with self.assertRaises(ValueError):
            self.check(replace(self.evidence, bars=bars))

    def test_matching_infinite_close(self):
        for value in (float("inf"), float("-inf")):
            with self.subTest(value=value):
                bars = self.batch.bars.copy()
                bars["Close"] = value
                with self.assertRaises(ValueError):
                    self.check(replace(self.evidence, bars=bars.copy()),
                        batch=SimpleNamespace(bars=bars, fetched_at=self.cutoff))

if __name__ == "__main__":
    unittest.main()
