"""Pure-Python unit self-checks for config, deterministic IDs, and diversion simulation."""

import json
import unittest
from src.simulation.diversion import VesselOrder, run_diversion_comparison


class TestCoreLogic(unittest.TestCase):
    def test_pipeline_config_valid(self) -> None:
        with open("configs/pipeline.json", "r", encoding="utf-8") as fh:
            cfg = json.load(fh)
        self.assertEqual(len(cfg["dataset"]["all_dates"]), 7)
        self.assertEqual(cfg["filter"]["vessel_type_min"], 70)
        self.assertEqual(cfg["filter"]["vessel_type_max"], 79)
        self.assertGreaterEqual(len(cfg["zones"]), 5)

    def test_diversion_capacity_and_suitability(self) -> None:
        sim_cfg = {
            "virginia_capacity_vessels": 2,
            "baltimore_wait_hours_base": 48.0,
            "virginia_divert_extra_hours": 14.0,
            "inland_drayage_hours": 6.0,
            "max_divert_draft_m": 15.0,
        }
        vessels = [
            VesselOrder("111", arrival_hour=0.0, deadline_hour=30.0, shipments=100, draft_m=12.0),
            VesselOrder("222", arrival_hour=1.0, deadline_hour=25.0, shipments=200, draft_m=16.5),  # too deep
            VesselOrder("333", arrival_hour=2.0, deadline_hour=28.0, shipments=150, draft_m=11.0),
            VesselOrder("444", arrival_hour=3.0, deadline_hour=80.0, shipments=50, draft_m=10.0),
        ]
        res = run_diversion_comparison(vessels, sim_cfg)
        self.assertEqual(res["all_wait"]["diverted_count"], 0)
        self.assertLessEqual(res["fcfs_divert"]["diverted_count"], 2)
        self.assertLessEqual(res["priority_overdue"]["diverted_count"], 2)

        # Vessel 222 exceeds max_divert_draft_m=15.0 so it must never be diverted
        for policy_res in res.values():
            dec_222 = [d for d in policy_res["decisions"] if d["mmsi"] == "222"][0]
            self.assertEqual(dec_222["decision"], "wait_baltimore")

        # Priority policy should reduce or equal delayed shipments compared to all_wait
        self.assertLessEqual(
            res["priority_overdue"]["delayed_shipments"],
            res["all_wait"]["delayed_shipments"],
        )

    def test_query_workload(self) -> None:
        from src.modeling.query_workload import percentile, rows_hash, run_workload, sample_workload

        keys = [(str(i), "2024-01-01") for i in range(50)]
        wl = sample_workload(keys, keys[::-1], 20, 42)
        self.assertEqual(wl, sample_workload(keys[::-1], keys, 20, 42))  # input order must not matter
        self.assertEqual(len(set(wl["q1"])), 20)
        self.assertEqual(percentile(list(range(1, 102)), 95), 96)
        self.assertEqual(rows_hash([("a", 1), ("b", 2)]), rows_hash([("b", 2), ("a", 1)]))
        self.assertNotEqual(rows_hash([("a", 1)]), rows_hash([("a", 2)]))
        res = run_workload(wl, 2, {"q1": lambda *k: [k], "q2": lambda *k: []})
        self.assertEqual((sum(res["q1"]["row_counts"]), sum(res["q2"]["row_counts"])), (20, 0))

    def test_run_index_resource_peaks(self) -> None:
        import os
        import tempfile
        from src.processing.build_run_index import parse_size, resource_peaks

        self.assertEqual(parse_size("1.5GiB / 2GiB"), 1.5 * 2**30)
        self.assertEqual(parse_size("512MiB"), 512 * 2**20)
        self.assertEqual(parse_size("0B / 1GiB"), 0)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "resources.csv")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("ts_utc,container,cpu_perc,mem_usage,mem_perc,net_io,block_io\n")
                fh.write("t1,ais_spark_worker_1,50.0%,1GiB / 2GiB,50%,0B / 0B,0B / 0B\n")
                fh.write("t1,ais_datanode,25.0%,1GiB / 2GiB,50%,0B / 0B,0B / 0B\n")
                fh.write("t1,ais_cassandra,90.0%,2GiB / 2GiB,99%,0B / 0B,0B / 0B\n")
                fh.write("t2,ais_spark_worker_1,10.0%,512MiB / 2GiB,25%,0B / 0B,0B / 0B\n")
            # Peak is per sample time summed over pipeline containers (Cassandra ignored): t1 = 2 GiB, 75% CPU.
            self.assertEqual(resource_peaks(path), (2, 2.0, 75.0))
            self.assertEqual(resource_peaks(os.path.join(tmp, "missing.csv")), (0, None, None))

    def test_manifest_row_count(self) -> None:
        # Same arithmetic as build_manifest.data_rows; that module needs zstandard, absent on some hosts.
        try:
            from src.ingestion.build_manifest import data_rows
        except ImportError:
            self.skipTest("zstandard not installed")
        self.assertEqual(data_rows(3, True), 2)
        self.assertEqual(data_rows(2, False), 2)

    def test_vessel_recompute_segments_stops_zones(self) -> None:
        from src.processing.audit_vessels import recompute

        with open("configs/pipeline.json", "r", encoding="utf-8") as fh:
            cfg = json.load(fh)

        def p(time, sog, lat=39.25):
            return {"base_date_time": f"2024-01-01 {time}", "longitude": -76.55, "latitude": lat, "sog": sog, "vessel_type": 70}

        rows = [p("10:00:00", 0.0), p("10:10:00", 0.5), p("10:20:00", 9.0), p("10:30:00", 9.0, lat=39.10),
                p("12:00:00", 0.0), p("12:16:00", 0.0), p("12:16:00", 0.0), p("12:20:00", 60.0)]
        got = recompute(rows, cfg)
        self.assertEqual(got["clean_points"], 6)  # one duplicate and one impossible speed removed
        self.assertEqual(len(got["segments"]), 2)  # 90 min silence splits the track
        self.assertEqual(got["stops"], [{"start": "2024-01-01 12:00:00", "minutes": 16.0}])
        self.assertEqual(got["zone_changes"], 1)


if __name__ == "__main__":
    unittest.main()
