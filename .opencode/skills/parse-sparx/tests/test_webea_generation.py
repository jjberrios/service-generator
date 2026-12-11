import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from uuid import UUID

import yaml

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import webea_generation as web
import webea_snapshot as snapshot


def identifier(number):
    return str(UUID(int=number))


class WebeaGenerationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name).resolve()
        self.capture = self.repo / "input/sparx/demo/snapshot"
        (self.capture / "elements").mkdir(parents=True)
        (self.capture / "documents").mkdir()
        self.doc = b'<table><tr><td>Tipo</td><td>DB</td></tr><tr><td>Nombre</td><td>prueba</td></tr></table>'
        (self.capture / "documents/step.html").write_bytes(self.doc)
        self.url = "http://webea.test:81/index.php?m=1"
        self.activity = self.element(5, 4, "Consultar", "Activity", attachments=[
            {"name": "Definición", "kind": "linked-document", "file": "documents/step.html"},
        ], status="Aprobado", relationships=[{
            "target": "Fin", "targetGuid": identifier(6), "connection": "SequenceFlow",
            "direction": "outgoing", "observedDirection": "source: Consultar; target: Fin", "label": "OK",
        }])
        entries = [
            self.element(3, 2, "Demo", "Servicio"), self.element(4, 3, "GET-/api/demo", "Método"),
            self.activity, self.element(6, 4, "Fin", "EndEvent"),
        ]
        metadata = {
            "baseUrl": self.url, "service": "demo", "elements": entries,
            "resolution": {"method": "packages", "guid": identifier(3), "path": "ARQ / Integración",
                           "architecture": "ARQ", "architectureGuid": identifier(1),
                           "packages": [{"guid": identifier(1), "name": "ARQ"},
                                        {"guid": identifier(2), "name": "5. Arquitectura de Integración"}]},
        }
        (self.capture / "capture.json").write_text(json.dumps(metadata), encoding="utf-8")
        self.assertEqual(snapshot.build(self.capture)[0], [])
        self.inputs = {"sparx": "input/sparx/demo/snapshot", "webea": {"baseUrl": self.url, "architecture": "ARQ"}}

    def element(self, number, parent, name, stereotype, **values):
        key = identifier(number)
        relative = f"elements/{key}.json"
        (self.capture / relative).write_text(json.dumps({
            "guid": key, "parentGuid": identifier(parent), "name": name, "type": "Activity",
            "stereotype": stereotype, "attachmentsReviewed": True, "attachments": [], **values,
        }), encoding="utf-8")
        return {"guid": key, "file": relative}

    def run_stage(self, script, *args):
        result = subprocess.run([sys.executable, "-B", str(SCRIPTS / script), *map(str, args)],
                                cwd=self.repo, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))

    def test_web_only_source_extracts_authority_detail_and_original_attachment(self):
        _, view = web.write_projection(self.capture)
        source = web.workspace_source(self.repo, "demo", self.inputs)
        authority_path = "authority.yml"
        self.run_stage("resolve_target_authority.py", source, authority_path, "--target", "demo", "--sparx-only")
        authority = yaml.safe_load((self.repo / authority_path).read_bytes())
        branch, = authority["branches"]
        self.assertEqual(authority["selection"]["status"], "resolved")
        operation, = branch["operations"]
        self.assertEqual((operation["method"], operation["path"]), ("GET", "/api/demo"))
        self.run_stage("build_authoritative_endpoint_detail.py", "--source-root", source, "--authority", authority_path,
                       "--output", "detail.yml", "--nonauthoritative-output", "other.yml")
        detail = yaml.safe_load((self.repo / "detail.yml").read_bytes())
        activity, = detail["operations"][0]["activities"]
        self.assertEqual(activity["activity"]["status"], "Aprobado")
        self.assertEqual(activity["activity"]["uuid"], identifier(5))
        self.assertEqual((self.repo / activity["embeddedLinkdoc"]["resolvedFile"]).read_bytes(), self.doc)
        inventory = yaml.safe_load((self.repo / "sparx-attachments.yml").read_bytes())
        self.assertEqual(inventory["documents"][0]["status"], "extracted")
        self.run_stage("extract_process_sequence.py", "--source-root", source, "--authority", authority_path,
                       "--output", "sequence.yml")
        sequence = yaml.safe_load((self.repo / "sequence.yml").read_bytes())
        edge, = sequence["operations"][0]["edges"]
        self.assertEqual((edge["fromName"], edge["toName"], edge["label"]), ("Consultar", "Fin", "OK"))
        self.assertEqual(web.write_projection(self.capture)[1], view)

    def test_web_source_matches_supplied_openapi(self):
        web.write_projection(self.capture)
        source = web.workspace_source(self.repo, "demo", self.inputs)
        openapi = {"operations": [{"method": "GET", "path": "/api/demo", "operationId": "query"}]}
        (self.repo / "openapi.yml").write_text(yaml.safe_dump(openapi), encoding="utf-8")
        self.run_stage("resolve_target_authority.py", source, "authority.yml", "--target", "demo",
                       "--openapi", "openapi.yml")
        authority = yaml.safe_load((self.repo / "authority.yml").read_bytes())
        operation, = authority["branches"][0]["operations"]
        self.assertEqual(operation["operationId"], "query")
        self.assertTrue(operation["methodOwner"]["isTargetService"])

    def test_modified_capture_and_different_model_fail_closed(self):
        _, view = web.write_projection(self.capture)
        with self.assertRaisesRegex(ValueError, "another service or model URL"):
            web.workspace_source(self.repo, "demo", {**self.inputs, "webea": {"baseUrl": "http://other.test"}})
        (self.capture / "documents/step.html").write_text("modified", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            web.workspace_source(self.repo, "demo", self.inputs)
        self.assertEqual(snapshot.build(self.capture)[0], [])
        with self.assertRaisesRegex(ValueError, "missing file"):
            web.workspace_source(self.repo, "demo", self.inputs)
        _, updated = web.write_projection(self.capture)
        self.assertNotEqual(updated, view)
        self.assertEqual(web.verify_projection(self.capture)[1], updated)

    def test_unavailable_attachment_blocks_projection(self):
        self.element(5, 4, "Consultar", "Activity", attachments=[{"name": "Documento ausente"}])
        self.assertEqual(snapshot.build(self.capture)[0], [])
        with self.assertRaisesRegex(ValueError, "Documento ausente"):
            web.write_projection(self.capture)

    def test_foreign_sequence_endpoint_requires_manifested_scope_and_connector_proof(self):
        external = identifier(7)
        connector = identifier(8)
        path = self.capture / self.activity["file"]
        activity = json.loads(path.read_bytes())
        activity["relationships"].append({
            "target": "Fin", "targetGuid": external, "connection": "SequenceFlow",
            "connectorGuid": connector, "direction": "incoming", "observedDirection": "Incoming",
            "observedConnector": {"guid": connector, "stereotype": "SequenceFlow",
                                  "source": {"guid": external}, "target": {"guid": identifier(5)}},
        })
        path.write_text(json.dumps(activity), encoding="utf-8")
        self.assertEqual(snapshot.build(self.capture)[0], [])
        with self.assertRaisesRegex(ValueError, "uncaptured endpoint"):
            web.write_projection(self.capture)
        scope = self.capture / "scope-endpoint-foreign.json"
        scope.write_text(json.dumps({
            "actualGuid": external, "expectedGuid": external, "name": "Fin",
            "breadcrumb": [{"name": "Other service", "guid": identifier(9)}, {"name": "Fin", "guid": external}],
        }), encoding="utf-8")
        self.assertEqual(snapshot.build(self.capture)[0], [])
        _, view = web.write_projection(self.capture)
        page = (view / f"EARoot/target/{identifier(5)}.htm").read_text(encoding="utf-8")
        self.assertIn("WebEA out-of-scope SequenceFlow GUID", page)
        self.assertIn("scope-endpoint-foreign.json", page)
        self.assertEqual(page.count("WebEA SequenceFlow target GUID"), 1)
        scope.write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "scope evidence hash mismatch"):
            web.verify_projection(self.capture)

    def test_web_sequence_keeps_explicit_gateway(self):
        path = self.capture / self.activity["file"]
        activity = json.loads(path.read_bytes())
        activity["relationships"][0].update(target="¿Válido?", targetGuid=identifier(7), label="")
        path.write_text(json.dumps(activity), encoding="utf-8")
        gateway = self.element(7, 4, "¿Válido?", "Gateway", relationships=[{
            "target": "Fin", "targetGuid": identifier(6), "connection": "SequenceFlow",
            "direction": "outgoing", "observedDirection": "Outgoing", "label": "Sí",
        }])
        capture_path = self.capture / "capture.json"
        capture = json.loads(capture_path.read_bytes())
        capture["elements"].append(gateway)
        capture_path.write_text(json.dumps(capture), encoding="utf-8")
        self.assertEqual(snapshot.build(self.capture)[0], [])
        _, source = web.write_projection(self.capture)
        self.run_stage("resolve_target_authority.py", source, "authority.yml", "--target", "demo", "--sparx-only")
        self.run_stage("extract_process_sequence.py", "--source-root", source, "--authority", "authority.yml",
                       "--output", "sequence.yml")
        operation, = yaml.safe_load((self.repo / "sequence.yml").read_bytes())["operations"]
        self.assertEqual(operation["unresolvedAmbiguousFlowRows"], [])
        self.assertEqual([(edge["fromRole"], edge["toRole"], edge["label"]) for edge in operation["edges"]],
                         [("activity", "gateway", ""), ("gateway", "endEvent", "Sí")])
