import glob
import json
import os
import sys
import tempfile
import unittest

# Add root to path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config_loader import load_config
from main_controller import MainController


class TestConfig(unittest.TestCase):
    def test_load_defaults(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            missing_path = os.path.join(tmpdir, "non_existent_config.json")
            config = load_config(missing_path)
            self.assertEqual(config["network"]["udp_port"], 5005)

    def test_custom_config(self):
        custom_data = {
            "network": {
                "udp_port": 9999
            },
            "thresholds": {
                "danger_dist": 1.0
            }
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, "config.json")
            with open(cfg_path, "w", encoding="utf-8") as f:
                json.dump(custom_data, f)

            config = load_config(cfg_path)
            self.assertEqual(config["network"]["udp_port"], 9999)
            self.assertEqual(config["thresholds"]["danger_dist"], 1.0)
            # Check default value preservation
            self.assertEqual(config["network"]["broadcast_ip"], "255.255.255.255")

    def test_main_controller_init(self):
        samples = glob.glob("sample_videos/*.mp4")
        if not samples:
            self.skipTest("No sample videos found for test")

        valid_video = os.path.abspath(samples[0])
        custom_data = {
            "vision": {
                "source": None,
                "model_path": "yolov8n.pt",
                "device": "cpu",
                "focal_length": 800,
                "conf_threshold": 0.25
            },
            "system": {
                "hud_timeout": 10.0
            }
        }
        orig_cwd = os.getcwd()
        controller = None
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, "config.json")
            with open(cfg_path, "w", encoding="utf-8") as f:
                json.dump(custom_data, f)

            try:
                os.chdir(tmpdir)
                controller = MainController(video_source=valid_video)
                self.assertEqual(controller.hud_timeout, 10.0)
            finally:
                os.chdir(orig_cwd)
                if controller is not None:
                    controller.reader_rear.stop()
                    if getattr(controller, "reader_front", None):
                        controller.reader_front.stop()
                    controller.bt_server.stop()
                    controller.executor.shutdown()
                    controller.trip_logger.cleanup()
                    if hasattr(controller, "recorder"):
                        controller.recorder.cleanup()
                    controller.udp_listener.stop()
                    controller.udp_broadcaster.close()


if __name__ == "__main__":
    unittest.main()
