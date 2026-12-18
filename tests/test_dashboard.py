"""Dashboard API checks on the exported Parquet. Need duckdb, pandas and fastapi: run in the app image."""

import os
import unittest

try:
    from src.visualization import server
except ImportError:
    server = None


@unittest.skipUnless(server and os.path.isdir("data/interim/parquet_31d"), "needs the app image and data/interim/parquet_31d")
class TestDashboard(unittest.TestCase):
    def test_hour_counts_match_vessel_list(self) -> None:
        for zone in ("baltimore_port", "offshore", ""):
            hours = server.api_hours("2024-01-15", zone)
            self.assertEqual([h["hour"] for h in hours], list(range(24)))
            for h in (0, 12, 23):
                vessels = server.api_vessels("2024-01-15", h, zone)
                self.assertEqual(len(vessels), hours[h]["vessels"])
                self.assertEqual(len({v["mmsi"] for v in vessels}), len(vessels))

    def test_track_keeps_stop_that_started_earlier(self) -> None:
        # This vessel stopped on 2024-01-01 and left on 2024-01-06.
        stop = server.api_track("2024-01-03", "352001121")["stops"][0]
        self.assertLess(stop["start"], "2024-01-03")
        self.assertGreater(stop["end"], "2024-01-03")
        self.assertNotIn(stop, server.api_track("2024-01-08", "352001121")["stops"])


@unittest.skipUnless(server, "needs duckdb from the app image")
class TestFeedGaps(unittest.TestCase):
    def test_only_silence_of_every_vessel_counts_as_feed_gap(self) -> None:
        import duckdb

        from src.processing.feed_gaps import feed_gaps

        con = duckdb.connect()
        con.execute("CREATE TABLE clean (mmsi VARCHAR, event_ts TIMESTAMP, sog DOUBLE)")
        # Both vessels are silent 01:00-03:00 (feed gap); only A is silent 03:00-06:00 (its own gap).
        points = [("A", h, 0.0) for h in (0, 1, 3, 6)] + [("B", h, 9.0) for h in (0, 1, 3, 4, 5, 6)]
        con.executemany("INSERT INTO clean VALUES (?, TIMESTAMP '2024-01-01' + to_hours(?), ?)", points)
        got = feed_gaps(con, 60, 1.0)
        self.assertEqual([(g["minutes"], g["splits"]) for g in got["gaps"]], [(120.0, 2)])
        self.assertEqual((got["splits_total"], got["splits_by_feed_gap"], got["splits_by_feed_gap_stopped_both_sides"]), (3, 2, 1))


if __name__ == "__main__":
    unittest.main()
