"""Closed REST / SOAP-decrypt / SFTP / text-file flow dialect of the payment batch profile (batch.version 1, no scope).

Only declared, evidence-bound constructs exist. There are no Java snippets, free expressions or implicit business
defaults: every value is one of the closed value forms below and every step lists its Sparx evidence.
"""
import re

import batch_shell_contract as c

OLD_KINDS = ('connect', 'disconnect', 'list-mtime', 'list-name', 'for-each', 'download', 'upload')
NEW_KINDS = ('rest-call', 'read-value-file', 'compute-date', 'assign', 'soap-decrypt', 'open-file', 'write-record',
             'close-file', 'result-file', 'put-file', 'if')
TOP_KEYS = ('variables', 'finalSteps', 'failureAssignments')
TYPES = ('string', 'integer', 'decimal', 'boolean', 'json', 'list')
SCALARS = ('string', 'integer', 'decimal', 'boolean')
NOW_FORMATS = ('yyyyMMdd', 'yyyy-MM-dd', 'yyyyMM', 'yyyyMMddHHmmssss')
CUTOFF_FORMATS = ('yyyy-MM-dd', 'yyyyMMdd')
REFORMAT_FORMATS = ('yyyyMMdd', 'yyyyMM')
FAILURE = ('fail-outcome', 'continue', 'next-item')
PATH = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*|\[\d{1,3}\])*$')
FIELD_PATH = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*$')
HEADER = re.compile(r'^[A-Za-z][A-Za-z0-9_-]*$')
JSON_NAME = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')
JAVA_TYPE = {'string': 'String', 'integer': 'Integer', 'decimal': 'java.math.BigDecimal', 'boolean': 'Boolean',
             'json': 'JsonNode', 'list': 'JsonNode'}


def is_extended(batch):
    """True when the IR uses any construct of this dialect (otherwise the original SFTP walker applies)."""
    if not isinstance(batch, dict):
        return False
    if set(batch) & set(TOP_KEYS):
        return True

    def scan(steps):
        for step in steps if isinstance(steps, list) else ():
            if not isinstance(step, dict):
                continue
            if step.get('kind') in NEW_KINDS or 'item' in step:
                return True
            if any(scan(step.get(k)) for k in ('steps', 'then', 'else')):
                return True
        return False
    return scan(batch.get('steps'))


def validate(batch, ctx):
    """ctx: evidence(obj), props (key -> declared property), connections (ids). Returns the batch."""
    return _Validator(batch, ctx).run()


class _Validator:
    def __init__(self, batch, ctx):
        self.batch, self.ctx = batch, ctx
        self.vars, self.assigned, self.items = {}, set(), {}
        self.ids, self.files, self.lists = set(), {}, set()
        self.connected, self.used = set(), set()
        self.final, self.loop, self.item_scope = False, False, []

    # ---- shared helpers -------------------------------------------------------------------------
    def require(self, ok, message):
        c.require(ok, message)

    def prop(self, key, secret=False):
        self.require(isinstance(key, str) and key in self.ctx['props'], f'unknown property {key!r}')
        self.require(self.ctx['props'][key]['secret'] is secret, f'property {key!r} has wrong secret classification')
        return key

    def var(self, name, expected=None, assigned=True):
        self.require(isinstance(name, str) and name in self.vars, f'unknown variable {name!r}')
        if assigned:
            self.require(name in self.assigned or 'initial' in self.vars[name], f'variable {name!r} is used before any assignment')
        if expected:
            self.require(self.vars[name]['type'] == expected, f'variable {name!r} must be of type {expected}')
        return self.vars[name]

    # ---- value expressions ----------------------------------------------------------------------
    def value(self, v, secret_ok=False, allowed=SCALARS):
        """Closed value forms; returns the static type."""
        self.require(isinstance(v, dict) and len(v) == 1, 'a value is a mapping with exactly one form key')
        form, arg = next(iter(v.items()))
        if form == 'literal':
            self.require(isinstance(arg, (str, int, bool)), 'literal must be text, integer or boolean')
            kind = 'boolean' if isinstance(arg, bool) else 'integer' if isinstance(arg, int) else 'string'
        elif form == 'property':
            self.prop(arg)
            kind = 'string'
        elif form == 'variable':
            info = self.var(arg)
            self.require(secret_ok or not info.get('secret'), f'secret variable {arg!r} may only be used as a header value')
            kind = info['type']
        elif form == 'field':
            c.keys(arg, ('of', 'path', 'as'), ('of', 'path', 'as'))
            self.require(arg['of'] in self.items or (arg['of'] in self.vars and self.vars[arg['of']]['type'] == 'json'),
                         'field needs a loop item or a json variable')
            if arg['of'] in self.vars:
                self.var(arg['of'])
            self.require(isinstance(arg['path'], str) and FIELD_PATH.fullmatch(arg['path']), 'invalid field path')
            self.require(arg['as'] in SCALARS, 'field type must be string, integer, decimal or boolean')
            kind = arg['as']
        elif form == 'concat':
            self.require(isinstance(arg, list) and len(arg) >= 2, 'concat needs at least two values')
            for part in arg:
                self.value(part, secret_ok)
            kind = 'string'
        elif form == 'leftpad':
            c.keys(arg, ('value', 'width', 'pad'), ('value', 'width', 'pad'))
            self.value(arg['value'], secret_ok)
            self.require(isinstance(arg['width'], int) and not isinstance(arg['width'], bool) and 1 <= arg['width'] <= 64
                         and isinstance(arg['pad'], str) and len(arg['pad']) == 1, 'leftpad needs width 1..64 and a one-character pad')
            kind = 'string'
        elif form == 'now':
            self.require(arg in NOW_FORMATS, f'now format must be one of {NOW_FORMATS}')
            kind = 'string'
        else:
            raise ValueError(f'batch: unsupported value form {form!r}')
        self.require(kind in allowed, f'value of type {kind} is not allowed here')
        return kind

    def prop_or_text(self, v):
        if isinstance(v, dict):
            self.value(v, allowed=('string',))
        else:
            self.prop(v)

    def text(self, v, secret_ok=False):
        return self.value(v, secret_ok, SCALARS)

    # ---- body nodes -----------------------------------------------------------------------------
    def node(self, n, depth=0):
        self.require(depth <= 6 and isinstance(n, dict) and len(n) == 1, 'invalid JSON body node')
        form, arg = next(iter(n.items()))
        if form == 'object':
            self.require(isinstance(arg, list) and arg, 'object needs a nonempty list of fields')
            seen = set()
            for entry in arg:
                c.keys(entry, ('name', 'value'), ('name', 'value'))
                self.require(isinstance(entry['name'], str) and JSON_NAME.fullmatch(entry['name']) and entry['name'] not in seen,
                             'invalid or duplicate JSON field name')
                seen.add(entry['name'])
                self.node(entry['value'], depth + 1)
        elif form == 'array':
            self.require(isinstance(arg, list) and arg, 'array needs nodes')
            for item in arg:
                self.node(item, depth + 1)
        elif form == 'attachments':
            c.keys(arg, ('files', 'wrapper', 'nameField', 'contentField'), ('files', 'nameField', 'contentField'))
            self.require(isinstance(arg['files'], list) and arg['files'] and len(set(arg['files'])) == len(arg['files'])
                         and all(f in self.files for f in arg['files']), 'attachments reference previously declared file handles')
            for key in ('nameField', 'contentField', 'wrapper'):
                if key in arg:
                    self.require(isinstance(arg[key], str) and JSON_NAME.fullmatch(arg[key]), 'invalid attachment field name')
        else:
            self.value(n)

    # ---- conditions -----------------------------------------------------------------------------
    def condition(self, cond):
        c.keys(cond, ('left', 'op', 'right'), ('left', 'op'))
        self.require(cond['op'] in ('equals', 'not-equals', 'present'), 'unsupported condition operator')
        kind = self.value(cond['left'])
        if cond['op'] == 'present':
            self.require('right' not in cond, 'present takes no right operand')
        else:
            self.require('right' in cond and kind in ('string', 'integer', 'boolean'), 'equals needs a right literal')
            right = cond['right']
            self.require({'string': isinstance(right, str), 'integer': isinstance(right, int) and not isinstance(right, bool),
                          'boolean': isinstance(right, bool)}[kind], 'right literal type must match the left operand')

    # ---- steps ----------------------------------------------------------------------------------
    def failure(self, step, allowed=FAILURE, default=None):
        policy = step.get('onFailure', default)
        self.require(policy in allowed, f'onFailure must be one of {list(allowed)}')
        if self.final:
            self.require(policy == 'continue', 'final steps must declare onFailure: continue (they run on every exit)')
        self.require(policy != 'next-item' or self.loop, 'next-item is only valid inside for-each')
        return policy

    def target(self, name, expected):
        info = self.var(name, expected, assigned=False)
        self.assigned.add(name)
        return info

    def conn(self, step, opened=True):
        name = step.get('connection')
        self.require(name in self.ctx['connections'], 'unknown connection')
        if opened:
            self.require(name in self.connected, 'SFTP operation before connect or after disconnect')
        return name

    def steps(self, steps, top=True):
        self.require(isinstance(steps, list) and steps, 'nonempty explicit steps required')
        for step in steps:
            self.step(step, top)

    def step(self, step, top):
        kind = step.get('kind') if isinstance(step, dict) else None
        common = ('id', 'kind', 'evidence')
        spec = {
            'connect': (('connection',), ('onFailure',)),
            'disconnect': (('connection',), ()),
            'list-mtime': (('connection', 'remoteDirectory', 'date', 'dateFormat', 'onFailure', 'emptyPolicy'), ()),
            'list-name': (('connection', 'remoteDirectory', 'date', 'dateFormat', 'onFailure', 'emptyPolicy'), ()),
            'for-each': (('list', 'steps'), ('item',)),
            'download': (('connection', 'remoteDirectory', 'filename', 'localDirectory', 'onFailure'), ()),
            'upload': (('connection', 'localDirectory', 'remoteDirectory', 'filename', 'onFailure'), ()),
            'rest-call': (('method', 'url', 'success', 'onFailure'), ('headers', 'query', 'body', 'extract')),
            'read-value-file': (('connection', 'remoteDirectory', 'filename', 'localDirectory', 'target', 'fallback'), ()),
            'compute-date': (('op', 'target'), ('format', 'dayVariable', 'whenDayMissing', 'source', 'previousMonthDays', 'dayTarget')),
            'assign': (('target', 'value'), ()),
            'soap-decrypt': (('encryptedUser', 'encryptedPassword', 'idTransaccion', 'outputs', 'onFailure'), ()),
            'open-file': (('directory', 'filename', 'separator', 'onFailure'), ()),
            'write-record': (('file', 'fields', 'onFailure'), ('after',)),
            'close-file': (('file',), ('onFailure',)),
            'result-file': (('directory', 'filename', 'separator', 'fields', 'onFailure'), ()),
            'put-file': (('connection', 'localDirectory', 'remoteDirectory', 'filename', 'onFailure'), ()),
            'if': (('condition', 'then'), ('else',)),
        }
        self.require(kind in spec, f'unsupported step kind {kind!r}')
        required, optional = spec[kind]
        c.keys(step, common + tuple(required) + tuple(optional), common + tuple(required))
        sid = c.identifier(step['id'])
        self.require(sid not in self.ids, 'duplicate step id')
        self.ids.add(sid)
        self.ctx['evidence'](step)
        if self.final:
            self.require(kind not in ('list-mtime', 'list-name', 'download', 'upload'),
                         'final steps do not support abort-style SFTP steps; use put-file/read-value-file with onFailure: continue')
        getattr(self, 'k_' + kind.replace('-', '_'))(step, top)

    def k_connect(self, step, top):
        name = self.conn(step, opened=False)
        self.require(top and name not in self.connected, 'connect must occur once at section level (not inside loops or conditions)')
        self.require('onFailure' in step or not self.final, 'final steps must declare onFailure: continue')
        if 'onFailure' in step:
            self.failure(step, ('fail-outcome', 'continue'))
        self.connected.add(name)
        self.used.add(name)

    def k_disconnect(self, step, top):
        name = self.conn(step)
        self.require(top, 'disconnect must occur at section level')
        self.connected.remove(name)

    def k_list_mtime(self, step, top):
        self.require(step['onFailure'] == 'abort', 'only explicitly specified abort-on-failure is supported')
        self.conn(step)
        self.require(not self.loop and top, 'listing only at section level')
        self.require(step['emptyPolicy'] in ('success', 'abort'), 'explicit empty-list policy required')
        for key in ('remoteDirectory', 'date', 'dateFormat'):
            self.prop(step[key])
        self.lists.add(step['id'])

    k_list_name = k_list_mtime

    def k_for_each(self, step, top):
        self.require(not self.loop, 'nested loops are unsupported')
        source = step['list']
        if 'item' in step:
            info = self.var(source)
            self.require(info['type'] == 'list', 'for-each over a variable needs a list variable')
            item = c.identifier(step['item'])
            self.require(item not in self.vars and item not in self.items, 'loop item collides with a variable')
            self.items[item] = 'json'
        else:
            self.require(source in self.lists, 'loop needs a preceding list step or a list variable with an item name')
            self.require(not self.final, 'final steps loop only over list variables')
            item = None
        self.loop = True
        self.item_scope.append(step.get('item'))
        self.steps(step['steps'], top=False)
        self.loop = False
        self.item_scope.pop()
        if item:
            del self.items[item]

    def k_download(self, step, top):
        self.require(step['onFailure'] == 'abort', 'only explicitly specified abort-on-failure is supported')
        self.conn(step)
        for key in ('remoteDirectory', 'localDirectory'):
            self.prop(step[key])
        if step['filename'] == '$item':
            self.require(self.loop and not step_item_is_json(self), '$item outside an SFTP-list loop')
        else:
            self.prop(step['filename'])

    k_upload = k_download

    def k_rest_call(self, step, top):
        self.require(step['method'] in ('GET', 'POST'), 'REST method must be GET or POST')
        self.prop_or_text(step['url'])
        self.failure(step)
        seen = set()
        for kind in ('headers', 'query'):
            seen = set()
            for entry in step.get(kind, ()):
                c.keys(entry, ('name', 'value'), ('name', 'value'))
                self.require(isinstance(entry['name'], str) and HEADER.fullmatch(entry['name'])
                             and entry['name'].lower() not in seen, f'invalid or duplicate {kind} name')
                seen.add(entry['name'].lower())
                self.text(entry['value'], secret_ok=(kind == 'headers'))
            self.require(isinstance(step.get(kind, []), list), f'{kind} must be a list')
        if step['method'] == 'GET':
            self.require('body' not in step, 'GET does not carry a body')
        else:
            self.require('body' in step, 'POST requires a body')
            self.node(step['body'])
        success = step['success']
        c.keys(success, ('status', 'arraySizeGreaterThan'), ('status',))
        statuses = success['status']
        self.require(isinstance(statuses, list) and statuses and all(isinstance(s, int) and not isinstance(s, bool) and 200 <= s <= 299
                                                                     for s in statuses) and len(set(statuses)) == len(statuses),
                     'success.status must list 2xx HTTP statuses')
        body_available = statuses == [200]
        if 'arraySizeGreaterThan' in success:
            c.keys(success['arraySizeGreaterThan'], ('path', 'value'), ('path', 'value'))
            cond = success['arraySizeGreaterThan']
            self.require(body_available and isinstance(cond['path'], str) and PATH.fullmatch(cond['path'])
                         and isinstance(cond['value'], int) and not isinstance(cond['value'], bool) and cond['value'] >= 0,
                         'arraySizeGreaterThan needs success.status [200] (the template client exposes the body only for HTTP 200)')
        extract = step.get('extract', [])
        self.require(isinstance(extract, list) and (body_available or not extract),
                     'extract needs success.status [200] (the template client exposes the body only for HTTP 200)')
        for entry in extract:
            c.keys(entry, ('path', 'as', 'target'), ('path', 'as', 'target'))
            self.require(isinstance(entry['path'], str) and PATH.fullmatch(entry['path']) and entry['as'] in TYPES,
                         'invalid extract path or type')
            self.target(entry['target'], entry['as'])
            self.require(not self.vars[entry['target']].get('secret'), 'extract cannot fill a secret variable')

    def k_read_value_file(self, step, top):
        self.conn(step)
        self.prop_or_text(step['remoteDirectory'])
        self.prop(step['localDirectory'])
        self.prop(step['filename'])
        fb = step['fallback']
        self.require(isinstance(fb, dict) and len(fb) == 1 and next(iter(fb)) in ('literal', 'property', 'none'), 'fallback must be literal, property or none')
        if 'literal' in fb:
            self.require(isinstance(fb['literal'], str), 'fallback literal must be text')
        elif 'property' in fb:
            self.prop(fb['property'])
        else:
            self.require(fb['none'] is True, 'fallback none must be true')
        self.target(step['target'], 'string')

    def k_compute_date(self, step, top):
        op = step['op']
        allowed = {'now': {'format'}, 'cutoff': {'format', 'dayVariable', 'whenDayMissing'},
                   'reformat': {'format', 'source'}, 'period': {'source', 'previousMonthDays', 'dayTarget'}}
        self.require(op in allowed, 'compute-date op must be now, cutoff, reformat or period')
        extras = set(step) - {'id', 'kind', 'evidence', 'op', 'target'}
        self.require(extras == allowed[op] - ({'dayTarget'} if 'dayTarget' not in step else set()),
                     f'compute-date {op} takes exactly {sorted(allowed[op])}')
        if op == 'now':
            self.require(step['format'] in NOW_FORMATS, 'unsupported date format')
        elif op == 'cutoff':
            self.require(step['format'] in CUTOFF_FORMATS and step['whenDayMissing'] == 'today', 'cutoff needs format and whenDayMissing: today')
            self.var(step['dayVariable'], 'string', assigned=False)
        elif op == 'reformat':
            self.require(step['format'] in REFORMAT_FORMATS, 'unsupported date format')
            self.var(step['source'], 'string')
        else:
            self.var(step['source'], 'string')
            days = step['previousMonthDays']
            self.require(isinstance(days, list) and days and all(isinstance(d, int) and not isinstance(d, bool) and 1 <= d <= 31 for d in days)
                         and len(set(days)) == len(days), 'previousMonthDays lists days of month')
            if 'dayTarget' in step:
                self.target(step['dayTarget'], 'string')
        self.target(step['target'], 'string')

    def k_assign(self, step, top):
        kind = self.value(step['value'])
        info = self.var(step['target'], assigned=False)
        self.require(info['type'] == kind and not info.get('secret'), 'assignment type mismatch')
        self.assigned.add(step['target'])

    def k_soap_decrypt(self, step, top):
        self.require(c.DECRYPT_FEATURE in self.ctx['features'], 'soap-decrypt needs the credential-decrypt-soap feature')
        self.prop(step['encryptedUser'], secret=True)
        self.prop(step['encryptedPassword'], secret=True)
        self.require(self.value(step['idTransaccion']) == 'string', 'idTransaccion must be text')
        out = step['outputs']
        c.keys(out, ('userApp', 'userKey'), ())
        self.require(out, 'soap-decrypt needs at least one output')
        for key, name in out.items():
            self.target(name, 'string')
            self.require(self.vars[name].get('secret') is True, 'decrypted credential variables must be declared secret: true')
        self.failure(step, ('fail-outcome', 'continue'))

    def file_args(self, step):
        if isinstance(step['directory'], dict):
            self.value(step['directory'], allowed=('string',))
        else:
            self.prop(step['directory'])
        self.value(step['filename'], allowed=('string',))
        self.prop_or_text(step['separator'])

    def k_open_file(self, step, top):
        self.file_args(step)
        self.failure(step, ('fail-outcome', 'continue'))
        self.files[step['id']] = step['separator']

    def fields(self, step):
        self.require(isinstance(step['fields'], list) and step['fields'], 'record fields required')
        for f in step['fields']:
            self.text(f)

    def k_write_record(self, step, top):
        self.require(step['file'] in self.files, 'write-record needs a previously opened file')
        self.fields(step)
        self.failure(step)
        for action in step.get('after', ()):
            self.require(isinstance(action, dict) and len(action) == 1, 'after actions are increment or add')
            form, arg = next(iter(action.items()))
            if form == 'increment':
                self.var(arg, 'integer')
            elif form == 'add':
                c.keys(arg, ('variable', 'value'), ('variable', 'value'))
                info = self.var(arg['variable'])
                self.require(info['type'] in ('integer', 'decimal') and self.value(arg['value']) == info['type'],
                             'add needs a numeric variable and a value of the same type')
            else:
                raise ValueError('batch: unsupported after action ' + str(form))

    def k_close_file(self, step, top):
        self.require(step['file'] in self.files, 'close-file needs a previously opened file')
        if 'onFailure' in step:
            self.failure(step, ('fail-outcome', 'continue'))

    def k_result_file(self, step, top):
        self.file_args(step)
        self.fields(step)
        self.failure(step, ('fail-outcome', 'continue'))
        self.files[step['id']] = step['separator']

    def k_put_file(self, step, top):
        self.conn(step)
        for key in ('localDirectory', 'remoteDirectory', 'filename'):
            self.value(step[key], allowed=('string',))
        self.failure(step, ('fail-outcome', 'continue', 'next-item'))

    def k_if(self, step, top):
        self.condition(step['condition'])
        self.steps(step['then'], top=False)
        if 'else' in step:
            self.steps(step['else'], top=False)

    # ---- whole IR ---------------------------------------------------------------------------------
    def run(self):
        batch = self.batch
        self.require(isinstance(batch.get('variables', []), list), 'variables must be a list')
        for item in batch.get('variables', []):
            c.keys(item, ('name', 'type', 'initial', 'secret', 'evidence'), ('name', 'type', 'evidence'))
            name = c.identifier(item['name'])
            self.require(name not in self.vars and item['type'] in TYPES, 'duplicate variable or unsupported type')
            self.ctx['evidence'](item)
            initial = item.get('initial')
            if item['type'] in ('integer', 'decimal'):
                self.require('initial' in item, 'numeric variables declare an explicit initial value')
            if 'initial' in item:
                ok = {'string': isinstance(initial, str), 'boolean': isinstance(initial, bool),
                      'integer': isinstance(initial, int) and not isinstance(initial, bool),
                      'decimal': isinstance(initial, (int, str)) and not isinstance(initial, bool)
                      and re.fullmatch(r'-?\d+(\.\d+)?', str(initial)) is not None}.get(item['type'], False)
                self.require(ok, 'initial value does not match the variable type')
            if 'secret' in item:
                self.require(isinstance(item['secret'], bool) and item['type'] == 'string', 'secret applies to string variables')
            self.vars[name] = dict(item)
        # A variable filled by failureAssignments may legitimately stay empty on the success path (optional attribute).
        self.assigned |= {i['target'] for i in batch.get('failureAssignments', []) if isinstance(i, dict) and i.get('target') in self.vars}
        for conn in batch['connections']:
            if 'idTransaccion' in conn:
                self.var(conn['idTransaccion'], 'string', assigned=False)
        self.steps(batch['steps'])
        main_connected = set(self.connected)
        self.connected = set()
        if 'finalSteps' in batch:
            self.final = True
            self.steps(batch['finalSteps'])
            self.final = False
        self.connected |= main_connected
        failure_vars = batch.get('failureAssignments', [])
        self.require(isinstance(failure_vars, list), 'failureAssignments must be a list')
        for item in failure_vars:
            c.keys(item, ('target', 'value', 'evidence'), ('target', 'value', 'evidence'))
            self.ctx['evidence'](item)
            info = self.var(item['target'], assigned=False)
            value = item['value']
            if value == {'failureDetail': True}:
                self.require(info['type'] == 'string' and not info.get('secret'), 'failureDetail fills a string variable')
            else:
                self.require(self.value(value) == info['type'] and not info.get('secret'), 'failure assignment type mismatch')
        self.require(self.used == set(self.ctx['connections']), 'unused connection declarations are not an implemented integration')
        return batch


def step_item_is_json(validator):
    """`$item` names an SFTP-list file; it is invalid inside a loop over a json list."""
    return bool(validator.item_scope) and validator.item_scope[-1] is not None


def walk(steps):
    """Depth-first iteration over every step of a section."""
    for step in steps:
        yield step
        for key in ('steps', 'then', 'else'):
            yield from walk(step.get(key, []) or [])


def all_steps(batch):
    yield from walk(batch['steps'])
    yield from walk(batch.get('finalSteps', []))
