"""Explicit target/Sparx «Servicio» name alias: recorded only on a user instruction, bound to the exact Sparx element; never inferred."""
from pathlib import Path
import hashlib
import subprocess
import sys
import tempfile
import unittest

import yaml

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import consistency_gate as gate  # noqa: E402
import service_identity  # noqa: E402
import sparx_only  # noqa: E402
import workspace as wsm  # noqa: E402
from sparx_attachments import inventory  # noqa: E402

TARGET = 'dom-sample-service'
SPARX = 'sample-service'
STATEMENT = 'usa el nombre de dom-sample-service para este servicio'
ELEMENT = {'name': SPARX, 'guid': '{GUID-1}', 'page': 'service.htm'}


class AliasTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name).resolve()
        self.root = self.repo / 'input/sparx'
        (self.root / 'js/data').mkdir(parents=True)
        self.page = 'input/sparx/service.htm'
        (self.repo / self.page).write_text('<p>Documented operation</p>', encoding='utf-8')
        self.ws = self.repo / '.factory/services' / TARGET
        (self.ws / 'consistency').mkdir(parents=True)
        self.authority = {'kind': 'sparx-target-authority', 'contractMode': 'sparx-only',
                          'target': {'name': SPARX, 'sourceRoot': 'input/sparx'},
                          'selection': {'status': 'resolved', 'authoritativeBranchRootId': '0.1'},
                          'hierarchySources': {'tocFiles': {}},
                          'branches': [{'branchRootId': '0.1', 'service': dict(ELEMENT, stereotype='Servicio'),
                                        'operations': [{'method': 'GET', 'path': '/x'}]}]}
        self.state = {'schemaVersion': 1, 'targetService': TARGET, 'inputs': {'contractMode': 'sparx-only'}}
        self.dump('service-generation-state.yml', self.state)
        self.dump('sparx-target-authority.yml', self.authority)
        self.dump('sparx-attachments.yml', inventory(self.repo, self.root, [self.page]))
        op = {'method': 'GET', 'path': '/x', 'operationId': 'getX', 'parameters': {}, 'requestBody': None,
              'responses': {'200': {'description': 'documented'}}, 'security': [],
              'lifecycle': {'disposition': 'active', 'state': 'ACTIVE'}}
        citation = {'path': self.page, 'sha256': self.sha(self.repo / self.page), 'locator': 'paragraph 1', 'quote': 'Documented operation'}
        self.dump('sparx-http-contract.yml', {'kind': 'sparx-http-contract', 'targetService': TARGET, 'operations': [op],
                                              'claims': {p: citation for p in sparx_only.leaf_paths([op], '/operations')}, 'unresolved': []})
        self.dump('sparx-spec.yml', {'unresolved': {}})
        self.dump('sparx-authoritative-endpoint-detail.yml', {})

    def dump(self, name, obj):
        (self.ws / name).write_text(yaml.safe_dump(obj, sort_keys=False, allow_unicode=True), encoding='utf-8')

    @staticmethod
    def sha(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def evaluate(self):
        return gate.current_decision(self.ws, self.repo, TARGET, review_decisions=False)

    def review(self):
        names = ('sparx-http-contract.yml', 'sparx-target-authority.yml', 'sparx-authoritative-endpoint-detail.yml', 'sparx-spec.yml', 'sparx-attachments.yml')
        self.dump('consistency/sparx-only-review.yml', {'reviewed': True, 'reviewedBy': 'semantic reviewer',
                  'reviewedAgainst': {n: self.sha(self.ws / n) for n in names}, 'findings': []})

    def record(self, statement=STATEMENT, alias=SPARX):
        return service_identity.record(wsm.Workspace(self.repo, TARGET), alias, statement, 'agent on user instruction',
                                       yaml.safe_load((self.ws / 'sparx-target-authority.yml').read_bytes()))

    def test_without_alias_a_different_sparx_name_blocks(self):
        result = self.evaluate()
        self.assertEqual(result['status'], gate.BLOCKED)
        self.assertIn('declare an explicit inputs.sparxServiceName alias', result['problems'][0])

    def test_no_fuzzy_matching_even_for_near_names(self):
        self.authority['target']['name'] = 'dom-sample-service '.strip().upper()
        self.dump('sparx-target-authority.yml', self.authority)
        self.assertEqual(self.evaluate()['status'], gate.BLOCKED)

    def test_recorded_alias_reaches_semantic_review_and_binds_the_evaluation_hash(self):
        state = self.record()
        self.assertEqual(state['inputs']['sparxServiceName'], SPARX)
        self.assertEqual(state['inputs']['sparxServiceNameProvenance']['sparxElement'], ELEMENT)
        self.assertEqual(state['inputs']['sparxServiceNameProvenance']['statement'], STATEMENT)
        self.assertNotIn('consistencyGate', state)
        self.assertEqual(self.evaluate()['status'], gate.SEMANTIC_REVIEW_PENDING)
        self.review()
        result = self.evaluate()
        self.assertEqual(result['status'], gate.AWAITING_AUTHORIZATION)
        bound = result['evaluationHash']
        state['inputs']['sparxServiceNameProvenance']['statement'] = STATEMENT + ' (edited)'
        self.dump('service-generation-state.yml', state)
        self.assertNotEqual(self.evaluate()['evaluationHash'], bound)

    def test_alias_bound_to_another_element_blocks(self):
        self.record()
        self.authority['branches'][0]['service']['guid'] = '{OTHER}'
        self.dump('sparx-target-authority.yml', self.authority)
        self.assertEqual(self.evaluate()['status'], gate.BLOCKED)

    def test_alias_requires_a_statement_naming_the_target_or_element(self):
        with self.assertRaises(service_identity.AliasError):
            self.record(statement='ok, continue')
        with self.assertRaises(service_identity.AliasError):
            self.record(alias='unrelated-name')
        self.assertNotIn('sparxServiceName', yaml.safe_load((self.ws / 'service-generation-state.yml').read_bytes())['inputs'])

    def test_hand_written_alias_without_provenance_blocks(self):
        self.state['inputs']['sparxServiceName'] = SPARX
        self.dump('service-generation-state.yml', self.state)
        self.assertEqual(self.evaluate()['status'], gate.BLOCKED)

    def test_existing_workspaces_without_alias_keep_their_hash(self):
        self.assertEqual(service_identity.digest_fields(self.state, TARGET), {})
        self.assertEqual(service_identity.sparx_name(self.state, TARGET), TARGET)

    def test_cli_records_only_the_alias(self):
        script = SCRIPTS / 'workspace_cli.py'
        done = subprocess.run([sys.executable, '-B', str(script), 'set-sparx-alias', TARGET, '--sparx-name', SPARX, '--statement', STATEMENT,
                               '--recorded-by', 'agent'], cwd=self.repo, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        state = yaml.safe_load((self.ws / 'service-generation-state.yml').read_bytes())
        self.assertEqual(set(state) - {'inputs'}, {'schemaVersion', 'targetService'})
        bad = subprocess.run([sys.executable, '-B', str(script), 'set-sparx-alias', TARGET, '--sparx-name', 'other', '--statement', STATEMENT,
                              '--recorded-by', 'agent'], cwd=self.repo, capture_output=True, text=True)
        self.assertEqual(bad.returncode, 3)


if __name__ == '__main__':
    unittest.main()
