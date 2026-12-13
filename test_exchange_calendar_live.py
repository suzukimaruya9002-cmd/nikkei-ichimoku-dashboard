"""Offline calendar integration checks; no quote retrieval or publication."""
import unittest
import pandas as pd
import exchange_calendars as xc
from data_platform import expected_from_exchange_calendar

class TestRealCalendar(unittest.TestCase):
    def test_japan(self):
        cal = xc.get_calendar("XTKS")
        for interval, count in (("1d",1),("1m",330),("5m",66),("15m",22)):
            idx = expected_from_exchange_calendar(cal,"2026-12-11","2026-12-13",interval,"2026-12-14 00:00Z")
            self.assertEqual(len(idx),count)
            self.assertEqual(idx[-1],pd.Timestamp("2026-12-11 06:30Z"))

    def test_us(self):
        cal = xc.get_calendar("XNYS")
        for interval,count in (("1d",1),("1m",390),("5m",78),("15m",26)):
            idx = expected_from_exchange_calendar(cal,"2026-12-11","2026-12-13",interval,"2026-12-14 00:00Z")
            self.assertEqual(len(idx),count)
            self.assertEqual(idx[-1],pd.Timestamp("2026-12-11 21:00Z"))

    def test_us_holiday_short_day(self):
        cal = xc.get_calendar("XNYS")
        idx = expected_from_exchange_calendar(cal,"2026-11-26","2026-11-27","15m","2026-11-28 00:00Z")
        self.assertEqual(len(idx),14)
        self.assertEqual(idx[-1],pd.Timestamp("2026-11-27 18:00Z"))

if __name__ == "__main__":
    unittest.main()
