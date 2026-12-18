"""Spark checks for ETL logic. Needs pyspark, so run inside the Spark container:

docker compose -f docker/docker-compose.yml --profile tools run --rm spark-submit \
  /opt/spark/bin/spark-submit --master "local[2]" tests/test_spark_logic.py
"""

import json
import unittest
from datetime import datetime, timedelta

try:
    from pyspark.sql import SparkSession
except ImportError:
    SparkSession = None

T0 = datetime(2024, 1, 1, 22, 0, 0)


def row(minute: float, sog: float | None, lat: float = 39.25, lon: float = -76.55, mmsi: str = "1"):
    ts = (T0 + timedelta(minutes=minute)).strftime("%Y-%m-%d %H:%M:%S")
    return (mmsi, ts, lon, lat, sog, None, None, "V", None, None, 70, None, 200.0, 30.0, 10.0, None, "A")


@unittest.skipIf(SparkSession is None, "pyspark not installed on host")
class TestSparkLogic(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.spark = SparkSession.builder.master("local[2]").config("spark.sql.shuffle.partitions", "2").getOrCreate()
        cls.spark.sparkContext.setLogLevel("ERROR")
        with open("configs/pipeline.json", "r", encoding="utf-8") as fh:
            cls.cfg = json.load(fh)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.spark.stop()

    def run_etl(self, rows):
        from src.processing.ais_etl import AIS_SCHEMA, build_clean_points, build_trajectories_and_events

        clean = build_clean_points(self.spark.createDataFrame(rows, AIS_SCHEMA), self.cfg)
        return clean, *build_trajectories_and_events(clean, self.cfg)

    def test_stop_needs_min_duration_and_does_not_cross_gap(self) -> None:
        rows = [row(m, 0.1) for m in (0, 5, 10)]  # 10 min: too short
        rows += [row(15, 8.0)]
        rows += [row(m, 0.2) for m in (20, 30, 40, 125)]  # 20 min stop, then silence over 60 min starts a new segment
        rows += [row(m, 0.0) for m in (130, 150)]  # same new segment as minute 125: 25 min stop, crosses midnight
        _, trajectories, events = self.run_etl(rows)
        stops = [r.asDict() for r in events.filter("event_type = 'stop'").orderBy("stop_start").collect()]
        self.assertEqual([s["stop_minutes"] for s in stops], [20.0, 25.0])
        self.assertEqual([s["segment_id"] for s in stops], ["1_1", "1_2"])
        self.assertEqual(stops[1]["event_date"], "2024-01-02")
        self.assertEqual(stops[0]["zone_id"], "baltimore_port")
        self.assertEqual(trajectories.count(), 2)
        self.assertEqual(events.filter("event_type != 'stop' AND stop_minutes IS NOT NULL").count(), 0)

    def test_duplicates_resolve_the_same_way_in_any_input_order(self) -> None:
        a, b = row(0, 5.0, lat=39.21), row(0, 5.0, lat=39.22)
        first = [tuple(r) for r in self.run_etl([a, b])[0].select("latitude").collect()]
        second = [tuple(r) for r in self.run_etl([b, a])[0].select("latitude").collect()]
        self.assertEqual(len(first), 1)
        self.assertEqual(first, second)

    def test_manifest_rows_reject_a_changed_file(self) -> None:
        from src.processing.ais_etl import manifest_row_count

        manifest = {"files": [{"date": "d1", "csv_bytes": 10, "data_rows": 3}, {"date": "d2", "csv_bytes": 20, "data_rows": 4}]}
        self.assertEqual(manifest_row_count(manifest, {"d1": 10, "d2": 20}), 7)
        with self.assertRaises(ValueError):
            manifest_row_count(manifest, {"d1": 11})


if __name__ == "__main__":
    unittest.main()
