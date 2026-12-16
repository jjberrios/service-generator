"""Closed, declarative IR of the generic REST-orchestration backend (claro-spring-ms 1.0.1, `plan.pattern: rest-orchestration-ir`).

The IR is written by the Sparx interpretation (never invented by the planner) and carried by `service-spec.yml#/restOrchestration`.
`validate(ir)` checks the closed vocabulary and the cross references and returns a normalized deep copy; `verify_evidence(ir, repo)`
grounds every evidence literal in its bound, hash-checked Sparx source. Anything outside the vocabulary stops with IRError: no step
kind, value reference or attribute is ever guessed or replaced by a placeholder. IR 1.1 adds only the optional `externalProperties` section and
the `property.<name>` value reference (runtime values supplied at deployment). Schema: materialize-full-service/docs/rest-orchestration-ir.md.
"""
from pathlib import Path
import copy
import hashlib
import re

import batch_evidence

IR_VERSION = 1
IR_MINOR_VERSION = '1.1'                      # backward compatible: adds externalProperties and the property.<name> value reference
IR_V12 = '1.2'                                # backward compatible: persistence writes, bounded expressions, per-call headers, technical continuation
SUPPORTED_VERSIONS = (IR_VERSION, IR_MINOR_VERSION, IR_V12)
KIND = 'rest-orchestration-ir'
PATTERN = 'rest-orchestration-ir'
STEP_KINDS = ('require-fields', 'allowed-values', 'require-when', 'remote-call', 'template-validate', 'set-default', 'map-value', 'assign',
              'build-document', 'decision', 'fail', 'respond', 'sql-insert', 'sql-select', 'sql-update')
V12_STEP_KINDS = ('sql-insert', 'sql-select', 'sql-update')
TERMINAL = ('fail', 'respond')
METHODS = ('GET', 'POST', 'PUT', 'PATCH', 'DELETE')
TECHNICAL_KINDS = ('timeout', 'unavailable', 'internal')
TEMPLATE_KINDS = ('string', 'number', 'integer', 'date', 'boolean')
OPERATORS = ('equals', 'not-equals', 'in', 'not-in', 'empty', 'not-empty')
COMPARISONS = ('less-than', 'less-or-equal', 'greater-than', 'greater-or-equal')     # IR 1.2, numeric, against a value reference
EXPRESSIONS = ('concat', 'add', 'coalesce', 'list', 'nowPlusMinutes')                  # IR 1.2 value expressions
SQL_KEYWORDS = ('SYSDATE',)
SQL_TYPES = ('text', 'integer', 'timestamp')
SQL_COLUMN = re.compile(r'^([A-Za-z][A-Za-z0-9_]{0,29})\.([A-Za-z][A-Za-z0-9_$#]{0,127})$')
SQL_SELECT_TYPES = ('text', 'integer')
SQL_BIND_TYPES = ('text', 'integer', 'date')
SQL_JOINS = ('left', 'inner')
SQL_FILTERS = ('equals', 'between')
SQL_NAME = re.compile(r'^[A-Za-z][A-Za-z0-9_$#]{0,127}$')
ERROR_FIELDS = ('status', 'code', 'subType', 'type', 'message', 'detail')
ROLES = ('transactionId', 'userId', 'applicationName')
HTTP_STATUS = {200: 'OK', 201: 'CREATED', 202: 'ACCEPTED', 204: 'NO_CONTENT', 400: 'BAD_REQUEST', 401: 'UNAUTHORIZED', 403: 'FORBIDDEN', 404: 'NOT_FOUND',
               405: 'METHOD_NOT_ALLOWED', 409: 'CONFLICT', 410: 'GONE', 412: 'PRECONDITION_FAILED', 415: 'UNSUPPORTED_MEDIA_TYPE', 422: 'UNPROCESSABLE_ENTITY',
               429: 'TOO_MANY_REQUESTS', 500: 'INTERNAL_SERVER_ERROR', 501: 'NOT_IMPLEMENTED', 502: 'BAD_GATEWAY', 503: 'SERVICE_UNAVAILABLE', 504: 'GATEWAY_TIMEOUT'}
PLACEHOLDERS = {'{field}', '{detail}', '{service}'}
TOP = {'irVersion', 'kind', 'service', 'sourceBindings', 'headers', 'requestHeaders', 'contractErrors', 'errorResponse', 'errors', 'dependencies',
       'responses', 'operations', 'unresolved', 'externalProperties', 'assumptions', 'limitations', 'persistence'}
PROPERTY_PATH = re.compile(r'^[a-z][a-z0-9]*(?:-[a-z0-9]+)*(?:\.[a-z][a-z0-9]*(?:-[a-z0-9]+)*)+$')
ENV_NAME = re.compile(r'^[A-Z][A-Z0-9_]*$')
RESERVED_PROPERTY_ROOTS = ('orchestration.dependencies.', 'spring.', 'server.', 'logging.', 'management.')
STEP_KEYS = {
    'require-fields': ({'fields', 'error'}, set()),
    'allowed-values': ({'field', 'values', 'error'}, set()),
    'require-when': ({'field', 'when', 'error'}, set()),
    'remote-call': ({'dependency', 'method', 'path', 'forwardHeaders', 'outcomes', 'otherwise', 'technical', 'store'},
                    {'query', 'pathVariables', 'body', 'cache', 'headers', 'failureStore', 'statusStore'}),
    'sql-insert': ({'table', 'columns', 'technical'}, {'store'}),
    'sql-update': ({'table', 'columns', 'where', 'technical'}, {'store', 'onEmpty'}),
    'sql-select': ({'from', 'columns', 'technical', 'store'}, {'joins', 'where', 'onEmpty', 'invalidError'}),
    'template-validate': ({'template', 'target', 'rules', 'messages', 'error', 'templateMissingError'}, set()),
    'set-default': ({'target', 'value'}, set()),
    'map-value': ({'source', 'mapping', 'store', 'unmappedError'}, set()),
    'assign': ({'store', 'value'}, set()),
    'build-document': ({'template', 'fills', 'store', 'templateMissingError'}, set()),
    'decision': ({'condition', 'then'}, {'else'}),
    'fail': ({'error'}, set()),
    'respond': ({'response'}, set()),
}
IDENT = re.compile(r'^[a-z][A-Za-z0-9]*$')
STEP_ID = re.compile(r'^[A-Za-z][A-Za-z0-9_]*$')
CODE = re.compile(r'^[A-Z][A-Z0-9_]*$')
HEADER = re.compile(r'^[a-z][a-z0-9-]*$')
SEGMENT = r'[A-Za-z0-9_$][A-Za-z0-9_$\-]*'
PATH = re.compile(rf'^{SEGMENT}(\.{SEGMENT})*$')
HTTP_PATH = re.compile(r'^/[A-Za-z0-9_\-./{}]*$')
JAVA_SAFE = re.compile(r'^[^\r\n]*$')


class IRError(ValueError):
    def __init__(self, problems):
        self.problems = list(problems)
        super().__init__('invalid rest-orchestration IR: ' + '; '.join(self.problems[:25]))


class _Check:
    def __init__(self):
        self.problems = []

    def __call__(self, condition, message):
        if not condition:
            self.problems.append(message)
        return bool(condition)


def _text(value):
    return isinstance(value, str) and value.strip() != '' and JAVA_SAFE.match(value) is not None


def _evidence(check, node, label):
    check(isinstance(node, dict) and isinstance(node.get('evidence'), list) and node['evidence']
          and all(isinstance(e, str) and '#' in e for e in node['evidence']), f'{label}: evidence "<bindingId>#<literal>" list required')


def _closed(check, node, required, optional, label):
    if not check(isinstance(node, dict), f'{label}: mapping required'):
        return False
    missing = sorted(required - set(node))
    unknown = sorted(set(node) - required - optional)
    check(not missing, f'{label}: missing {missing}')
    check(not unknown, f'{label}: unsupported attribute(s) {unknown} (closed IR)')
    return not missing


def _template_text(check, text, label, allowed):
    if check(_text(text), f'{label}: non-empty single-line text required'):
        found = set(re.findall(r'\{[A-Za-z]+\}', text))
        check(found <= allowed, f'{label}: unsupported placeholder(s) {sorted(found - allowed)}')


class _Refs:
    """Value reference checker; `defined` are the variables stored before the current step on every path."""

    def __init__(self, check, headers, params, properties=(), v12=False):
        self.check, self.headers, self.params, self.properties, self.v12 = check, headers, params, set(properties), v12

    def path_ref(self, ref, label, defined, targets=('request', 'var')):
        """request.<path> | var.<name>.<path> (assignable/navigable locations)."""
        if not self.check(isinstance(ref, str), f'{label}: path reference string required'):
            return
        root, _, rest = ref.partition('.')
        if root == 'var':
            name, _, path = rest.partition('.')
            self.check('var' in targets and name in defined and (path == '' or PATH.match(path)), f'{label}: {ref!r} is not a defined var path')
        elif root == 'request':
            self.check('request' in targets and PATH.match(rest or ''), f'{label}: {ref!r} is not a request path')
        elif root == 'params':
            self.check('params' in targets and rest in self.params, f'{label}: {ref!r} is not a declared operation parameter')
        else:
            self.check(False, f'{label}: unsupported path reference {ref!r}')

    def value(self, ref, label, defined):
        check = self.check
        if isinstance(ref, dict):
            if set(ref) == {'lookup'} and _closed(check, ref['lookup'], {'from', 'list', 'keyField', 'key', 'valueField'}, set(), f'{label}.lookup'):
                lookup = ref['lookup']
                self.value(lookup['from'], f'{label}.lookup.from', defined)
                self.value(lookup['key'], f'{label}.lookup.key', defined)
                check(lookup['list'] == '' or (isinstance(lookup['list'], str) and PATH.match(lookup['list'])), f'{label}.lookup.list: path or "" required')
                for key in ('keyField', 'valueField'):
                    check(isinstance(lookup[key], str) and PATH.match(lookup[key]), f'{label}.lookup.{key}: path required')
            elif set(ref) == {'json'}:
                self.value(ref['json'], f'{label}.json', defined)
            elif len(ref) == 1 and next(iter(ref)) in EXPRESSIONS:
                self.expression(ref, label, defined)
            else:
                check(False, f'{label}: unsupported value reference {sorted(ref)} (supported: lookup, json' + (', ' + ', '.join(EXPRESSIONS) if self.v12 else '') + ')')
            return
        if not check(isinstance(ref, str), f'{label}: value reference required'):
            return
        if ref == 'null' or ref in ('bool:true', 'bool:false'):
            return
        if ref == 'now':
            check(self.v12, f'{label}: the now value requires irVersion {IR_V12!r}')
            return
        if ref.startswith('literal:'):
            check(JAVA_SAFE.match(ref), f'{label}: single-line literal required')
            return
        if ref.startswith('int:'):
            check(re.fullmatch(r'-?\d{1,18}', ref[4:]) is not None, f'{label}: integer literal required')
            return
        root, _, rest = ref.partition('.')
        if root == 'header':
            check(rest in self.headers, f'{label}: header {rest!r} is not declared')
        elif root == 'property':
            check(rest in self.properties, f'{label}: external property {rest!r} is not declared in externalProperties (IR 1.1)')
        elif root == 'request' and rest == '':
            return
        elif root in ('request', 'var', 'params'):
            self.path_ref(ref, label, defined, ('request', 'var', 'params'))
        else:
            check(False, f'{label}: unsupported value reference {ref!r}')

    def expression(self, ref, label, defined):
        """IR 1.2 bounded expressions: concat (texts), add (integers), coalesce (first non-empty), list (JSON array), nowPlusMinutes (clock)."""
        check = self.check
        name, operands = next(iter(ref.items()))
        if not check(self.v12, f'{label}: the {name} expression requires irVersion {IR_V12!r}'):
            return
        if name == 'nowPlusMinutes':
            self.value(operands, f'{label}.nowPlusMinutes', defined)
            return
        minimum = 2 if name in ('concat', 'add', 'coalesce') else 1
        if check(isinstance(operands, list) and len(operands) >= minimum, f'{label}.{name}: list of at least {minimum} value references required'):
            for index, item in enumerate(operands):
                self.value(item, f'{label}.{name}[{index}]', defined)


def validate(ir):
    """Normalized deep copy of a structurally valid IR, else IRError listing every problem (unsupported kinds included)."""
    check = _Check()
    if not isinstance(ir, dict):
        raise IRError(['IR must be a mapping'])
    ir = copy.deepcopy(ir)
    if ir.get('irVersion') in (1.1, 1.2) and not isinstance(ir.get('irVersion'), bool):
        ir['irVersion'] = IR_MINOR_VERSION if ir['irVersion'] == 1.1 else IR_V12      # YAML reads 1.1/1.2 as floats; the normalized form is text
    check(ir.get('irVersion') in SUPPORTED_VERSIONS and not isinstance(ir.get('irVersion'), bool) and ir.get('kind') == KIND,
          f'irVersion one of {SUPPORTED_VERSIONS} and kind {KIND} required')
    v12 = ir.get('irVersion') == IR_V12
    unknown = sorted(set(ir) - TOP)
    check(not unknown, f'unsupported top-level section(s) {unknown} (closed IR)')
    properties = _external_properties(check, ir)
    _notes(check, ir, v12)
    check(_text(ir.get('service')), 'service name required')
    bindings = ir.get('sourceBindings')
    if check(isinstance(bindings, list) and bindings, 'sourceBindings required'):
        ids = [b.get('id') for b in bindings if isinstance(b, dict)]
        check(len(ids) == len(bindings) == len(set(ids)), 'sourceBindings need unique ids')
        for b in bindings:
            check(isinstance(b, dict) and set(b) == {'id', 'path', 'sha256'} and str(b.get('path', '')).startswith('input/sparx/')
                  and '..' not in str(b.get('path', '')).split('/') and re.fullmatch(r'[0-9a-f]{64}', str(b.get('sha256', ''))),
                  f'sourceBinding {b!r}: id, input/sparx/ path and sha256 required')
    headers = {}
    for index, header in enumerate(ir.get('headers') or []):
        label = f'headers[{index}]'
        if _closed(check, header, {'name', 'required', 'evidence'}, set(), label):
            check(isinstance(header['name'], str) and HEADER.match(header['name']) and header['name'] not in headers, f'{label}: unique lowercase header name required')
            check(isinstance(header['required'], bool), f'{label}: required must be boolean')
            headers[header['name']] = header
            _evidence(check, header, label)
    roles = ir.get('requestHeaders')
    if _closed(check, roles, {'evidence'}, set(ROLES), 'requestHeaders'):
        check(any(r in roles for r in ROLES), 'requestHeaders: at least one role mapping required (D-013)')
        for role in ROLES:
            check(role not in roles or roles[role] in headers, f'requestHeaders.{role}: undeclared header {roles.get(role)!r}')
        _evidence(check, roles, 'requestHeaders')
    errors = {}
    for index, error in enumerate(ir.get('errors') or []):
        label = f'errors[{index}]'
        technical = isinstance(error, dict) and error.get('category') == 'technical'
        if _closed(check, error, {'code', 'category', 'httpStatus', 'detail', 'evidence'} | ({'technicalKind'} if technical else set()), set(), label):
            check(isinstance(error['code'], str) and CODE.match(error['code']) and error['code'] not in errors, f'{label}: unique code required')
            check(error['category'] in ('functional', 'technical'), f'{label}: category functional|technical required')
            check(error['httpStatus'] in HTTP_STATUS and error['httpStatus'] >= 400, f'{label}: supported error httpStatus (>= 400) required')
            _template_text(check, error['detail'], f'{label}.detail', PLACEHOLDERS)
            if technical:
                check(error['technicalKind'] in TECHNICAL_KINDS, f'{label}: technicalKind must be one of {TECHNICAL_KINDS}')
            _evidence(check, error, label)
            errors[error['code']] = error
    kinds = [e.get('technicalKind') for e in errors.values() if e.get('category') == 'technical']
    check(sorted(kinds) == sorted(TECHNICAL_KINDS), f'exactly one technical error per kind {TECHNICAL_KINDS} required (timeout, unavailable, internal failures of dependencies and unexpected faults)')
    functional = {c for c, e in errors.items() if e.get('category') == 'functional'}
    contract = ir.get('contractErrors')
    if _closed(check, contract, {'missingHeader', 'malformedBody', 'evidence'}, set(), 'contractErrors'):
        check(contract['missingHeader'] in functional and contract['malformedBody'] in functional, 'contractErrors: functional catalogue codes required')
        _evidence(check, contract, 'contractErrors')
    response_error = ir.get('errorResponse')
    if _closed(check, response_error, {'message', 'typeSource', 'evidence'}, {'errorListField', 'errorJoin'} | ({'bodyPaths'} if v12 else set()), 'errorResponse'):
        check(_text(response_error['message']), 'errorResponse.message required')
        check(response_error['typeSource'] == 'exception-class', 'errorResponse.typeSource: only exception-class is supported')
        field = response_error.get('errorListField')
        check(field is None or (isinstance(field, str) and IDENT.match(field) and field not in ('status', 'code', 'subType', 'type', 'message', 'detail')),
              'errorResponse.errorListField must be a new lowerCamel field name')
        check(response_error.get('errorJoin') is None or isinstance(response_error['errorJoin'], str), 'errorResponse.errorJoin must be text')
        paths = response_error.get('bodyPaths')
        if paths is not None and check(isinstance(paths, dict) and paths and set(paths) <= set(ERROR_FIELDS),
                                       f'errorResponse.bodyPaths: mapping of {ERROR_FIELDS} to body paths required'):
            check(all(isinstance(p, str) and PATH.match(p) for p in paths.values()) and len(set(paths.values())) == len(paths),
                  'errorResponse.bodyPaths: unique dotted body paths required')
        _evidence(check, response_error, 'errorResponse')
    dependencies = {}
    for index, dep in enumerate(ir.get('dependencies') or []):
        label = f'dependencies[{index}]'
        if _closed(check, dep, {'id', 'service', 'evidence'}, set(), label):
            check(isinstance(dep['id'], str) and IDENT.match(dep['id']) and dep['id'] not in dependencies, f'{label}: unique lowerCamel id required')
            check(_text(dep['service']), f'{label}: service name required')
            _evidence(check, dep, label)
            dependencies[dep['id']] = dep
    responses = {}
    for index, response in enumerate(ir.get('responses') or []):
        label = f'responses[{index}]'
        if _closed(check, response, {'id', 'httpStatus', 'fields', 'evidence'}, set(), label):
            check(isinstance(response['id'], str) and IDENT.match(response['id']) and response['id'] not in responses, f'{label}: unique lowerCamel id required')
            check(response['httpStatus'] in HTTP_STATUS and response['httpStatus'] < 400, f'{label}: supported success httpStatus (< 400) required')
            check(isinstance(response['fields'], list) and response['fields'], f'{label}: fields required')
            _evidence(check, response, label)
            responses[response['id']] = response
    operations = ir.get('operations')
    check(isinstance(operations, list) and operations, 'operations required')
    seen_ops = set()
    any_template = False
    for index, op in enumerate(operations or []):
        label = f'operations[{index}]'
        if not _closed(check, op, {'operationId', 'method', 'path', 'requestBody', 'steps', 'evidence'}, {'parameters', 'defaultResponse'}, label):
            continue
        check(isinstance(op['operationId'], str) and IDENT.match(op['operationId']) and op['operationId'] not in seen_ops, f'{label}: unique lowerCamel operationId required')
        seen_ops.add(op.get('operationId'))
        check(op['method'] in METHODS and isinstance(op['path'], str) and HTTP_PATH.match(op['path']), f'{label}: method and path required')
        check(op['requestBody'] in ('json-object', None), f'{label}: requestBody must be json-object or null')
        check(op['requestBody'] is None or op['method'] != 'GET', f'{label}: GET operations carry no body')
        params = op.get('parameters') or {}
        param_names = set()
        if _closed(check, params, set(), {'path', 'query'}, f'{label}.parameters'):
            for name in params.get('path') or []:
                check(isinstance(name, str) and IDENT.match(name), f'{label}.parameters.path: lowerCamel names required')
                param_names.add(name)
            check(set(re.findall(r'\{([^}]+)\}', op['path'])) == set(params.get('path') or []), f'{label}: path variables must equal parameters.path')
            for q in params.get('query') or []:
                if _closed(check, q, {'name', 'required'}, set(), f'{label}.parameters.query'):
                    check(isinstance(q['name'], str) and IDENT.match(q['name']) and q['name'] not in param_names, f'{label}.parameters.query: unique lowerCamel names required')
                    check(isinstance(q['required'], bool), f'{label}.parameters.query.required must be boolean')
                    param_names.add(q['name'])
        _evidence(check, op, label)
        refs = _Refs(check, headers, param_names, properties, v12)
        ids = set()
        state = {'template': False, 'v12': v12, 'technical': {c for c, e in errors.items() if e.get('category') == 'technical'}}
        _steps(check, op['steps'], f'{label}.steps', refs, set(), ids, errors, functional, dependencies, responses, state)
        any_template = any_template or state['template']
        steps = op['steps'] if isinstance(op['steps'], list) else []
        terminal = _terminal(steps)
        default = op.get('defaultResponse')
        check(terminal or default in responses, f'{label}: defaultResponse required when the flow does not end with fail/respond')
        check(not (terminal and default is not None), f'{label}: defaultResponse is unreachable because the flow always ends with fail/respond')
        check(default is None or default in responses, f'{label}: unknown defaultResponse {default!r}')
    for response in responses.values():
        for f_index, item in enumerate(response['fields'] if isinstance(response['fields'], list) else []):
            flabel = f'responses[{response["id"]}].fields[{f_index}]'
            if _closed(check, item, {'name', 'value'}, set(), flabel):
                check(isinstance(item['name'], str) and PATH.match(item['name']), f'{flabel}: dotted name required')
                # Response values are resolved at the end of a flow; vars must be defined on every path reaching the response.
                _Refs(check, headers, _all_params(operations), properties, v12).value(item['value'], flabel, _all_vars(operations))
    if any_template:
        check(response_error and response_error.get('errorJoin') is not None, 'errorResponse.errorJoin is required when template-validate is used')
    unresolved = ir.get('unresolved')
    check(isinstance(unresolved, list), 'unresolved list required (empty only when nothing is open)')
    for index, item in enumerate(unresolved or []):
        check(isinstance(item, dict) and _text(item.get('id')) and _text(item.get('description')), f'unresolved[{index}]: id and description required')
    _persistence(check, ir, v12)
    if check.problems:
        raise IRError(check.problems)
    return ir


ENTITY_NAME = re.compile(r'^[A-Z][A-Za-z0-9]{0,63}$')


def sql_tables(ir):
    """(tables written or selected `from` by SQL steps), in first-use order; lookup and join tables need no entity."""
    found = []

    def walk(steps):
        for step in steps or []:
            kind = step.get('kind')
            table = step.get('table') if kind in ('sql-insert', 'sql-update') else (step.get('from') or {}).get('table') if kind == 'sql-select' else None
            if isinstance(table, str) and table not in found:
                found.append(table)
            walk(step.get('then'))
            walk(step.get('else'))
    for op in ir.get('operations') or []:
        if isinstance(op, dict):
            walk(op.get('steps'))
    return found


def _persistence(check, ir, v12):
    """IR 1.2 optional persistence model: entities (table, class name, single numeric id column) rendered as JPA entity + Spring Data repository (D-027)."""
    model = ir.get('persistence')
    if model is None:
        return
    if not check(v12, f'persistence requires irVersion {IR_V12!r}'):
        return
    if not _closed(check, model, {'entities', 'evidence'}, set(), 'persistence'):
        return
    _evidence(check, model, 'persistence')
    entities = model['entities']
    if not check(isinstance(entities, list) and entities, 'persistence.entities: nonempty list required'):
        return
    tables, names = set(), set()
    for index, entity in enumerate(entities):
        label = f'persistence.entities[{index}]'
        if not _closed(check, entity, {'table', 'name', 'idColumn', 'idType'}, set(), label):
            continue
        check(isinstance(entity['table'], str) and SQL_NAME.fullmatch(entity['table']) and entity['table'].upper() not in tables, f'{label}.table: unique SQL identifier required')
        check(isinstance(entity['name'], str) and ENTITY_NAME.fullmatch(entity['name']) and entity['name'] not in names, f'{label}.name: unique UpperCamel name required')
        check(isinstance(entity['idColumn'], str) and SQL_NAME.fullmatch(entity['idColumn']), f'{label}.idColumn: SQL identifier required')
        check(entity['idType'] == 'integer', f'{label}.idType: only integer (Long) is supported')
        tables.add(str(entity.get('table')).upper())
        names.add(entity.get('name'))
    for table in sql_tables(ir):
        check(table.upper() in tables, f'persistence: table {table!r} used by a SQL step needs a declared entity')


def _external_properties(check, ir):
    """IR 1.1 externalized runtime configuration: named values supplied at deployment (never documentation values, never defaulted)."""
    items = ir.get('externalProperties')
    if items is None:
        return set()
    if not check(ir.get('irVersion') in (IR_MINOR_VERSION, IR_V12), f'externalProperties requires irVersion {IR_MINOR_VERSION!r} or {IR_V12!r}'):
        return set()
    if not check(isinstance(items, list) and items, 'externalProperties: nonempty list required when present'):
        return set()
    names, paths, envs = set(), set(), set()
    for index, item in enumerate(items):
        label = f'externalProperties[{index}]'
        if not _closed(check, item, {'name', 'property', 'env', 'required', 'evidence'}, {'description'}, label):
            continue
        check(isinstance(item['name'], str) and IDENT.match(item['name']) and item['name'] not in names, f'{label}: unique lowerCamel name required')
        check(isinstance(item['property'], str) and PROPERTY_PATH.match(item['property']) and item['property'] not in paths
              and not item['property'].startswith(RESERVED_PROPERTY_ROOTS), f'{label}: unique dotted kebab-case Spring property path required (not under {RESERVED_PROPERTY_ROOTS})')
        check(isinstance(item['env'], str) and ENV_NAME.match(item['env']) and item['env'] not in envs, f'{label}: unique UPPER_SNAKE environment variable name required')
        check(isinstance(item['required'], bool), f'{label}: required must be boolean')
        check('description' not in item or _text(item['description']), f'{label}: description must be single-line text')
        _evidence(check, item, label)
        names.add(item.get('name'))
        paths.add(item.get('property'))
        envs.add(item.get('env'))
    return {n for n in names if isinstance(n, str)}


def _notes(check, ir, v12):
    """IR 1.2 `assumptions` (conservative delegated choices) and `limitations` (documented source gaps that are NOT implemented). Both are
    recorded and reported; they never add behavior. Open questions that must block generation stay in `unresolved`."""
    for key in ('assumptions', 'limitations'):
        items = ir.get(key)
        if items is None:
            continue
        if not check(v12, f'{key} requires irVersion {IR_V12!r}') or not check(isinstance(items, list) and items, f'{key}: nonempty list required when present'):
            continue
        seen = set()
        for index, item in enumerate(items):
            label = f'{key}[{index}]'
            if _closed(check, item, {'id', 'statement'}, {'evidence'}, label):
                check(_text(item['id']) and item['id'] not in seen, f'{label}: unique id required')
                check(_text(item['statement']), f'{label}: single-line statement required')
                if 'evidence' in item:
                    _evidence(check, item, label)
                seen.add(item['id'])


def _all_params(operations):
    names = set()
    for op in operations or []:
        params = (op or {}).get('parameters') or {}
        names |= set(params.get('path') or []) | {q.get('name') for q in params.get('query') or [] if isinstance(q, dict)}
    return names


def _all_vars(operations):
    names = set()

    def walk(steps):
        for step in steps or []:
            if isinstance(step, dict):
                for key in ('store', 'failureStore', 'statusStore'):
                    if step.get(key):
                        names.add(step[key])
                walk(step.get('then'))
                walk(step.get('else'))
    for op in operations or []:
        walk((op or {}).get('steps'))
    return names


def _steps(check, steps, label, refs, defined, ids, errors, functional, dependencies, responses, state):
    """Validate a step list; returns the variables defined on every path after it."""
    if not check(isinstance(steps, list) and steps, f'{label}: nonempty step list required'):
        return defined
    defined = set(defined)
    for index, step in enumerate(steps):
        slabel = f'{label}[{index}]'
        kind = step.get('kind') if isinstance(step, dict) else None
        if not check(kind in STEP_KINDS, f'{slabel}: unsupported step kind {kind!r}; supported kinds: {", ".join(STEP_KINDS)}'):
            continue
        if not check(kind not in V12_STEP_KINDS or state.get('v12'), f'{slabel}: step kind {kind!r} requires irVersion {IR_V12!r}'):
            continue
        required, optional = STEP_KEYS[kind]
        common = {'id', 'kind', 'evidence'} | ({'activity'} if kind != 'decision' else set())
        if not _closed(check, step, required | common, optional, f'{slabel} ({kind})'):
            continue
        check(isinstance(step['id'], str) and STEP_ID.match(step['id']) and step['id'] not in ids, f'{slabel}: unique step id required')
        ids.add(step['id'])
        if kind != 'decision':
            check(_text(step['activity']), f'{slabel}: activity name required (D-013 activity log)')
        _evidence(check, step, slabel)
        check(kind not in TERMINAL or index == len(steps) - 1, f'{slabel}: {kind} must be the last step of its list')
        check(kind != 'decision' or not (_terminal(step.get('then')) and _terminal(step.get('else'))) or index == len(steps) - 1,
              f'{slabel}: a decision whose branches both end the flow must be the last step of its list')

        def code(value, where, allowed=functional):
            check(value in allowed, f'{slabel}.{where}: {value!r} is not a catalogued functional error')
        if kind == 'require-fields':
            check(isinstance(step['fields'], list) and step['fields'], f'{slabel}.fields required')
            for f_index, field in enumerate(step['fields'] if isinstance(step['fields'], list) else []):
                refs.path_ref(field, f'{slabel}.fields[{f_index}]', defined, ('request', 'var', 'params'))
            code(step['error'], 'error')
        elif kind == 'allowed-values':
            refs.path_ref(step['field'], f'{slabel}.field', defined, ('request', 'var', 'params'))
            check(isinstance(step['values'], list) and step['values'] and all(isinstance(v, str) and JAVA_SAFE.match(v) for v in step['values']),
                  f'{slabel}.values: nonempty list of literal texts required')
            code(step['error'], 'error')
        elif kind == 'require-when':
            refs.path_ref(step['field'], f'{slabel}.field', defined, ('request', 'var', 'params'))
            if _closed(check, step['when'], {'field', 'equals'}, set(), f'{slabel}.when'):
                refs.path_ref(step['when']['field'], f'{slabel}.when.field', defined, ('request', 'var', 'params'))
                check(isinstance(step['when']['equals'], str), f'{slabel}.when.equals: literal text required')
            code(step['error'], 'error')
        elif kind == 'remote-call':
            _remote(check, step, slabel, refs, defined, errors, functional, dependencies, responses, state)
            defined.add(step['store'])
            for key in ('failureStore', 'statusStore'):
                if step.get(key):
                    defined.add(step[key])
        elif kind in ('sql-insert', 'sql-update'):
            _sql_write(check, step, slabel, refs, defined, state)
            if 'onEmpty' in step:
                code(step['onEmpty'], 'onEmpty')
            if step.get('store'):
                defined.add(step['store'])
        elif kind == 'sql-select':
            _sql_select(check, step, slabel, refs, defined, state, functional)
            defined.add(step['store'])
        elif kind == 'template-validate':
            state['template'] = True
            refs.value(step['template'], f'{slabel}.template', defined)
            refs.value(step['target'], f'{slabel}.target', defined)
            rules = step['rules']
            if _closed(check, rules, {'separator', 'ignorePrefix', 'mandatory', 'conditional', 'notApplicable', 'arrayTypeLabel', 'types'}, set(), f'{slabel}.rules'):
                for key in ('separator', 'ignorePrefix', 'mandatory', 'conditional', 'notApplicable', 'arrayTypeLabel'):
                    check(isinstance(rules[key], str) and rules[key] != '' and JAVA_SAFE.match(rules[key]), f'{slabel}.rules.{key}: literal text required')
                check(isinstance(rules['types'], dict) and rules['types'] and all(isinstance(k, str) and k and v in TEMPLATE_KINDS for k, v in rules['types'].items()),
                      f'{slabel}.rules.types: label -> one of {TEMPLATE_KINDS} required')
            messages = step['messages']
            if _closed(check, messages, {'mandatory', 'type'}, set(), f'{slabel}.messages'):
                _template_text(check, messages['mandatory'], f'{slabel}.messages.mandatory', {'{path}'})
                _template_text(check, messages['type'], f'{slabel}.messages.type', {'{path}', '{type}'})
            code(step['error'], 'error')
            code(step['templateMissingError'], 'templateMissingError')
        elif kind == 'set-default':
            refs.path_ref(step['target'], f'{slabel}.target', defined)
            check(isinstance(step['target'], str) and step['target'].count('.') >= 1 and not re.fullmatch(r'var\.[^.]+', step['target']),
                  f'{slabel}.target: a field inside request or a stored var required')
            refs.value(step['value'], f'{slabel}.value', defined)
        elif kind == 'map-value':
            refs.value(step['source'], f'{slabel}.source', defined)
            check(isinstance(step['mapping'], dict) and step['mapping'] and all(isinstance(k, str) and isinstance(v, str) and JAVA_SAFE.match(k + v)
                                                                               for k, v in step['mapping'].items()), f'{slabel}.mapping: text -> text required')
            code(step['unmappedError'], 'unmappedError')
            check(isinstance(step['store'], str) and IDENT.match(step['store']), f'{slabel}.store: lowerCamel var required')
            defined.add(step['store'])
        elif kind == 'assign':
            refs.value(step['value'], f'{slabel}.value', defined)
            check(isinstance(step['store'], str) and IDENT.match(step['store']), f'{slabel}.store: lowerCamel var required')
            defined.add(step['store'])
        elif kind == 'build-document':
            refs.value(step['template'], f'{slabel}.template', defined)
            check(isinstance(step['store'], str) and IDENT.match(step['store']), f'{slabel}.store: lowerCamel var required')
            check(isinstance(step['fills'], list), f'{slabel}.fills: list required')
            for f_index, fill in enumerate(step['fills'] if isinstance(step['fills'], list) else []):
                if _closed(check, fill, {'target', 'value'}, set(), f'{slabel}.fills[{f_index}]'):
                    check(isinstance(fill['target'], str) and PATH.match(fill['target']), f'{slabel}.fills[{f_index}].target: document path required')
                    refs.value(fill['value'], f'{slabel}.fills[{f_index}].value', defined)
            code(step['templateMissingError'], 'templateMissingError')
            defined.add(step['store'])
        elif kind == 'decision':
            condition = step['condition']
            if _closed(check, condition, {'value', 'operator'}, {'values'} | ({'against'} if state.get('v12') else set()), f'{slabel}.condition'):
                refs.value(condition['value'], f'{slabel}.condition.value', defined)
                op = condition['operator']
                values = condition.get('values')
                if op in COMPARISONS:
                    check(state.get('v12'), f'{slabel}.condition.operator: {op} requires irVersion {IR_V12!r}')
                    check(values is None and 'against' in condition, f'{slabel}.condition: {op} compares with `against` (a value reference), not values')
                    if 'against' in condition:
                        refs.value(condition['against'], f'{slabel}.condition.against', defined)
                elif check(op in OPERATORS, f'{slabel}.condition.operator: one of {OPERATORS + (COMPARISONS if state.get("v12") else ())} required'):
                    check('against' not in condition, f'{slabel}.condition.against: only for {COMPARISONS}')
                    if op in ('empty', 'not-empty'):
                        check(values is None, f'{slabel}.condition.values: not allowed for {op}')
                    else:
                        check(isinstance(values, list) and values and all(isinstance(v, str) for v in values)
                              and (len(values) == 1 or op in ('in', 'not-in')), f'{slabel}.condition.values: literal texts required (exactly one for equals/not-equals)')
            after_then = _steps(check, step['then'], f'{slabel}.then', refs, defined, ids, errors, functional, dependencies, responses, state)
            after_else = _steps(check, step['else'], f'{slabel}.else', refs, defined, ids, errors, functional, dependencies, responses, state) if 'else' in step else set(defined)
            then_ends = _terminal(step['then'])
            else_ends = 'else' in step and _terminal(step['else'])
            if then_ends and else_ends:
                defined = after_then | after_else
            elif then_ends:
                defined = after_else
            elif else_ends:
                defined = after_then
            else:
                defined = after_then & after_else
        elif kind == 'fail':
            code(step['error'], 'error', (set(functional) | set(state['technical'])) if state.get('v12') else functional)
        elif kind == 'respond':
            check(step['response'] in responses, f'{slabel}.response: unknown response {step["response"]!r}')
    return defined


def _terminal(steps):
    """Whether a step list always ends the flow (fail/respond, or a final decision whose branches both end it)."""
    if not (isinstance(steps, list) and steps and isinstance(steps[-1], dict)):
        return False
    last = steps[-1]
    if last.get('kind') in TERMINAL:
        return True
    return last.get('kind') == 'decision' and _terminal(last.get('then')) and _terminal(last.get('else'))


def _remote(check, step, label, refs, defined, errors, functional, dependencies, responses, state=None):
    state = state or {}
    v12 = state.get('v12')
    for key in ('headers', 'failureStore', 'statusStore'):
        check(key not in step or v12, f'{label}.{key} requires irVersion {IR_V12!r}')
    check(step['dependency'] in dependencies, f'{label}.dependency: undeclared dependency {step["dependency"]!r}')
    check(step['method'] in METHODS, f'{label}.method: one of {METHODS} required')
    check(isinstance(step['path'], str) and HTTP_PATH.match(step['path']), f'{label}.path: absolute HTTP path required')
    check(isinstance(step['forwardHeaders'], bool), f'{label}.forwardHeaders: boolean required')
    check(isinstance(step['store'], str) and IDENT.match(step['store']), f'{label}.store: lowerCamel var required')
    stores = [step.get('store')]
    for key in ('failureStore', 'statusStore'):
        if key in step:
            check(isinstance(step[key], str) and IDENT.match(step[key]) and step[key] not in stores, f'{label}.{key}: distinct lowerCamel var required')
            stores.append(step[key])
    outbound = step.get('headers')
    if outbound is not None and check(isinstance(outbound, list) and outbound, f'{label}.headers: nonempty list required'):
        names = set()
        for index, item in enumerate(outbound):
            if _closed(check, item, {'name', 'value'}, set(), f'{label}.headers[{index}]'):
                name = item['name']
                check(isinstance(name, str) and re.fullmatch(r'[A-Za-z][A-Za-z0-9\-]*', name) and name.lower() not in names,
                      f'{label}.headers[{index}].name: unique HTTP header name required')
                names.add(str(name).lower())
                refs.value(item['value'], f'{label}.headers[{index}].value', defined)
    if v12:
        functional = set(functional) | set(state.get('technical') or ())          # IR 1.2: an unexpected answer may fail with a technical code
    variables = step.get('pathVariables') or {}
    check(isinstance(variables, dict) and set(re.findall(r'\{([^}]+)\}', str(step['path']))) == set(variables), f'{label}: pathVariables must match the path template')
    for name, ref in (variables.items() if isinstance(variables, dict) else []):
        refs.value(ref, f'{label}.pathVariables.{name}', defined)
    query = step.get('query') or {}
    if check(isinstance(query, dict), f'{label}.query: mapping required'):
        for name, ref in query.items():
            check(isinstance(name, str) and re.fullmatch(r'[A-Za-z][A-Za-z0-9_.\-]*', name), f'{label}.query: parameter name required')
            refs.value(ref, f'{label}.query.{name}', defined)
    if step.get('body') is not None:
        refs.value(step['body'], f'{label}.body', defined)
        check(step['method'] != 'GET', f'{label}: GET calls carry no body')
    seen = set()

    def branch(item, where, with_statuses):
        if not _closed(check, item, {'then'} | ({'statuses'} if with_statuses else set()), {'error', 'response'}, where):
            return
        if with_statuses:
            check(isinstance(item['statuses'], list) and item['statuses'] and all(isinstance(s, int) and 100 <= s <= 599 and s not in seen for s in item['statuses']),
                  f'{where}.statuses: unique HTTP status integers required')
            seen.update(s for s in item['statuses'] if isinstance(s, int))
        then = item['then']
        check(then in ('continue', 'fail', 'respond'), f'{where}.then: continue|fail|respond required')
        check(then != 'fail' or item.get('error') in functional, f'{where}.error: catalogued functional error required for fail')
        check(then != 'respond' or item.get('response') in responses, f'{where}.response: declared response required for respond')
        check(then == 'fail' or 'error' not in item, f'{where}.error only applies to fail')
        check(then == 'respond' or 'response' not in item, f'{where}.response only applies to respond')
    if check(isinstance(step['outcomes'], list) and step['outcomes'], f'{label}.outcomes: nonempty list required'):
        for index, item in enumerate(step['outcomes']):
            branch(item, f'{label}.outcomes[{index}]', True)
    check(not any(s >= 500 for s in seen), f'{label}: statuses >= 500 are technical failures (technical.internal), not outcomes')
    branch(step['otherwise'], f'{label}.otherwise', False)
    technical = step['technical']
    if _closed(check, technical, set(TECHNICAL_KINDS), set(), f'{label}.technical'):
        for kind in TECHNICAL_KINDS:
            error = errors.get(technical[kind]) or {}
            check(error.get('category') == 'technical' and error.get('technicalKind') == kind, f'{label}.technical.{kind}: technical error of kind {kind} required')
    cache = step.get('cache')
    if cache is not None and _closed(check, cache, {'ttlMinutes', 'staleOnTechnicalFailure'}, set(), f'{label}.cache'):
        check(step['method'] == 'GET', f'{label}.cache: only GET answers may be cached')
        check(isinstance(cache['ttlMinutes'], int) and not isinstance(cache['ttlMinutes'], bool) and cache['ttlMinutes'] > 0, f'{label}.cache.ttlMinutes: positive integer required')
        check(isinstance(cache['staleOnTechnicalFailure'], bool), f'{label}.cache.staleOnTechnicalFailure: boolean required')


def _sql_write(check, step, label, refs, defined, state):
    """Validate a single DML statement with closed expressions and bound values."""
    update = step['kind'] == 'sql-update'

    def identifier(value, where):
        return check(isinstance(value, str) and SQL_NAME.fullmatch(value), f'{where}: SQL identifier required')

    def predicate(item, where, allow_upper=False):
        optional = {'upperCaseColumn'} if allow_upper else set()
        if _closed(check, item, {'column', 'value', 'type'}, optional, where):
            identifier(item['column'], f'{where}.column')
            refs.value(item['value'], f'{where}.value', defined)
            check(item['type'] in ('text', 'integer'), f'{where}.type: text or integer required')
            upper = item.get('upperCaseColumn', False)
            check(isinstance(upper, bool) and (not upper or item['type'] == 'text'),
                  f'{where}.upperCaseColumn: boolean; true requires text')

    identifier(step['table'], f'{label}.table')
    columns = step['columns']
    if check(isinstance(columns, list) and columns, f'{label}.columns: nonempty list required'):
        seen = set()
        for index, column in enumerate(columns):
            clabel = f'{label}.columns[{index}]'
            optional = {'value', 'sql', 'type'} | ({'lookup'} if update else set())
            if not _closed(check, column, {'column'}, optional, clabel):
                continue
            if identifier(column['column'], f'{clabel}.column'):
                check(column['column'].upper() not in seen, f'{clabel}.column: unique SQL identifier required')
            seen.add(str(column['column']).upper())
            if not check(len({'value', 'sql', 'lookup'} & column.keys()) == 1,
                         f'{clabel}: exactly one assignment expression required'):
                continue
            if 'sql' in column:
                check(column['sql'] in SQL_KEYWORDS and 'type' not in column, f'{clabel}.sql: one of {SQL_KEYWORDS} (no type)')
            elif 'lookup' in column:
                check('type' not in column, f'{clabel}.type: not allowed for lookup')
                lookup = column['lookup']
                if _closed(check, lookup, {'table', 'column', 'where'}, set(), f'{clabel}.lookup'):
                    identifier(lookup['table'], f'{clabel}.lookup.table')
                    identifier(lookup['column'], f'{clabel}.lookup.column')
                    predicate(lookup['where'], f'{clabel}.lookup.where', allow_upper=True)
            else:
                refs.value(column['value'], f'{clabel}.value', defined)
                check(column.get('type', 'text') in SQL_TYPES, f'{clabel}.type: one of {SQL_TYPES}')
    if update and check(isinstance(step['where'], list) and step['where'], f'{label}.where: nonempty list required'):
        for index, item in enumerate(step['where']):
            predicate(item, f'{label}.where[{index}]')
    technical = step['technical']
    if _closed(check, technical, set(TECHNICAL_KINDS), set(), f'{label}.technical'):
        for kind in TECHNICAL_KINDS:
            check(technical[kind] in (state.get('technical') or ()), f'{label}.technical.{kind}: catalogued technical error required')
    if 'store' in step:
        check(isinstance(step['store'], str) and IDENT.match(step['store']), f'{label}.store: lowerCamel var required')


def _sql_select(check, step, label, refs, defined, state, functional):
    """IR 1.2 persistence read: one SELECT over literal tables/aliases/columns with declared joins and bound filters; the rows are stored as a JSON array of objects."""
    aliases = set()

    def table(node, where, extra=frozenset()):
        if not _closed(check, node, {'table', 'alias'} | set(extra), set(), where):
            return
        check(isinstance(node['table'], str) and SQL_NAME.match(node['table']), f'{where}.table: SQL identifier required')
        ok = isinstance(node['alias'], str) and re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,29}', node['alias']) and node['alias'].upper() not in aliases
        check(ok, f'{where}.alias: unique SQL alias required')
        aliases.add(str(node['alias']).upper())

    def column(text, where):
        match = SQL_COLUMN.match(text) if isinstance(text, str) else None
        check(match is not None and match.group(1).upper() in aliases, f'{where}: <alias>.<column> of a declared table alias required')
    table(step['from'], f'{label}.from')
    joins = step.get('joins') or []
    check(isinstance(joins, list), f'{label}.joins: list required')
    for index, join in enumerate(joins if isinstance(joins, list) else []):
        jlabel = f'{label}.joins[{index}]'
        if not _closed(check, join, {'type', 'table', 'alias', 'on'}, set(), jlabel):
            continue
        check(join['type'] in SQL_JOINS, f'{jlabel}.type: one of {SQL_JOINS}')
        table(join, jlabel, {'type', 'on'})
        if _closed(check, join['on'], {'left', 'right'}, set(), f'{jlabel}.on'):
            column(join['on']['left'], f'{jlabel}.on.left')
            column(join['on']['right'], f'{jlabel}.on.right')
    columns = step['columns']
    if check(isinstance(columns, list) and columns, f'{label}.columns: nonempty list required'):
        names = set()
        for index, item in enumerate(columns):
            clabel = f'{label}.columns[{index}]'
            if not _closed(check, item, {'column', 'as', 'type'}, set(), clabel):
                continue
            column(item['column'], f'{clabel}.column')
            check(isinstance(item['as'], str) and IDENT.match(item['as']) and item['as'] not in names, f'{clabel}.as: unique lowerCamel name required')
            names.add(item['as'])
            check(item['type'] in SQL_SELECT_TYPES, f'{clabel}.type: one of {SQL_SELECT_TYPES}')
    filters = step.get('where') or []
    check(isinstance(filters, list), f'{label}.where: list required')
    for index, item in enumerate(filters if isinstance(filters, list) else []):
        flabel = f'{label}.where[{index}]'
        if not isinstance(item, dict) or not _closed(check, item, {'column', 'operator', 'value', 'type'}, {'upper', 'optional'}, flabel):
            continue
        column(item['column'], f'{flabel}.column')
        check(item['operator'] in SQL_FILTERS, f'{flabel}.operator: one of {SQL_FILTERS}')
        check(item['type'] in SQL_BIND_TYPES, f'{flabel}.type: one of {SQL_BIND_TYPES}')
        check(('upper' in item) == (item['operator'] == 'between'), f'{flabel}.upper: required for between only')
        refs.value(item['value'], f'{flabel}.value', defined)
        if 'upper' in item:
            refs.value(item['upper'], f'{flabel}.upper', defined)
        check(item.get('optional', False) in (True, False), f'{flabel}.optional: boolean')
    technical = step['technical']
    if _closed(check, technical, set(TECHNICAL_KINDS), set(), f'{label}.technical'):
        for kind in TECHNICAL_KINDS:
            check(technical[kind] in (state.get('technical') or ()), f'{label}.technical.{kind}: catalogued technical error required')
    check(isinstance(step['store'], str) and IDENT.match(step['store']), f'{label}.store: lowerCamel var required')
    if 'onEmpty' in step:
        check(step['onEmpty'] in functional, f'{label}.onEmpty: {step["onEmpty"]!r} is not a catalogued functional error')
    if 'invalidError' in step:
        check(step['invalidError'] in functional, f'{label}.invalidError: {step["invalidError"]!r} is not a catalogued functional error')


# --------------------------------------------------------------------------------------------------------------- evidence
def evidence_lists(ir):
    """(label, evidence list) of every IR element that must be grounded."""
    for key in ('requestHeaders', 'contractErrors', 'errorResponse'):
        yield key, ir[key]['evidence']
    for key, ident in (('headers', 'name'), ('errors', 'code'), ('dependencies', 'id'), ('responses', 'id'), ('externalProperties', 'name')):
        for item in ir.get(key) or []:
            yield f'{key}[{item[ident]}]', item['evidence']
    if ir.get('persistence'):
        yield 'persistence', ir['persistence']['evidence']
    for key in ('assumptions', 'limitations'):
        for item in ir.get(key) or []:
            if item.get('evidence'):
                yield f'{key}[{item["id"]}]', item['evidence']

    def walk(steps, label):
        for step in steps or []:
            yield f'{label}/{step["id"]}', step['evidence']
            yield from walk(step.get('then'), f'{label}/{step["id"]}/then')
            yield from walk(step.get('else'), f'{label}/{step["id"]}/else')
    for op in ir['operations']:
        yield f'operations[{op["operationId"]}]', op['evidence']
        yield from walk(op['steps'], f'operations[{op["operationId"]}]')


def verify_evidence(ir, repo):
    """Raise IRError unless every binding is current (sha256) and every evidence literal occurs in its bound source."""
    ground(ir['sourceBindings'], evidence_lists(ir), repo)


def ground(bindings, labelled_entries, repo):
    """Ground `<bindingId>#<literal>` entries in hash-checked sources under input/sparx (IRError listing every problem)."""
    repo = Path(repo).resolve()
    texts, problems = {}, []
    root = (repo / 'input' / 'sparx').resolve()
    for binding in bindings:
        if not (isinstance(binding, dict) and {'id', 'path', 'sha256'} <= set(binding)):
            problems.append(f'source binding {binding!r}: id, path and sha256 required')
            continue
        path = (repo / binding['path']).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            problems.append(f'source binding {binding["id"]}: missing or outside input/sparx')
            continue
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != binding['sha256']:
            problems.append(f'source binding {binding["id"]}: {binding["path"]} changed since interpretation')
            continue
        texts[binding['id']] = batch_evidence.page_text(data)
    for label, entries in labelled_entries:
        for entry in entries:
            binding, _, fragment = entry.partition('#')
            wanted = batch_evidence.normalize(fragment)
            if binding not in texts:
                problems.append(f'{label}: unknown or unusable binding {binding!r}')
            elif len(wanted) < batch_evidence.MIN_LENGTH:
                problems.append(f'{label}: evidence {fragment!r} too short to ground')
            elif wanted not in texts[binding]:
                problems.append(f'{label}: {fragment!r} not found in {binding}')
    if problems:
        raise IRError(problems)


def readiness(ir, base_readiness):
    """(functionalGenerationReady, blockers). Open IR items or a not strictly ready base spec stay blockers."""
    blockers = [{'id': u['id'], 'source': 'restOrchestration.unresolved', 'description': u['description']} for u in ir.get('unresolved') or []]
    base = base_readiness or {}
    if base.get('strictImplementationReady', base.get('implementationReady')) is not True:
        blockers.append({'id': 'BASE-SPEC-NOT-STRICTLY-READY', 'source': 'service-spec.readiness',
                         'description': 'the reconciled service-spec is not strictImplementationReady; its blockers stay open'})
    return not blockers, blockers
