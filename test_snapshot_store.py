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
