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

    def test_hours_flag_gaps_in_the_source(self) -> None:
        hours = server.api_hours("2024-01-17", "baltimore_port")
        self.assertEqual({h["hour"]: h["missing_minutes"] for h in hours if h["missing_minutes"]}, {18: 16, 19: 60, 20: 18})
        self.assertEqual(hours[19]["vessels"], 0)
        self.assertFalse(any(h["missing_minutes"] for h in server.api_hours("2024-01-15", "")))

    def test_track_keeps_stop_that_started_earlier(self) -> None:
        # This vessel stopped on 2024-01-01 and left on 2024-01-06.
        stop = server.api_track("2024-01-03", "352001121")["stops"][0]
        self.assertLess(stop["start"], "2024-01-03")
        self.assertGreater(stop["end"], "2024-01-03")
        self.assertNotIn(stop, server.api_track("2024-01-08", "352001121")["stops"])

    def test_benchmarks_are_medians_of_measured_runs(self) -> None:
        got = server.api_benchmarks()
        pick = lambda **w: [s for s in got["setups"] if all(s[k] == v for k, v in w.items())]
        spark, = pick(subset="31d", engine="spark", executors=3, variant=None)
        duck, = pick(subset="31d", engine="duckdb", source="csv")
        self.assertEqual((spark["runs"], round(spark["duration_sec"], 1)), (3, 143.1))  # the numbers of the report
        self.assertEqual((duck["runs"], round(duck["duration_sec"], 1)), (3, 56.5))
        self.assertTrue(all(s["min_sec"] <= s["duration_sec"] <= s["max_sec"] for s in got["setups"]))
        self.assertEqual(set(got["ingest_sec"]), {"1d", "3d", "7d", "31d"})

    def test_optimization_schedule_adds_up_to_metrics(self) -> None:
        got = server.api_optimization()
        for method, value in {**got["metrics"]["baselines"], "ga_best": got["metrics"]["ga_best"]}.items():
            rows = [r for r in got["schedule"] if r["method"] == method]
            self.assertEqual(len(rows), got["metrics"]["vessels"])
            self.assertEqual(sum(r["shipments"] for r in rows if r["late"]), value["late_shipments"])
        with self.assertRaises(server.HTTPException):
            server.api_optimization("../runs")

    def test_map_positions_match_hourly_counts(self) -> None:
        vessels = server.api_map_positions("2024-01-15")
        hours = server.api_hours("2024-01-15", "")
        for h in (0, 12, 23):
            self.assertEqual(sum(any(p[0] // 6 == h for p in v["points"]) for v in vessels), hours[h]["vessels"])

    def test_map_flows_days_add_up_to_month_without_position_jumps(self) -> None:
        month = {(f["origin"], f["target"]): f["trips"] for f in server.api_map_flows()}
        days = [f for d in range(1, 32) for f in server.api_map_flows(f"2024-01-{d:02d}")]
        self.assertEqual(sum(month.values()), sum(f["trips"] for f in days))
        self.assertNotIn(("baltimore_port", "virginia_approach"), month)
        self.assertGreater(month["virginia_approach", "virginia_port"], 200)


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
