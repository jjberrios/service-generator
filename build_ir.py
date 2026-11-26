import hashlib, yaml, sys
from pathlib import Path

ROOT = Path('.')
PAGES = {'S1': 1096, 'S2': 1099, 'S3': 1101, 'S4': 1102, 'S5': 1107, 'S7': 1112, 'S8': 1114, 'S9': 1115, 'S10': 1116, 'S11': 1097, 'S12': 1098}
bindings = []
for sid, n in PAGES.items():
    p = f'input/sparx/EARoot/EA5/EA{n}.htm'
    bindings.append({'id': sid, 'path': p, 'sha256': hashlib.sha256((ROOT / p).read_bytes()).hexdigest()})


def ev(*pairs):
    return [f'{a}#{b}' for a, b in pairs]


E_VAL = ev(('S1', 'Si algún parámetro no cumple con las validaciones, devolver código HTTP 400'))
tech = {'timeout': 'IDT1', 'unavailable': 'IDT2', 'internal': 'IDT3'}
n = [0]


def sid():
    n[0] += 1
    return f's{n[0]}'


def step(kind, activity=None, evidence=None, **kw):
    d = {'id': sid(), 'kind': kind}
    if activity:
        d['activity'] = activity
    d['evidence'] = evidence
    d.update(kw)
    return d


def hdrs(extra=None):
    h = [{'name': 'x-correlation-id', 'value': 'header.transactionid'},
         {'name': 'x-request-id', 'value': 'header.msgid'},
         {'name': 'x-app-id', 'value': 'property.xAppId'},
         {'name': 'x-channel', 'value': 'property.xChannel'},
         {'name': 'x-user-id', 'value': 'property.xUserId'},
         {'name': 'traceparent', 'value': 'property.traceparent'}]
    return h + (extra or [])


E_HDR = ev(('S11', 'Identificación única de la solicitud'))
BEARER = {'concat': ['literal:Bearer ', 'var.token.access_token']}
SOV_BODY = ('{"MessageRequest":{"Header":{"HeaderRequest":{"consumer":"SOVOS","country":"PE","language":"ES","msgType":"REQUEST",'
            '"operation":"generarComprobante","system":"SW.Paperless"}},"Body":{"generarComprobanteRequest":{"docTxt":[{"valor":null}]}}}}')
CODE_PATH = 'var.sendResp.MessageResponse.Body.generarComprobanteResponse.codigo'


def leaf(result, status, submission, message, next_now, code):
    ev_ = ev(('S3', 'newStatus = 2'))
    return [
        step('assign', 'Clasificar resultado', ev(('S5', 'TRANSIENT_ERROR')), store='result', value=f'literal:{result}'),
        step('assign', 'Estado nuevo', ev(('S10', 'Guardar en la variable de memoria newStatus')), store='newStatus', value=f'int:{status}'),
        step('assign', 'Resultado envio', ev(('S1', 'attemptType')), store='submission', value=f'literal:{submission}'),
        step('assign', 'Mensaje de error', ev(('S5', 'asignar mensaje de respuesta de respuesta ultima actividad ejecutada')), store='errorMessage', value=message),
        step('assign', 'Codigo de respuesta', ev(('S5', 'asignar codigo de respuesta ultima actividad ejecutada')), store='responseCode', value=code),
        step('assign', 'Proxima fecha de intento', ev(('S3', 'Calcular la fecha del siguiente reintento')), store='nextAttemptDate',
             value={'nowPlusMinutes': 'property.retryDelayMinutes'} if next_now else 'now'),
    ]


def transient_or_max(message, code):
    """Caso B unless the maximum attempts is reached (Caso C)."""
    return [step('decision', None, ev(('S10', 'Se alcanzó o superó el máximo configurable de intentos')),
                 condition={'value': 'var.attemptNext', 'operator': 'greater-or-equal', 'against': 'property.maxAttempts'},
                 then=leaf('NONTRANSIENT_ERROR', 4, 'NO_PROCESADO', message, False, code),
                 **{'else': leaf('TRANSIENT_ERROR', 3, 'NO_PROCESADO', message, True, code)})]


send_steps = [
    step('remote-call', 'Enviar CPE a SOVOS', ev(('S9', 'Consumo de servicio REST'), ('S9', 'EXITO SI DEVUELVE 0')),
         dependency='sovos', method='POST', path='/api/v1/facturacionelectronica', body='var.sovosDoc', forwardHeaders=False,
         headers=hdrs([{'name': 'Authorization', 'value': BEARER}]),
         outcomes=[{'statuses': [200], 'then': 'continue'}], otherwise={'then': 'continue'}, technical=tech,
         failureStore='sendFailure', statusStore='sendStatus', store='sendResp'),
    step('decision', None, ev(('S9', 'es exito cuando')),
         condition={'value': 'var.sendFailure', 'operator': 'not-empty'},
         then=transient_or_max({'concat': ['literal:SOVOS: ', 'var.sendFailure.message']}, 'literal:TECHNICAL'),
         **{'else': [step('decision', None, ev(('S9', 'es exito cuando')),
                          condition={'value': CODE_PATH, 'operator': 'equals', 'values': ['0']},
                          then=leaf('SUCCESS', 2, 'PROCESADO', 'null', False, 'literal:0'),
                          **{'else': leaf('NONTRANSIENT_ERROR', 4, 'NO_PROCESADO', {'concat': ['literal:SOVOS codigo ', CODE_PATH]}, False, {'coalesce': [CODE_PATH, 'literal:SOVOS']})})]}),
]

unreachable_branch = transient_or_max('literal:APIMG_UNREACHABLE', 'literal:APIMG_UNREACHABLE')

steps = [
    step('require-fields', 'Validar parametros de entrada', E_VAL, fields=['request.requestId'], error='IDF1'),
    step('set-default', 'Asumir INITIAL', ev(('S1', 'asumir el valor INITIAL')), target='request.attemptType', value='literal:INITIAL'),
    step('allowed-values', 'Validar attemptType', ev(('S1', 'solo se permiten los valores INITIAL o RETRY')), field='request.attemptType',
         values=['INITIAL', 'RETRY'], error='IDF1'),
    step('remote-call', 'Obtener datos de Solicitud', ev(('S2', 'Validar que el registro exista en FACEL.EPDREQUEST')),
         dependency='cpeRequest', method='GET', path='/api/v1/emisiones/{id}', pathVariables={'id': 'request.requestId'}, forwardHeaders=False,
         headers=hdrs(), outcomes=[{'statuses': [200], 'then': 'continue'}, {'statuses': [404], 'then': 'fail', 'error': 'IDF2'}],
         otherwise={'then': 'fail', 'error': 'IDT3'}, technical=tech, store='req'),
    step('assign', 'Siguiente intento', ev(('S5', 'Registrar data.attemptNumber + 1')), store='attemptNext',
         value={'add': [{'coalesce': ['var.req.data.attemptNumber', 'int:0']}, 'int:1']}),
    step('decision', None, ev(('S3', 'INITIAL: permitir únicamente si el estado es REGISTRADO')),
         condition={'value': 'request.attemptType', 'operator': 'equals', 'values': ['INITIAL']},
         then=[step('decision', None, ev(('S3', 'INITIAL: permitir únicamente si el estado es REGISTRADO')),
                    condition={'value': 'var.req.data.epdQueryStatusId', 'operator': 'not-equals', 'values': ['1']},
                    then=[step('fail', 'Estado no permite INITIAL', ev(('S3', 'INITIAL: permitir únicamente si el estado es REGISTRADO')), error='IDF4')])],
         **{'else': [step('decision', None, ev(('S3', 'RETRY: permitir únicamente si el estado es ERROR_TRANSITORIO')),
                          condition={'value': 'var.req.data.epdQueryStatusId', 'operator': 'not-equals', 'values': ['3']},
                          then=[step('fail', 'Estado no permite RETRY', ev(('S3', 'RETRY: permitir únicamente si el estado es ERROR_TRANSITORIO')), error='IDF4')])]}),
    step('decision', None, ev(('S3', 'validar que el siguiente intento no supere MAX_ATTEMPTS')),
         condition={'value': 'var.attemptNext', 'operator': 'greater-than', 'against': 'property.maxAttempts'},
         then=[step('fail', 'Limite de intentos', ev(('S3', 'validar que el siguiente intento no supere MAX_ATTEMPTS')), error='IDF4')]),
    step('build-document', 'Construir solicitud de token', ev(('S8', 'El Request contiene client_id y client_secret')), template={'json': 'literal:{}'},
         fills=[{'target': 'client_id', 'value': 'property.claroClientId'}, {'target': 'client_secret', 'value': 'property.claroClientSecret'}],
         store='tokenReq', templateMissingError='IDF4'),
    step('remote-call', 'Obtener token', ev(('S8', 'Si la generación del token falla, detener el flujo')),
         dependency='tokenService', method='POST', path='/generatoken', body='var.tokenReq', forwardHeaders=False,
         outcomes=[{'statuses': [200], 'then': 'continue'}], otherwise={'then': 'fail', 'error': 'IDT3'}, technical=tech, store='token'),
    step('remote-call', 'Verificar conexion a SOVOS', ev(('S4', 'Este GET verifica la conectividad hacia APIMG')),
         dependency='sovosHealthcheck', method='GET', path='/api/v1/sovosHealthcheck', forwardHeaders=False,
         headers=[{'name': 'Authorization', 'value': BEARER}, {'name': 'X-Correlation-Id', 'value': 'header.transactionid'},
                  {'name': 'Accept', 'value': 'literal:application/json'}],
         outcomes=[{'statuses': [200], 'then': 'continue'}], otherwise={'then': 'continue'}, technical=tech,
         failureStore='healthFailure', statusStore='healthStatus', store='health'),
    step('build-document', 'Construir comprobante SOVOS', ev(('S9', 'Colocar la trama CPE persistida en docTxt[0].valor')),
         template={'json': f'literal:{SOV_BODY}'},
         fills=[{'target': 'MessageRequest.Body.generarComprobanteRequest.docTxt.0.valor', 'value': 'var.req.data.inputPayload'},
                {'target': 'MessageRequest.Body.generarComprobanteRequest.ruc', 'value': 'property.sovosRuc'},
                {'target': 'MessageRequest.Body.generarComprobanteRequest.login', 'value': 'property.sovosLogin'},
                {'target': 'MessageRequest.Body.generarComprobanteRequest.clave', 'value': 'property.sovosClave'},
                {'target': 'MessageRequest.Body.generarComprobanteRequest.tipoFoliacion', 'value': 'property.sovosTipoFoliacion'},
                {'target': 'MessageRequest.Body.generarComprobanteRequest.tipoRetorno', 'value': 'property.sovosTipoRetorno'}],
         store='sovosDoc', templateMissingError='IDF4'),
    step('decision', None, ev(('S4', 'Si RESPONSE.status = APIMG_REACHABLE')),
         condition={'value': 'var.health.status', 'operator': 'equals', 'values': ['APIMG_REACHABLE']},
         then=send_steps, **{'else': unreachable_branch}),
    step('sql-insert', 'Registrar el intento', ev(('S5', 'INSERT INTO ATTEMPTNUMBER'), ('S5', 'EPDREQUESTRETRY')), table='EPDREQUESTRETRY',
         columns=[{'column': 'EPDREQUESTID', 'value': 'request.requestId', 'type': 'integer'},
                  {'column': 'ATTEMPTNUMBER', 'value': 'var.attemptNext', 'type': 'integer'},
                  {'column': 'RESULT', 'value': 'var.result'},
                  {'column': 'RESPONSECODE', 'value': 'var.responseCode'},
                  {'column': 'ERRORMESSAGE', 'value': 'var.errorMessage'},
                  {'column': 'ATTEMPTDATE', 'sql': 'SYSDATE'},
                  {'column': 'NEXTATTEMPTDATE', 'value': 'var.nextAttemptDate', 'type': 'timestamp'},
                  {'column': 'CREATIONUSER', 'value': 'header.userid'},
                  {'column': 'CREATIONDATE', 'sql': 'SYSDATE'}],
         technical={'timeout': 'IDT1', 'unavailable': 'IDT2', 'internal': 'IDT2'}),
    step('decision', None, ev(('S10', 'Ejecutar este INSERT únicamente cuando ACT 9 determine ERROR_NO_TRANSITORIO')),
         condition={'value': 'var.newStatus', 'operator': 'equals', 'values': ['4']},
         then=[step('sql-insert', 'Guardar error no transitorio', ev(('S10', 'INSERT INTO NONTRANSIENTERROR')), table='NONTRANSIENTERROR',
                    columns=[{'column': 'MESSAGEPAYLOAD', 'value': 'var.errorMessage'},
                             {'column': 'EPDREQUESTID', 'value': 'request.requestId', 'type': 'integer'},
                             {'column': 'CREATIONUSER', 'value': 'header.userid'},
                             {'column': 'CREATIONDATE', 'sql': 'SYSDATE'}],
                    technical={'timeout': 'IDT2', 'unavailable': 'IDT2', 'internal': 'IDT2'})]),
    step('build-document', 'Construir actualizacion de estado', ev(('S11', 'Código numérico del nuevo estado')), template={'json': 'literal:{}'},
         fills=[{'target': 'epdQueryStatusId', 'value': 'var.newStatus'}], store='statusBody', templateMissingError='IDF4'),
    step('remote-call', 'Actualizar estado en SOVOS', ev(('S11', 'ACTUALIZAR_ESTADO_SOLICITUD')),
         dependency='cpeRequest', method='PATCH', path='/api/v1/emisiones/{idSolicitud}/estado', pathVariables={'idSolicitud': 'request.requestId'},
         body='var.statusBody', forwardHeaders=False,
         headers=[{'name': 'x-correlation-id', 'value': 'header.transactionid'}, {'name': 'x-client-version-id', 'value': 'header.userid'},
                  {'name': 'x-app-id', 'value': 'property.xAppId'}, {'name': 'x-channel', 'value': 'property.xChannel'},
                  {'name': 'x-request-id', 'value': 'header.msgid'}, {'name': 'x-user-id', 'value': 'property.xUserId'},
                  {'name': 'traceparent', 'value': 'property.traceparent'}],
         outcomes=[{'statuses': [200], 'then': 'continue'}], otherwise={'then': 'fail', 'error': 'IDT3'}, technical=tech, store='statusUpdated'),
    step('build-document', 'Construir historico', ev(('S12', 'Registrar el histórico (snapshot) de la solicitud CPE')), template={'json': 'literal:{}'},
         fills=[{'target': 'epdRequestId', 'value': 'request.requestId'}], store='histBody', templateMissingError='IDF4'),
    step('remote-call', 'Registrar Historico', ev(('S12', 'POST /api/v1/emisioneshist')),
         dependency='cpeHistory', method='POST', path='/api/v1/emisioneshist', body='var.histBody', forwardHeaders=False,
         headers=[{'name': 'x-correlation-id', 'value': 'header.transactionid'}, {'name': 'x-client-version-id', 'value': 'property.xClientVersionId'},
                  {'name': 'x-app-id', 'value': 'property.xAppId'}, {'name': 'x-channel', 'value': 'property.xChannel'},
                  {'name': 'x-request-id', 'value': 'header.msgid'}, {'name': 'x-user-id', 'value': 'property.xUserId'},
                  {'name': 'traceparent', 'value': 'property.traceparent'}],
         outcomes=[{'statuses': [200, 201], 'then': 'continue'}], otherwise={'then': 'fail', 'error': 'IDT3'}, technical=tech, store='history'),
]

EVP = ev(('S11', 'Identificación de aplicación origen'))


def prop(name, path, env, required=True, evd=None):
    return {'name': name, 'property': path, 'env': env, 'required': required, 'evidence': evd or EVP}


props = [
    prop('xAppId', 'orq-invoice.outbound.x-app-id', 'ORQ_INVOICE_X_APP_ID'),
    prop('xChannel', 'orq-invoice.outbound.x-channel', 'ORQ_INVOICE_X_CHANNEL', evd=ev(('S11', 'Identificación del canal'))),
    prop('xUserId', 'orq-invoice.outbound.x-user-id', 'ORQ_INVOICE_X_USER_ID', evd=ev(('S11', 'Identificación del usuario o componente invocador'))),
    prop('traceparent', 'orq-invoice.outbound.traceparent', 'ORQ_INVOICE_TRACEPARENT', False, ev(('S11', 'Trazabilidad distribuida'))),
    prop('xClientVersionId', 'orq-invoice.outbound.x-client-version-id', 'ORQ_INVOICE_X_CLIENT_VERSION_ID', False, ev(('S12', 'x-client-version-id'))),
    prop('maxAttempts', 'orq-invoice.retry.max-attempts', 'ORQ_INVOICE_MAX_ATTEMPTS', True, ev(('S3', 'Máximo de intentos totales, incluyendo el envío INITIAL'))),
    prop('retryDelayMinutes', 'orq-invoice.retry.delay-minutes', 'ORQ_INVOICE_RETRY_DELAY_MINUTES', True,
         ev(('S3', 'Tiempo de espera configurable entre intentos'))),
    prop('claroClientId', 'orq-invoice.token.client-id', 'CLARO_CLIENT_ID', True, ev(('S8', 'Identificador de cliente'))),
    prop('claroClientSecret', 'orq-invoice.token.client-secret', 'CLARO_CLIENT_SECRET', True, ev(('S8', 'Secreto de cliente'))),
    prop('sovosRuc', 'orq-invoice.sovos.ruc', 'SOVOS_RUC', True, ev(('S9', 'RUC de la empresa'))),
    prop('sovosLogin', 'orq-invoice.sovos.login', 'SOVOS_LOGIN', True, ev(('S7', 'Utilizar como login de SOVOS en la actividad de envío'))),
    prop('sovosClave', 'orq-invoice.sovos.clave', 'SOVOS_CLAVE', True, ev(('S7', 'Utilizar como clave de SOVOS en la actividad de envío'))),
    prop('sovosTipoFoliacion', 'orq-invoice.sovos.tipo-foliacion', 'SOVOS_TIPO_FOLIACION', True, ev(('S9', 'Tipo de foliación'))),
    prop('sovosTipoRetorno', 'orq-invoice.sovos.tipo-retorno', 'SOVOS_TIPO_RETORNO', True, ev(('S9', 'Tipo de retorno'))),
]

EE = ev(('S2', 'Gestionar las excepciones técnicas estándar'))
errors = [
    {'code': 'IDF1', 'category': 'functional', 'httpStatus': 400, 'detail': 'Parametros de entrada invalidos. {field} presenta valor no valido.', 'evidence': E_VAL},
    {'code': 'IDF2', 'category': 'functional', 'httpStatus': 404, 'detail': 'No se encontro la solicitud de comprobante electronico.',
     'evidence': ev(('S2', 'Si no existe, finalizar la transacción y retornar HTTP 404'))},
    {'code': 'IDF3', 'category': 'functional', 'httpStatus': 409, 'detail': 'La solicitud ya fue procesada o el intento esta duplicado.',
     'evidence': ev(('S3', 'Verificar que no exista otro procesamiento activo para el mismo idSolicitud'))},
    {'code': 'IDF4', 'category': 'functional', 'httpStatus': 422, 'detail': 'La solicitud no permite ejecutar el intento (estado o limite de reintentos).',
     'evidence': ev(('S3', 'Si alguna validación falla, detener el flujo y devolver el error correspondiente'))},
    {'code': 'IDT1', 'category': 'technical', 'technicalKind': 'timeout', 'httpStatus': 504, 'detail': 'Error de timeout en {service} - Detalle: {detail}',
     'evidence': ev(('S2', 'HTTP 504 (timeout)'))},
    {'code': 'IDT2', 'category': 'technical', 'technicalKind': 'unavailable', 'httpStatus': 503, 'detail': 'Error de disponibilidad en {service} - Detalle: {detail}',
     'evidence': ev(('S2', 'HTTP 503 (servicio no disponible)'))},
    {'code': 'IDT3', 'category': 'technical', 'technicalKind': 'internal', 'httpStatus': 500, 'detail': 'Error interno: {detail}',
     'evidence': ev(('S2', 'HTTP 500 (error interno)'))},
]

ok_fields = [
    {'name': 'response.responseAudit.transactionId', 'value': 'header.transactionid'},
    {'name': 'response.responseAudit.Code', 'value': 'literal:200'},
    {'name': 'response.responseAudit.Message', 'value': 'literal:OK'},
    {'name': 'response.responseAudit.Status', 'value': 'literal:SUCCESS'},
    {'name': 'response.responseData.attemptNumber', 'value': 'var.attemptNext'},
    {'name': 'response.responseData.requestId', 'value': 'request.requestId'},
    {'name': 'response.responseData.submissionResult', 'value': 'var.submission'},
    {'name': 'response.responseData.previousStatus', 'value': 'var.req.data.epdQueryStatusId'},
    {'name': 'response.responseData.currentStatus', 'value': 'var.newStatus'},
]

ir = {
    'irVersion': '1.2', 'kind': 'rest-orchestration-ir', 'service': 'orq-invoice', 'sourceBindings': bindings,
    'headers': [{'name': h, 'required': True, 'evidence': ev(('S1', h if h not in ('transactionid','userid') else {'transactionid':'transactionId','userid':'userId'}[h]))} for h in ('transactionid', 'msgid', 'timestamp', 'userid', 'accept')],
    'requestHeaders': {'transactionId': 'transactionid', 'userId': 'userid', 'evidence': ev(('S1', 'transactionId'))},
    'contractErrors': {'missingHeader': 'IDF1', 'malformedBody': 'IDF1', 'evidence': E_VAL},
    'errorResponse': {'message': 'ORQ_INVOICE_ERROR', 'typeSource': 'exception-class', 'errorJoin': '; ', 'evidence': E_VAL,
                      'bodyPaths': {'code': 'response.responseAudit.Code', 'message': 'response.responseAudit.Message',
                                    'detail': 'response.responseAudit.Detail', 'status': 'response.responseAudit.Status',
                                    'subType': 'response.responseAudit.Subtype', 'type': 'response.responseAudit.Type'}},
    'errors': errors,
    'dependencies': [
        {'id': 'cpeRequest', 'service': 'dom-cpeRequest', 'evidence': ev(('S2', 'dom-cpeRequest'))},
        {'id': 'tokenService', 'service': 'generatoken', 'evidence': ev(('S8', 'generatoken'))},
        {'id': 'sovosHealthcheck', 'service': 'sovosHealthcheck', 'evidence': ev(('S4', 'sovosHealthcheck'))},
        {'id': 'sovos', 'service': 'facturacionelectronica', 'evidence': ev(('S9', 'Enviar CPE a SOVOS'))},
        {'id': 'cpeHistory', 'service': 'emission-cpehist', 'evidence': ev(('S12', 'emission-cpehist'))},
    ],
    'externalProperties': props,
    'responses': [{'id': 'ok', 'httpStatus': 200, 'fields': ok_fields, 'evidence': ev(('S9', 'es exito cuando'))}],
    'operations': [{'operationId': 'enviarCpe', 'method': 'POST', 'path': '/api/v1/orq-invoice/send', 'requestBody': 'json-object',
                    'steps': steps, 'defaultResponse': 'ok', 'evidence': E_VAL}],
    'assumptions': [
        {'id': 'A-01', 'statement': 'Orden de ejecucion: token -> healthcheck -> envio a SOVOS (Sparx exige el token antes de invocar SOVOS y el healthcheck requiere Authorization).',
         'evidence': ev(('S8', 'Ejecutar antes de invocar SOVOS'))},
        {'id': 'A-02', 'statement': 'Si el envio a SOVOS o el healthcheck fallan por error tecnico se registra TRANSIENT_ERROR y el flujo responde 200 con submissionResult NO_PROCESADO; al alcanzar MAX_ATTEMPTS pasa a ERROR_NO_TRANSITORIO.',
         'evidence': ev(('S10', 'Caso B. Error transitorio, timeout o indisponibilidad de SOVOS'))},
        {'id': 'A-03', 'statement': 'MAX_ATTEMPTS y RETRY_DELAY_MINUTES son propiedades externas (Sparx declara 3 y 1 como valores propuestos, pendientes de aprobacion).',
         'evidence': ev(('S3', 'pendiente de aprobación de arquitectura'))},
        {'id': 'A-04', 'statement': 'Los codigos funcionales IDF1..IDF4 (400/404/409/422) y IDT1..IDT3 se asignan por estado HTTP del Swagger; Sparx no nombra los codigos de esta operacion.',
         'evidence': E_VAL},
        {'id': 'A-05', 'statement': 'login/clave de SOVOS se leen de propiedades externas (VAULT/ConsultaClaves como prerequisito externo) en lugar del SOAP desencriptar.',
         'evidence': ev(('S7', 'Utilizar como login de SOVOS en la actividad de envío'))},
    ],
    'limitations': [
        {'id': 'L-01', 'statement': 'Ejecucion secuencial por idSolicitud (verificacion de procesamiento activo) no implementada: Sparx no documenta un mecanismo de bloqueo.',
         'evidence': ev(('S3', 'La ejecución debe ser secuencial por solicitud'))},
        {'id': 'L-02', 'statement': 'Validacion de NEXTATTEMPTDATE en RETRY (lectura de EPDREQUESTRETRY) no implementada: el IR no admite lecturas de base de datos.',
         'evidence': ev(('S3', 'obtener NEXTATTEMPTDATE (EPDREQUESTRETRY)'))},
        {'id': 'L-03', 'statement': 'Consulta de claves SOAP (ConsultaClavesWS desencriptar) no implementada (SOAP no soportado); ver A-05. Tampoco la obtencion de configuracion (sod-general-configurations, grupo/clave pendientes de registrar).',
         'evidence': ev(('S7', 'Consumo de servicio web SOAP'))},
        {'id': 'L-04', 'statement': 'Origen de X-Correlation-Id del healthcheck y URL/errores de emission-cpehist estan por confirmar en Sparx; se usa transactionId y las rutas documentadas.',
         'evidence': ev(('S4', 'Confirmar con arquitectura el origen exacto'))},
        {'id': 'L-05', 'statement': 'PATCH de estado envia solo epdQueryStatusId (unico campo documentado); el incremento de ATTEMPTNUMBER se persiste en EPDREQUESTRETRY.',
         'evidence': ev(('S11', 'Código numérico del nuevo estado'))},
    ],
    'unresolved': [],
}
out = Path('.factory/services/orq-invoice/rest-orchestration-ir.yml')
out.write_text(yaml.safe_dump(ir, sort_keys=False, allow_unicode=True, width=200), encoding='utf-8')
sys.path.insert(0, '.opencode/skills/plan-service-implementation/scripts')
import rest_orchestration_ir as m
try:
    m.validate(ir)
    print('VALID')
except m.IRError as e:
    print('\n'.join(e.problems))
