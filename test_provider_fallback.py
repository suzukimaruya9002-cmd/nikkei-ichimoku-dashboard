import unittest
import pandas as pd
from data_platform import Request, Batch
from provider_fallback import ApprovedProvider, AcquisitionFailed, acquire_approved

class TestFallback(unittest.TestCase):
    def test_scopes_failure_and_success(self):
        for interval in ("1d", "1m"):
            with self.subTest(interval=interval):
                idx = pd.date_range("2026-12-11", periods=2, freq="D" if interval=="1d" else "min", tz="UTC")
                req = Request("JP", "synthetic", interval, idx, "raw")
                now = idx[-1]+pd.Timedelta(days=1)
                bars = pd.DataFrame({"Open":[10,11],"High":[12,13],"Low":[9,10],"Close":[11,12]}, index=idx)
                calls = []
                class Fake:
                    def __init__(self, name, mode):
                        self.name, self.mode = name, mode
                    def daily(self, r):
                        self.assert_interval(r, "1d")
                        return self.run()
                    def intraday(self, r):
                        self.assert_interval(r, "1m")
                        return self.run()
                    def assert_interval(self, r, expected):
                        if r.interval != expected:
                            raise AssertionError("wrong interval")
                    def run(self):
                        calls.append(self.name)
                        if self.mode == "error":
                            raise RuntimeError("synthetic secret")
                        return Batch(bars, "unexpected-source" if self.mode=="wrong" else self.name,
                                     now+pd.Timedelta(seconds=1) if self.mode=="future" else now,
                                     idx[-1], "raw")
                def entry(name, mode, permission="test-only", market="JP"):
                    return ApprovedProvider(name, Fake(name, mode), frozenset({(market,interval)}), permission)
                entries = [entry("unapproved","ok",""), entry("other","ok",market="US"),
                           entry("broken","error"), entry("wrong","wrong"),
                           entry("future","future"), entry("valid","ok")]
                batch, attempts = acquire_approved(req, entries, now)
                self.assertEqual(batch.source, "valid")
                self.assertEqual(calls, ["broken","wrong","future","valid"])
                self.assertEqual(attempts, (("broken","RuntimeError"),("wrong","ValueError"),("future","ValueError")))
                with self.assertRaises(AcquisitionFailed) as ctx:
                    acquire_approved(req, entries[:-1], now)
                self.assertEqual(ctx.exception.attempts, attempts)
                with self.assertRaises(ValueError):
                    acquire_approved(req, entries, "2026-12-12")
