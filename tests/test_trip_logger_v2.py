import csv
import os
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from trip_logger import TripLogger


class TestTripLoggerV2(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory(prefix="visor_trip_v2_")
        self.logger = TripLogger(output_dir=self.tmpdir.name)

    def tearDown(self):
        self.logger.cleanup()
        if self.logger.worker_thread and self.logger.worker_thread.is_alive():
            self.logger.worker_thread.join(timeout=2.0)
        self.tmpdir.cleanup()

    def test_thread_safe_flush_and_close_under_load(self):
        errors = []
        total_rows = 400
        start_res = self.logger.start_trip(label="StressTest", trip_id="stress_run_01")
        self.assertEqual(start_res["status"], "started")

        def producer(worker_idx):
            try:
                for i in range(total_rows // 4):
                    self.logger.log_step({
                        "speed": 30.0 + (i % 50),
                        "tilt": float((i % 20) - 10),
                        "fps": 20.0,
                        "warning": {"level": "none", "direction": "none"},
                        "lat": 25.033 + worker_idx * 0.001,
                        "lng": 121.565,
                    })
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=producer, args=(idx,)) for idx in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        summary = self.logger.stop_trip()
        self.assertEqual(errors, [])
        self.assertEqual(summary["status"], "stopped")
        self.assertEqual(summary["records_count"], total_rows)
        self.assertIsNone(self.logger.csv_file)
        self.assertIsNone(self.logger.csv_writer)

        with open(summary["file"], "r", encoding="utf-8", newline="") as f:
            rows = list(csv.reader(f))
        self.assertEqual(len(rows) - 1, total_rows)

        # Repeated rapid start/stop while writers race stop_trip must not raise or corrupt state.
        for cycle in range(5):
            res = self.logger.start_trip(label=f"Race{cycle}", trip_id=f"race_cycle_{cycle}")
            self.assertEqual(res["status"], "started")
            stop_flag = threading.Event()
            race_errors = []

            def rapid_writer():
                while not stop_flag.is_set():
                    try:
                        self.logger.log_step({
                            "speed": 42.0,
                            "fps": 18.0,
                            "warning": {"level": "warning", "direction": "left"},
                        })
                    except Exception as exc:
                        race_errors.append(exc)

            wt = threading.Thread(target=rapid_writer)
            wt.start()
            threading.Event().wait(0.02)
            s = self.logger.stop_trip()
            stop_flag.set()
            wt.join(timeout=2.0)
            self.assertEqual(race_errors, [])
            self.assertEqual(s["status"], "stopped")
            self.assertIsNone(self.logger.csv_file)

    def test_alert_counts_not_double_counted(self):
        self.logger.start_trip(label="AlertCountTest", trip_id="alert_check_01")
        self.logger.log_step({
            "speed": 50.0,
            "warning": {"level": "danger", "direction": "front", "dist": 2.5, "ttc": 0.7},
        })
        self.logger.log_step({
            "speed": 45.0,
            "warning": {"level": "danger", "direction": "rear", "dist": 2.0, "ttc": 0.9},
        })
        self.logger.log_step({
            "speed": 40.0,
            "warning": {"level": "warning", "direction": "left", "dist": 4.2, "ttc": 1.6},
        })
        self.logger.log_step({
            "speed": 38.0,
            "warning": {"level": "none", "direction": "none"},
        })

        live_status = self.logger.get_status()
        self.assertEqual(live_status["fcw_alerts"], 1)
        self.assertEqual(live_status["bsd_alerts"], 1)
        self.assertEqual(live_status["rcw_alerts"], 1)
        self.assertEqual(live_status["danger_alerts"], 2)
        self.assertEqual(live_status["events_count"], 3)
        self.assertEqual(live_status["total_alerts"], 3)

        summary = self.logger.stop_trip()
        self.assertEqual(summary["fcw_alerts"], 1)
        self.assertEqual(summary["bsd_alerts"], 1)
        self.assertEqual(summary["rcw_alerts"], 1)
        self.assertEqual(summary["danger_alerts"], 2)
        self.assertEqual(summary["events_fcw"], 1)
        self.assertEqual(summary["events_bsd"], 1)
        self.assertEqual(summary["events_rcw"], 1)
        self.assertEqual(summary["events_danger"], 2)
        self.assertEqual(summary["total_alerts"], 3)

    def test_zero_fps_and_latency_when_no_positive_samples(self):
        self.logger.start_trip(label="EmptyFpsTest", trip_id="no_fps_01")
        self.logger.log_step({"speed": 0.0, "fps": 0.0})
        summary = self.logger.stop_trip()

        self.assertEqual(summary["avg_fps"], 0.0)
        self.assertEqual(summary["avg_latency_ms"], 0.0)

        with open(summary["thesis_report_path"], "r", encoding="utf-8") as f:
            report_text = f.read()
        self.assertIn("0.0 FPS", report_text)
        self.assertIn("0.0 ms", report_text)
        self.assertNotIn("22.4 FPS", report_text)
        self.assertNotIn("44.6 ms", report_text)

    def test_list_trips_discovers_custom_csv_names(self):
        self.logger.start_trip(label="CustomA", trip_id="naturalistic_r1_001")
        self.logger.stop_trip()
        self.logger.start_trip(label="StdB", trip_id="trip_20261226_000001")
        self.logger.stop_trip()

        # Non-CSV file and directory ending in .csv must be ignored.
        with open(os.path.join(self.tmpdir.name, "notes.txt"), "w", encoding="utf-8") as f:
            f.write("ignore me")
        os.makedirs(os.path.join(self.tmpdir.name, "fake_dir.csv"))

        names = [item["name"] for item in self.logger.list_trips()]
        self.assertIn("naturalistic_r1_001.csv", names)
        self.assertIn("trip_20261226_000001.csv", names)
        self.assertNotIn("notes.txt", names)
        self.assertNotIn("fake_dir.csv", names)


if __name__ == "__main__":
    unittest.main()
