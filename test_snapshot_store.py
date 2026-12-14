import tempfile
import unittest
from pathlib import Path
import pandas as pd
from data_platform import Request, Batch
from snapshot_store import SnapshotStore

class TestSnapshotStore(unittest.TestCase):
    def test_history_and_reopen(self):
        with tempfile.TemporaryDirectory() as directory:
            store = SnapshotStore(directory)
            idx = pd.DatetimeIndex(["2026-12-14 06:30Z"])
            req = Request("JP", "synthetic", "1d", idx, "raw")
            bars = pd.DataFrame({"Open":[10],"High":[13],"Low":[9],"Close":[11],"Volume":[100]},index=idx)
            first = pd.Timestamp("2026-12-14 07:00Z")
            second = first + pd.Timedelta(hours=1)
            def batch(at, frame):
                return Batch(frame, "synthetic", at, idx[-1], "raw")
            self.assertTrue(store.save(req, batch(first, bars)))
            revised = bars.assign(Close=12)
            self.assertTrue(store.save(req, batch(second, revised)))
            self.assertFalse(store.save(req, batch(second, bars)))
            with self.assertRaises(ValueError):
                store.save(req, batch(second + pd.Timedelta(hours=1), bars.assign(High=1)))
            store = SnapshotStore(directory)
            self.assertIsNone(store.read(req, first-pd.Timedelta(seconds=1)))
            pd.testing.assert_frame_equal(store.read(req, first).bars, bars)
            pd.testing.assert_frame_equal(store.read(req, second).bars, revised)
            minute = Request("JP", "synthetic", "1m", idx, "raw")
            self.assertIsNone(store.read(minute, second))
            self.assertTrue(store.save(minute, batch(second, bars)))
            pd.testing.assert_frame_equal(store.read(minute, second).bars, bars)
            pd.testing.assert_frame_equal(store.read(req, second).bars, revised)

    def test_covering_snapshot_as_of(self):
        with tempfile.TemporaryDirectory() as directory:
            store = SnapshotStore(directory)
            idx = pd.date_range("2026-12-10 06:30Z", periods=2, freq="D")
            req = Request("JP", "synthetic", "1d", idx, "raw")
            sub = Request("JP", "synthetic", "1d", idx[1:], "raw")
            bars = pd.DataFrame({"Open":[10,11],"High":[13,14],"Low":[9,10],"Close":[11,12]}, index=idx)
            first = idx[-1] + pd.Timedelta(hours=1)
            second = first + pd.Timedelta(hours=1)
            store.save(req, Batch(bars, "synthetic", first, idx[-1], "raw"))
            revised = bars.iloc[1:].assign(Close=13)
            store.save(sub, Batch(revised, "synthetic", second, idx[-1], "raw"))
            self.assertIsNone(store.read(sub, first-pd.Timedelta(seconds=1)))
            pd.testing.assert_frame_equal(store.read(sub, first).bars, bars.iloc[1:])
            pd.testing.assert_frame_equal(store.read(sub, second).bars, revised)
            pd.testing.assert_frame_equal(store.read(req, second).bars, bars)
            missing = Request("JP", "synthetic", "1d", idx + pd.Timedelta(days=2), "raw")
            self.assertIsNone(store.read(missing, second))

    def test_private_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            path.chmod(0o755)
            with self.assertRaises(PermissionError):
                SnapshotStore(path)
            path.chmod(0o700)
            (path / ".git").mkdir()
            with self.assertRaises(ValueError):
                SnapshotStore(path / "data")

if __name__ == "__main__":
    unittest.main()
