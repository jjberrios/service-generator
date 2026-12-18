"""Generic REST-orchestration backend (closed IR -> plan -> Java): synthetic IR fixture only; temporary repository; no Maven, no network."""
import copy
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import yaml

REPO = Path(__file__).resolve().parents[4]
SKILLS = REPO / '.opencode' / 'skills'
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(SKILLS / 'materialize-full-service' / 'scripts'))
sys.path.insert(0, str(SKILLS / 'plan-service-implementation' / 'scripts'))
sys.path.insert(0, str(SKILLS / 'service-workspace' / 'scripts'))
sys.path.insert(0, str(SKILLS / 'reconcile-service-spec' / 'scripts'))
import rest_ir_fixture as fx  # noqa: E402
import rest_orchestration_ir as irm  # noqa: E402
import rest_orchestration_ir_materializer as rim  # noqa: E402
import rest_orchestration_ir_plan as planner  # noqa: E402
import consolidate_rest_orchestration_ir as consolidator  # noqa: E402
import style_lint  # noqa: E402
import typed_backends  # noqa: E402

ARCH = 'archetypes/claro-spring-ms/v1.0.1'
PACKAGE = 'com.acme.sample.support'


def plan_of(ir):
    return {'service': {'name': fx.SERVICE, 'package': PACKAGE, 'packagePath': PACKAGE.replace('.', '/')}, 'restOrchestration': irm.validate(ir)}


def step(ir, ident):
    def walk(steps):
        for item in steps:
            if item['id'] == ident:
                return item
            found = walk(item.get('then') or []) or walk(item.get('else') or [])
            if found:
                return found
        return None
    return walk(ir['operations'][0]['steps'])


class IRValidationTests(unittest.TestCase):
    def assert_invalid(self, ir, fragment):
        with self.assertRaises(irm.IRError) as raised:
            irm.validate(ir)
        self.assertTrue(any(fragment in p for p in raised.exception.problems), raised.exception.problems)

    def test_fixture_is_valid_and_normalized_copy(self):
        ir = fx.ir()
        self.assertEqual(irm.validate(ir), ir)

    def test_unsupported_step_kind_stops_explicitly(self):
        ir = fx.ir()
        ir['operations'][0]['steps'].insert(1, {'id': 'x', 'kind': 'publish-event', 'activity': 'Publicar', 'evidence': fx.EV})
        self.assert_invalid(ir, "unsupported step kind 'publish-event'")

    def test_closed_vocabulary_rejects_unknown_attributes_and_sections(self):
        ir = fx.ir()
        step(ir, 's4')['retry'] = 3
        ir['persistence'] = {}
        self.assert_invalid(ir, "unsupported attribute(s) ['retry']")
        self.assert_invalid(ir, "unsupported top-level section(s) ['persistence']")

    def test_technical_catalogue_must_cover_every_kind(self):
        ir = fx.ir()
        ir['errors'] = [e for e in ir['errors'] if e['code'] != 'IDT2']
        self.assert_invalid(ir, 'exactly one technical error per kind')

    def test_vars_must_be_defined_on_every_path(self):
        ir = fx.ir()
        step(ir, 's9')['else'][0]['store'] = 'other'
        self.assert_invalid(ir, "'var.series' is not a defined var path")

    def test_terminal_steps_and_default_response_rules(self):
        ir = fx.ir()
        ir['operations'][0]['steps'].insert(0, {'id': 'f', 'kind': 'fail', 'activity': 'Fallar', 'error': 'IDF1', 'evidence': fx.EV})
        self.assert_invalid(ir, 'fail must be the last step')
        ir = fx.ir()
        ir['operations'][0].pop('defaultResponse')
        self.assert_invalid(ir, 'defaultResponse required')
        ir = fx.ir()
        ir['operations'][0]['steps'].append({'id': 'r', 'kind': 'respond', 'activity': 'Responder', 'response': 'ok', 'evidence': fx.EV})
        self.assert_invalid(ir, 'defaultResponse is unreachable')

    def test_remote_call_constraints(self):
        ir = fx.ir()
        step(ir, 's11')['cache'] = {'ttlMinutes': 5, 'staleOnTechnicalFailure': True}
        self.assert_invalid(ir, 'only GET answers may be cached')
        ir = fx.ir()
        step(ir, 's7')['outcomes'].append({'statuses': [503], 'then': 'continue'})
        self.assert_invalid(ir, 'statuses >= 500 are technical failures')
        ir = fx.ir()
        step(ir, 's7')['technical']['timeout'] = 'IDT2'
        self.assert_invalid(ir, 'technical.timeout: technical error of kind timeout required')
        ir = fx.ir()
        step(ir, 's7')['outcomes'][1]['response'] = 'unknown'
        self.assert_invalid(ir, 'declared response required for respond')

    def test_every_element_needs_evidence(self):
        ir = fx.ir()
        step(ir, 's5')['evidence'] = []
        self.assert_invalid(ir, 'evidence "<bindingId>#<literal>" list required')

    def test_readiness_keeps_unresolved_items_as_blockers(self):
        ir = fx.ir()
        ir['unresolved'] = [{'id': 'U-1', 'description': 'list-level obligation of template sections is not documented'}]
        ready, blockers = irm.readiness(irm.validate(ir), {'strictImplementationReady': True})
        self.assertFalse(ready)
        self.assertEqual([b['id'] for b in blockers], ['U-1'])
        self.assertFalse(irm.readiness(fx.ir(), {'strictImplementationReady': False})[0])
        self.assertTrue(irm.readiness(fx.ir(), {'strictImplementationReady': True})[0])


class ExternalPropertiesIRTests(unittest.TestCase):
    """IR 1.1 externalProperties: closed, evidenced, declared before use, and absent from IR 1 documents."""

    def assert_invalid(self, ir, fragment):
        with self.assertRaises(irm.IRError) as raised:
            irm.validate(ir)
        self.assertTrue(any(fragment in p for p in raised.exception.problems), raised.exception.problems)

    def test_minor_version_is_valid_and_normalized(self):
        ir = fx.ir_with_properties()
        self.assertEqual(irm.validate(ir), ir)
        ir['irVersion'] = 1.1                       # YAML float spelling
        self.assertEqual(irm.validate(ir)['irVersion'], '1.1')
        self.assertEqual(irm.validate(fx.ir())['irVersion'], 1)

    def test_properties_need_the_minor_version_and_declaration(self):
        ir = fx.ir_with_properties()
        ir['irVersion'] = 1
        self.assert_invalid(ir, "externalProperties requires irVersion '1.1'")
        ir = fx.ir_with_properties()
        step(ir, 's5')['value'] = fx.lookup('property.undeclaredKey')
        self.assert_invalid(ir, "external property 'undeclaredKey' is not declared")
        ir = fx.ir()
        step(ir, 's9a')['value'] = 'property.issuerKeyName'
        self.assert_invalid(ir, "external property 'issuerKeyName' is not declared")

    def test_property_shape_is_closed(self):
        ir = fx.ir_with_properties()
        ir['externalProperties'][0]['value'] = 'invented'
        self.assert_invalid(ir, "unsupported attribute(s) ['value']")
        ir = fx.ir_with_properties()
        ir['externalProperties'][1]['env'] = 'SAMPLE_ISSUER_KEY'
        self.assert_invalid(ir, 'unique UPPER_SNAKE environment variable name required')
        ir = fx.ir_with_properties()
        ir['externalProperties'][0]['property'] = 'orchestration.dependencies.settings.base-url'
        self.assert_invalid(ir, 'Spring property path required')
        ir = fx.ir_with_properties()
        ir['externalProperties'][0]['evidence'] = []
        self.assert_invalid(ir, 'evidence "<bindingId>#<literal>" list required')

    def test_property_is_not_an_assignable_or_validated_field(self):
        ir = fx.ir_with_properties()
        ir['operations'][0]['steps'][0]['fields'].append('property.issuerKeyName')
        self.assert_invalid(ir, "unsupported path reference 'property.issuerKeyName'")


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / fx.PAGE).parent.mkdir(parents=True)
        (self.root / fx.PAGE).write_text(fx.TEXT, encoding='utf-8')

    def test_grounded_evidence_passes(self):
        irm.verify_evidence(irm.validate(fx.ir()), self.root)

    def test_ungrounded_literal_or_changed_source_blocks(self):
        ir = fx.ir()
        step(ir, 's4')['evidence'] = ['S1#retry three times with backoff']
        with self.assertRaises(irm.IRError):
            irm.verify_evidence(irm.validate(ir), self.root)
        (self.root / fx.PAGE).write_text(fx.TEXT + ' changed', encoding='utf-8')
        with self.assertRaises(irm.IRError):
            irm.verify_evidence(irm.validate(fx.ir()), self.root)

    def test_external_property_evidence_is_grounded(self):
        irm.verify_evidence(irm.validate(fx.ir_with_properties()), self.root)
        ir = fx.ir_with_properties()
        ir['externalProperties'][0]['evidence'] = ['S1#the issuer key is RUC 20100000001']
        with self.assertRaises(irm.IRError) as raised:
            irm.verify_evidence(irm.validate(ir), self.root)
        self.assertTrue(any('externalProperties[issuerKeyName]' in p for p in raised.exception.problems))


class GenerationTests(unittest.TestCase):
    def test_generation_is_deterministic_ascii_lf_and_lint_clean(self):
        first = rim.generate(plan_of(fx.ir()))
        second = rim.generate(plan_of(fx.ir()))
        self.assertEqual(first[0], second[0])
        files = {**first[0], **{'variant/' + p: t for p, t in rim.generate(plan_of(fx.ir_variant()))[0].items()}}
        findings = [f for path, text in files.items() for f in style_lint.lint_text(path, text)]
        self.assertEqual(findings, [])
        for text in files.values():
            self.assertTrue(text.isascii())
            self.assertNotIn('\r', text)

    def test_no_persistence_components_and_every_step_has_an_activity(self):
        files, constants, _, _ = rim.generate(plan_of(fx.ir()))
        self.assertFalse(any(re.search(r'@Entity|JpaRepository|CrudRepository|jakarta\.persistence', t) for t in files.values()))
        flow = next(t for p, t in files.items() if p.endswith('/orchestration/CreateQuoteFlow.java'))
        for ident in ('S1', 'S4', 'S6', 'S9A', 'S9B', 'S10', 'S11'):
            self.assertIn(f'ConstanApi.ACT_CREATE_QUOTE_{ident}', flow)
        self.assertEqual(constants['ACT_CREATE_QUOTE_S4'], 'Obtener configuraciones')
        self.assertIn('.cache("60", true)', flow)
        self.assertIn('.on("200", Branch.respond("duplicate"))', flow)

    def test_traceability_lists_uncovered_flow_steps_honestly(self):
        plan = plan_of(fx.ir())
        _, _, cov, gaps = rim.generate(plan)
        trace = rim.gt.traceability(plan, cov, gaps)
        rules = {r['rule']: r for r in trace['rules']}
        self.assertEqual(rules['createQuote:step:s1']['status'], 'covered')
        self.assertEqual(rules['createQuote:step:s6']['status'], 'covered')
        self.assertEqual(rules['error:IDT1']['status'], 'covered')
        self.assertEqual([r for r in trace['rules'] if r['status'] == 'uncovered'], [])
        self.assertIn('CreateQuoteFlowTest#scenario01Default', rules['createQuote:step:s11']['tests'])
        self.assertEqual(rules['createQuote:service:delegation-and-body-logging']['status'], 'covered')
        # A branch that no IR-derived input can select is reported, never fabricated.
        ir = fx.ir()
        step(ir, 's9')['condition'] = {'value': 'header.x-app-id', 'operator': 'equals', 'values': ['web']}
        plan = plan_of(ir)
        _, _, cov, gaps = rim.generate(plan)
        rules = {r['rule']: r for r in rim.gt.traceability(plan, cov, gaps)['rules']}
        self.assertEqual(rules['createQuote:step:s9']['status'], 'uncovered')
        self.assertEqual(rules['createQuote:step:s9a']['status'], 'uncovered')
        self.assertIn('cannot be selected', rules['createQuote:step:s9']['reason'])
        self.assertEqual(rules['createQuote:step:s9b']['status'], 'covered')

    def test_ir_errors_are_reported_as_unsupported_backend_input(self):
        ir = fx.ir()
        ir['operations'][0]['steps'][0]['kind'] = 'loop'
        with self.assertRaises(rim.Failure) as raised:
            rim.generate({'service': {'name': fx.SERVICE, 'package': PACKAGE, 'packagePath': PACKAGE.replace('.', '/')}, 'restOrchestration': ir})
        self.assertEqual(raised.exception.kind, 'unsupported')

    def test_external_properties_are_injected_never_valued(self):
        files, _, cov, _ = rim.generate(plan_of(fx.ir_with_properties()))
        base = 'src/main/java/' + PACKAGE.replace('.', '/')
        props = files[f'{base}/configuration/ExternalProperties.java']
        self.assertIn('@Value("${sample.company-defaults.issuer-key:${SAMPLE_ISSUER_KEY}}") String property1', props)
        self.assertIn('@Value("${sample.company-defaults.channel-label:${SAMPLE_CHANNEL_LABEL:}}") String property2', props)
        self.assertIn('values.put("issuerKeyName", property1);', props)
        flow = files[f'{base}/orchestration/CreateQuoteFlow.java']
        self.assertIn('private final ExternalProperties properties;', flow)
        self.assertIn('properties.get("issuerKeyName")', flow)
        self.assertIn('JsonPaths.set(document, "header.channel", properties.get("channelLabel"));', flow)
        flow_test = files['src/test/java/' + PACKAGE.replace('.', '/') + '/orchestration/CreateQuoteFlowTest.java']
        self.assertIn('new CreateQuoteFlow(new RemoteExecutor(gateways(), new ResponseCache(), Clock.systemUTC()), properties)', flow_test)
        self.assertIn('new ExternalProperties("value1", "value2")', flow_test)
        self.assertIn('src/test/java/' + PACKAGE.replace('.', '/') + '/configuration/ExternalPropertiesTest.java', files)
        self.assertIn(('runtime:external-properties', 'ExternalPropertiesTest#configuredValuesAreReturnedAndOthersAreAbsentOrRejected'), cov)
        doc = files[rim.gj.EXTERNAL_DOC]
        self.assertIn('| `issuerKeyName` | `sample.company-defaults.issuer-key` | `SAMPLE_ISSUER_KEY` | yes |', doc)
        self.assertIn('orchestration.dependencies.settings.base-url', doc)
        self.assertIn('`orchestration.dependencies.settings.connect-timeout-seconds` | `orchestration.dependencies.settings.read-timeout-seconds`', doc)
        client_config = files[f'{base}/configuration/ClientConfig.java']
        self.assertIn('@Value("${orchestration.dependencies.settings.connect-timeout-seconds}") int settingsConnectTimeoutSeconds', client_config)
        self.assertIn('@Value("${orchestration.dependencies.settings.read-timeout-seconds}") int settingsReadTimeoutSeconds', client_config)
        self.assertIn('if (connectTimeoutSeconds <= 0 || readTimeoutSeconds <= 0)', client_config)
        self.assertIn('factory.setConnectTimeout((int) TimeUnit.SECONDS.toMillis(connectTimeoutSeconds));', client_config)
        self.assertIn('factory.setReadTimeout((int) TimeUnit.SECONDS.toMillis(readTimeoutSeconds));', client_config)
        self.assertEqual(rim.component_type(rim.gj.EXTERNAL_DOC), 'external-configuration-documentation')
        findings = [f for path, text in files.items() if path.endswith('.java') for f in style_lint.lint_text(path, text)]
        self.assertEqual(findings, [])

    def test_ir_1_output_is_unchanged_by_the_minor_version(self):
        files = rim.generate(plan_of(fx.ir()))[0]
        self.assertFalse(any('ExternalProperties' in p or p == rim.gj.EXTERNAL_DOC for p in files))
        self.assertFalse(any('properties.get(' in t for t in files.values()))


class ScenarioModelTests(unittest.TestCase):
    """The IR model behind the flow tests: inputs only satisfy the IR's own checks; ends are computed, never assumed."""

    def test_scenarios_are_deterministic_and_reach_every_step(self):
        import rest_orchestration_ir_scenarios as sc
        for ir in (fx.ir(), fx.ir_variant(), fx.ir_with_properties()):
            ir = irm.validate(ir)
            for op in ir['operations']:
                first, uncovered = sc.scenarios(ir, op)
                self.assertEqual(first, sc.scenarios(ir, op)[0])
                self.assertEqual(uncovered, [])
        kept, _ = sc.scenarios(irm.validate(fx.ir()), fx.ir()['operations'][0])
        ends = {s['label']: s['end'] for s in kept}
        self.assertEqual((ends['Default']['kind'], ends['Default']['status']), ('response', 200))
        self.assertEqual(ends['S4Otherwise']['code'], 'IDF2')
        self.assertEqual(ends['S7Status200']['response'], 'duplicate')
        self.assertEqual(ends['S2Rejected']['code'], 'IDF1')

    def test_lookup_keys_follow_the_value_the_flow_uses(self):
        import rest_orchestration_ir_scenarios as sc
        ir = irm.validate(fx.ir_with_properties())
        default = next(s for s in sc.scenarios(ir, ir['operations'][0])[0] if s['label'] == 'Default')
        settings = next(c for c in default['calls'] if c['step'] == 's4')
        keys = {e['configKey']: e['configValue'] for e in settings['body']['data']}
        self.assertEqual(keys, {'value1': 'v', '1': '{}', 'documentTemplate': '{}'})   # property test value, requestType, literal key

    def test_unmodelled_runtime_faults_drop_the_scenario(self):
        import rest_orchestration_ir_scenarios as sc
        step = {'id': 't', 'kind': 'template-validate', 'rules': {'separator': '|', 'ignorePrefix': '$', 'mandatory': 'M', 'conditional': 'C',
                                                                  'notApplicable': 'N/A', 'arrayTypeLabel': 'ARRAY', 'types': {'VARCHAR': 'string'}},
                'messages': {'mandatory': '{path}', 'type': '{path} {type}'}}
        with self.assertRaises(sc.Gap):
            sc.template_findings(step, {'a': 'X|VARCHAR'}, {'a': 'v'})
        self.assertEqual(sc.template_findings(step, {'a': 'M|VARCHAR', '$x': 'ignored'}, {})[0], ['a'])


class DispatchTests(unittest.TestCase):
    def test_typed_backends_are_unchanged_and_generic_backend_is_not_name_bound(self):
        self.assertEqual(typed_backends.module_name('financingAgreement'), 'financing_agreement_materializer')
        self.assertEqual(typed_backends.module_name('collection-integration'), 'rest_client_materializer')
        self.assertIsNone(typed_backends.module_name(fx.SERVICE))
        self.assertEqual(typed_backends.declared(Path(rim.__file__)), ())
        self.assertTrue(rim.is_pattern({'plan': {'pattern': 'rest-orchestration-ir'}}))
        self.assertFalse(rim.is_pattern({'plan': {'pattern': 'remote-orchestration'}}))


class PipelineTests(unittest.TestCase):
    """Consolidation -> planning -> deterministic materialization in a temporary repository (gate patched; no Maven)."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        shutil.copytree(REPO / ARCH, self.root / ARCH, ignore=shutil.ignore_patterns('__pycache__'))
        (self.root / fx.PAGE).parent.mkdir(parents=True)
        (self.root / fx.PAGE).write_text(fx.TEXT, encoding='utf-8')
        self.ws = self.root / '.factory' / 'services' / fx.SERVICE
        self.ws.mkdir(parents=True)
        self.dump('service-generation-state.yml', {'schemaVersion': 1, 'targetService': fx.SERVICE, 'archetype': {'path': ARCH},
                                                   'inputs': {'contractMode': 'sparx-only', 'openapi': None}})
        base = fx.base_spec()
        base['service']['package'] = PACKAGE
        self.dump('service-spec.yml', base)
        self.dump('rest-orchestration-ir.yml', fx.ir())

    def dump(self, name, doc):
        (self.ws / name).write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True), encoding='utf-8')

    def consolidate(self):
        spec, ready, blockers = consolidator.consolidate(self.ws, self.root)
        self.dump('service-spec.yml', spec)
        return spec, ready, blockers

    def materialize(self):
        import full_materializer as fm
        planning, params, plan = planner.build(self.ws, self.root, fx.SERVICE, ARCH)
        (self.ws / 'implementation-plan.yml').write_bytes(planner.dump(plan))
        (self.ws / 'full-planning-input.yml').write_bytes(planner.dump(planning))
        (self.ws / 'generation-parameters.yml').write_bytes(planner.dump(params))
        with patch.object(fm.gate, 'check_cleared'):
            return fm.materialize(self.root, fx.SERVICE), plan

    def test_consolidation_rejects_contract_mismatch_and_keeps_blockers(self):
        ir = fx.ir()
        ir['headers'][2]['required'] = True
        self.dump('rest-orchestration-ir.yml', ir)
        with self.assertRaises(consolidator.ConsolidationError):
            consolidator.consolidate(self.ws, self.root)
        ir = fx.ir()
        ir['unresolved'] = [{'id': 'U-1', 'description': 'open source question'}]
        self.dump('rest-orchestration-ir.yml', ir)
        _, ready, blockers = self.consolidate()
        self.assertFalse(ready)
        with self.assertRaises(planner.PlanningError):
            planner.build(self.ws, self.root, fx.SERVICE, ARCH)

    def test_end_to_end_generation_is_complete_and_honest(self):
        spec, ready, _ = self.consolidate()
        self.assertTrue(ready)
        self.assertEqual(spec['pattern'], 'rest-orchestration-ir')
        report, plan = self.materialize()
        self.assertEqual(report['status'], 'complete')
        self.assertEqual(report['preventiveStyleLint']['findings'], 0)
        self.assertEqual(report['verification']['maven'], 'not-executed')
        out = self.root / 'output' / fx.SERVICE
        constants = (out / 'src/main/java' / PACKAGE.replace('.', '/') / 'utils/ConstanApi.java').read_text(encoding='utf-8')
        self.assertIn('ACT_CREATE_QUOTE_S11', constants)
        self.assertTrue((out / 'pom.xml').is_file())
        self.assertTrue((out / 'src/main/resources/application.properties').is_file())
        self.assertEqual(plan['technicalChoices']['mavenAdditions']['dependencies'], [])
        pom = (out / 'pom.xml').read_text(encoding='utf-8')
        self.assertEqual(pom.count('<dependency>'), (self.root / ARCH / 'template/pom.xml').read_text(encoding='utf-8').count('<dependency>'))
        trace = yaml.safe_load((self.ws / 'tests-traceability.yml').read_bytes())
        scope = yaml.safe_load((self.ws / 'coverage-scope.yml').read_bytes())
        self.assertGreater(trace['covered'], 0)
        self.assertEqual(trace['uncovered'], 0)
        self.assertTrue((out / 'src/test/java' / PACKAGE.replace('.', '/') / 'service/impl/DomSampleOrchestratorServiceImplTest.java').is_file())
        self.assertEqual(scope['status'], 'not-verified')
        lint = style_lint.lint_project(out)
        self.assertEqual(lint['findings'], [], lint['findings'][:5])
        # Unchanged inputs => identical bytes, nothing rewritten.
        again, _ = self.materialize()
        self.assertEqual(again['payloadTreeSha256'], report['payloadTreeSha256'])
        self.assertEqual(again['written'], [])

    def test_stale_spec_after_planning_blocks_materialization(self):
        self.consolidate()
        import full_materializer as fm
        _, _, plan = planner.build(self.ws, self.root, fx.SERVICE, ARCH)
        (self.ws / 'implementation-plan.yml').write_bytes(planner.dump(plan))
        spec = yaml.safe_load((self.ws / 'service-spec.yml').read_bytes())
        spec['restOrchestration']['operations'][0]['steps'][1]['values'] = ['1']
        self.dump('service-spec.yml', spec)
        with patch.object(fm.gate, 'check_cleared'), self.assertRaises(fm.MaterializationError):
            fm.materialize(self.root, fx.SERVICE)
        self.assertFalse((self.root / 'output' / fx.SERVICE).exists())

    def properties_pipeline(self):
        self.dump('rest-orchestration-ir.yml', fx.ir_with_properties())
        spec, ready, _ = self.consolidate()
        self.assertTrue(ready)
        self.assertEqual(spec['restOrchestration']['irVersion'], '1.1')
        return self.materialize()

    def test_integrations_are_mirrored_into_both_configuration_files(self):
        report, plan = self.properties_pipeline()
        self.assertEqual(plan['plan']['patternVersion'], '1.1')
        self.assertEqual([p['name'] for p in plan['technicalChoices']['externalConfiguration']['properties']], ['issuerKeyName', 'channelLabel'])
        out = self.root / 'output' / fx.SERVICE
        created = (out / 'src/main/resources/application.properties').read_text(encoding='utf-8')
        self.assertIn('sample.company-defaults.issuer-key=${SAMPLE_ISSUER_KEY}', created)
        self.assertIn('sample.company-defaults.channel-label=${SAMPLE_CHANNEL_LABEL:}', created)
        configmap = (out / 'config/configmap.yml.j2').read_text(encoding='utf-8')
        self.assertIn('sample.company-defaults.issuer-key=${SAMPLE_ISSUER_KEY}', configmap)
        for item in report['assembly']['configMapInputs'].values():
            self.assertIn(f'{item["property"]}={item["expression"]}', configmap)
            self.assertIn(f'{item["property"]}=${{', created)
        self.assertIn('.connect-timeout-seconds=1', configmap)
        self.assertIn('.read-timeout-seconds=3', configmap)
        self.assertIn('spring.autoconfigure.exclude=', configmap)
        self.assertNotIn('spring.datasource.', configmap)
        rows = {p['name']: p for p in report['externalConfiguration']['properties']}
        self.assertEqual(rows['issuerKeyName']['applicationProperties'], 'placeholder-in-created-application.properties')
        self.assertTrue((out / rim.gj.EXTERNAL_DOC).is_file())
        self.assertEqual(style_lint.lint_project(out)['findings'], [])

    def test_existing_application_properties_adds_missing_integration_keys(self):
        existing = self.root / 'output' / fx.SERVICE / 'src/main/resources/application.properties'
        existing.parent.mkdir(parents=True)
        existing.write_bytes(b'# owned by the environment team\nserver.port=8080\nsample.company-defaults.channel-label=local\n')
        before = existing.read_bytes()
        report, _ = self.properties_pipeline()
        self.assertTrue(existing.read_bytes().startswith(before))
        self.assertIn(b'sample.company-defaults.issuer-key=${SAMPLE_ISSUER_KEY}', existing.read_bytes())
        rows = report['externalConfiguration']['properties']
        self.assertTrue(all(r['applicationProperties'] == 'missing-properties-added; existing-values-preserved' for r in rows))
        self.assertEqual(report['externalConfiguration']['documentation'], rim.gj.EXTERNAL_DOC)

    def validate(self):
        import validate_generated_service as vgs
        with patch.object(vgs.gate, 'check_cleared'):
            return vgs.validate(self.root, fx.SERVICE)

    def test_validator_checks_the_d013_obligations_of_the_pattern(self):
        self.consolidate()
        self.materialize()
        result = self.validate()
        self.assertEqual(result['status'], 'passed', result['violations'])
        logging = [k for k in result['checks'] if k.startswith('serviceLogging:')]
        self.assertEqual(len(logging), 1)
        self.assertTrue(result['checks']['traceabilityPointsToExistingTests'])
        # Removing the body logging (or the activity markers) from the generated code is caught, not tolerated.
        out = self.root / 'output' / fx.SERVICE / 'src/main/java' / PACKAGE.replace('.', '/')
        impl = next((out / 'service/impl').glob('*ServiceImpl.java'))
        impl.write_text(impl.read_text(encoding='utf-8').replace('ActivityLogger.logContenido(log, ctx.menTran()', 'log.info(ctx.menTran()'), encoding='utf-8')
        flow = out / 'orchestration/CreateQuoteFlow.java'
        flow.write_text(flow.read_text(encoding='utf-8').replace('ConstanApi.ACT_CREATE_QUOTE_S4', '"Obtener configuraciones"'), encoding='utf-8')
        result = self.validate()
        detail = result['violations'][[v['check'] for v in result['violations']].index(logging[0])]['detail']
        self.assertTrue(any('logContenido' in d for d in detail), detail)
        self.assertTrue(any('ACT_CREATE_QUOTE_S4' in d for d in detail), detail)


@unittest.skipUnless(shutil.which('javac') and shutil.which('java') and (Path.home() / '.m2' / 'repository').is_dir(), 'JDK or the local Maven cache is not available')
class CompileAndRunWithoutMavenTests(unittest.TestCase):
    """javac + JUnit Platform launcher against local jars. NOT Maven, Checkstyle or JaCoCo."""
    LAUNCHER = '''import org.junit.platform.launcher.*;
import org.junit.platform.launcher.core.*;
import org.junit.platform.launcher.listeners.*;
import org.junit.platform.engine.discovery.DiscoverySelectors;
import java.io.PrintWriter;

public class Run {
    public static void main(String[] args) {
        LauncherDiscoveryRequest request = LauncherDiscoveryRequestBuilder.request().selectors(DiscoverySelectors.selectPackage(args[0])).build();
        SummaryGeneratingListener listener = new SummaryGeneratingListener();
        LauncherFactory.create().execute(request, listener);
        PrintWriter out = new PrintWriter(System.out);
        listener.getSummary().printTo(out);
        listener.getSummary().printFailuresTo(out, 15);
        out.flush();
        System.exit(listener.getSummary().getTotalFailureCount() == 0 && listener.getSummary().getTestsFoundCount() > 0 ? 0 : 1);
    }
}
'''

    def test_generated_main_and_tests_compile_and_pass(self):
        for name, ir in (('primary', fx.ir()), ('variant', fx.ir_variant()), ('external-properties', fx.ir_with_properties())):
            with self.subTest(shape=name):
                self.compile_and_run(ir)

    def test_generated_update_compiles_and_passes(self):
        from test_rest_orchestration_ir_v12 import ir_with_update
        self.compile_and_run(ir_with_update())

    def compile_and_run(self, ir):
        import jars
        compile_jars = [j for j in jars.collect(True) if 'jpamodelgen' not in j]
        lombok = [j for j in compile_jars if '/lombok-1' in j.replace('\\', '/')]
        needed = ('mockito-core', 'junit-jupiter-api', 'junit-platform-launcher', 'spring-test', 'json-path', 'spring-web', 'jackson-datatype-jsr310')
        if not lombok or any(not any(n in j for j in compile_jars) for n in needed):
            self.skipTest('required jars are not in the local cache')
        files, constants, _, _ = rim.generate(plan_of(ir))
        template = REPO / ARCH / 'template'
        for rel in ('src/main/java/__BASE_PACKAGE_PATH__/utils/ActivityLogger.java', 'src/main/java/__BASE_PACKAGE_PATH__/utils/ConstanApi.java',
                    'src/test/java/__BASE_PACKAGE_PATH__/utils/ActivityLoggerTest.java'):
            text = (template / rel).read_text(encoding='utf-8').replace('__BASE_PACKAGE__', PACKAGE)
            if rel.endswith('ConstanApi.java'):
                text = text.replace(rim.MARKER, rim.MARKER + '\n' + rim.gj.activity_constants(constants) + '\n', 1)
            files[rel.replace('__BASE_PACKAGE_PATH__', PACKAGE.replace('.', '/'))] = text
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for rel, text in files.items():
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_text(text, encoding='utf-8')
            classes, args = root / 'classes', root / 'javac.args'
            sources = [str(p).replace('\\', '/') for p in (root / 'src').rglob('*.java')]
            args.write_text('\n'.join(['-parameters', '-proc:full', '-processorpath', f'"{lombok[0]}"'.replace('\\', '/'), '-d', f'"{classes}"'.replace('\\', '/'), '-cp',
                                       '"' + os.pathsep.join(compile_jars).replace('\\', '/') + '"'] + [f'"{s}"' for s in sources]), encoding='utf-8')
            done = subprocess.run(['javac', f'@{args}'], capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr[-3000:])
            launcher = root / 'launcher'
            launcher.mkdir()
            (launcher / 'Run.java').write_text(self.LAUNCHER, encoding='ascii')
            run_jars = [j for j in compile_jars if 'lombok' not in j]
            built = subprocess.run(['javac', '-d', str(launcher), '-cp', os.pathsep.join(run_jars), str(launcher / 'Run.java')], capture_output=True, text=True)
            self.assertEqual(built.returncode, 0, built.stderr[-800:])
            result = subprocess.run(['java', '-cp', os.pathsep.join([str(launcher), str(classes)] + run_jars), 'Run', PACKAGE], capture_output=True, text=True)
            found = re.search(r'(\d+) tests found', result.stdout)
            self.assertEqual(result.returncode, 0, result.stdout[-3000:])
            self.assertGreater(int(found.group(1)) if found else 0, 30)


if __name__ == '__main__':
    unittest.main()
