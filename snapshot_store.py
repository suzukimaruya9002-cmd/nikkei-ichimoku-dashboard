"""Local private SQLite snapshot store. Never publish the database."""
import sqlite3
import json
from pathlib import Path
import pandas as pd
from data_platform import Batch, validate

class SnapshotStore:
    def __init__(self, directory):
        self.directory = Path(directory).expanduser().resolve()
        if any((p / ".git").exists() for p in (self.directory, *self.directory.parents)):
            raise ValueError("store must be outside git checkout")
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.directory.stat().st_mode & 0o077:
            raise PermissionError("private directory required")
        self.path = self.directory / "snapshots.sqlite3"
        with self.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS snapshots (key TEXT PRIMARY KEY, fetched TEXT NOT NULL, payload TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS snapshot_history (key TEXT NOT NULL, fetched_ns INTEGER NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(key, fetched_ns))")
            for key, fetched, payload in db.execute("SELECT key, fetched, payload FROM snapshots"):
                db.execute("INSERT OR IGNORE INTO snapshot_history VALUES (?, ?, ?)", (key, pd.Timestamp(fetched).value, payload))

    def connect(self):
        return sqlite3.connect(self.path)

    @staticmethod
    def key(request):
        return json.dumps([request.market, request.symbol, request.interval, request.adjustment,
                           [t.isoformat() for t in request.expected.tz_convert("UTC")]])

    def save(self, request, batch):
        bars = validate(request, batch)
        fetched = batch.fetched_at.tz_convert("UTC").isoformat()
        payload = json.dumps(dict(source=batch.source, fetched=fetched,
            finalized=batch.finalized_at.isoformat(), adjustment=batch.adjustment,
            columns=list(bars.columns), values=bars.to_numpy().tolist()), allow_nan=False)
        with self.connect() as db:
            cursor = db.execute("INSERT OR IGNORE INTO snapshot_history VALUES (?, ?, ?)",
                                (self.key(request), batch.fetched_at.value, payload))
            return cursor.rowcount == 1

    def read(self, request, as_of):
        now = pd.Timestamp(as_of)
        if pd.isna(now) or now.tzinfo is None:
            raise ValueError("timezone required")
        # Select a single covering snapshot; never splice different sources or vintages.
        expected = request.expected
        if not isinstance(expected, pd.DatetimeIndex) or expected.tz is None or expected.hasnans or not expected.is_unique or not expected.is_monotonic_increasing or len(expected) == 0:
            raise ValueError("index")
        identity = [request.market, request.symbol, request.interval, request.adjustment]
        with self.connect() as db:
            rows = db.execute("SELECT key, payload FROM snapshot_history WHERE fetched_ns<=? ORDER BY fetched_ns DESC, key ASC", (now.value,))
            for key, payload in rows:
                stored = json.loads(key)
                if stored[:4] != identity:
                    continue
                dates = pd.DatetimeIndex(stored[4])
                if not expected.isin(dates).all():
                    continue
                p = json.loads(payload)
                fetched = pd.Timestamp(p["fetched"])
                if fetched > now:
                    continue
                frame = pd.DataFrame(p["values"], columns=p["columns"], index=dates)
                frame = frame.loc[expected.tz_convert("UTC")].copy()
                frame.index = expected
                batch = Batch(frame, p["source"], fetched, pd.Timestamp(p["finalized"]), p["adjustment"])
                return Batch(validate(request, batch), batch.source, batch.fetched_at, batch.finalized_at, batch.adjustment)
        return None
