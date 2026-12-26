import hashlib
import io
import os
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from tools import visor_deploy


class TestVisorDeploy(unittest.TestCase):
    def test_manifest_files_exist(self):
        manifest = visor_deploy.load_manifest()
        self.assertIn("pi5", manifest["targets"])
        self.assertIn("pizero", manifest["targets"])
        for target in ("pi5", "pizero"):
            cfg = manifest["targets"][target]
            self.assertTrue((REPO_ROOT / cfg["service_file"]).is_file(), f"Missing {cfg['service_file']}")
            files = visor_deploy.resolve_files(manifest, target, with_models=False, install_service=True)
            for rel in files:
                self.assertTrue((REPO_ROOT / rel).is_file(), f"Missing {rel} for target {target}")

    def test_build_tar_gz_posix_and_sha256(self):
        manifest = visor_deploy.load_manifest()
        files = visor_deploy.resolve_files(manifest, "pizero", with_models=False, install_service=True)
        tar_bytes, sha_map = visor_deploy.build_tar_gz_bytes(REPO_ROOT, files)

        self.assertGreater(len(tar_bytes), 0)
        self.assertEqual(set(sha_map.keys()), set(files))

        with tempfile.TemporaryDirectory(prefix="visor_deploy_test_") as tmp:
            with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r:gz") as tf:
                names = tf.getnames()
                for n in names:
                    self.assertNotIn("\\", n)
                tf.extractall(tmp, filter="data")
            for rel, expected_sha in sha_map.items():
                extracted = Path(tmp) / rel
                self.assertTrue(extracted.is_file())
                actual_sha = hashlib.sha256(extracted.read_bytes()).hexdigest()
                self.assertEqual(actual_sha, expected_sha)

    def test_dry_run_exits_zero(self):
        rc = visor_deploy.main(["--target", "all", "--code-only", "--dry-run"])
        self.assertEqual(rc, 0)

    def test_proxy_jump_ssh_cmd_has_no_tty_flag(self):
        cmd = visor_deploy.build_ssh_cmd(
            user="visor_hud",
            host="192.168.4.60",
            remote_cmd="echo ok",
            timeout=3,
            relay_jump="pi5@192.168.4.1",
        )
        self.assertNotIn("-t", cmd)
        self.assertIn("-J", cmd)
        self.assertIn("pi5@192.168.4.1", cmd)
        self.assertIn("BatchMode=yes", cmd)
        self.assertEqual(cmd[-2], "visor_hud@192.168.4.60")


if __name__ == "__main__":
    unittest.main()
