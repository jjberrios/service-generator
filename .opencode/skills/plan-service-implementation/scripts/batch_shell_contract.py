"""Closed, evidence-backed batch IR. No Java snippets or implicit business defaults."""
import re

import archetype_contract as _contracts

PROFILE = _contracts.BATCH_SHELL
PAYMENT_PROFILE = _contracts.BATCH_SHELL_PAYMENT
PROFILES = (PROFILE, PAYMENT_PROFILE)
PAYMENT_FEATURES = frozenset(_contracts.CAPABILITIES[PAYMENT_PROFILE]['featureModules'])
KEYWORDS = set(('abstract assert boolean break byte case catch char class const continue default do double else enum extends final finally float for goto if implements import instanceof int interface long native new package private protected public return short static strictfp super switch synchronized this throw throws transient try void volatile while true false null _').split())
IDENTIFIER = re.compile(r'^[A-Za-z][A-Za-z0-9_]*$')
PROPERTY = re.compile(r'^[a-z][a-z0-9]*(?:\.[a-z][a-z0-9]*)+$')
GENERIC_KEYS = {'log4j.file.dir', *(f'{code}.{part}' for code in ('idf0', 'idf1', 'idt1', 'idt2', 'idt3') for part in ('codigo', 'mensaje'))}
DECRYPT_FEATURE = 'credential-decrypt-soap'
DECRYPT_FIELDS = {'wsEbsConsultaClavesWSUrl', 'wsEbsConsultaClavesWSMaxRequestTimeout',
                  'wsEbsConsultaClavesWSMaxConnectionTimeout', 'wsEbsConsultaClavesWSCodigoAplicacion'}
STRUCTURE_ONLY = 'structure-only'
PORTS_FLOW = 'ports-flow'
RESERVED_LOCALS = {'msjTrx', 'nomMetodoActual', 'tiempoInicio', 'messageTransaction', 'idTransaccion', 'e', 'logger',
                   'externalProperties', 'service', 'appender'}
PRIMITIVES = ('String', 'Integer', 'Long', 'Boolean')
FIELD_TYPES = PRIMITIVES + ('Double',)
TRANSFORMS = {'group-by': ('source', 'key', 'into', 'group', 'itemsField'),
              'match': ('group', 'itemsField', 'other', 'key', 'into', 'intoDto', 'map'),
              'diff-filter': ('source', 'left', 'right', 'into', 'intoDto', 'map')}
PARSE_JSON = 'parse-json'
PARSE_JSON_KEYS = ('source', 'into', 'intoDto', 'fields', 'onFailure')
JSON_INT_LIST = 'List<Integer>'
JSON_TYPES = ('String', 'Integer', 'Boolean', JSON_INT_LIST)
GENERIC_FIELDS = {'log4jDir', *(code + part for code in ('idf0', 'idf1', 'idt1', 'idt2', 'idt3') for part in ('Codigo', 'Mensaje'))}
# The payment archetype template always binds these keys/fields in PropertiesExterno (REST timeouts and the SOAP decrypt proxy).
PAYMENT_WS_KEYS = ('ws.ebsConsultaClavesWS.url', 'ws.ebsConsultaClavesWS.max.request.timeout',
                   'ws.ebsConsultaClavesWS.max.connection.timeout', 'ws.ebsConsultaClavesWS.codigo.aplicacion')
PAYMENT_KEYS = frozenset(PAYMENT_WS_KEYS + ('rest.connect.timeout.ms', 'rest.read.timeout.ms'))
PAYMENT_FIELDS = frozenset({'propCodigoAplicacion', 'wsEbsConsultaClavesWSUrl', 'wsEbsConsultaClavesWSMaxRequestTimeout',
                            'wsEbsConsultaClavesWSMaxConnectionTimeout', 'restConnectTimeoutMs', 'restReadTimeoutMs'})


def require(ok, message):
    if not ok:
        raise ValueError('batch: ' + message)


def identifier(value):
    require(isinstance(value, str) and IDENTIFIER.fullmatch(value) and value not in KEYWORDS,
            f'invalid Java identifier {value!r}')
    return value


def keys(obj, allowed, required):
    require(isinstance(obj, dict), 'expected a mapping')
    require(not set(obj) - set(allowed), f'unsupported fields {sorted(set(obj) - set(allowed))}')
    require(set(required) <= set(obj), f'missing fields {sorted(set(required) - set(obj))}')


def features_of(generation):
    """Feature modules the selected archetype declares AND this backend implements."""
    if (generation or {}).get('profile') == PAYMENT_PROFILE:
        # The payment archetype records backendSupport as not-implemented until its human freeze;
        # the backend capability registry is the authority for which modules this profile implements.
        return frozenset(m['id'] for m in generation.get('featureModules', ())
                         if isinstance(m, dict) and m.get('id') in PAYMENT_FEATURES)
    return frozenset(m['id'] for m in (generation or {}).get('featureModules', ())
                     if isinstance(m, dict) and str(m.get('backendSupport', '')).startswith('supported'))


def _validate_ports_flow(batch, evidence, payment=False):
    """Orchestration of the Sparx flow against generated ports; no concrete integration is implied."""
    omitted = batch['omittedBehavior']
    require(isinstance(omitted, list) and omitted, 'ports-flow scope requires explicit omittedBehavior')
    ids = set()
    for item in omitted:
        keys(item, ('id', 'description', 'evidence', 'accepted'), ('id', 'description', 'evidence'))
        require(identifier(item['id']) not in ids and isinstance(item['description'], str) and item['description'].strip()
                and item.get('accepted', True) is True,
                'omitted behavior needs a unique id and description (accepted, when present, must be true)')
        ids.add(item['id'])
        evidence(item)
    require(batch['connections'] == [] and batch['steps'] == [] and batch['properties'] == [],
            'ports-flow scope declares no properties, connections or steps')
    outcomes = batch['outcomes']
    keys(outcomes, ('success', 'generalFailure', 'evidence'), ('success', 'generalFailure', 'evidence'))
    evidence(outcomes)
    require(outcomes['success'] in ('idf0', 'idf1') and outcomes['generalFailure'] in ('idt1', 'idt2', 'idt3'),
            'unsupported outcome property group')

    dtos = {}
    require(isinstance(batch['dtos'], list) and batch['dtos'], 'dtos required')
    all_dtos = {d.get('name') for d in batch['dtos'] if isinstance(d, dict)}
    for dto in batch['dtos']:
        keys(dto, ('name', 'fields', 'evidence'), ('name', 'fields', 'evidence'))
        name = identifier(dto['name'])
        require(name[0].isupper() and name not in dtos and name not in PRIMITIVES, 'invalid or duplicate dto name')
        evidence(dto)
        require(isinstance(dto['fields'], list) and dto['fields'], 'dto fields required')
        fnames = set()
        for field in dto['fields']:
            keys(field, ('name', 'type'), ('name', 'type'))
            ftype = field['type']
            require(identifier(field['name']) not in fnames and isinstance(ftype, str) and (
                ftype in FIELD_TYPES or (ftype.startswith('List<') and ftype.endswith('>') and ftype[5:-1] in all_dtos)
                or (payment and ftype == JSON_INT_LIST)),
                'invalid dto field')
            fnames.add(field['name'])
        dtos[name] = {f['name']: f['type'] for f in dto['fields']}

    def ptype(text):
        require(isinstance(text, str), 'type expected')
        inner = text[5:-1] if text.startswith('List<') and text.endswith('>') else text
        require(inner in dtos or (inner in PRIMITIVES and inner == text), f'unknown type {text!r}')
        return text

    ports = {}
    require(isinstance(batch['ports'], list) and batch['ports'], 'ports required')
    for port in batch['ports']:
        keys(port, ('id', 'kind', 'methods', 'evidence'), ('id', 'kind', 'methods', 'evidence'))
        pid = identifier(port['id'])
        require(pid[0].isupper() and pid not in ports and pid not in dtos, 'invalid or duplicate port id')
        require(port['kind'] in ('db', 'rest', 'mail'), 'unsupported port kind')
        evidence(port)
        methods = {}
        require(isinstance(port['methods'], list) and port['methods'], 'port methods required')
        for method in port['methods']:
            keys(method, ('name', 'params', 'returns', 'evidence'), ('name', 'params', 'returns', 'evidence'))
            mname = identifier(method['name'])
            require(mname not in methods, 'duplicate port method')
            evidence(method)
            params = []
            require(isinstance(method['params'], list), 'params must be a list')
            for param in method['params']:
                keys(param, ('name', 'type'), ('name', 'type'))
                identifier(param['name'])
                params.append(ptype(param['type']))
            returns = method['returns']
            require(returns == 'void' or ptype(returns), 'invalid return type')
            methods[mname] = (params, returns)
        ports[pid] = methods

    seen = set()
    used_methods = set()
    logged = set()
    port_fields = {pid[:1].lower() + pid[1:] for pid in ports}

    def operand(text, env):
        require(isinstance(text, str), 'operand expected')
        head, _, field = text.partition('.')
        require(head in env, f'unknown variable {head!r}')
        vtype = env[head]
        if not field:
            return vtype
        require(vtype in dtos and field in dtos[vtype], f'unknown field {text!r}')
        return dtos[vtype][field]

    def simple(cond, env):
        keys(cond, ('left', 'op', 'right'), ('left', 'op'))
        op = cond['op']
        require(op in ('<', 'present', 'nonempty', 'equals', 'true'), 'unsupported condition operator')
        if op == '<':
            require('right' in cond and operand(cond['left'], env) == 'Integer'
                    and operand(cond['right'], env) == 'Integer', 'comparison needs Integer operands')
        elif op == 'present':
            require('right' not in cond and cond['left'] in env and env[cond['left']] in dtos,
                    'present needs a dto variable')
        elif op == 'nonempty':
            require('right' not in cond and cond['left'] in env and env[cond['left']].startswith('List<'),
                    'nonempty needs a list variable')
        elif op == 'equals':
            vtype = operand(cond['left'], env)
            require(vtype in ('Integer', 'Long', 'String') and 'right' in cond, 'equals needs an Integer, Long or String operand')
            if vtype == 'String':
                require(isinstance(cond['right'], str), 'equals literal must be a string')
            else:
                require(isinstance(cond['right'], int) and not isinstance(cond['right'], bool),
                        'equals literal must be an integer')
        else:
            require('right' not in cond and operand(cond['left'], env) == 'Boolean', 'true needs a Boolean operand')

    def condition(step, env):
        """A step condition is either one simple comparison or all/any of several."""
        if 'all' in step or 'any' in step:
            require(('all' in step) != ('any' in step) and not ({'left', 'op', 'right'} & set(step)),
                    'condition is a simple comparison or exactly one of all/any')
            group = step.get('all', step.get('any'))
            require(isinstance(group, list) and len(group) >= 2, 'all/any need at least two comparisons')
            for cond in group:
                simple(cond, env)
        else:
            simple({k: step[k] for k in ('left', 'op', 'right') if k in step}, env)

    def walk(steps, env, depth):
        require(isinstance(steps, list) and steps, 'nonempty explicit flow steps required')
        in_loop = depth > 0
        for step in steps:
            kind = step.get('kind') if isinstance(step, dict) else None
            common = {'id', 'kind', 'evidence'}
            cond_keys = {'left', 'op', 'right', 'all', 'any'}
            extra = {'call': {'port', 'method', 'args', 'result', 'onFailure'}, 'for-each': {'list', 'item', 'steps'},
                     'if': cond_keys | {'then', 'else'}, 'guard': cond_keys}
            extra.update({k: set(v) for k, v in TRANSFORMS.items()})
            if payment:
                extra[PARSE_JSON] = set(PARSE_JSON_KEYS)
            require(kind in extra, f'unsupported flow step kind {kind!r}' + (
                ' (parse-json exists only in the payment profile, PSH-D-015)' if kind == PARSE_JSON else ''))
            required = {'call': {'port', 'method', 'args', 'onFailure'}, 'for-each': {'list', 'item', 'steps'},
                        'if': {'then'}, 'guard': set(), PARSE_JSON: set(PARSE_JSON_KEYS)}
            required.update({k: set(v) for k, v in TRANSFORMS.items()})
            required = required[kind]
            keys(step, common | extra[kind], common | required)
            require(identifier(step['id']) not in seen, 'duplicate flow step id')
            seen.add(step['id'])
            evidence(step)
            if kind == 'call':
                require(step['port'] in ports and step['method'] in ports[step['port']], 'unknown port method')
                params, returns = ports[step['port']][step['method']]
                require(isinstance(step['args'], list) and len(step['args']) == len(params), 'argument count mismatch')
                for arg, expected in zip(step['args'], params):
                    require(operand(arg, env) == expected, 'argument type mismatch')
                require(step['onFailure'] in ('abort', 'skip-item', 'log'), 'unsupported failure policy')
                require(step['onFailure'] != 'skip-item' or in_loop, 'skip-item only inside for-each')
                require(step['onFailure'] != 'abort' or not in_loop, 'abort is not supported inside for-each; use skip-item or log')
                used_methods.add((step['port'], step['method']))
                if 'result' in step:
                    require(returns != 'void' and identifier(step['result']) not in env, 'invalid call result variable')
                    if step['onFailure'] == 'log':
                        logged.add(step['result'])
                    require(step['result'] not in RESERVED_LOCALS and step['result'] not in port_fields,
                            'call result variable collides with a generated name')
                    env[step['result']] = returns
                else:
                    require(returns == 'void', 'non-void call needs a result variable')
            elif kind == 'for-each':
                require(depth < 2, 'loops nested deeper than two levels are unsupported')
                require(step['list'] in env and env[step['list']].startswith('List<'), 'for-each needs a list variable')
                item_type = env[step['list']][5:-1]
                require(identifier(step['item']) not in env, 'loop variable already declared')
                require(step['item'] not in RESERVED_LOCALS and step['item'] not in port_fields, 'loop variable collides with a generated name')
                walk(step['steps'], {**env, step['item']: item_type}, depth + 1)
            elif kind in TRANSFORMS or kind == PARSE_JSON:
                require(identifier(step['into']) not in env and step['into'] not in RESERVED_LOCALS
                        and step['into'] not in port_fields, 'transform result variable invalid or already declared')
                env[step['into']] = (_parse_json(step, env, dtos, in_loop, logged) if kind == PARSE_JSON
                                     else _transform(step, env, dtos))
            elif kind == 'guard':
                require(in_loop, 'guard only inside for-each')
                condition(step, env)
            else:
                condition(step, env)
                walk(step['then'], dict(env), depth)
                if 'else' in step:
                    walk(step['else'], dict(env), depth)

    walk(batch['flow'], {}, 0)
    require({(p, m) for p, ms in ports.items() for m in ms} == used_methods, 'every declared port method must be used by the flow')
    if 'adapters' in batch:
        validate_adapters(batch, evidence)


def _field_of(dto, field, dtos):
    require(dto in dtos and field in dtos[dto], f'unknown field {dto}.{field}')
    return dtos[dto][field]


def _list_of(env, name, dtos):
    require(name in env and env[name].startswith('List<') and env[name][5:-1] in dtos, 'list variable of a dto expected')
    return env[name][5:-1]


def _mapping(step, sources, dtos, target):
    """`map` entries {to, from: <alias>.<field>}: every target field type must equal its source field type."""
    require(target in dtos and isinstance(step['map'], list) and step['map'], 'map and a declared target dto required')
    done = set()
    for entry in step['map']:
        keys(entry, ('to', 'from'), ('to', 'from'))
        alias, _, field = str(entry['from']).partition('.')
        require(alias in sources and field and entry['to'] not in done, 'invalid map entry')
        done.add(entry['to'])
        require(_field_of(sources[alias], field, dtos) == _field_of(target, entry['to'], dtos), 'map field types differ')


def _transform(step, env, dtos):
    """Validate one in-memory transformation; returns the declared type of its result variable."""
    kind = step['kind']
    if kind == 'group-by':
        item = _list_of(env, step['source'], dtos)
        group = step['group']
        require(group in dtos, 'unknown group dto')
        require(_field_of(item, step['key'], dtos) == _field_of(group, step['key'], dtos), 'group key types differ')
        require(_field_of(group, step['itemsField'], dtos) == f'List<{item}>', 'itemsField must be a list of the source items')
        return f'List<{group}>'
    if kind == 'match':
        group = env.get(step['group'])
        require(group in dtos, 'match needs a group dto variable')
        items = _field_of(group, step['itemsField'], dtos)
        require(items.startswith('List<'), 'itemsField must be a list')
        item, other = items[5:-1], _list_of(env, step['other'], dtos)
        require(_field_of(item, step['key'], dtos) == _field_of(other, step['key'], dtos), 'match key types differ')
        _mapping(step, {'group': group, 'item': item, 'other': other}, dtos, step['intoDto'])
        return f'List<{step["intoDto"]}>'
    item = _list_of(env, step['source'], dtos)
    require(_field_of(item, step['left'], dtos) == _field_of(item, step['right'], dtos), 'compared field types differ')
    _mapping(step, {'item': item}, dtos, step['intoDto'])
    return f'List<{step["intoDto"]}>'


def _parse_json(step, env, dtos, in_loop, logged=frozenset()):
    """PSH-D-015: a String holding an embedded JSON document is read into typed fields of a declared dto.

    Target types come from the dto field (String, Integer, Boolean, List<Integer>); `json` is a dotted path; `required`
    fields missing or of the wrong type fail the step; optional ones stay null. Failure: abort (general failure) or skip-item."""
    source = step['source']
    require(isinstance(source, str) and source, 'parse-json needs a String source expression')
    head, _, field = source.partition('.')
    require(head in env, f'unknown variable {head!r}')
    require(head not in logged, 'parse-json source comes from a call with onFailure log (it may be null): use abort or skip-item for that call')
    vtype = env[head] if not field else _field_of(env[head], field, dtos)
    require(vtype == 'String', 'parse-json source must be a String (variable or dto field)')
    target = step['intoDto']
    require(target in dtos and isinstance(step['fields'], list) and step['fields'], 'parse-json needs a declared target dto and fields')
    done = set()
    for entry in step['fields']:
        keys(entry, ('to', 'json', 'required'), ('to', 'json', 'required'))
        ftype = _field_of(target, entry['to'], dtos)
        require(entry['to'] not in done and ftype in JSON_TYPES, f'parse-json target {entry["to"]!r} must be a new String/Integer/Boolean/List<Integer> field')
        require(isinstance(entry['json'], str) and JSON_PATH.fullmatch(entry['json']) and isinstance(entry['required'], bool),
                'parse-json field needs a dotted json path and a boolean required')
        done.add(entry['to'])
    require(step['onFailure'] in ('abort', 'skip-item'), 'parse-json failure policy is abort or skip-item')
    require(step['onFailure'] != 'skip-item' or in_loop, 'skip-item only inside for-each')
    require(step['onFailure'] != 'abort' or not in_loop, 'abort is not supported inside for-each; use skip-item')
    return target


VERBS = ('GET', 'POST', 'PATCH')
JSON_PATH = re.compile(r'^[A-Za-z][A-Za-z0-9]*(?:\.[A-Za-z][A-Za-z0-9]*)*$')
RESULTS = ('none', 'scalar', 'single', 'list')
MAIL_FIELDS = ('subject', 'to', 'cc', 'bcc', 'bodyFormat', 'body')


def _ref(text, params, dtos):
    require(isinstance(text, str), 'argument reference expected')
    name, _, field = text.partition('.')
    require(name in params, f'unknown argument {name!r}')
    kind = params[name]
    if field:
        require(kind in dtos and field in dtos[kind], f'unknown field {text!r}')
        require(dtos[kind][field] != JSON_INT_LIST, 'List<Integer> dto fields are only filled by parse-json')
        return dtos[kind][field]
    require(kind in PRIMITIVES, f'argument {name!r} is not a primitive')
    return kind


def _now(spec):
    keys(spec, ('format', 'plusDays'), ('format',))
    require(isinstance(spec['format'], str) and spec['format'].strip()
            and isinstance(spec.get('plusDays', 0), int) and not isinstance(spec.get('plusDays', 0), bool),
            'now needs a date format and an optional integer plusDays')


def _rest_extras(method, params, dtos, returns, inner):
    """Headers, path parameters and response envelope of a REST method (all explicit, evidence-backed)."""
    for header in method.get('headers', []):
        keys(header, ('name', 'value', 'now', 'userKey'), ('name',))
        require(isinstance(header['name'], str) and header['name'] and
                sum(k in header for k in ('value', 'now', 'userKey')) == 1, 'header needs exactly one of value/now/userKey')
        if 'now' in header:
            _now(header['now'])
        elif 'userKey' in header:
            require(header['userKey'] is True, 'userKey must be true')
        else:
            require(isinstance(header['value'], str) and header['value'], 'header value must be text')
    tokens = set()
    for pp in method.get('pathParams', []):
        keys(pp, ('token', 'from'), ('token', 'from'))
        require(isinstance(pp['token'], str) and re.fullmatch(r'\{[A-Za-z]+\}', pp['token']) and pp['token'] in method['path']
                and pp['token'] not in tokens, 'path token like {name} present in the path')
        tokens.add(pp['token'])
        _ref(pp['from'], params, dtos)
    require(re.sub(r'\{[A-Za-z]+\}', '', method['path']) == method['path'] or tokens == set(re.findall(r'\{[A-Za-z]+\}', method['path'])),
            'every path token needs a pathParams entry')
    if 'responsePath' in method:
        require(isinstance(method['responsePath'], str) and JSON_PATH.fullmatch(method['responsePath'])
                and (returns.startswith('List<') or inner in dtos), 'responsePath only applies to dto/list results')


def validate_adapters(batch, evidence):
    """Concrete integrations for declared ports; everything derived from names is an explicit assumption."""
    dtos = {d['name']: {f['name']: f['type'] for f in d['fields']} for d in batch['dtos']}
    ports = {p['id']: p for p in batch['ports']}
    adapters = batch['adapters']
    require(isinstance(adapters, list) and adapters, 'adapters must be a non-empty list')
    seen = set()
    for adapter in adapters:
        keys(adapter, ('port', 'methods', 'evidence'), ('port', 'methods', 'evidence'))
        require(adapter['port'] in ports and adapter['port'] not in seen, 'adapter needs a unique declared port')
        seen.add(adapter['port'])
        evidence(adapter)
        port = ports[adapter['port']]
        declared = {m['name']: m for m in port['methods']}
        require(isinstance(adapter['methods'], list)
                and [m.get('name') for m in adapter['methods']] and
                sorted(m.get('name') for m in adapter['methods']) == sorted(declared),
                'adapter must implement every method of its port exactly once')
        for method in adapter['methods']:
            spec = declared[method['name']]
            params = {p['name']: p['type'] for p in spec['params']}
            returns = spec['returns']
            inner = returns[5:-1] if returns.startswith('List<') else returns
            require(method.get('assumed') is True, 'adapter methods must be marked assumed')
            evidence(method)
            if port['kind'] == 'db':
                keys(method, ('name', 'sql', 'bind', 'result', 'columns', 'assumed', 'evidence', 'lock'),
                     ('name', 'sql', 'bind', 'result', 'columns', 'assumed', 'evidence'))
                require(isinstance(method['sql'], str) and method['sql'].strip(), 'sql required')
                if 'lock' in method:
                    require(method['lock'] is True and method['result'] in ('single', 'list')
                            and re.search(r'\bFOR\s+UPDATE\b', method['sql'], re.I),
                            'lock needs a single/list query whose own sql contains FOR UPDATE (the lock text is spec-owned)')
                require(isinstance(method['bind'], list) and method['sql'].count('?') == len(method['bind']),
                        'bind must match the sql placeholders')
                for ref in method['bind']:
                    _ref(ref, params, dtos)
                result = method['result']
                require(result in RESULTS, 'unsupported result kind')
                expected = {'none': returns == 'void', 'scalar': returns in PRIMITIVES,
                            'single': returns in dtos, 'list': returns.startswith('List<')}[result]
                require(expected, 'result kind does not match the port return type')
                cols = method['columns']
                require(isinstance(cols, list), 'columns must be a list')
                if result in ('single', 'list'):
                    require(cols, 'columns required for dto results')
                    fields = set()
                    for col in cols:
                        keys(col, ('column', 'field'), ('column', 'field'))
                        require(isinstance(col['column'], str) and col['column'].strip()
                                and col['field'] in dtos[inner] and col['field'] not in fields
                                and dtos[inner][col['field']] != JSON_INT_LIST, 'invalid column mapping')
                        fields.add(col['field'])
                else:
                    require(cols == [], 'columns only apply to dto results')
            elif port['kind'] == 'rest':
                keys(method, ('name', 'httpMethod', 'path', 'query', 'body', 'assumed', 'evidence', 'okStatus',
                              'headers', 'pathParams', 'responsePath'),
                     ('name', 'httpMethod', 'path', 'query', 'body', 'assumed', 'evidence'))
                _rest_extras(method, params, dtos, returns, inner)
                require(method['httpMethod'] in VERBS, 'unsupported http method')
                require(isinstance(method['path'], str) and method['path'].startswith('/') and ' ' not in method['path'],
                        'path must start with /')
                require(returns in ('void', 'Boolean') or inner in dtos, 'rest methods return void, Boolean or dto types')
                require(isinstance(method['query'], list), 'query must be a list')
                if 'okStatus' in method:
                    require(returns == 'Boolean' and isinstance(method['okStatus'], list) and method['okStatus']
                            and all(isinstance(s, int) and 100 <= s <= 599 for s in method['okStatus']),
                            'okStatus only applies to Boolean rest methods and lists HTTP statuses')
                for q in method['query']:
                    keys(q, ('name', 'value', 'from', 'now'), ('name',))
                    if 'now' in q:
                        require(sum(k in q for k in ('from', 'value', 'now')) == 1 and isinstance(q['name'], str) and q['name'],
                                'query entry needs exactly one of from/value/now')
                        _now(q['now'])
                        continue
                    require(all(isinstance(q[k], str) and q[k] for k in q), 'query entries need text')
                    require(('from' in q) != ('value' in q), 'query entry needs exactly one of from/value')
                    if 'from' in q:
                        _ref(q['from'], params, dtos)
                require(isinstance(method['body'], list) and (not method['body'] or method['httpMethod'] != 'GET'),
                        'only POST/PATCH carry a body')
                for item in method['body']:
                    keys(item, ('json', 'from', 'value', 'now', 'list', 'items', 'differs'), ('json',))
                    require(isinstance(item['json'], str) and item['json'], 'json name required')
                    forms = [k for k in ('from', 'value', 'now', 'list', 'differs') if k in item]
                    require(len(forms) == 1 and ('items' in item) == ('list' in item),
                            'body item needs exactly one of from/value/now/list/differs')
                    if 'now' in item:
                        _now(item['now'])
                        continue
                    if 'list' in item:
                        require(item['list'] in params and params[item['list']].startswith('List<')
                                and params[item['list']][5:-1] in dtos and isinstance(item['items'], list) and item['items'],
                                'body list needs a list parameter and items')
                        elem = params[item['list']][5:-1]
                        for sub in item['items']:
                            keys(sub, ('json', 'from'), ('json', 'from'))
                            alias, _, field = str(sub['from']).partition('.')
                            require(isinstance(sub['json'], str) and sub['json'] and alias == 'item'
                                    and _field_of(elem, field, dtos) in FIELD_TYPES, 'body list item needs json and item.<field>')
                        continue
                    if 'differs' in item:
                        diff = item['differs']
                        keys(diff, ('left', 'right', 'whenDifferent', 'whenSame'), ('left', 'right', 'whenDifferent', 'whenSame'))
                        require(_ref(diff['left'], params, dtos) == _ref(diff['right'], params, dtos)
                                and isinstance(diff['whenDifferent'], str) and isinstance(diff['whenSame'], str),
                                'differs compares two same-type references and yields text')
                        continue
                    if 'value' in item:
                        require(isinstance(item['value'], str) and item['value'], 'literal body value must be text')
                    else:
                        _ref(item['from'], params, dtos)
            else:
                keys(method, ('name', 'placeholders', 'assumed', 'evidence'),
                     ('name', 'placeholders', 'assumed', 'evidence'))
                require(returns == 'void' and spec['params'], 'mail methods return void and take the configuration dto')
                cfg = dtos.get(spec['params'][0]['type'])
                require(cfg and all(cfg.get(f) == 'String' for f in MAIL_FIELDS),
                        'first mail argument must be a dto with subject,to,cc,bcc,bodyFormat,body strings')
                tokens = set()
                for ph in method['placeholders']:
                    keys(ph, ('token', 'from'), ('token', 'from'))
                    require(isinstance(ph['token'], str) and re.fullmatch(r'\{[A-Za-z]+\}', ph['token'])
                            and ph['token'] not in tokens, 'placeholder token like {name}')
                    tokens.add(ph['token'])
                    _ref(ph['from'], params, dtos)
    return batch


def limitations_accepted(batch):
    """ports-flow whose every omitted behavior is an explicitly accepted, documented limitation (not a pending gap)."""
    omitted = batch.get('omittedBehavior') or []
    return batch.get('scope') == PORTS_FLOW and bool(omitted) and all(i.get('accepted') is True for i in omitted)


def adapter_kinds(batch):
    ports = {p['id']: p['kind'] for p in batch.get('ports', ())}
    return sorted({ports[a['port']] for a in batch.get('adapters', ())})


def uses_parse_json(batch):
    """PSH-D-015: some flow step reads an embedded JSON document (generates util/JsonEmbebido)."""
    def scan(steps):
        return any(s.get('kind') == PARSE_JSON or scan(s.get('steps') or []) or scan(s.get('then') or []) or scan(s.get('else') or [])
                   for s in steps or [])
    return scan((batch or {}).get('flow'))


def uses_lock(batch):
    """Run-scoped transaction (PSH-D-011): some db method declares a row lock."""
    ports = {p['id']: p['kind'] for p in (batch or {}).get('ports', ())}
    return any(m.get('lock') for a in (batch or {}).get('adapters', ()) if ports.get(a['port']) == 'db' for m in a['methods'])


def adapter_properties(batch, profile=None):
    """Operator-provided keys derived from the adapter kinds; never carry values.

    The payment profile shares the template REST timeout keys (rest.connect.timeout.ms / rest.read.timeout.ms), so only the
    per-port base URL is added there.
    """
    out = []
    ports = {p['id']: p['kind'] for p in batch.get('ports', ())}
    kinds = adapter_kinds(batch)
    if 'db' in kinds:
        out += [('bd.url', 'bdUrl', False), ('bd.user', 'bdUser', False), ('bd.password', 'bdPassword', True)]
    if any('userKey' in h for a in batch.get('adapters', ()) for m in a['methods'] for h in m.get('headers', ())):
        out.append(('rest.user.key', 'restUserKey', True))
    if 'rest' in kinds:
        for adapter in batch['adapters']:
            if ports[adapter['port']] == 'rest':
                pid = adapter['port']
                out.append((f'rest.{pid.lower()}.url', f'rest{pid}Url', False))
                if profile != PAYMENT_PROFILE:
                    out.append((f'rest.{pid.lower()}.timeout.ms', f'rest{pid}TimeoutMs', False))
    if 'mail' in kinds:
        out += [('mail.smtp.host', 'mailSmtpHost', False), ('mail.smtp.port', 'mailSmtpPort', False),
                ('mail.smtp.user', 'mailSmtpUser', False), ('mail.smtp.password', 'mailSmtpPassword', True),
                ('mail.from', 'mailFrom', False)]
    return [{'key': k, 'field': f, 'secret': s} for k, f, s in out]


def maven_additions(batch, profile=None):
    """Justified service-specific dependencies. The payment POM already declares jackson/httpclient (REST client module) and
    plain JDBC needs only the operator's external driver (never invented), so there only the mail library is added."""
    kinds = adapter_kinds(batch)
    out = []
    if 'rest' in kinds and profile != PAYMENT_PROFILE:
        out += [{'groupId': 'com.fasterxml.jackson.core', 'artifactId': 'jackson-databind', 'version': '2.9.10.8',
                 'justification': 'JSON body/response handling of the REST adapters', 'requiredBy': 'util/RestClienteHttp'},
                {'groupId': 'org.apache.httpcomponents', 'artifactId': 'httpclient', 'version': '4.5.13',
                 'justification': 'HTTP client with PATCH support for the REST adapters', 'requiredBy': 'util/RestClienteHttp'}]
    if 'mail' in kinds:
        out.append({'groupId': 'com.sun.mail', 'artifactId': 'javax.mail', 'version': '1.6.2',
                    'justification': 'SMTP notification adapter', 'requiredBy': 'port mail adapter'})
    return out


REQUIRED_PLACEHOLDER = re.compile(r'<<\s*REQUIRED\b', re.I)


def placeholders(node, path='batch'):
    """A `<<REQUIRED:...>>` value in the IR means a spec-owned input is still missing: planning stops, it is never invented."""
    if isinstance(node, dict):
        for key, value in node.items():
            placeholders(value, f'{path}.{key}')
    elif isinstance(node, list):
        for index, value in enumerate(node):
            placeholders(value, f'{path}[{index}]')
    elif isinstance(node, str):
        require(not REQUIRED_PLACEHOLDER.search(node), f'unresolved <<REQUIRED:...>> placeholder at {path}: the spec-owned value is missing')


def validate(batch, features=frozenset(), profile=PROFILE):
    """Validate normalized functional spec; evidence uses source binding ids, e.g. ea#node.

    profile selects the closed IR dialect: the default keeps the original profile unchanged;
    PAYMENT_PROFILE accepts structure-only or the bounded SFTP flow and rejects every other scope/variant.
    """
    require(profile in PROFILES, f'unsupported batch profile {profile!r}')
    payment = profile == PAYMENT_PROFILE
    if payment:
        require(isinstance(batch, dict) and 'variant' not in batch and batch.get('scope') in (None, STRUCTURE_ONLY, PORTS_FLOW),
                'unsupported batch IR for this profile: only structure-only, the bounded SFTP/REST/file flow or ports-flow '
                '(no variant)')
        require(batch.get('scope') != PORTS_FLOW or 'adapters' in batch,
                'unsupported batch IR for this profile: ports-flow needs explicit adapters (this archetype never ships '
                'adapters that only raise OperacionNoImplementadaException)')
        placeholders(batch)
        require(features == PAYMENT_FEATURES, 'the payment profile needs its archetype feature modules '
                '(rest-json-client, credential-decrypt-soap, sftp-transfer)')
    if isinstance(batch, dict) and batch.get('variant') == 'payment-sync-v1':
        import batch_payment_sync_model
        return batch_payment_sync_model.validate(batch)
    decrypt = DECRYPT_FEATURE in features
    base = ('version', 'properties', 'connections', 'steps', 'outcomes', 'sourceBindings')
    structure = isinstance(batch, dict) and batch.get('scope') == STRUCTURE_ONLY
    ports_flow = isinstance(batch, dict) and batch.get('scope') == PORTS_FLOW
    extra_keys = ('scope', 'omittedBehavior') if structure else (
        ('scope', 'omittedBehavior', 'dtos', 'ports', 'flow') if ports_flow else ())
    extended = False
    if payment and not structure and not ports_flow:
        import batch_shell_flow
        extended = batch_shell_flow.is_extended(batch)
    optional = ('adapters',) if ports_flow else (batch_shell_flow.TOP_KEYS if extended else ())
    keys(batch, base + extra_keys + optional, base + extra_keys)
    require(batch['version'] == 1, 'unsupported IR version')
    require(isinstance(batch['sourceBindings'], list) and batch['sourceBindings'], 'source bindings required')
    bindings = set()
    for binding in batch['sourceBindings']:
        keys(binding, ('id', 'path', 'sha256'), ('id', 'path', 'sha256'))
        name = identifier(binding['id'])
        require(name not in bindings, 'duplicate source binding')
        bindings.add(name)
        path = binding['path']
        require(isinstance(path, str) and path.startswith('input/sparx/') and '\\' not in path
                and not set(path.split('/')) & {'', '.', '..'} and ':' not in path, 'unsafe Sparx source path')
        require(re.fullmatch('[a-f0-9]{64}', str(binding['sha256'])), 'source SHA-256 required')

    def evidence(obj):
        refs = obj.get('evidence')
        require(isinstance(refs, list) and refs and all(isinstance(r, str) and '#' in r
                and r.split('#', 1)[0] in bindings and r.split('#', 1)[1].strip() for r in refs), 'bound evidence required')

    require(isinstance(batch['properties'], list), 'properties must be a list')
    props, fields = {}, set(GENERIC_FIELDS) | (DECRYPT_FIELDS if decrypt and not payment else set()) | (PAYMENT_FIELDS if payment else set())
    for prop in batch['properties']:
        keys(prop, ('key', 'field', 'secret', 'evidence'), ('key', 'field', 'secret', 'evidence'))
        key, field = prop['key'], identifier(prop['field'])
        require(PROPERTY.fullmatch(str(key)) and key not in GENERIC_KEYS and key not in props
                and not (payment and key in PAYMENT_KEYS), 'duplicate/invalid property key')
        require(field not in fields and isinstance(prop['secret'], bool), 'duplicate field or missing secret classification')
        evidence(prop)
        props[key] = prop
        fields.add(field)

    def prop(key, secret=False):
        require(isinstance(key, str) and key in props, f'unknown property {key!r}')
        require(props[key]['secret'] is secret, f'property {key!r} has wrong secret classification')

    if ports_flow:
        _validate_ports_flow(batch, evidence, payment)
        return batch
    if structure:
        omitted = batch['omittedBehavior']
        require(isinstance(omitted, list) and omitted, 'structure-only scope requires explicit omittedBehavior')
        ids = set()
        for item in omitted:
            keys(item, ('id', 'description', 'evidence'), ('id', 'description', 'evidence'))
            require(identifier(item['id']) not in ids and isinstance(item['description'], str) and item['description'].strip(),
                    'omitted behavior needs a unique id and description')
            ids.add(item['id'])
            evidence(item)
        require(batch['connections'] == [] and batch['steps'] == [] and batch['properties'] == [],
                'structure-only scope declares no properties, connections or steps')
        outcomes = batch['outcomes']
        keys(outcomes, ('generalFailure', 'evidence'), ('generalFailure', 'evidence'))
        evidence(outcomes)
        require(outcomes['generalFailure'] in ('idt1', 'idt2', 'idt3'), 'unsupported outcome property group')
        return batch

    require(isinstance(batch['connections'], list) and (batch['connections'] or extended), 'SFTP connections required')
    connections = set()
    for conn in batch['connections']:
        keys(conn, ('id', 'username', 'host', 'port', 'password', 'credentialMode', 'evidence') + (('idTransaccion',) if extended else ()),
             ('id', 'username', 'host', 'port', 'password', 'credentialMode', 'evidence'))
        require('idTransaccion' not in conn or conn['credentialMode'] == 'decrypted-soap',
                'connection idTransaccion only applies to decrypted-soap connections')
        name = identifier(conn['id'])
        require(name not in connections, 'duplicate connection')
        connections.add(name)
        evidence(conn)
        mode = conn['credentialMode']
        require(mode == 'resolved-external' or (mode == 'decrypted-soap' and decrypt),
                'unsupported credential mode: resolved-external, or decrypted-soap only when the selected archetype '
                'implements the credential-decrypt-soap feature')
        for key in ('username', 'host', 'port', 'password'):
            prop(conn[key], secret=(key == 'password' or (mode == 'decrypted-soap' and key == 'username')))

    outcomes = batch['outcomes']
    keys(outcomes, ('success', 'sftpFailure', 'generalFailure', 'evidence'), ('success', 'sftpFailure', 'generalFailure', 'evidence'))
    evidence(outcomes)
    for key in ('success', 'sftpFailure', 'generalFailure'):
        require(outcomes[key] in ('idf0', 'idf1', 'idt1', 'idt2', 'idt3'), 'unsupported outcome property group')

    if extended:
        return batch_shell_flow.validate(batch, {'evidence': evidence, 'props': props, 'connections': connections, 'features': features})

    seen, connected, used = set(), set(), set()
    def walk(steps, lists, in_loop=False):
        require(isinstance(steps, list) and steps, 'nonempty explicit steps required')
        for step in steps:
            kind = step.get('kind') if isinstance(step, dict) else None
            common = {'id', 'kind', 'evidence'}
            extra = {'connect': {'connection'}, 'disconnect': {'connection'},
                     'list-mtime': {'connection', 'remoteDirectory', 'date', 'dateFormat', 'onFailure', 'emptyPolicy'},
                     'list-name': {'connection', 'remoteDirectory', 'date', 'dateFormat', 'onFailure', 'emptyPolicy'},
                     'for-each': {'list', 'steps'},
                     'download': {'connection', 'remoteDirectory', 'filename', 'localDirectory', 'onFailure'},
                     'upload': {'connection', 'localDirectory', 'remoteDirectory', 'filename', 'onFailure'}}
            require(kind in extra, f'unsupported step kind {kind!r}' + (
                ' for this profile: REST/other flow steps are outside the bounded IR (stop; never invented)' if payment else ''))
            keys(step, common | extra[kind], common | extra[kind])
            name = identifier(step['id'])
            require(name not in seen, 'duplicate step id')
            seen.add(name)
            evidence(step)
            if 'onFailure' in step:
                require(step['onFailure'] == 'abort', 'only explicitly specified abort-on-failure is supported')
            if 'connection' in step:
                conn = step['connection']
                require(conn in connections, 'unknown connection')
                if kind == 'connect':
                    require(not in_loop and conn not in connected, 'connect must occur once outside loops')
                    connected.add(conn)
                    used.add(conn)
                elif kind == 'disconnect':
                    require(not in_loop and conn in connected, 'disconnect requires an open connection outside loops')
                    connected.remove(conn)
                else:
                    require(conn in connected, 'SFTP operation before connect or after disconnect')
            if kind.startswith('list-'):
                require(not in_loop, 'nested listing unsupported')
                require(step['emptyPolicy'] in ('success', 'abort'), 'explicit empty-list policy required')
                for key in ('remoteDirectory', 'date', 'dateFormat'):
                    prop(step[key])
                lists.add(name)
            elif kind == 'for-each':
                require(not in_loop and step['list'] in lists, 'loop needs a preceding list; nested loops unsupported')
                walk(step['steps'], set(lists), True)
            elif kind in ('download', 'upload'):
                for key in ('remoteDirectory', 'localDirectory'):
                    prop(step[key])
                filename = step['filename']
                if filename == '$item':
                    require(in_loop, '$item outside loop')
                else:
                    prop(filename)
    walk(batch['steps'], set())
    require(used == connections, 'unused connection declarations are not an implemented integration')
    return batch
