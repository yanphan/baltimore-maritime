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


if __name__ == "__main__":
    unittest.main()
