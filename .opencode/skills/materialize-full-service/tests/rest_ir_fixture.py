"""Synthetic, service-agnostic REST-orchestration IR fixture (sample domain; no real Sparx export, no real service)."""
import copy
import hashlib

SERVICE = 'dom-sample-orchestrator'
PAGE = 'input/sparx/sample/orchestration.htm'
TEXT = ('<html><body><p>Documented orchestration behavior for the sample service.</p>'
        '<p>Validate mandatory request fields and return IDF1.</p><p>Read settings with a local cache of 60 minutes.</p></body></html>')
EV = ['S1#Documented orchestration behavior for the sample service']


def sha(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def lookup(key):
    return {'lookup': {'from': 'var.settings', 'list': 'data', 'keyField': 'configKey', 'key': key, 'valueField': 'configValue'}}


def tech():
    return {'timeout': 'IDT1', 'unavailable': 'IDT2', 'internal': 'IDT3'}


def ir():
    return copy.deepcopy({
        'irVersion': 1, 'kind': 'rest-orchestration-ir', 'service': SERVICE,
        'sourceBindings': [{'id': 'S1', 'path': PAGE, 'sha256': sha(TEXT)}],
        'headers': [{'name': 'x-correlation-id', 'required': True, 'evidence': EV}, {'name': 'x-user-id', 'required': True, 'evidence': EV},
                    {'name': 'x-app-id', 'required': False, 'evidence': EV}],
        'requestHeaders': {'transactionId': 'x-correlation-id', 'userId': 'x-user-id', 'applicationName': 'x-app-id', 'evidence': EV},
        'contractErrors': {'missingHeader': 'IDF1', 'malformedBody': 'IDF1', 'evidence': EV},
        'errorResponse': {'message': 'SAMPLE_SERVICE_ERROR', 'typeSource': 'exception-class', 'errorListField': 'errors', 'errorJoin': '; ', 'evidence': EV},
        'errors': [
            {'code': 'IDF1', 'category': 'functional', 'httpStatus': 400, 'detail': 'Parametros obligatorios incompletos. {field} presenta valor no valido.', 'evidence': EV},
            {'code': 'IDF2', 'category': 'functional', 'httpStatus': 400, 'detail': 'Error al obtener configuraciones. {detail}', 'evidence': EV},
            {'code': 'IDF3', 'category': 'functional', 'httpStatus': 400, 'detail': 'Datos que no cumplen el formato. {detail}', 'evidence': EV},
            {'code': 'IDF4', 'category': 'functional', 'httpStatus': 400, 'detail': 'Error al validar la referencia.', 'evidence': EV},
            {'code': 'IDF5', 'category': 'functional', 'httpStatus': 422, 'detail': 'Tipo no soportado.', 'evidence': EV},
            {'code': 'IDT1', 'category': 'technical', 'technicalKind': 'timeout', 'httpStatus': 504, 'detail': 'Error de timeout en {service} - Detalle: {detail}', 'evidence': EV},
            {'code': 'IDT2', 'category': 'technical', 'technicalKind': 'unavailable', 'httpStatus': 503, 'detail': 'Error disponibilidad en {service} - Detalle: {detail}', 'evidence': EV},
            {'code': 'IDT3', 'category': 'technical', 'technicalKind': 'internal', 'httpStatus': 500, 'detail': 'Error interno: {detail}', 'evidence': EV}],
        'dependencies': [{'id': 'settings', 'service': 'sod-settings', 'evidence': EV}, {'id': 'registry', 'service': 'dom-registry', 'evidence': EV}],
        'responses': [
            {'id': 'ok', 'httpStatus': 200, 'evidence': EV, 'fields': [{'name': 'code', 'value': 'int:200'}, {'name': 'message', 'value': 'literal:Operacion exitosa.'},
                                                                       {'name': 'data.reference', 'value': 'request.reference'},
                                                                       {'name': 'data.number', 'value': 'var.registered.data.number'}]},
            {'id': 'duplicate', 'httpStatus': 200, 'evidence': EV, 'fields': [{'name': 'code', 'value': 'int:200'},
                                                                              {'name': 'message', 'value': 'literal:Referencia ya registrada.'}]}],
        'operations': [{
            'operationId': 'createQuote', 'method': 'POST', 'path': '/api/v1/quotes', 'requestBody': 'json-object', 'evidence': EV, 'defaultResponse': 'ok',
            'steps': [
                {'id': 's1', 'kind': 'require-fields', 'activity': 'Validar parametros', 'fields': ['request.requestType', 'request.reference', 'request.payload'],
                 'error': 'IDF1', 'evidence': EV},
                {'id': 's2', 'kind': 'allowed-values', 'activity': 'Validar tipo', 'field': 'request.requestType', 'values': ['1', '2'], 'error': 'IDF1', 'evidence': EV},
                {'id': 's3', 'kind': 'require-when', 'activity': 'Validar serie', 'field': 'request.series', 'when': {'field': 'request.mode', 'equals': '2'},
                 'error': 'IDF1', 'evidence': EV},
                {'id': 's4', 'kind': 'remote-call', 'activity': 'Obtener configuraciones', 'dependency': 'settings', 'method': 'GET', 'path': '/api/v1/settings',
                 'query': {'group': 'literal:Properties'}, 'forwardHeaders': True, 'outcomes': [{'statuses': [200], 'then': 'continue'}],
                 'otherwise': {'then': 'fail', 'error': 'IDF2'}, 'technical': tech(), 'cache': {'ttlMinutes': 60, 'staleOnTechnicalFailure': True},
                 'store': 'settings', 'evidence': EV},
                {'id': 's5', 'kind': 'set-default', 'activity': 'Completar emisor', 'target': 'request.payload.H.issuer', 'value': lookup('literal:issuerKey'), 'evidence': EV},
                {'id': 's6', 'kind': 'template-validate', 'activity': 'Validar plantilla', 'template': {'json': lookup('request.requestType')},
                 'target': 'request.payload', 'rules': {'separator': '|', 'ignorePrefix': '$', 'mandatory': 'M', 'conditional': 'C', 'notApplicable': 'N/A',
                                                        'arrayTypeLabel': 'ARRAY', 'types': {'VARCHAR': 'string', 'DOUBLE': 'number', 'INTEGER': 'integer', 'DATE': 'date'}},
                 'messages': {'mandatory': 'El campo {path} es mandatorio.', 'type': 'El campo {path} debe ser de tipo {type}.'},
                 'error': 'IDF3', 'templateMissingError': 'IDF3', 'evidence': EV},
                {'id': 's7', 'kind': 'remote-call', 'activity': 'Validar duplicado', 'dependency': 'registry', 'method': 'GET', 'path': '/api/v1/registrations',
                 'query': {'reference': 'request.reference'}, 'forwardHeaders': True,
                 'outcomes': [{'statuses': [404], 'then': 'continue'}, {'statuses': [200], 'then': 'respond', 'response': 'duplicate'}],
                 'otherwise': {'then': 'fail', 'error': 'IDF4'}, 'technical': tech(), 'store': 'existing', 'evidence': EV},
                {'id': 's8', 'kind': 'map-value', 'activity': 'Mapear tipo', 'source': 'request.requestType', 'mapping': {'1': 'A', '2': 'B'},
                 'store': 'typeCode', 'unmappedError': 'IDF5', 'evidence': EV},
                {'id': 's9', 'kind': 'decision', 'condition': {'value': 'request.mode', 'operator': 'equals', 'values': ['1']}, 'evidence': EV,
                 'then': [{'id': 's9a', 'kind': 'assign', 'activity': 'Serie automatica', 'store': 'series', 'value': 'literal:AUTO', 'evidence': EV}],
                 'else': [{'id': 's9b', 'kind': 'assign', 'activity': 'Serie manual', 'store': 'series', 'value': 'request.series', 'evidence': EV}]},
                {'id': 's10', 'kind': 'build-document', 'activity': 'Construir documento', 'template': {'json': lookup('literal:documentTemplate')},
                 'fills': [{'target': 'header.type', 'value': 'var.typeCode'}, {'target': 'header.series', 'value': 'var.series'},
                           {'target': 'body', 'value': 'request.payload'}], 'store': 'document', 'templateMissingError': 'IDF3', 'evidence': EV},
                {'id': 's11', 'kind': 'remote-call', 'activity': 'Registrar', 'dependency': 'registry', 'method': 'POST', 'path': '/api/v1/registrations',
                 'body': 'var.document', 'forwardHeaders': True, 'outcomes': [{'statuses': [200, 201], 'then': 'continue'}],
                 'otherwise': {'then': 'fail', 'error': 'IDF4'}, 'technical': tech(), 'store': 'registered', 'evidence': EV}]}],
        'unresolved': []})


def ir_variant():
    """Second shape: GET with path/query parameters, a final decision that always ends the flow, no error list field, no remote call."""
    doc = ir()
    doc['errorResponse'].pop('errorListField')
    doc['operations'].append({
        'operationId': 'getQuote', 'method': 'GET', 'path': '/api/v1/quotes/{quoteId}', 'requestBody': None, 'evidence': EV,
        'parameters': {'path': ['quoteId'], 'query': [{'name': 'channel', 'required': False}]},
        'steps': [
            {'id': 'g1', 'kind': 'require-fields', 'activity': 'Validar identificador', 'fields': ['params.quoteId'], 'error': 'IDF1', 'evidence': EV},
            {'id': 'g2', 'kind': 'decision', 'condition': {'value': 'params.channel', 'operator': 'in', 'values': ['web', 'app']}, 'evidence': EV,
             'then': [{'id': 'g3', 'kind': 'respond', 'activity': 'Responder', 'response': 'duplicate', 'evidence': EV}],
             'else': [{'id': 'g4', 'kind': 'fail', 'activity': 'Rechazar canal', 'error': 'IDF4', 'evidence': EV}]}]})
    return doc


def ir_with_properties():
    """IR 1.1: externalized runtime configuration used as a lookup key and as a document fill (values are supplied at deployment)."""
    doc = ir()
    doc['irVersion'] = '1.1'
    doc['externalProperties'] = [
        {'name': 'issuerKeyName', 'property': 'sample.company-defaults.issuer-key', 'env': 'SAMPLE_ISSUER_KEY', 'required': True, 'evidence': EV},
        {'name': 'channelLabel', 'property': 'sample.company-defaults.channel-label', 'env': 'SAMPLE_CHANNEL_LABEL', 'required': False,
         'description': 'optional label of the channel', 'evidence': EV}]
    steps = doc['operations'][0]['steps']
    steps[4]['value'] = lookup('property.issuerKeyName')
    steps[9]['fills'].append({'target': 'header.channel', 'value': 'property.channelLabel'})
    return doc


def contract_operation():
    """Reconciled contract shape that the IR must equal (headers, parameters, body)."""
    headers = [{'name': 'x-correlation-id', 'required': True}, {'name': 'x-user-id', 'required': True}, {'name': 'x-app-id', 'required': False}]
    return {'operationId': 'createQuote', 'method': 'POST', 'path': '/api/v1/quotes',
            'contract': {'parameters': {'path': [], 'query': [], 'header': headers, 'cookie': []}, 'requestBody': {'content': {'application/json': {}}},
                         'responses': {'200': {'description': 'ok'}}}}


def base_spec():
    return {'service': {'name': SERVICE, 'contractMode': 'sparx-only'}, 'operations': [contract_operation()],
            'readiness': {'contractComplete': True, 'behaviorComplete': True, 'strictImplementationReady': True, 'implementationReady': True, 'blockers': []},
            'unresolved': {'conflicts': [], 'ambiguities': [], 'missingEvidence': []}, 'validation': {'warnings': [], 'errors': []}}
