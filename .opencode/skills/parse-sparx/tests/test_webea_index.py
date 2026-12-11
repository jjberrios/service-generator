import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from index_sparx import evidence_id, evidence_page_key
from webea_index import build_webea_index


class WebeaIndexTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.repo = Path(directory.name).resolve()
        self.root = self.repo / "input/sparx/svc/snapshot"
        (self.root / "elements").mkdir(parents=True)
        self.file = self.root / "elements/service.json"
        service = {"guid": "Ab", "name": "svc", "stereotype": "Servicio", "notes": "Literal",
                   "relationships": [{"type": "Dependency", "targetGuid": "missing"}]}
        self.file.write_text(json.dumps(json.dumps(service)), encoding="utf-8")
        self.manifest = {
            "service": "svc", "resolution": {"guid": "{AB}", "method": "elements", "path": "P / svc"},
            "elements": [{"guid": "Ab", "file": "elements/service.json",
                          "sha256": hashlib.sha256(self.file.read_bytes()).hexdigest()}],
        }
        self.write_manifest()

    def write_manifest(self):
        (self.root / "manifest.json").write_text(json.dumps(self.manifest), encoding="utf-8")

    def index(self):
        return build_webea_index(self.root, self.repo, evidence_page_key, evidence_id)

    def test_index_preserves_original_locator_without_inferring_containment(self):
        index = self.index()
        self.assertEqual(index, self.index())
        page = index["pages"][0]
        self.assertEqual(page["textBlocks"][0]["locator"], "/notes")
        self.assertEqual(page["textBlocks"][0]["text"], "Literal")
        self.assertFalse(page["links"][0]["resolved"])
        self.assertEqual(index["relationships"], [])
        self.assertIsInstance(json.loads(self.file.read_bytes()), str)

    def test_rejects_tampering(self):
        self.file.write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            self.index()

    def test_rejects_escaping_path(self):
        self.manifest["elements"][0]["file"] = "elements/../../outside.json"
        self.write_manifest()
        with self.assertRaisesRegex(ValueError, "invalid snapshot path"):
            self.index()


if __name__ == "__main__":
    unittest.main()
