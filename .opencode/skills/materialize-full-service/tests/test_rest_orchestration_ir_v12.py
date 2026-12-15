"""IR 1.2 of the generic REST-orchestration backend (persistence INSERT, bounded expressions, outbound headers, technical continuation) and the
leading-slash normalization of Sparx method names. Synthetic fixture only; no Maven, no network, no database."""
from pathlib import Path
import sys
import unittest

REPO = Path(__file__).resolve().parents[4]
SKILLS = REPO / '.opencode' / 'skills'
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(SKILLS / 'materialize-full-service' / 'scripts'))
sys.path.insert(0, str(SKILLS / 'plan-service-implementation' / 'scripts'))
sys.path.insert(0, str(SKILLS / 'service-workspace' / 'scripts'))
sys.path.insert(0, str(SKILLS / 'parse-sparx' / 'scripts'))
import rest_ir_fixture as fx  # noqa: E402
import rest_orchestration_ir as irm  # noqa: E402
import rest_orchestration_ir_materializer as rim  # noqa: E402
import rest_orchestration_ir_scenarios as sc  # noqa: E402
import resolve_target_authority as ra  # noqa: E402
import style_lint  # noqa: E402

PACKAGE = 'com.acme.sample.support'
EV = fx.EV


def ir12():
    """IR 1.2 shape: a registration that continues on technical failures, records the attempt in the database and maps headers per call."""
    doc = fx.ir_with_properties()
    doc['irVersion'] = '1.2'
    doc['externalProperties'].append({'name': 'retryDelayMinutes', 'property': 'sample.retry.delay-minutes', 'env': 'SAMPLE_RETRY_DELAY', 'required': True,
                                      'evidence': EV})
    doc['errorResponse']['bodyPaths'] = {'subType': 'response.audit.subType', 'detail': 'response.audit.detail', 'code': 'response.audit.code'}
    doc['assumptions'] = [{'id': 'A-1', 'statement': 'conservative delegated choice', 'evidence': EV}]
    doc['limitations'] = [{'id': 'L-1', 'statement': 'documented gap, not implemented'}]
    steps = doc['operations'][0]['steps']
    register = steps[-1]
    register['headers'] = [{'name': 'x-request-id', 'value': 'header.x-correlation-id'},
                           {'name': 'Authorization', 'value': {'concat': ['literal:Bearer ', 'property.issuerKeyName']}}]
    register['failureStore'] = 'registerFailure'
    register['statusStore'] = 'registerStatus'
    register['outcomes'] = [{'statuses': [200, 201], 'then': 'continue'}]
    register['otherwise'] = {'then': 'fail', 'error': 'IDT3'}
    steps.append({'id': 's12', 'kind': 'decision', 'evidence': EV, 'condition': {'value': 'var.registerFailure', 'operator': 'not-empty'},
                  'then': [{'id': 's13', 'kind': 'assign', 'activity': 'Calcular intento', 'store': 'attempt',
                            'value': {'add': [{'coalesce': ['var.registered.data.attempt', 'int:0']}, 'int:1']}, 'evidence': EV},
                           {'id': 's14', 'kind': 'sql-insert', 'activity': 'Registrar intento', 'table': 'REQUESTRETRY', 'evidence': EV,
                            'columns': [{'column': 'REQUESTID', 'value': 'request.reference', 'type': 'integer'},
                                        {'column': 'ATTEMPTNUMBER', 'value': 'var.attempt', 'type': 'integer'},
                                        {'column': 'ERRORMESSAGE', 'value': 'var.registerFailure.message'},
                                        {'column': 'NEXTATTEMPTDATE', 'value': {'nowPlusMinutes': 'property.retryDelayMinutes'}, 'type': 'timestamp'},
                                        {'column': 'CREATIONDATE', 'sql': 'SYSDATE'}],
                            'technical': {'timeout': 'IDT2', 'unavailable': 'IDT2', 'internal': 'IDT2'}},
                           {'id': 's15', 'kind': 'decision', 'evidence': EV, 'condition': {'value': 'var.attempt', 'operator': 'greater-or-equal', 'against': 'int:3'},
                            'then': [{'id': 's16', 'kind': 'fail', 'activity': 'Limite de intentos', 'error': 'IDF5', 'evidence': EV}]}]})
    return doc


def plan_of(ir):
    return {'service': {'name': fx.SERVICE, 'package': PACKAGE, 'packagePath': PACKAGE.replace('.', '/')}, 'restOrchestration': irm.validate(ir)}


class MethodRouteTests(unittest.TestCase):
    def test_missing_leading_slash_is_restored_deterministically(self):
        self.assertEqual(ra.method_route('POST-api/v1/orq-invoice/send'), ('POST', '/api/v1/orq-invoice/send'))
        self.assertEqual(ra.method_route('POST-/api/v1/orq-invoice/send'), ('POST', '/api/v1/orq-invoice/send'))
        self.assertEqual(ra.method_route('GET /api/v1/x/{id}'), ('GET', '/api/v1/x/{id}'))
        self.assertIsNone(ra.method_route('POST-send'))            # a bare word is never treated as a route
        self.assertIsNone(ra.method_route('Validar envio'))
        self.assertNotEqual(ra.method_route('POST-api/v1/Send'), ('POST', '/api/v1/send'))   # no case folding


class ValidationTests(unittest.TestCase):
    def test_v12_document_is_valid_and_normalized(self):
        doc = ir12()
        self.assertEqual(irm.validate(doc), doc)
        doc['irVersion'] = 1.2
        self.assertEqual(irm.validate(doc)['irVersion'], '1.2')

    def test_v12_constructs_are_rejected_in_older_versions(self):
        doc = ir12()
        doc['irVersion'] = '1.1'
        with self.assertRaises(irm.IRError) as raised:
            irm.validate(doc)
        text = ' '.join(raised.exception.problems)
        for fragment in ("step kind 'sql-insert' requires", 'failureStore requires', 'assumptions requires', 'bodyPaths'):
            self.assertIn(fragment, text)

    def test_sql_insert_shape_is_closed(self):
        doc = ir12()
        insert = doc['operations'][0]['steps'][-1]['then'][1]
        insert['columns'][4]['sql'] = 'SYSTIMESTAMP'
        insert['columns'][0]['column'] = 'BAD NAME'
        insert['technical']['timeout'] = 'IDF1'
        with self.assertRaises(irm.IRError) as raised:
            irm.validate(doc)
        text = ' '.join(raised.exception.problems)
        self.assertIn("sql: one of ('SYSDATE',)", text)
        self.assertIn('column: SQL identifier required', text)
        self.assertIn('technical.timeout: catalogued technical error required', text)


def ir_with_update():
    doc = ir12()
    doc['operations'][0]['steps'].insert(1, {
        'id': 's20', 'kind': 'sql-update', 'activity': 'Actualizar solicitud', 'evidence': EV,
        'table': 'REQUESTS', 'store': 'affectedRows', 'onEmpty': 'IDF1',
        'columns': [
            {'column': 'STATUS', 'lookup': {'table': 'CATALOG', 'column': 'ID',
                                           'where': {'column': 'DESCRIPTION', 'value': 'literal:OPEN',
                                                     'type': 'text', 'upperCaseColumn': True}}},
            {'column': 'UPDATED', 'sql': 'SYSDATE'},
        ],
        'where': [{'column': 'ID', 'value': 'int:7', 'type': 'integer'}],
        'technical': {'timeout': 'IDT2', 'unavailable': 'IDT2', 'internal': 'IDT2'},
    })
    return doc


class GenerationTests(unittest.TestCase):
    def test_sql_update_renders_bounded_lookup_and_rejects_missing_or_unsafe_predicate(self):
        doc = ir_with_update()
        update = doc['operations'][0]['steps'][1]
        files, _, cov, _ = rim.generate(plan_of(doc))
        base = 'src/main/java/' + PACKAGE.replace('.', '/')
        flow = files[f'{base}/orchestration/CreateQuoteFlow.java']
        self.assertIn('sql.executeUpdate(menTran, new SqlUpdate("REQUESTS")', flow)
        self.assertIn('.lookup("STATUS", "CATALOG", "ID", "DESCRIPTION", Values.text("OPEN"), SqlInsert.Type.TEXT, true)', flow)
        self.assertIn('.where("ID", Values.integer("7"), SqlInsert.Type.INTEGER)', flow)
        self.assertIn('.onEmpty("IDF1")', flow)
        self.assertIn(('runtime:sql-update-required-predicate', 'SqlUpdateTest#refusesUpdateWithoutWhere'), cov)
        findings = [f for path, text in files.items() if path.endswith('.java') for f in style_lint.lint_text(path, text)]
        self.assertEqual([], findings, findings[:5])
        for where in ([], [{'column': 'ID OR 1=1', 'value': 'int:7', 'type': 'integer'}]):
            with self.subTest(where=where), self.assertRaises(irm.IRError):
                update['where'] = where
                irm.validate(doc)

    def test_v12_components_are_generated_lint_clean(self):
        files, _, cov, gaps = rim.generate(plan_of(ir12()))
        base = 'src/main/java/' + PACKAGE.replace('.', '/')
        flow = files[f'{base}/orchestration/CreateQuoteFlow.java']
        self.assertIn('private final SqlWriter sql;', flow)
        self.assertIn('private final Clock clock;', flow)
        self.assertIn('SqlInsert.into("REQUESTRETRY")', flow)
        self.assertIn('.keyword("CREATIONDATE", "SYSDATE")', flow)
        self.assertIn('Expressions.nowPlusMinutes(clock, properties.get("retryDelayMinutes"))', flow)
        self.assertIn('.header("Authorization", Expressions.concat(Values.text("Bearer "), properties.get("issuerKeyName")))', flow)
        self.assertIn('.failureStore("registerFailure")', flow)
        self.assertIn('Expressions.greaterOrEqual(ctx.var("attempt"), Values.integer("3"))', flow)
        self.assertIn('@PersistenceContext', files[f'{base}/persistence/SqlWriter.java'])
        self.assertIn('@JsonValue', files[f'{base}/dto/response/ErrorResponse.java'])
        self.assertIn('call.headers().forEach(target::set);', files[f'{base}/client/RemoteGateway.java'])
        self.assertIn('jsonPath("$.response.audit.subType")', next(t for p, t in files.items() if p.endswith('ControllerTest.java')))
        self.assertIn(('runtime:sql-insert-statement', 'SqlInsertTest#statementBindsTypedValuesAndKeepsDeclaredKeywords'), cov)
        findings = [f for path, text in files.items() if path.endswith('.java') for f in style_lint.lint_text(path, text)]
        self.assertEqual(findings, [], findings[:5])
        self.assertTrue(all(text.isascii() for text in files.values()))

    def test_sql_select_is_validated_generated_lint_clean_and_closed(self):
        doc = ir12()
        steps = doc['operations'][0]['steps']
        select = {'id': 's20', 'kind': 'sql-select', 'activity': 'Consultar casos', 'evidence': EV, 'store': 'rows', 'invalidError': 'IDF1', 'onEmpty': 'IDF1',
                  'from': {'table': 'CASES', 'alias': 'C'},
                  'joins': [{'type': 'left', 'table': 'ERRORS', 'alias': 'N', 'on': {'left': 'C.ID', 'right': 'N.CASEID'}}],
                  'columns': [{'column': 'C.ID', 'as': 'id', 'type': 'integer'}, {'column': 'N.MESSAGE', 'as': 'message', 'type': 'text'}],
                  'where': [{'column': 'C.DAY', 'operator': 'between', 'value': 'request.reference', 'upper': 'request.reference', 'type': 'date'},
                            {'column': 'C.KIND', 'operator': 'equals', 'value': 'int:1', 'type': 'integer', 'optional': True}],
                  'technical': {'timeout': 'IDT2', 'unavailable': 'IDT2', 'internal': 'IDT2'}}
        steps.insert(1, select)
        files, _, cov, _ = rim.generate(plan_of(doc))
        base = 'src/main/java/' + PACKAGE.replace('.', '/')
        flow = files[f'{base}/orchestration/CreateQuoteFlow.java']
        self.assertIn('private final SqlReader reader;', flow)
        self.assertIn('SqlSelect.from("CASES", "C")', flow)
        self.assertIn('.join("LEFT", "ERRORS", "N", "C.ID", "N.CASEID")', flow)
        self.assertIn('.onEmpty("IDF1")', flow)
        self.assertIn('@Transactional(readOnly = true)', files[f'{base}/persistence/SqlReader.java'])
        self.assertIn(('runtime:sql-select-statement', 'SqlSelectTest#statementJoinsFiltersAndConvertsRows'), cov)
        findings = [f for path, text in files.items() if path.endswith('.java') for f in style_lint.lint_text(path, text)]
        self.assertEqual(findings, [], findings[:5])
        bad = ir12()
        bad['operations'][0]['steps'].insert(1, {**select, 'where': [{**select['where'][0], 'column': 'X.DAY'}]})
        with self.assertRaises(irm.IRError):
            irm.validate(bad)
        old = ir12()
        old['irVersion'] = '1.1'
        with self.assertRaises(irm.IRError):
            irm.validate(old)

    def test_technical_continuation_and_sql_steps_are_reached_by_scenarios(self):
        ir = irm.validate(ir12())
        kept, uncovered = sc.scenarios(ir, ir['operations'][0])
        reached = {s for scenario in kept for s in scenario['reached']}
        self.assertTrue({'s13', 's14'} <= reached, uncovered)
        technical = next(s for s in kept if s['label'] == 'S11TechnicalFailure')
        self.assertEqual(technical['end']['status'], 200)

    def test_older_versions_do_not_get_v12_runtime(self):
        files = rim.generate(plan_of(fx.ir_with_properties()))[0]
        self.assertFalse(any('Expressions' in p or '/persistence/' in p for p in files))
        self.assertFalse(any('failureStore' in t for t in files.values()))


if __name__ == '__main__':
    unittest.main()
