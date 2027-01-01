import hashlib
import unittest
import shutil
import tempfile
from pathlib import Path
from unittest.mock import patch
import mirror_public_data as mirror

class MirrorPolicyTests(unittest.TestCase):
    def test_dynamic_release_paths(self):
        for path in (
            "models/9b34dd83fbca/sunlight-bus.glb",
            "models/eta/20270101-split-travel-p50-v4/serving.json",
            "models/eta/20270101-split-travel-p50-v4/run-model.json",
            "road-eta/20270101-59c72ece0f66/road_model_v2.json.gz",
            "corridor-baseline/corridor_historical_20270101-6cafaec422cf.json",
            "lrt/lrt-trips-mon_thu.json",
            "route_polylines_20270101_abcdef.manifest.json",
        ):
            self.assertTrue(mirror.allowed("cdn", path), path)

    def test_unreviewed_or_private_paths_not_published(self):
        for path in (
            "raw_logs/a.json", "deep_scan/trip.json", "other/new.json", "scripts/run.py",
            "models/raw_logs/oops.json", "models/eta/20270101/raw-observations.json",
            "road-eta/private/manifest.json", "lrt/credentials.json", "models/token.json",
            "models/../../escape.json", "/etc/secret.json",
        ):
            self.assertFalse(mirror.allowed("cdn", path), path)
        self.assertFalse(mirror.allowed("bus", "raw_logs/day.json"))
        self.assertFalse(mirror.allowed("dsat", "deep_scan/day.json"))

    def test_old_sources_are_explicitly_allowlisted(self):
        self.assertTrue(mirror.allowed("dsat", "dsat-data/BUS_POLE.csv"))
        self.assertTrue(mirror.allowed("dsat", "route-metadata.json"))
        self.assertTrue(mirror.allowed("bus", "segment_times.json"))
        self.assertFalse(mirror.allowed("dsat", "colab/01_raw_logs_to_training.ipynb"))

    def test_git_blob_integrity_and_json_format(self):
        path = "route-metadata.json"
        data = b'{"route":"3"}'
        meta = {path: {"size": len(data), "sha": mirror.git_blob_sha(data)}}
        mirror.verify_data("cdn", "unused", meta, {path: data})
        with self.assertRaisesRegex(ValueError, "Git blob integrity"):
            mirror.verify_data("cdn", "unused", meta, {path: b'{"route":"4"}'})
        bad = b'broken json'
        meta = {path: {"size": len(bad), "sha": mirror.git_blob_sha(bad)}}
        with self.assertRaisesRegex(ValueError, "invalid JSON"):
            mirror.verify_data("cdn", "unused", meta, {path: bad})

    def test_frozen_snapshot_has_no_network_dependency(self):
        with patch.object(mirror, "http", side_effect=AssertionError("unexpected network")), patch.object(mirror, "api_json", side_effect=AssertionError("unexpected API")):
            pin, blobs, files = mirror.read_frozen_dsat()
        self.assertEqual(pin, mirror.FROZEN_DSAT_COMMIT)
        self.assertEqual(set(files), mirror.DSAT_FILES)
        self.assertEqual(len(blobs), 6)
        with self.assertRaisesRegex(ValueError, "local-only"):
            mirror.get_tree("dsat", None)
        with self.assertRaisesRegex(ValueError, "local-only"):
            mirror.read_archive("dsat", pin, blobs, None)

    def test_frozen_snapshot_tamper_and_unexpected_file_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            snap = Path(tmp) / "dsat"
            shutil.copytree(mirror.FROZEN_DSAT_DIR, snap)
            with (snap / "route-metadata.json").open("ab") as f:
                f.write(b" ")
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                mirror.read_frozen_dsat(snap)
            shutil.copy2(mirror.FROZEN_DSAT_DIR / "route-metadata.json", snap / "route-metadata.json")
            (snap / "extra.json").write_text("{}")
            with self.assertRaisesRegex(ValueError, "unexpected file"):
                mirror.read_frozen_dsat(snap)

    def test_live_manifest_contract_requires_https_redirect(self):
        workflow = (Path(__file__).resolve().parent.parent / ".github/workflows/mirror-public-data.yml").read_text()
        self.assertIn("--proto '=https' --proto-redir '=https'", workflow)
        self.assertIn("Live manifest could not be verified over trusted HTTPS", workflow)

if __name__ == "__main__":
    unittest.main()
