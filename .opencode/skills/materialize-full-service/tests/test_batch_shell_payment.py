"""Synthetic tests of the claro-java-shell-payment batch profile. No reference reads, Maven or remote execution."""
from pathlib import Path
import copy
import sys
import unittest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_batch_shell import BatchShellFixture, REPO
import archetype_contract as ac
import batch_shell_contract as contract
import batch_shell_plan as bp
import batch_shell_materializer as bm
import full_materializer as fm
import profiles

PAYMENT_ARCH = 'archetypes/claro-java-shell-payment/v1.0.0'
BASE = 'src/main/java/pe/com/claro/shell/example/'
EV = ['ea#synthetic transfer flow']


class PaymentFixture(BatchShellFixture):
    ARCH = PAYMENT_ARCH
    # Fixture-only copy of the archetype: the real one stays unapproved/not generation-enabled (human freeze step).
    ARCH_IDENTITY = {'approved': True}

    def setUp(self):
        super().setUp()
        self.cfg['template_parameters']['REST_CLIENT_CLASS'] = 'ExampleHttpClient'
        self.write_cfg()

    def write_cfg(self):
        from test_batch_shell import dump
        dump(self.ws / 'full-planning-input.yml', self.cfg)
        self.review()
        self.authorize()

    def structure_spec(self):
        spec = copy.deepcopy(self.spec)
        spec['batch'] = {'version': 1, 'scope': 'structure-only', 'sourceBindings': spec['batch']['sourceBindings'],
                         'properties': [], 'connections': [], 'steps': [],
                         'omittedBehavior': [{'id': 'flow', 'description': 'Flow is not interpreted yet', 'evidence': EV}],
                         'outcomes': {'generalFailure': 'idt3', 'evidence': EV}}
        spec['readiness'] = {'strictImplementationReady': False, 'functionalCodeGenerationReady': False,
                             'scaffoldImplementationReady': True, 'blockers': ['flow']}
        return spec

    def decrypted_spec(self):
        spec = copy.deepcopy(self.spec)
        for prop in spec['batch']['properties']:
            if prop['field'] in ('USER', 'PASSWORD'):
                prop['secret'] = True
        spec['batch']['connections'][0]['credentialMode'] = 'decrypted-soap'
        return spec


class PaymentProfileTests(PaymentFixture, unittest.TestCase):
    def test_registered_without_changing_the_existing_profile(self):
        cap = ac.CAPABILITIES[ac.BATCH_SHELL_PAYMENT]
        self.assertEqual((cap['inputKind'], cap['templateDialect']), ('batch', '@@TOKEN@@'))
        self.assertIn(ac.BATCH_SHELL, ac.CAPABILITIES)
        self.assertNotEqual(ac.BATCH_SHELL, ac.BATCH_SHELL_PAYMENT)
        self.assertEqual(contract.PROFILE, ac.BATCH_SHELL)
        self.assertEqual(profiles.resolve(yaml.safe_load((self.arch / 'archetype.yml').read_bytes())), ac.BATCH_SHELL_PAYMENT)

    def test_feature_modules_supported_for_this_profile_only(self):
        payment = yaml.safe_load((self.arch / 'archetype.yml').read_bytes())['generation']
        self.assertEqual(contract.features_of(payment), contract.PAYMENT_FEATURES)
        original = yaml.safe_load((REPO / 'archetypes/claro-java-8-shell/v1.0.0/archetype.yml').read_bytes())['generation']
        self.assertNotIn('rest-json-client', contract.features_of(original))

    def test_unapproved_archetype_stays_behind_the_human_freeze_gate(self):
        arch = yaml.safe_load((self.arch / 'archetype.yml').read_bytes())
        arch['identity'].update(approved=False, generationEnabled=False)
        from test_batch_shell import dump
        dump(self.arch / 'archetype.yml', arch)
        with self.assertRaisesRegex(ValueError, 'not approved/enabled'):
            bp.build(self.repo, self.spec, self.cfg)

    def test_deterministic_plan_uses_the_template_without_python_client_or_pom_additions(self):
        self.plan()
        first = (self.ws / 'implementation-plan.yml').read_bytes()
        self.plan()
        self.assertEqual(first, (self.ws / 'implementation-plan.yml').read_bytes())
        plan = yaml.safe_load(first)
        self.assertEqual(plan['plan']['profile'], ac.BATCH_SHELL_PAYMENT)
        self.assertEqual(plan['mavenAdditions'], [])
        paths = {e['path'] for e in plan['files']['generate']}
        self.assertIn(BASE + 'client/ExampleHttpClient.java', paths)
        self.assertEqual(len(paths), 21)
        self.assertEqual(len(plan['files']['generate']), len(paths))
        self.assertIn('config/Example.properties', paths)
        self.assertIn('config/log4j.properties', paths)
        by_path = {e['path']: e['componentType'] for e in plan['files']['generate']}
        self.assertEqual(by_path['config/Example.properties'], 'batch-archetype-template')
        self.assertNotIn('batch-config', by_path.values())
        self.assertFalse([p for p in paths if p.endswith('RestClienteHttp.java')])
        params = yaml.safe_load((self.ws / 'generation-parameters.yml').read_bytes())
        self.assertEqual(params['parameters']['profile'], ac.BATCH_SHELL_PAYMENT)

    def test_rest_client_parameter_is_explicit(self):
        cfg = copy.deepcopy(self.cfg)
        del cfg['template_parameters']['REST_CLIENT_CLASS']
        with self.assertRaises(ValueError):
            bp.build(self.repo, self.spec, cfg)


class PaymentRenderTests(PaymentFixture, unittest.TestCase):
    def test_structure_only_renders_template_and_marks_unresolved_behavior(self):
        plan = bp.build(self.repo, self.structure_spec(), self.cfg)
        rendered = bm.render_project(plan, self.repo)
        for rel in ('client/ExampleHttpClient.java', 'proxy/EbsConsultaClavesWSService.java', 'util/SFTPConnectionManager.java',
                    'exception/SFTPException.java', 'util/Constantes.java'):
            self.assertIn(BASE + rel, rendered)
        self.assertIn('src/main/resources/applicationProxyWS.xml', rendered)
        self.assertIn('src/test/java/pe/com/claro/shell/example/client/ExampleHttpClientTest.java', rendered)
        service = rendered[BASE + 'service/ExampleServiceImpl.java'][1]
        self.assertIn('PENDIENTE', service)
        self.assertNotIn('idf0', service)
        test = rendered['src/test/java/pe/com/claro/shell/example/service/ExampleServiceImplTest.java'][1]
        self.assertNotIn('RunWith', test)
        self.assertNotIn('MockitoJUnitRunner', test)
        readme = rendered['README.MD'][1]
        self.assertIn('flow', readme)
        self.assertIn('rest.connect.timeout.ms', readme)
        self.assertIn('ebsConsultaClavesService-Client', readme)
        self.assertNotIn('{{', readme)
        self.assertNotIn('@@', ''.join(text for _, text in rendered.values()))
        self.assertEqual(plan['mavenAdditions'], [])

    def test_sftp_flow_renders_with_payment_proxy_contract(self):
        plan = bp.build(self.repo, self.decrypted_spec(), self.cfg)
        rendered = bm.render_project(plan, self.repo)
        service = rendered[BASE + 'service/ExampleServiceImpl.java'][1]
        self.assertIn('desencriptarCredenciales(msjTrx,', service)
        self.assertIn('externalProperties.propCodigoAplicacion', service)
        self.assertNotIn('WSException', service)
        self.assertNotIn('wsEbsConsultaClavesWSCodigoAplicacion', service)
        self.assertIn('listarArchivos', service)
        test = rendered['src/test/java/pe/com/claro/shell/example/service/ExampleServiceImplTest.java'][1]
        self.assertNotIn('RunWith', test)
        self.assertIn('mock(SFTPConnectionManager.class)', test)
        props = rendered[BASE + 'util/PropertiesExterno.java'][1]
        self.assertEqual(props.count('public String restReadTimeoutMs;'), 1)
        self.assertIn('public String HOST;', props)
        config = rendered['config/Example.properties'][1]
        self.assertIn('ftp.test.host=<<REQUIRED:ftp.test.host>>', config)
        self.assertEqual(config.count('ftp.test.host='), 1)
        self.assertIn('rest.connect.timeout.ms=<<REQUIRED:rest.connect.timeout.ms>>', config)
        self.assertNotIn('batch-config', {ct for ct, _ in rendered.values()})

    def test_required_properties_include_template_bound_keys(self):
        records = bm.property_records(bp.build(self.repo, self.spec, self.cfg)['batch'], ac.BATCH_SHELL_PAYMENT)
        keys = {r['key'] for r in records}
        self.assertTrue(contract.PAYMENT_KEYS <= keys)
        original = {r['key'] for r in bm.property_records(self.spec['batch'])}
        self.assertFalse(contract.PAYMENT_KEYS & original)

    def test_full_materialization_is_guarded_idempotent_and_valid(self):
        self.plan()
        first = fm.materialize(self.repo, self.service)
        out = self.repo / 'output' / self.service
        manifest = (out / fm.MANIFEST).read_bytes()
        second = fm.materialize(self.repo, self.service)
        self.assertEqual(first['status'], 'complete')
        self.assertEqual(first['profile'], ac.BATCH_SHELL_PAYMENT)
        self.assertEqual(second['written'], [])
        self.assertEqual(manifest, (out / fm.MANIFEST).read_bytes())
        self.assertTrue((out / BASE / 'client/ExampleHttpClient.java').is_file())
        self.assertTrue((out / 'config/Example.properties').is_file())
        self.assertTrue((out / 'config/log4j.properties').is_file())
        self.assertIn('<<REQUIRED:LOG_DIR>>', (out / 'config/log4j.properties').read_text(encoding='utf-8'))
        report = yaml.safe_load((self.ws / 'materialization-report.yml').read_bytes())
        self.assertEqual(list(report['pendingDeploymentParameters']), ['LOG_DIR'])
        self.assertEqual(report['pendingDeploymentParameters']['LOG_DIR']['files'], ['config/log4j.properties'])
        required = yaml.safe_load((self.ws / 'required-properties.yml').read_bytes())
        self.assertIn('LOG_DIR', required['pendingDeploymentParameters'])
        import validate_generated_service as validator
        result = validator.validate(self.repo, self.service)
        self.assertEqual(result['status'], 'passed', result['violations'])

    def test_generated_java_parses_as_java8(self):
        import test_batch_shell as existing
        existing.BatchShellTests.test_all_generated_java_parses_as_java8_without_dependency_resolution(self)

    def test_structure_only_is_reported_incomplete(self):
        from test_batch_shell import dump
        dump(self.ws / 'service-spec.yml', self.structure_spec())
        plan = bp.build(self.repo, self.structure_spec(), self.cfg)
        self.assertFalse(plan['generation']['functionalGenerationReady'])
        self.assertEqual(plan['scope'], 'structure-only')


class PaymentUnsupportedTests(PaymentFixture, unittest.TestCase):
    def assert_stops(self, spec, pattern='batch'):
        with self.assertRaisesRegex(ValueError, pattern):
            bp.build(self.repo, spec, self.cfg)

    def test_incomplete_rest_flow_step_is_an_explicit_error(self):
        spec = copy.deepcopy(self.spec)
        spec['batch']['steps'].insert(1, {'id': 'call', 'kind': 'rest-call', 'evidence': EV})
        self.assert_stops(spec, 'missing fields')

    def test_unknown_flow_step_kinds_are_still_unsupported(self):
        spec = copy.deepcopy(self.spec)
        spec['batch']['steps'].insert(1, {'id': 'mail', 'kind': 'send-mail', 'evidence': EV})
        self.assert_stops(spec, 'unsupported step kind .send-mail.')

    def test_ports_flow_needs_adapters_and_variant_is_unsupported(self):
        features = contract.features_of(yaml.safe_load((self.arch / 'archetype.yml').read_bytes())['generation'])
        for key, value in (('scope', 'ports-flow'), ('variant', 'payment-sync-v1')):
            batch = copy.deepcopy(self.spec['batch'])
            batch[key] = value
            with self.assertRaisesRegex(ValueError, 'unsupported batch IR for this profile'):
                contract.validate(batch, features, ac.BATCH_SHELL_PAYMENT)

    def test_template_bound_property_keys_cannot_be_redeclared(self):
        spec = copy.deepcopy(self.spec)
        spec['batch']['properties'].append({'key': 'rest.connect.timeout.ms', 'field': 'x', 'secret': False, 'evidence': EV})
        self.assert_stops(spec, 'duplicate/invalid property key')
        spec = copy.deepcopy(self.spec)
        spec['batch']['properties'][0]['field'] = 'propCodigoAplicacion'
        self.assert_stops(spec, 'duplicate field')

    def test_unsupported_feature_modules_stop_planning(self):
        arch = yaml.safe_load((self.arch / 'archetype.yml').read_bytes())
        arch['generation']['featureModules'].append({'id': 'mail-notification', 'defaultEnabled': True})
        from test_batch_shell import dump
        dump(self.arch / 'archetype.yml', arch)
        self.assert_stops(self.spec, 'feature modules not implemented')

    def test_decrypted_soap_requires_secret_properties(self):
        spec = self.decrypted_spec()
        spec['batch']['properties'][1]['secret'] = False
        self.assert_stops(spec)

    def test_unused_non_template_class_is_still_reported(self):
        plan = bp.build(self.repo, self.spec, self.cfg)
        rendered = bm.render_project(plan, self.repo)
        rendered[BASE + 'util/Orphan.java'] = ('batch-service', 'package x;\npublic class Orphan {}\n')
        with self.assertRaisesRegex(ValueError, 'unused class'):
            bm.check_quality(rendered, plan, plan['batch'])


if __name__ == '__main__':
    unittest.main()
