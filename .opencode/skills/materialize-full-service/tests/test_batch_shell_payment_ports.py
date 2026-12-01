"""Payment profile ports-flow (PSH-D-010..014): REST via the archetype client facade, JDBC with a run-scoped lock transaction,
SMTP mail, closed validation of <<REQUIRED:...>> placeholders and profile gating. Synthetic IR only; no reference reads, Maven
or remote execution."""
from pathlib import Path
import copy
import sys
import unittest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_batch_shell import dump
from test_batch_shell_payment import PaymentFixture, PAYMENT_ARCH, BASE
import archetype_contract as ac
import batch_shell_contract as contract
import batch_shell_plan as bp
import batch_shell_materializer as bm
import full_materializer as fm

EV = ['ea#synthetic transfer flow']
TEST_BASE = 'src/test/java/pe/com/claro/shell/example/'


def call(step_id, port, method, args, policy, result=None):
    return {'id': step_id, 'kind': 'call', 'port': port, 'method': method, 'args': args, 'onFailure': policy, 'evidence': EV,
            **({'result': result} if result else {})}


class PaymentPortsFixture(PaymentFixture):
    def ports_spec(self, lock=True):
        spec = copy.deepcopy(self.spec)
        mail_fields = ('subject', 'to', 'cc', 'bcc', 'bodyFormat', 'body')
        batch = {
            'version': 1, 'scope': 'ports-flow', 'sourceBindings': spec['batch']['sourceBindings'],
            'properties': [], 'connections': [], 'steps': [],
            'omittedBehavior': [{'id': 'scheduling', 'description': 'Periodic execution is owned by the external scheduler',
                                 'evidence': EV, 'accepted': True}],
            'dtos': [{'name': 'Job', 'evidence': EV, 'fields': [{'name': 'id', 'type': 'Long'}, {'name': 'attempts', 'type': 'Integer'},
                                                               {'name': 'label', 'type': 'String'}]},
                     {'name': 'Cfg', 'evidence': EV, 'fields': [{'name': n, 'type': 'String'} for n in mail_fields]}],
            'ports': [
                {'id': 'JobStore', 'kind': 'db', 'evidence': EV, 'methods': [
                    {'name': 'pending', 'params': [], 'returns': 'List<Job>', 'evidence': EV},
                    {'name': 'maxAttempts', 'params': [], 'returns': 'Integer', 'evidence': EV},
                    {'name': 'recordFailure', 'params': [{'name': 'job', 'type': 'Job'}], 'returns': 'void', 'evidence': EV}]},
                {'id': 'Remote', 'kind': 'rest', 'evidence': EV, 'methods': [
                    {'name': 'fetchCfg', 'params': [], 'returns': 'Cfg', 'evidence': EV},
                    {'name': 'prepare', 'params': [{'name': 'job', 'type': 'Job'}], 'returns': 'Boolean', 'evidence': EV}]},
                {'id': 'Mailer', 'kind': 'mail', 'evidence': EV, 'methods': [
                    {'name': 'send', 'params': [{'name': 'cfg', 'type': 'Cfg'}, {'name': 'job', 'type': 'Job'}], 'returns': 'void', 'evidence': EV}]}],
            'flow': [call('getCfg', 'Remote', 'fetchCfg', [], 'log', 'cfg'),
                     call('listPending', 'JobStore', 'pending', [], 'abort', 'jobs'),
                     call('readMax', 'JobStore', 'maxAttempts', [], 'abort', 'max'),
                     {'id': 'eachJob', 'kind': 'for-each', 'list': 'jobs', 'item': 'job', 'evidence': EV, 'steps': [
                         {'id': 'canRetry', 'kind': 'if', 'left': 'job.attempts', 'op': '<', 'right': 'max', 'evidence': EV,
                          'then': [call('prepareJob', 'Remote', 'prepare', ['job'], 'skip-item', 'prepared')],
                          'else': [call('failJob', 'JobStore', 'recordFailure', ['job'], 'skip-item'),
                                   call('mailJob', 'Mailer', 'send', ['cfg', 'job'], 'log')]}]}],
            'outcomes': {'success': 'idf0', 'generalFailure': 'idt3', 'evidence': EV},
            'adapters': [
                {'port': 'JobStore', 'evidence': EV, 'methods': [
                    {'name': 'pending', 'sql': 'SELECT ID, ATTEMPTS, LABEL FROM JOBS WHERE STATE = 1' + (' FOR UPDATE' if lock else ''),
                     'bind': [], 'result': 'list', **({'lock': True} if lock else {}),
                     'columns': [{'column': 'ID', 'field': 'id'}, {'column': 'ATTEMPTS', 'field': 'attempts'}, {'column': 'LABEL', 'field': 'label'}],
                     'assumed': True, 'evidence': EV},
                    {'name': 'maxAttempts', 'sql': 'SELECT MAX(N) FROM LIMITS', 'bind': [], 'result': 'scalar', 'columns': [],
                     'assumed': True, 'evidence': EV},
                    {'name': 'recordFailure', 'sql': 'INSERT INTO FAILURES (JOBID, MESSAGE) VALUES (?, ?)', 'bind': ['job.id', 'job.label'],
                     'result': 'none', 'columns': [], 'assumed': True, 'evidence': EV}]},
                {'port': 'Remote', 'evidence': EV, 'methods': [
                    {'name': 'fetchCfg', 'httpMethod': 'GET', 'path': '/api/v1/cfg', 'query': [{'name': 'status', 'value': '1'}],
                     'body': [], 'responsePath': 'data', 'assumed': True, 'evidence': EV},
                    {'name': 'prepare', 'httpMethod': 'PATCH', 'path': '/api/v1/jobs', 'query': [],
                     'body': [{'json': 'id', 'from': 'job.id'}], 'okStatus': [204], 'assumed': True, 'evidence': EV}]},
                {'port': 'Mailer', 'evidence': EV, 'methods': [
                    {'name': 'send', 'placeholders': [{'token': '{label}', 'from': 'job.label'}], 'assumed': True, 'evidence': EV}]}]}
        spec['batch'] = batch
        spec['readiness'] = {'strictImplementationReady': False, 'functionalCodeGenerationReady': False,
                             'scaffoldImplementationReady': True, 'blockers': ['scheduling']}
        return spec

    def adopt(self, spec):
        dump(self.ws / 'service-spec.yml', spec)
        dump(self.ws / 'sparx-spec.yml', {'service': spec['service'], 'batch': spec['batch']})
        self.review()
        self.authorize()


class PaymentPortsPlanningTests(PaymentPortsFixture, unittest.TestCase):
    def test_capability_limits_describe_the_extended_profile(self):
        limits = ac.CAPABILITIES[ac.BATCH_SHELL_PAYMENT]['limits']
        for removed in ('rest-flow-steps-unsupported', 'no-persistence', 'no-mail'):
            self.assertNotIn(removed, limits)
        for added in ('ports-flow-db-rest-mail-v1', 'jdbc-external-driver-run-scoped-lock-transaction',
                      'mail-smtp-javax-mail', 'rest-through-archetype-client-facade', 'scheduling-external',
                      'unresolved-required-placeholder-stops-planning'):
            self.assertIn(added, limits)
        self.assertIn('no-persistence', ac.CAPABILITIES[ac.BATCH_SHELL]['limits'])

    def test_plan_adds_only_the_mail_dependency_and_plans_config_once(self):
        plan = bp.build(self.repo, self.ports_spec(), self.cfg)
        self.assertEqual([(a['groupId'], a['artifactId']) for a in plan['mavenAdditions']], [('com.sun.mail', 'javax.mail')])
        paths = [e['path'] for e in plan['files']['generate']]
        self.assertEqual(len(paths), len(set(paths)))
        for expected in (BASE + 'util/ConexionBd.java', BASE + 'util/RestClienteHttp.java', BASE + 'port/JobStoreImpl.java',
                         BASE + 'port/MailerImpl.java', TEST_BASE + 'port/JobStoreImplTest.java', TEST_BASE + 'port/RemoteImplTest.java',
                         'config/Example.properties'):
            self.assertIn(expected, paths)
        self.assertNotIn(TEST_BASE + 'port/MailerImplTest.java', paths)

    def test_adapter_properties_share_the_template_rest_timeouts(self):
        batch = self.ports_spec()['batch']
        keys = [p['key'] for p in contract.adapter_properties(batch, ac.BATCH_SHELL_PAYMENT)]
        self.assertIn('rest.remote.url', keys)
        self.assertNotIn('rest.remote.timeout.ms', keys)
        self.assertIn('rest.remote.timeout.ms', [p['key'] for p in contract.adapter_properties(batch)])

    def test_unresolved_required_placeholder_stops_planning(self):
        for mutate in (lambda b: b['adapters'][0]['methods'][0].update(sql='SELECT <<REQUIRED:epdrequest.sql>> FOR UPDATE'),
                       lambda b: b['adapters'][1]['methods'][0].update(path='/<<REQUIRED:cfg.path>>'),
                       lambda b: b['omittedBehavior'][0].update(description='<<REQUIRED:why>>')):
            spec = self.ports_spec()
            mutate(spec['batch'])
            with self.assertRaisesRegex(ValueError, r'unresolved <<REQUIRED'):
                bp.build(self.repo, spec, self.cfg)

    def test_lock_needs_for_update_and_a_query_result(self):
        spec = self.ports_spec()
        spec['batch']['adapters'][0]['methods'][0]['sql'] = 'SELECT ID, ATTEMPTS, LABEL FROM JOBS'
        with self.assertRaisesRegex(ValueError, 'lock needs'):
            bp.build(self.repo, spec, self.cfg)
        spec = self.ports_spec()
        spec['batch']['adapters'][0]['methods'][2].update(lock=True)
        with self.assertRaisesRegex(ValueError, 'lock needs'):
            bp.build(self.repo, spec, self.cfg)

    def test_ports_flow_without_adapters_is_not_silently_stubbed(self):
        spec = self.ports_spec()
        del spec['batch']['adapters']
        with self.assertRaisesRegex(ValueError, 'needs explicit adapters'):
            bp.build(self.repo, spec, self.cfg)

    def test_readiness_must_stay_honest(self):
        spec = self.ports_spec()
        spec['readiness']['functionalCodeGenerationReady'] = True
        with self.assertRaises(Exception):
            bp.build(self.repo, spec, self.cfg)

    def test_other_profile_keeps_its_original_timeout_keys_and_dependencies(self):
        batch = self.ports_spec()['batch']
        self.assertIn('rest.remote.timeout.ms', [p['key'] for p in contract.adapter_properties(batch)])
        self.assertEqual([a['artifactId'] for a in contract.maven_additions(batch)], ['jackson-databind', 'httpclient', 'javax.mail'])
        self.assertEqual([a['artifactId'] for a in contract.maven_additions(batch, ac.BATCH_SHELL_PAYMENT)], ['javax.mail'])


class PaymentPortsRenderTests(PaymentPortsFixture, unittest.TestCase):
    def render(self, lock=True):
        plan = bp.build(self.repo, self.ports_spec(lock), self.cfg)
        return plan, bm.render_project(plan, self.repo)

    def test_lock_mode_shares_one_transaction_for_the_whole_run(self):
        plan, rendered = self.render()
        connection = rendered[BASE + 'util/ConexionBd.java'][1]
        self.assertIn('setAutoCommit(false)', connection)
        for method in ('confirmar', 'revertir', 'cerrar'):
            self.assertIn(f'public void {method}()', connection)
        service = rendered[BASE + 'service/ExampleServiceImpl.java'][1]
        self.assertIn('conexionBd.confirmar();', service)
        self.assertIn('conexionBd.revertir();', service)
        self.assertIn('conexionBd.cerrar();', service)
        adapter = rendered[BASE + 'port/JobStoreImpl.java'][1]
        self.assertIn('conexionBd.abrir().prepareStatement(', adapter)
        self.assertNotIn('import java.sql.Connection;', adapter)
        self.assertIn('FOR UPDATE', adapter)

    def test_without_lock_the_original_per_call_connection_is_kept(self):
        plan, rendered = self.render(lock=False)
        self.assertNotIn('setAutoCommit', rendered[BASE + 'util/ConexionBd.java'][1])
        self.assertNotIn('confirmar', rendered[BASE + 'service/ExampleServiceImpl.java'][1])
        self.assertIn('try (Connection conexion = conexionBd.abrir()', rendered[BASE + 'port/JobStoreImpl.java'][1])

    def test_rest_goes_through_the_archetype_client_facade(self):
        plan, rendered = self.render()
        facade = rendered[BASE + 'util/RestClienteHttp.java'][1]
        self.assertIn('import pe.com.claro.shell.example.client.ExampleHttpClient;', facade)
        self.assertIn('cliente.exchange(', facade)
        self.assertIn('HttpResponseException', facade)
        self.assertNotIn('HttpClients', facade)
        self.assertNotIn('HttpPost', facade)
        adapter = rendered[BASE + 'port/RemoteImpl.java'][1]
        self.assertIn('externalProperties.restReadTimeoutMs', adapter)
        self.assertNotIn('RemoteTimeoutMs', adapter)
        self.assertIn('estado == 204', adapter)

    def test_properties_config_and_pom_follow_the_archetype(self):
        plan, rendered = self.render()
        props = rendered[BASE + 'util/PropertiesExterno.java'][1]
        for key in ('bd.url', 'bd.user', 'bd.password', 'rest.remote.url', 'mail.smtp.host', 'mail.from'):
            self.assertIn('${' + key + '}', props)
        self.assertNotIn('rest.remote.timeout.ms', props)
        self.assertEqual(props.count('public String restReadTimeoutMs;'), 1)
        config = rendered['config/Example.properties'][1]
        self.assertIn('rest.connect.timeout.ms=<<REQUIRED:rest.connect.timeout.ms>>', config)
        self.assertIn('rest.remote.url=<<REQUIRED:rest.remote.url>>', config)
        self.assertIn('bd.password=<<REQUIRED:bd.password>>', config)
        self.assertEqual(config.count('rest.remote.url='), 1)
        pom = rendered['pom.xml'][1]
        self.assertEqual(pom.count('<artifactId>javax.mail</artifactId>'), 1)
        self.assertEqual(pom.count('<artifactId>jackson-databind</artifactId>'), 1)
        self.assertEqual(pom.count('<artifactId>httpclient</artifactId>'), 1)
        self.assertIn('<artifactId>jsch</artifactId>', pom)
        readme = rendered['README.MD'][1]
        self.assertIn('FOR UPDATE', readme)
        self.assertIn('rest.remote.url', readme)
        self.assertNotIn('{{', readme)
        self.assertNotIn('@@', ''.join(text for _, text in rendered.values()))
        bm.check_quality(rendered, plan, plan['batch'])

    def test_generated_tests_follow_the_archetype_convention(self):
        plan, rendered = self.render()
        texts = {path: text for path, (_, text) in rendered.items() if path.startswith('src/test/') and 'port/' in path
                 or path.endswith('ExampleServiceImplTest.java')}
        self.assertEqual(len(texts), 3)
        for path, text in texts.items():
            self.assertNotIn('RunWith', text, path)
            self.assertNotIn('MockitoJUnitRunner', text, path)
            self.assertNotIn('@Mock', text, path)
            self.assertNotIn('@InjectMocks', text, path)
        service = texts[TEST_BASE + 'service/ExampleServiceImplTest.java']
        self.assertIn('mock(ConexionBd.class)', service)
        self.assertIn('verify(conexionBd).confirmar();', service)
        self.assertIn('verify(conexionBd).revertir();', service)
        self.assertIn('run_ruta_canRetrySi_debeRegistrarExito', service)
        self.assertIn('run_falla_listPending_debeRegistrarFalloGeneral', service)
        self.assertIn('run_falla_failJob_debeContinuarConSiguiente', service)
        self.assertIn('inject(adaptador, "conexionBd", conexionBd);', texts[TEST_BASE + 'port/JobStoreImplTest.java'])

class PaymentPortsPathDerivationTests(PaymentPortsFixture, unittest.TestCase):
    """PSH-D-016: `any` is a disjunction and exclusive sibling branches on one operand do not blow up the derived paths."""

    def eq(self, value):
        return {'left': 'code', 'op': 'equals', 'right': value}

    def render_service_test(self, extra):
        spec = self.ports_spec()
        spec['batch']['flow'].append(call('getCode', 'JobStore', 'maxAttempts', [], 'abort', 'code'))
        spec['batch']['flow'].extend(extra)
        plan = bp.build(self.repo, spec, self.cfg)
        rendered = bm.render_project(plan, self.repo)
        return rendered[TEST_BASE + 'service/ExampleServiceImplTest.java'][1]

    def test_any_of_equals_on_one_operand_is_a_disjunction(self):
        service = self.render_service_test([
            {'id': 'okCode', 'kind': 'if', 'any': [self.eq(1), self.eq(2), self.eq(3)], 'evidence': EV,
             'then': [call('onOk', 'JobStore', 'maxAttempts', [], 'log', 'okValue')],
             'else': [call('onKo', 'JobStore', 'maxAttempts', [], 'log', 'koValue')]}])
        self.assertIn('okCodeSi', service)
        self.assertIn('okCodeNo', service)

    def test_nested_ifs_on_one_operand_are_satisfiable(self):
        service = self.render_service_test([
            {'id': 'isOne', 'kind': 'if', **self.eq(1), 'evidence': EV,
             'then': [call('one', 'JobStore', 'maxAttempts', [], 'log', 'oneValue')],
             'else': [{'id': 'isAny', 'kind': 'if', 'any': [self.eq(2), self.eq(3)], 'evidence': EV,
                       'then': [call('twoThree', 'JobStore', 'maxAttempts', [], 'log', 'twoValue')],
                       'else': [call('other', 'JobStore', 'maxAttempts', [], 'log', 'otherValue')]}]}])
        self.assertIn('isOneNo_isAnySi', service)
        self.assertIn('isOneNo_isAnyNo', service)

    def test_all_of_different_equals_is_still_a_contradiction(self):
        with self.assertRaisesRegex(ValueError, 'contradictory conditions on one operand'):
            self.render_service_test([
                {'id': 'both', 'kind': 'if', 'all': [self.eq(1), self.eq(2)], 'evidence': EV,
                 'then': [call('x', 'JobStore', 'maxAttempts', [], 'log', 'xValue')]}])

    def test_many_sequential_branches_degrade_to_representative_paths(self):
        extra = [{'id': f'c{n}', 'kind': 'if', **self.eq(n), 'evidence': EV,
                  'then': [call(f'k{n}', 'JobStore', 'maxAttempts', [], 'log', f'v{n}')]} for n in range(1, 8)]
        service = self.render_service_test(extra)
        self.assertIn('// Nota:', service)
        self.assertIn('rutas representativas', service)
        for n in range(1, 8):
            self.assertIn(f'c{n}Si', service)


class PaymentPortsParseJsonTests(PaymentPortsFixture, unittest.TestCase):
    """PSH-D-015: embedded JSON document -> typed dto fields (closed step, payment profile only)."""

    def json_spec(self):
        spec = self.ports_spec()
        batch = spec['batch']
        batch['dtos'][1]['fields'].append({'name': 'configValue', 'type': 'String'})
        batch['dtos'].append({'name': 'Retry', 'evidence': EV, 'fields': [
            {'name': 'maxAttempts', 'type': 'Integer'}, {'name': 'delays', 'type': 'List<Integer>'},
            {'name': 'subject', 'type': 'String'}, {'name': 'active', 'type': 'Boolean'}]})
        batch['flow'][0]['onFailure'] = 'abort'
        batch['flow'].insert(1, {'id': 'parseCfg', 'kind': 'parse-json', 'source': 'cfg.configValue', 'into': 'retry', 'intoDto': 'Retry',
                                 'fields': [{'to': 'maxAttempts', 'json': 'maxAttempts', 'required': True},
                                            {'to': 'delays', 'json': 'retryDelaysMinutesByAttempt', 'required': True},
                                            {'to': 'subject', 'json': 'mail.subject', 'required': False},
                                            {'to': 'active', 'json': 'active', 'required': False}],
                                 'onFailure': 'abort', 'evidence': EV})
        return spec

    def invalid(self, mutate, pattern):
        spec = self.json_spec()
        mutate(spec['batch'])
        with self.assertRaisesRegex(ValueError, pattern):
            bp.build(self.repo, spec, self.cfg)

    def step(self, batch):
        return batch['flow'][1]

    def test_plan_adds_helper_and_test_without_pom_change(self):
        plan = bp.build(self.repo, self.json_spec(), self.cfg)
        paths = [e['path'] for e in plan['files']['generate']]
        self.assertIn(BASE + 'util/JsonEmbebido.java', paths)
        self.assertIn(TEST_BASE + 'util/JsonEmbebidoTest.java', paths)
        self.assertEqual([a['artifactId'] for a in plan['mavenAdditions']], ['javax.mail'])
        self.assertIn('embedded-json-in-string-parse-json-v1', ac.CAPABILITIES[ac.BATCH_SHELL_PAYMENT]['limits'])
        plain = bp.build(self.repo, self.ports_spec(), self.cfg)
        self.assertNotIn(BASE + 'util/JsonEmbebido.java', [e['path'] for e in plain['files']['generate']])

    def test_closed_validation(self):
        self.invalid(lambda b: self.step(b).update(source='cfg.subject2'), 'unknown field')
        self.invalid(lambda b: self.step(b).update(source='job'), 'unknown variable')
        self.invalid(lambda b: self.step(b).update(source='cfg'), 'must be a String')
        self.invalid(lambda b: self.step(b).update(intoDto='Nope'), 'declared target dto')
        self.invalid(lambda b: self.step(b).update(onFailure='log'), 'abort or skip-item')
        self.invalid(lambda b: self.step(b).update(onFailure='skip-item'), 'only inside for-each')
        self.invalid(lambda b: self.step(b)['fields'].append({'to': 'maxAttempts', 'json': 'x', 'required': True}), 'new String')
        self.invalid(lambda b: self.step(b)['fields'][0].update(json='a..b'), 'dotted json path')
        self.invalid(lambda b: self.step(b)['fields'][0].update(required='yes'), 'boolean required')
        self.invalid(lambda b: self.step(b).update(code='x'), 'unsupported fields')
        self.invalid(lambda b: self.step(b).update(into='cfg'), 'already declared')
        self.invalid(lambda b: b['dtos'][0]['fields'].append({'name': 'bad', 'type': 'List<Long>'}), 'invalid dto field')
        self.invalid(lambda b: b['adapters'][0]['methods'][0]['columns'].append({'column': 'X', 'field': 'bad'}), 'invalid column mapping')

    def test_list_of_integers_cannot_feed_sql_or_columns(self):
        def bind(batch):
            batch['dtos'][0]['fields'].append({'name': 'delays', 'type': 'List<Integer>'})
            batch['adapters'][0]['methods'][2].update(sql='INSERT INTO F (A) VALUES (?)', bind=['job.delays'])
        self.invalid(bind, 'only filled by parse-json')

        def column(batch):
            batch['dtos'][0]['fields'].append({'name': 'delays', 'type': 'List<Integer>'})
            batch['adapters'][0]['methods'][0]['columns'].append({'column': 'D', 'field': 'delays'})
        self.invalid(column, 'invalid column mapping')

    def test_other_profile_rejects_parse_json(self):
        batch = self.json_spec()['batch']
        batch['dtos'][2]['fields'] = [f for f in batch['dtos'][2]['fields'] if f['type'] != 'List<Integer>']
        batch['flow'][1]['fields'] = [f for f in batch['flow'][1]['fields'] if f['to'] != 'delays']
        with self.assertRaisesRegex(ValueError, 'payment profile'):
            contract.validate(batch, frozenset(), contract.PROFILE)

    def test_source_from_a_log_policy_call_is_rejected(self):
        self.invalid(lambda b: b['flow'][0].update(onFailure='log'), 'may be null')

    def test_skip_item_inside_a_loop_is_accepted(self):
        spec = self.json_spec()
        batch = spec['batch']
        step = batch['flow'].pop(1)
        step.update(source='job.label', onFailure='skip-item', into='retryJob')
        batch['flow'][3]['steps'].insert(0, step)
        bp.build(self.repo, spec, self.cfg)

    def test_rendered_service_helper_and_tests(self):
        plan = bp.build(self.repo, self.json_spec(), self.cfg)
        rendered = bm.render_project(plan, self.repo)
        service = rendered[BASE + 'service/ExampleServiceImpl.java'][1]
        self.assertIn('import pe.com.claro.shell.example.util.JsonEmbebido;', service)
        self.assertIn('JsonEmbebido.leer(cfg == null ? null : cfg.getConfigValue())', service)
        self.assertIn('retry.setMaxAttempts(JsonEmbebido.entero(n_parseCfg, "maxAttempts", true));', service)
        self.assertIn('retry.setDelays(JsonEmbebido.listaEnteros(n_parseCfg, "retryDelaysMinutesByAttempt", true));', service)
        self.assertIn('retry.setSubject(JsonEmbebido.cadena(n_parseCfg, "mail.subject", false));', service)
        self.assertIn('throw e;', service)
        helper = rendered[BASE + 'util/JsonEmbebido.java'][1]
        for fragment in ('com.fasterxml.jackson.databind.ObjectMapper', 'public static java.util.List<Integer>' if False else 'public static List<Integer> listaEnteros',
                         'JSON embebido invalido"'):
            self.assertIn(fragment, helper)
        self.assertNotIn('getMessage', helper)
        self.assertIn('java.util.List<Integer> delays;', rendered[BASE + 'dto/Retry.java'][1])
        helper_test = rendered[TEST_BASE + 'util/JsonEmbebidoTest.java'][1]
        for name in ('leeValoresTipados', 'obligatorioAusenteFalla', 'tipoIncorrectoFalla', 'elMensajeDeErrorNoExponeElContenido'):
            self.assertIn(name, helper_test)
        flow_test = rendered[TEST_BASE + 'service/ExampleServiceImplTest.java'][1]
        self.assertIn('setConfigValue("{\\"active\\": true,', flow_test)
        self.assertIn('run_falla_parseCfg_JsonInvalido_debeRegistrarFalloGeneral', flow_test)
        self.assertIn('run_falla_parseCfg_CampoObligatorioAusente_debeRegistrarFalloGeneral', flow_test)
        self.assertNotIn('RunWith', helper_test)
        bm.check_quality(rendered, plan, plan['batch'])
        self.assertEqual(rendered['pom.xml'][1].count('<artifactId>jackson-databind</artifactId>'), 1)

    def test_generated_java_parses_as_java8(self):
        import test_batch_shell as existing
        self.adopt(self.json_spec())
        existing.BatchShellTests.test_all_generated_java_parses_as_java8_without_dependency_resolution(self)

    def test_facade_and_mail_adapter_render_contracts(self):
        plan = bp.build(self.repo, self.ports_spec(), self.cfg)
        rendered = bm.render_project(plan, self.repo)
        facade = rendered[BASE + 'util/RestClienteHttp.java'][1]
        for fragment in ('public int ejecutarEstado(', 'public String ejecutar(', 'e.getStatusCode() == 404', 'return 200;',
                         'Integer.parseInt(externalProperties.restConnectTimeoutMs.trim())'):
            self.assertIn(fragment, facade)
        mail = rendered[BASE + 'port/MailerImpl.java'][1]
        self.assertIn('javax.mail', mail)
        self.assertIn('externalProperties.mailSmtpHost', mail)
        self.assertNotIn('RunWith', mail)


class PaymentPortsMaterializationTests(PaymentPortsFixture, unittest.TestCase):
    def test_full_materialization_reports_accepted_scope_and_pending_parameters(self):
        self.adopt(self.ports_spec())
        self.plan()
        first = fm.materialize(self.repo, self.service)
        second = fm.materialize(self.repo, self.service)
        self.assertEqual(first['status'], 'complete')
        self.assertEqual(second['written'], [])
        self.assertEqual(first['profile'], ac.BATCH_SHELL_PAYMENT)
        self.assertEqual(list(first['pendingDeploymentParameters']), ['LOG_DIR'])
        out = self.repo / 'output' / self.service
        for rel in ('config/Example.properties', 'config/log4j.properties', 'src/main/java/pe/com/claro/shell/example/util/ConexionBd.java'):
            self.assertTrue((out / rel).is_file(), rel)
        import validate_generated_service as validator
        result = validator.validate(self.repo, self.service)
        self.assertEqual(result['status'], 'passed', result['violations'])
        register = yaml.safe_load((self.ws / 'assumptions-register.yml').read_bytes())
        self.assertEqual([m['port'] for m in register['assumptions']].count('JobStore'), 3)
        self.assertEqual([m['artifactId'] for m in register['mavenAdditions']], ['javax.mail'])

    def test_generated_java_parses_as_java8(self):
        import test_batch_shell as existing
        self.adopt(self.ports_spec())
        existing.BatchShellTests.test_all_generated_java_parses_as_java8_without_dependency_resolution(self)


if __name__ == '__main__':
    unittest.main()
