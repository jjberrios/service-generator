"""reconcile_specs.py in sparx-only mode with target-local evidence (no whole-export semantic units), executed through runner-equivalent
sandbox links. Synthetic repository only; the consistency gate guard is patched (it is covered by the service-workspace suites)."""
from pathlib import Path
import hashlib
import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

import yaml

SKILLS = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SKILLS / 'reconcile-service-spec' / 'scripts'))
sys.path.insert(0, str(SKILLS / 'service-workspace' / 'scripts'))
import reconcile_specs as rs  # noqa: E402
import sandbox_paths as sp  # noqa: E402
import consistency_gate  # noqa: E402,F401  (puts the audit/parse script roots on sys.path, as in the runner)
import sparx_only  # noqa: E402
import workspace as wsm  # noqa: E402
from sparx_attachments import inventory  # noqa: E402

SERVICE = 'example-service'
PAGE = 'input/sparx/service.htm'
KEY = 'page-sha256-0001'


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class SparxOnlyReconcileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name).resolve()
        (self.repo / 'input/sparx/js/data').mkdir(parents=True)
        (self.repo / PAGE).write_text('<p>Documented operation</p><p>Validate the mandatory fields of the request</p>', encoding='utf-8')
        self.ws = self.repo / '.factory/services' / SERVICE
        (self.ws / 'consistency').mkdir(parents=True)
        authority = {'kind': 'sparx-target-authority', 'contractMode': 'sparx-only', 'target': {'name': SERVICE, 'sourceRoot': 'input/sparx'},
                     'selection': {'status': 'resolved', 'authoritativeBranchRootId': '0.1'}, 'hierarchySources': {'tocFiles': {}},
                     'branches': [{'branchRootId': '0.1', 'service': {'page': 'service.htm'}, 'operations': [{'method': 'GET', 'path': '/x'}]}]}
        self.dump('service-generation-state.yml', {'targetService': SERVICE, 'inputs': {'contractMode': 'sparx-only'}})
        self.dump('sparx-target-authority.yml', authority)
        self.dump('sparx-attachments.yml', inventory(self.repo, self.repo / 'input/sparx', [PAGE]))
        op = {'method': 'GET', 'path': '/x', 'operationId': 'getX', 'parameters': {}, 'requestBody': None,
              'responses': {'200': {'description': 'documented'}}, 'security': [], 'lifecycle': {'disposition': 'active', 'state': 'ACTIVE'}}
        citation = {'path': PAGE, 'sha256': sha((self.repo / PAGE).read_bytes()), 'locator': 'paragraph 1', 'quote': 'Documented operation'}
        self.dump('sparx-http-contract.yml', {'kind': 'sparx-http-contract', 'targetService': SERVICE, 'operations': [op],
                                              'claims': {p: citation for p in sparx_only.leaf_paths([op], '/operations')}, 'unresolved': []})
        self.dump('sparx-authoritative-endpoint-detail.yml', {'version': 1, 'kind': 'sparx-authoritative-endpoint-detail',
                                                              'operations': [{'activities': [{'activity': {'pageEvidenceKey': KEY}}]}]})
        self.dump('rest-orchestration-ir.yml', {'sourceBindings': [{'id': 'S1', 'path': PAGE, 'sha256': sha((self.repo / PAGE).read_bytes())}]})
        self.sparx = {'version': 1, 'kind': 'sparx-spec', 'contractMode': 'sparx-only',
                      'authority': {'detailSha256': sha((self.ws / 'sparx-authoritative-endpoint-detail.yml').read_bytes())},
                      'active': {'operations': [{'method': 'GET', 'path': '/x', 'operationId': 'getX', 'evidenceIds': [KEY], 'confidenceClass': 'explicit',
                                                 'steps': [{'id': 'a1', 'evidence': ['S1#Validate the mandatory fields of the request']}]}]},
                      'traceability': {'evidenceUsed': [KEY], 'sourceUnits': [], 'lifecycleStates': []},
                      'inactive': {'operations': []}, 'unresolved': {'conflicts': [], 'ambiguities': [], 'missingEvidence': []},
                      'knownLimitations': ['L-1: documented limitation kept visible']}
        self.dump('sparx-spec.yml', self.sparx)

    def dump(self, name, doc):
        (self.ws / name).write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True), encoding='utf-8')

    def run_reconcile(self):
        """Same layout as workspace.run_script: cwd is a sandbox whose entries are links to the workspace and repository roots."""
        box = self.repo / '.factory/.sandboxes' / SERVICE / 'run'
        box.mkdir(parents=True)
        for name, target in (('.factory', self.ws), ('input', self.repo / 'input')):
            wsm.make_link(box / name, target)
        cwd, out, err = os.getcwd(), io.StringIO(), io.StringIO()
        try:
            os.chdir(box)
            with patch.object(rs, '_enforce_consistency_gate', return_value=None), patch.object(sys, 'argv', ['reconcile_specs.py']), \
                    redirect_stdout(out), redirect_stderr(err):
                code = rs.main()
        finally:
            os.chdir(cwd)
            wsm.drop_sandbox(box)
        return code, err.getvalue()

    def test_target_local_reconciliation_through_sandbox_links(self):
        code, err = self.run_reconcile()
        self.assertEqual(code, 0, err)
        spec = yaml.safe_load((self.ws / 'service-spec.yml').read_bytes())
        self.assertEqual(spec['service']['contractMode'], 'sparx-only')
        self.assertEqual(spec['service']['name'], SERVICE)
        self.assertIn('sparxContract', spec['sources'])
        self.assertNotIn('openapi', spec['sources'])
        self.assertEqual(spec['operations'][0]['behavior']['matchStatus'], 'matched')
        trace = spec['traceability']['sparx']
        self.assertEqual(trace['evidenceModel'], 'target-local-endpoint-detail')
        self.assertEqual(trace['literalEvidence']['citations'], 1)
        self.assertEqual(spec['knownLimitations'], ['L-1: documented limitation kept visible'])
        self.assertTrue(spec['readiness']['implementationReady'])

    def test_citation_outside_the_target_local_detail_blocks(self):
        self.sparx['active']['operations'][0]['evidenceIds'] = ['page-sha256-foreign']
        self.dump('sparx-spec.yml', self.sparx)
        code, err = self.run_reconcile()
        self.assertEqual(code, 2)
        self.assertIn('page-sha256-foreign', err)

    def test_ungrounded_literal_blocks(self):
        self.sparx['active']['operations'][0]['steps'][0]['evidence'] = ['S1#retry three times with exponential backoff']
        self.dump('sparx-spec.yml', self.sparx)
        code, err = self.run_reconcile()
        self.assertEqual(code, 2)
        self.assertIn('not found in S1', err)

    def test_stale_detail_binding_blocks(self):
        self.sparx['authority']['detailSha256'] = '0' * 64
        self.dump('sparx-spec.yml', self.sparx)
        code, err = self.run_reconcile()
        self.assertEqual(code, 2)
        self.assertIn('detailSha256', err)

    def test_binding_outside_the_attachment_closure_blocks(self):
        (self.repo / 'input/sparx/other.htm').write_text('<p>Validate the mandatory fields of the request</p>', encoding='utf-8')
        self.dump('rest-orchestration-ir.yml', {'sourceBindings': [{'id': 'S1', 'path': 'input/sparx/other.htm',
                                                                    'sha256': sha((self.repo / 'input/sparx/other.htm').read_bytes())}]})
        code, err = self.run_reconcile()
        self.assertEqual(code, 2)
        self.assertIn('attachment closure', err)

    def test_safe_read_yaml_keeps_rejecting_escapes(self):
        outside = self.repo.parent / (self.repo.name + '-outside.yml')
        outside.write_text('a: 1', encoding='utf-8')
        self.addCleanup(outside.unlink)
        with self.assertRaises(rs.ReconciliationFailure):
            rs.safe_read_yaml(outside, yaml, self.repo)
        self.assertFalse(sp.contained(outside, self.repo))


if __name__ == '__main__':
    unittest.main()
