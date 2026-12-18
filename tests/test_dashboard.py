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


if __name__ == "__main__":
    unittest.main()
