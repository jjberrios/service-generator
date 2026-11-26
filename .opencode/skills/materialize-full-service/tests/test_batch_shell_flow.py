"""Synthetic tests of the REST/SOAP/SFTP/text-file flow dialect of the payment batch profile (IR modeled on a financing-documents flow)."""
from pathlib import Path
import copy
import re
import sys
import unittest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_batch_shell import dump, sha
from test_batch_shell_payment import PaymentFixture, PAYMENT_ARCH, BASE, EV
import archetype_contract as ac
import batch_shell_contract as contract
import batch_shell_flow as flow
import batch_shell_plan as bp
import batch_shell_materializer as bm
import full_materializer as fm

TEST = 'src/test/java/pe/com/claro/shell/example/service/ExampleServiceImplTest.java'
SERVICE = BASE + 'service/ExampleServiceImpl.java'


def lit(value):
    return {'literal': value}


def var(name):
    return {'variable': name}


def prop(key):
    return {'property': key}


def field(of, path, kind='string'):
    return {'field': {'of': of, 'path': path, 'as': kind}}


def flow_batch(bindings):
    def props(*specs):
        return [{'key': key, 'field': fld, 'secret': secret, 'evidence': EV} for key, fld, secret in specs]
    properties = props(
        ('fin.sftp.host', 'sftpHost', False), ('fin.sftp.user', 'sftpUser', False), ('fin.sftp.port', 'sftpPort', False),
        ('fin.sftp.pass', 'sftpPass', True), ('fin.enc.user', 'encUser', True), ('fin.enc.clave', 'encClave', True),
        ('fin.ruta.origen', 'rutaOrigen', False), ('fin.ruta.destino', 'rutaDestino', False), ('fin.archivo.fecha', 'archivoFecha', False),
        ('fin.dir.local', 'dirLocal', False), ('fin.separador', 'separador', False), ('fin.cuotas.url', 'cuotasUrl', False),
        ('fin.control.url', 'controlUrl', False), ('fin.correo.url', 'correoUrl', False), ('fin.cliente', 'cliente', False),
        ('fin.app', 'appId', False))
    variables = [{'name': n, 'type': t, 'evidence': EV, **extra} for n, t, extra in (
        ('msId', 'string', {}), ('userApp', 'string', {'secret': True}), ('userKey', 'string', {'secret': True}),
        ('diaCorte', 'string', {}), ('fechaCorte', 'string', {}), ('periodo', 'string', {}), ('dia', 'string', {}),
        ('rutaFinal', 'string', {}), ('cuotas', 'list', {}), ('correl', 'integer', {'initial': 1}),
        ('total', 'decimal', {'initial': 0}), ('cant', 'integer', {'initial': 0}), ('estado', 'integer', {'initial': 0}),
        ('obs', 'string', {}), ('nombreResultado', 'string', {}))]
    headers = [{'name': 'x-request-id', 'value': var('msId')}, {'name': 'user_key', 'value': var('userKey')},
               {'name': 'x-app-id', 'value': prop('fin.app')}]
    s = lambda sid, kind, **kw: {'id': sid, 'kind': kind, 'evidence': EV, **kw}
    steps = [
        s('marca', 'compute-date', op='now', format='yyyyMMddHHmmssss', target='msId'),
        s('auth', 'soap-decrypt', encryptedUser='fin.enc.user', encryptedPassword='fin.enc.clave', idTransaccion=var('msId'),
          outputs={'userApp': 'userApp', 'userKey': 'userKey'}, onFailure='fail-outcome'),
        s('abrir', 'connect', connection='Source', onFailure='continue'),
        s('leer', 'read-value-file', connection='Source', remoteDirectory='fin.ruta.origen', filename='fin.archivo.fecha',
          localDirectory='fin.dir.local', target='diaCorte', fallback={'none': True}),
        s('corte', 'compute-date', op='cutoff', dayVariable='diaCorte', format='yyyy-MM-dd', whenDayMissing='today', target='fechaCorte'),
        s('per', 'compute-date', op='period', source='fechaCorte', previousMonthDays=[1, 2], target='periodo', dayTarget='dia'),
        s('ruta', 'assign', target='rutaFinal',
          value={'concat': [prop('fin.ruta.destino'), lit('/'), var('periodo'), lit('/'), var('dia')]}),
        s('obtenerCuotas', 'rest-call', method='GET', url='fin.cuotas.url', headers=headers,
          query=[{'name': 'fechaCorte', 'value': var('fechaCorte')}],
          success={'status': [200], 'arraySizeGreaterThan': {'path': 'data', 'value': 0}},
          extract=[{'path': 'data', 'as': 'list', 'target': 'cuotas'}], onFailure='fail-outcome'),
        s('abrirCab', 'open-file', directory='fin.dir.local', filename=lit('cabecera.txt'), separator='fin.separador', onFailure='fail-outcome'),
        s('cuotasLoop', 'for-each', list='cuotas', item='cuota', steps=[
            s('esCliente', 'if', condition={'left': field('cuota', 'isClient'), 'op': 'equals', 'right': 'S'}, then=[
                s('registrar', 'write-record', file='abrirCab', onFailure='next-item', fields=[
                    {'concat': [lit('COB'), {'leftpad': {'value': var('correl'), 'width': 5, 'pad': '0'}}]},
                    field('cuota', 'numero'), field('cuota', 'importe', 'decimal'), field('cuota', 'nota')],
                    after=[{'increment': 'correl'}, {'increment': 'cant'},
                           {'add': {'variable': 'total', 'value': field('cuota', 'importe', 'decimal')}}])])]),
        s('cerrarCab', 'close-file', file='abrirCab'),
        s('subir', 'put-file', connection='Source', localDirectory=prop('fin.dir.local'), remoteDirectory=var('rutaFinal'),
          filename=lit('cabecera.txt'), onFailure='continue'),
        s('cerrar', 'disconnect', connection='Source'),
    ]
    final = [
        s('nombre', 'assign', target='nombreResultado', value={'concat': [lit('resultado-'), {'now': 'yyyyMMdd'}, lit('.txt')]}),
        s('reabrir', 'connect', connection='Source', onFailure='continue'),
        s('resultado', 'result-file', directory='fin.dir.local', filename=var('nombreResultado'), separator='fin.separador',
          fields=[var('fechaCorte'), var('rutaFinal'), var('estado'), var('obs')], onFailure='continue'),
        s('subirRes', 'put-file', connection='Source', localDirectory=prop('fin.dir.local'), remoteDirectory=prop('fin.ruta.destino'),
          filename=var('nombreResultado'), onFailure='continue'),
        s('correo', 'rest-call', method='POST', url='fin.correo.url', headers=headers[:1] + headers[2:],
          body={'object': [{'name': 'idTransaccion', 'value': var('msId')},
                           {'name': 'listaArchivosAdjuntos', 'value': {'attachments': {
                               'files': ['abrirCab', 'resultado'], 'wrapper': 'archivoAdjunto', 'nameField': 'nombre', 'contentField': 'archivo'}}}]},
          success={'status': [200]}, onFailure='continue'),
        s('guardarControl', 'if', condition={'left': var('estado'), 'op': 'equals', 'right': 0}, then=[
            s('control', 'rest-call', method='POST', url='fin.control.url', headers=headers,
              body={'object': [{'name': 'cutoffDate', 'value': var('fechaCorte')},
                               {'name': 'billingControl', 'value': {'array': [{'object': [
                                   {'name': 'headerFileName', 'value': lit('cabecera.txt')},
                                   {'name': 'processedQuotes', 'value': var('cant')},
                                   {'name': 'processedAmount', 'value': var('total')}]}]}}]},
              success={'status': [201]}, onFailure='continue')]),
        s('cerrarFinal', 'disconnect', connection='Source'),
    ]
    return {'version': 1, 'sourceBindings': bindings, 'properties': properties,
            'connections': [{'id': 'Source', 'username': 'fin.sftp.user', 'host': 'fin.sftp.host', 'port': 'fin.sftp.port',
                             'password': 'fin.sftp.pass', 'credentialMode': 'resolved-external', 'evidence': EV}],
            'variables': variables, 'steps': steps, 'finalSteps': final,
            'failureAssignments': [{'target': 'estado', 'value': lit(1), 'evidence': EV},
                                   {'target': 'obs', 'value': {'failureDetail': True}, 'evidence': EV}],
            'outcomes': {'success': 'idf0', 'sftpFailure': 'idt2', 'generalFailure': 'idt3', 'evidence': EV}}


class FlowFixture(PaymentFixture):
    def setUp(self):
        super().setUp()
        self.spec = copy.deepcopy(self.spec)
        self.sftp_batch = copy.deepcopy(self.spec['batch'])
        self.spec['batch'] = flow_batch(self.spec['batch']['sourceBindings'])
        self.save()

    def save(self):
        dump(self.ws / 'service-spec.yml', self.spec)
        dump(self.ws / 'sparx-spec.yml', {'service': self.spec['service'], 'batch': self.spec['batch']})
        self.review()
        self.authorize()

    def validate(self, batch):
        gen = yaml.safe_load((self.arch / 'archetype.yml').read_bytes())['generation']
        return contract.validate(copy.deepcopy(batch), contract.features_of(gen), ac.BATCH_SHELL_PAYMENT)

    def mutate(self, change):
        batch = copy.deepcopy(self.spec['batch'])
        change(batch)
        return batch

    def find(self, batch, sid):
        return next(x for x in flow.all_steps(batch) if x['id'] == sid)

    def assert_stops(self, change, pattern):
        with self.assertRaisesRegex(ValueError, pattern):
            self.validate(self.mutate(change))


class FlowValidationTests(FlowFixture, unittest.TestCase):
    def test_complete_flow_is_valid_and_other_profiles_still_reject_it(self):
        self.validate(self.spec['batch'])
        gen = yaml.safe_load((REPO_ARCH / 'claro-java-8-shell/v1.0.0/archetype.yml').read_bytes())['generation']
        with self.assertRaises(ValueError):
            contract.validate(copy.deepcopy(self.spec['batch']), contract.features_of(gen), contract.PROFILE)

    def test_sftp_only_ir_keeps_the_original_walker(self):
        self.assertFalse(flow.is_extended(self.sftp_batch))
        self.validate(self.sftp_batch)

    def test_rest_call_rules(self):
        cases = [
            (lambda b: self.find(b, 'obtenerCuotas').update(method='PUT'), 'GET or POST'),
            (lambda b: self.find(b, 'obtenerCuotas').update(body={'object': [{'name': 'a', 'value': lit('x')}]}), 'GET does not carry a body'),
            (lambda b: self.find(b, 'control').pop('body'), 'POST requires a body'),
            (lambda b: self.find(b, 'obtenerCuotas').update(onFailure='next-item'), 'next-item is only valid inside'),
            (lambda b: self.find(b, 'obtenerCuotas')['success'].update(status=[201]), 'needs success.status'),
            (lambda b: self.find(b, 'obtenerCuotas')['success'].update(status=[404]), '2xx'),
            (lambda b: self.find(b, 'obtenerCuotas').update(url='fin.sftp.pass'), 'wrong secret classification'),
            (lambda b: self.find(b, 'obtenerCuotas')['headers'].append({'name': 'X-App-Id', 'value': lit('x')}), 'duplicate headers'),
            (lambda b: self.find(b, 'obtenerCuotas')['query'].append({'name': 'k', 'value': var('userKey')}), 'secret variable'),
            (lambda b: self.find(b, 'obtenerCuotas')['extract'][0].update(target='msId'), 'must be of type list'),
            (lambda b: self.find(b, 'obtenerCuotas').update(unexpected=1), 'unsupported fields'),
        ]
        for change, pattern in cases:
            with self.subTest(pattern=pattern):
                self.assert_stops(change, pattern)

    def test_soap_decrypt_outputs_must_be_secret_variables(self):
        self.assert_stops(lambda b: next(v for v in b['variables'] if v['name'] == 'userKey').pop('secret'), 'declared secret')
        self.assert_stops(lambda b: self.find(b, 'auth').update(encryptedUser='fin.app'), 'secret classification')

    def test_dates_and_variables_are_closed(self):
        cases = [
            (lambda b: self.find(b, 'marca').update(format='dd/MM/yyyy'), 'unsupported date format'),
            (lambda b: self.find(b, 'corte').update(whenDayMissing='yesterday'), 'whenDayMissing'),
            (lambda b: self.find(b, 'per').update(previousMonthDays=[]), 'previousMonthDays'),
            (lambda b: self.find(b, 'per').update(op='weekday'), 'op must be'),
            (lambda b: self.find(b, 'corte').update(dayVariable='nope'), 'unknown variable'),
            (lambda b: next(v for v in b['variables'] if v['name'] == 'correl').pop('initial'), 'explicit initial'),
            (lambda b: self.find(b, 'ruta').update(value={'literal': 3}), 'type mismatch'),
            (lambda b: self.find(b, 'ruta').update(value={'eval': 'x'}), 'unsupported value form'),
            (lambda b: self.find(b, 'ruta').update(target='cuotas'), 'type mismatch|not allowed|unknown'),
        ]
        for change, pattern in cases:
            with self.subTest(pattern=pattern):
                self.assert_stops(change, pattern)

    def test_variable_used_before_assignment_is_rejected(self):
        def reorder(batch):
            batch['steps'].insert(0, batch['steps'].pop(5))
        self.assert_stops(reorder, 'before any assignment')

    def test_files_records_and_counters(self):
        cases = [
            (lambda b: self.find(b, 'registrar').update(file='nope'), 'previously opened'),
            (lambda b: self.find(b, 'registrar').update(fields=[]), 'record fields required'),
            (lambda b: self.find(b, 'registrar').update(after=[{'increment': 'total'}]), 'must be of type integer'),
            (lambda b: self.find(b, 'registrar').update(after=[{'add': {'variable': 'total', 'value': lit(1)}}]), 'same type'),
            (lambda b: self.find(b, 'registrar').update(after=[{'reset': 'cant'}]), 'unsupported after'),
            (lambda b: self.find(b, 'abrirCab').update(separator='nope'), 'unknown property'),
            (lambda b: self.find(b, 'correo')['body']['object'][1]['value']['attachments'].update(files=['ghost']), 'previously declared'),
            (lambda b: self.find(b, 'correo')['body']['object'][1]['value']['attachments'].update(files=['resultado', 'abrirCab', 'abrirCab']), 'previously declared'),
        ]
        for change, pattern in cases:
            with self.subTest(pattern=pattern):
                self.assert_stops(change, pattern)

    def test_attachments_need_files_declared_before_the_call(self):
        def move(batch):
            call = batch['finalSteps'].pop(4)
            batch['finalSteps'].insert(0, call)
        self.assert_stops(move, 'previously declared')

    def test_final_steps_run_on_every_exit_so_they_must_continue(self):
        self.assert_stops(lambda b: self.find(b, 'correo').update(onFailure='fail-outcome'), 'final steps must declare onFailure: continue')
        self.assert_stops(lambda b: self.find(b, 'reabrir').pop('onFailure'), 'must declare onFailure')
        self.assert_stops(lambda b: b['finalSteps'].insert(0, {'id': 'again', 'kind': 'list-name', 'connection': 'Source',
                                                               'remoteDirectory': 'fin.ruta.origen', 'date': 'fin.app', 'dateFormat': 'fin.app',
                                                               'onFailure': 'abort', 'emptyPolicy': 'success', 'evidence': EV}), 'final steps do not support')

    def test_conditions_loops_and_connections(self):
        cases = [
            (lambda b: self.find(b, 'esCliente')['condition'].update(op='contains'), 'unsupported condition operator'),
            (lambda b: self.find(b, 'esCliente')['condition'].update(right=1), 'right literal type'),
            (lambda b: self.find(b, 'cuotasLoop').update(list='msId'), 'list variable'),
            (lambda b: self.find(b, 'cuotasLoop').update(item='msId'), 'collides'),
            (lambda b: self.find(b, 'cuotasLoop')['steps'].append({'id': 'inner', 'kind': 'for-each', 'list': 'cuotas', 'item': 'x',
                                                                    'steps': [], 'evidence': EV}), 'nested loops'),
            (lambda b: self.find(b, 'subir').update(connection='Ghost'), 'unknown connection'),
            (lambda b: self.find(b, 'cerrar').update(connection='Ghost'), 'unknown connection'),
            (lambda b: b['steps'].remove(self.find(b, 'abrir')), 'before connect'),
            (lambda b: self.find(b, 'esCliente').update(evidence=[]), 'bound evidence'),
        ]
        for change, pattern in cases:
            with self.subTest(pattern=pattern):
                self.assert_stops(change, pattern)

    def test_failure_assignments_are_typed_and_not_secret(self):
        self.assert_stops(lambda b: b['failureAssignments'][0].update(value=lit('x')), 'type mismatch')
        self.assert_stops(lambda b: b['failureAssignments'].append({'target': 'userKey', 'value': {'failureDetail': True}, 'evidence': EV}),
                          'failureDetail fills a string variable')

    def test_variable_secret_flows_only_into_headers(self):
        self.assert_stops(lambda b: self.find(b, 'correo')['body']['object'].append({'name': 'k', 'value': var('userKey')}), 'secret variable')

    def test_evidence_grounding_covers_new_sections(self):
        import batch_evidence
        entries = {label for label, _ in batch_evidence._evidence_lists(self.spec['batch'])}
        self.assertTrue({'finalSteps[correo]', 'variables[msId]', 'failureAssignments[estado]'} <= entries)
        self.assertIn('steps[cuotasLoop]/esCliente/registrar', entries)
        self.assertIn('finalSteps[guardarControl]/control', entries)
        batch = self.mutate(lambda b: self.find(b, 'control').update(evidence=['ea#not in the source page']))
        dump(self.ws / 'sparx-spec.yml', {'service': self.spec['service'], 'batch': batch})
        with self.assertRaises(batch_evidence.EvidenceError):
            batch_evidence.verify(batch, self.repo)


REPO_ARCH = Path(__file__).resolve().parents[4] / 'archetypes'


class FlowRenderTests(FlowFixture, unittest.TestCase):
    def render(self):
        plan = bp.build(self.repo, self.spec, self.cfg)
        return plan, bm.render_project(plan, self.repo)

    def test_service_uses_the_template_clients_and_closed_constructs(self):
        plan, rendered = self.render()
        self.assertEqual(plan['mavenAdditions'], [])
        service = rendered[SERVICE][1]
        for expected in ('private ExampleHttpClient restClient;', 'restClient.exchange("GET", externalProperties.cuotasUrl',
                         'ebsConsultaClavesWSService.desencriptar(idTx, request)', 'v_userKey = credenciales_auth.getClave();',
                         'headers_obtenerCuotas.put("user_key", valorTexto(v_userKey));', 'ahora("yyyyMMddHHmmssss")',
                         'fechaCorte(v_diaCorte, "yyyy-MM-dd")', 'periodo(v_fechaCorte, 1, 2)', 'for (JsonNode it_cuota : elementos(v_cuotas))',
                         'rellenarIzquierda(v_correl, 5, \'0\')', 'registro(externalProperties.separador',
                         'java.nio.charset.StandardCharsets.UTF_8', 'adjuntar(body_correo_1, a_abrirCab, f_abrirCab, "archivoAdjunto", "nombre", "archivo")',
                         'hre_control.getStatusCode() != 201', '"S".equals(jsonTexto(it_cuota, "isClient"))',
                         'Integer.valueOf(0).equals(v_estado)', 'v_total = v_total.add(', 'static String periodo(String fechaIso, Integer... diasMesAnterior)',
                         'Proceso detenido: " + stage + " - " + detalleFallo(e)', 'continue;', 'batchConn_Source.enviarArchivo('):
            self.assertIn(expected, service)
        self.assertNotIn('lombok', service.lower())
        self.assertNotIn('Lombok', ''.join(t for _, t in rendered.values()))
        self.assertLess(service.index('catch (Exception e)'), service.index('// Sparx step: nombre'))
        self.assertLess(service.index('} finally {'), service.index('// Sparx step: nombre'))
        self.assertNotIn('class ExampleHttpClient', service)
        self.assertEqual(plan['mavenAdditions'], [])

    def test_decrypted_credentials_are_never_logged_or_written_to_files(self):
        _, rendered = self.render()
        service = rendered[SERVICE][1]
        self.assertNotIn('logger.info(msjTrx + v_userKey', service)
        self.assertNotRegex(service, r'registro\([^)]*v_userKey')
        self.assertNotRegex(service, r'query_\w+\.put\([^)]*v_userKey')

    def test_tests_are_junit4_programmatic_mockito_derived_from_the_ir(self):
        _, rendered = self.render()
        test = rendered[TEST][1]
        self.assertNotIn('RunWith', test)
        self.assertIn('mock(ExampleHttpClient.class)', test)
        for expected in ('run_cuandoFlujoExitoso_debeEjecutarLosPasosDeclarados', 'run_falla_obtenerCuotas_terminaConFalloGeneral',
                         'run_falla_auth_terminaConFalloGeneral', 'run_falla_leer_usaValorAlternativo',
                         'helper_per_periodoRetrocedeUnMesSoloEnLosDiasDeclarados', 'helper_corte_fechaCorteUsaMesActualYDiaDelArchivo',
                         'helper_rellenarIzquierda', 'helper_registro', 'Assert.assertEquals("k", headers_obtenerCuotas.getValue().get("user_key"))',
                         '\\"isClient\\": \\"S\\"', 'new HttpResponseException(201', '"2026-01-01", 1, 2', 'descargaConContenido("05")'):
            self.assertIn(expected, test)
        self.assertNotIn('run_falla_control', test)
        self.assertNotIn('run_falla_correo_terminaConFalloGeneral', test)

    def test_required_properties_and_config_list_declared_keys_only(self):
        plan = bp.build(self.repo, self.spec, self.cfg)
        keys = {r['key'] for r in bm.property_records(plan['batch'], ac.BATCH_SHELL_PAYMENT)}
        self.assertTrue({'fin.cuotas.url', 'fin.separador', 'rest.read.timeout.ms'} <= keys)
        secrets = {r['key'] for r in bm.property_records(plan['batch'], ac.BATCH_SHELL_PAYMENT) if r['secret']}
        self.assertEqual(secrets, {'fin.sftp.pass', 'fin.enc.user', 'fin.enc.clave'})

    def test_full_materialization_is_guarded_idempotent_and_valid(self):
        self.plan()
        first = fm.materialize(self.repo, self.service)
        second = fm.materialize(self.repo, self.service)
        self.assertEqual(first['status'], 'complete')
        self.assertEqual(second['written'], [])
        out = self.repo / 'output' / self.service
        self.assertTrue((out / SERVICE).is_file())
        trace = yaml.safe_load((self.ws / 'tests-traceability.yml').read_bytes())
        self.assertTrue(any(t['method'].startswith('helper_') for t in trace['tests']))
        import validate_generated_service as validator
        result = validator.validate(self.repo, self.service)
        self.assertEqual(result['status'], 'passed', result['violations'])

    def test_manual_edits_of_the_generated_service_are_protected(self):
        self.plan()
        fm.materialize(self.repo, self.service)
        target = self.repo / 'output' / self.service / SERVICE
        target.write_text(target.read_text(encoding='utf-8') + '\n// edicion manual\n', encoding='utf-8')
        with self.assertRaises(fm.MaterializationError):
            fm.materialize(self.repo, self.service)

    def test_generated_java_parses_as_java8(self):
        import test_batch_shell as existing
        existing.BatchShellTests.test_all_generated_java_parses_as_java8_without_dependency_resolution(self)

    def test_decrypted_sftp_credentials_use_the_ms_transaction_id(self):
        batch = copy.deepcopy(self.spec['batch'])
        batch['properties'] = [dict(p, secret=True) if p['key'] in ('fin.sftp.user',) else p for p in batch['properties']]
        batch['connections'][0].update(credentialMode='decrypted-soap', idTransaccion='msId')
        self.spec['batch'] = batch
        self.save()
        plan = bp.build(self.repo, self.spec, self.cfg)
        rendered = bm.render_project(plan, self.repo)
        service, test = rendered[SERVICE][1], rendered[TEST][1]
        self.assertIn('crearConexionSource(msjTrx, v_msId)', service)
        self.assertIn('protected SFTPConnectionManager crearConexionSource(String msjTrx, String idTx) throws Exception', service)
        self.assertIn('desencriptarCredenciales(idTx, externalProperties.sftpUser, externalProperties.sftpPass)', service)
        self.assertIn('crearConexionSource(anyString(), any())', test)
        batch['connections'][0]['idTransaccion'] = 'nope'
        with self.assertRaisesRegex(ValueError, 'unknown variable'):
            self.validate(batch)
        batch['connections'][0].update(credentialMode='resolved-external', idTransaccion='msId')
        with self.assertRaisesRegex(ValueError, 'only applies to decrypted-soap'):
            self.validate(batch)

    def test_reformat_date_and_literal_fallbacks(self):
        batch = copy.deepcopy(self.spec['batch'])
        batch['variables'].append({'name': 'fechaCompacta', 'type': 'string', 'evidence': EV})
        batch['steps'].insert(6, {'id': 'compacta', 'kind': 'compute-date', 'op': 'reformat', 'source': 'fechaCorte',
                                  'format': 'yyyyMMdd', 'target': 'fechaCompacta', 'evidence': EV})
        self.find(batch, 'leer')['fallback'] = {'literal': '01'}
        self.spec['batch'] = batch
        self.save()
        plan = bp.build(self.repo, self.spec, self.cfg)
        service = bm.render_project(plan, self.repo)[SERVICE][1]
        self.assertIn('v_fechaCompacta = reformatear(v_fechaCorte, "yyyyMMdd");', service)
        self.assertIn('v_diaCorte = "01";', service)

    def string_value_batch(self):
        batch = copy.deepcopy(self.spec['batch'])
        batch['variables'].append({'name': 'separador', 'type': 'string', 'evidence': EV})
        batch['steps'].insert(7, {'id': 'sep', 'kind': 'assign', 'target': 'separador', 'value': lit('|'), 'evidence': EV})
        self.find(batch, 'obtenerCuotas')['url'] = {'concat': [prop('fin.cuotas.url'), lit('/'), var('msId')]}
        self.find(batch, 'abrirCab')['separator'] = var('separador')
        self.find(batch, 'resultado')['separator'] = var('separador')
        self.find(batch, 'leer')['remoteDirectory'] = {'concat': [prop('fin.ruta.origen'), lit('/')]}
        return batch

    def test_closed_string_values_for_url_separator_and_read_remote_directory(self):
        batch = self.string_value_batch()
        self.validate(batch)
        self.spec['batch'] = batch
        self.save()
        plan = bp.build(self.repo, self.spec, self.cfg)
        rendered = bm.render_project(plan, self.repo)
        service, test = rendered[SERVICE][1], rendered[TEST][1]
        for expected in ('restClient.exchange("GET", texto(externalProperties.cuotasUrl, "/", v_msId), query_obtenerCuotas',
                         'registro(v_separador, new Object[]', 'texto(externalProperties.rutaOrigen, "/"), externalProperties.archivoFecha'):
            self.assertIn(expected, service)
        self.assertEqual(service.count('registro(v_separador,'), 2)
        self.assertIn('eq("GET"), anyString()', test)
        self.assertIn('http://localhost/fin.cuotas.url', test)

    def test_closed_string_values_keep_variable_and_secret_rules(self):
        base = self.string_value_batch

        def with_change(change):
            batch = base()
            change(batch)
            with self.assertRaises(ValueError) as ctx:
                self.validate(batch)
            return str(ctx.exception)
        url = lambda b: self.find(b, 'obtenerCuotas')
        sep = lambda b: self.find(b, 'abrirCab')
        cases = [
            (lambda b: url(b).update(url={'concat': [prop('fin.cuotas.url'), var('ghost')]}), 'unknown variable'),
            (lambda b: url(b).update(url={'concat': [prop('fin.cuotas.url'), var('userKey')]}), 'secret variable'),
            (lambda b: url(b).update(url={'concat': [prop('fin.sftp.pass'), lit('/')]}), 'wrong secret classification'),
            (lambda b: url(b).update(url={'concat': [prop('fin.nope'), lit('/')]}), 'unknown property'),
            (lambda b: url(b).update(url=var('correl')), 'not allowed here'),
            (lambda b: (b['variables'].append({'name': 'tarde', 'type': 'string', 'evidence': EV}),
                        url(b).update(url={'concat': [prop('fin.cuotas.url'), var('tarde')]})), 'before any assignment'),
            (lambda b: sep(b).update(separator=var('cuotas')), 'not allowed here'),
            (lambda b: sep(b).update(separator=var('userKey')), 'secret variable'),
            (lambda b: sep(b).update(separator=var('ghost')), 'unknown variable'),
            (lambda b: b['steps'].remove(self.find(b, 'sep')), 'before any assignment'),
            (lambda b: self.find(b, 'leer').update(remoteDirectory={'concat': [prop('fin.ruta.origen'), var('userKey')]}), 'secret variable'),
            (lambda b: self.find(b, 'leer').update(remoteDirectory=var('correl')), 'not allowed here'),
            (lambda b: self.find(b, 'leer').update(remoteDirectory='fin.nope'), 'unknown property'),
        ]
        for change, pattern in cases:
            with self.subTest(pattern=pattern):
                self.assertRegex(with_change(change), pattern)

    def test_minimal_rest_only_flow_needs_no_sftp_connection(self):
        batch = {'version': 1, 'sourceBindings': self.spec['batch']['sourceBindings'],
                 'properties': [{'key': 'fin.cuotas.url', 'field': 'cuotasUrl', 'secret': False, 'evidence': EV}],
                 'connections': [], 'variables': [],
                 'steps': [{'id': 'ping', 'kind': 'rest-call', 'method': 'GET', 'url': 'fin.cuotas.url', 'evidence': EV,
                            'success': {'status': [200]}, 'onFailure': 'fail-outcome'}],
                 'outcomes': {'success': 'idf0', 'sftpFailure': 'idt2', 'generalFailure': 'idt3', 'evidence': EV}}
        self.spec['batch'] = batch
        self.save()
        plan = bp.build(self.repo, self.spec, self.cfg)
        rendered = bm.render_project(plan, self.repo)
        self.assertIn('restClient.exchange("GET"', rendered[SERVICE][1])
        self.assertNotIn('SFTPConnectionManager batchConn', rendered[SERVICE][1])


if __name__ == '__main__':
    unittest.main()
