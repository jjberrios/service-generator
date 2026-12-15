"""Deterministic flow scenarios of the generic REST-orchestration backend, derived ONLY from the validated IR.

A Python model of the generated Java runtime (JsonPaths, Values, Checks, Steps, TemplateValidator, RemoteExecutor, flow dispatch) executes an
operation on synthetic inputs: a request, operation parameters, the declared headers ("v"), the external properties of the generated tests
("value<i>") and one answer per reached dependency call. Inputs are built by a repair loop that only satisfies the IR's own checks (required
fields, declared literals, mapped values, lookups keyed by the value the flow will use, decision literals). The expected end of every scenario
(declared response status and text fields, or catalogued error code) is what the model of the IR semantics computes; nothing is assumed.

A scenario that would need anything else (an unexpected runtime fault, an uncontrollable value) is dropped, and steps that no kept scenario
reaches are reported as uncovered with a reason. No business value is invented: synthetic texts are placeholders ("v", "k", "{}").
"""
import copy
import json
import re
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

MISSING = type('Missing', (), {'__repr__': lambda self: 'MISSING'})()
CANDIDATE_STATUSES = (200, 201, 204, 202, 404, 409, 422, 400, 410, 412, 403, 401)
MAX_REPAIRS = 120
NOW = datetime(2026, 1, 1, 0, 0, 0)          # the fixed clock of the generated flow tests (2026-01-01T00:00:00Z, UTC)
TECHNICAL_STATUS = 503                        # answer used by the technical-continuation scenarios (IR 1.2 failureStore)
COMPARISONS = ('less-than', 'less-or-equal', 'greater-than', 'greater-or-equal')


class Gap(Exception):
    """The Java runtime would leave the declared behavior (configuration fault or unexpected exception): no scenario is emitted."""


class Failure(Exception):
    def __init__(self, code, step, cause=None):
        super().__init__(code)
        self.code, self.step, self.cause = code, step, cause or {}


# ------------------------------------------------------------------------------------------------ JsonPaths / Values model
def is_container(value):
    return isinstance(value, (dict, list))


def get(root, path):
    current = MISSING if root is None else root
    if not path:
        return current
    for segment in path.split('.'):
        if isinstance(current, list) and segment.isdigit():
            index = int(segment)
            current = current[index] if index < len(current) else MISSING
        elif isinstance(current, dict):
            current = current.get(segment, MISSING)
        else:
            return MISSING
    return current


def put(root, path, value):
    segments = path.split('.')
    current = root
    for segment in segments[:-1]:
        if not isinstance(current.get(segment), dict):
            current[segment] = {}
        current = current[segment]
    current[segments[-1]] = None if value is MISSING else value


def is_empty(value):
    return value is MISSING or value is None or (isinstance(value, str) and value.strip() == '')


def text(value):
    if value is MISSING or value is None:
        return None
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, (int, float, str)):
        return str(value)
    return json.dumps(value, separators=(',', ':'), ensure_ascii=False)


def items(source, path):
    node = get(source, path)
    if isinstance(node, list):
        return list(node)
    return [node] if isinstance(node, dict) else []


def parse(value):
    if value is MISSING or value is None:
        return MISSING
    if is_container(value):
        return value
    raw = text(value)
    if raw is None or raw.strip() == '':
        return MISSING
    try:
        return json.loads(raw)
    except ValueError:
        return MISSING


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def decimal(value):
    """Model of Expressions.decimal: numbers or numeric texts (containers, booleans and absent values are not numbers)."""
    if value is MISSING or value is None or is_container(value):
        return None
    try:
        return Decimal(text(value).strip())
    except (InvalidOperation, AttributeError):
        return None


def integer(value):
    number = decimal(value)
    if number is None or number != number.to_integral_value():
        return None
    return int(number)


def matches(value, accepted):
    raw = text(value)
    if raw is None or is_container(value):
        return False
    for candidate in accepted:
        if raw == candidate:
            return True
        if is_number(value):
            try:
                if float(candidate) == float(value):
                    return True
            except ValueError:
                pass
    return False


# --------------------------------------------------------------------------------------------------------- IR helpers
def walk(steps):
    for step in steps or []:
        yield step
        yield from walk(step.get('then'))
        yield from walk(step.get('else'))


def ancestry(steps, parents=()):
    """{step id: [(decision id, branch bool), ...]} decisions that must be taken to reach each step."""
    found = {}
    for step in steps or []:
        found[step['id']] = list(parents)
        if step['kind'] == 'decision':
            found.update(ancestry(step['then'], parents + ((step['id'], True),)))
            found.update(ancestry(step.get('else'), parents + ((step['id'], False),)))
    return found


def continue_status(step):
    for outcome in step['outcomes']:
        if outcome['then'] == 'continue':
            return outcome['statuses'][0]
    if step['otherwise']['then'] == 'continue':
        return undeclared_status(step)
    return step['outcomes'][0]['statuses'][0]


def undeclared_status(step):
    declared = {s for o in step['outcomes'] for s in o['statuses']}
    return next(s for s in CANDIDATE_STATUSES if s not in declared)


def referenced_paths(op, ir):
    """Request/parameter paths referenced anywhere in the operation (to know which ones must be objects)."""
    found = set()

    def scan(node):
        if isinstance(node, str):
            root, _, rest = node.partition('.')
            if root in ('request', 'params') and rest:
                found.add((root, rest))
        elif isinstance(node, dict):
            for value in node.values():
                scan(value)
        elif isinstance(node, list):
            for value in node:
                scan(value)
    scan(op['steps'])
    for response in ir['responses']:
        scan(response['fields'])
    return found


# ------------------------------------------------------------------------------------------------------- template model
def template_findings(step, template, document):
    """(messages, findings[(path, kind)]) of the generated TemplateValidator; configuration faults are Gaps."""
    rules = step['rules']
    messages, findings = [], []

    def message(pattern, path, kind):
        return pattern.replace('{path}', path).replace('{type}', kind or '')

    def walk_object(tpl, doc, prefix):
        for name, rule in tpl.items():
            if name.startswith(rules['ignorePrefix']):
                continue
            path = name if not prefix else prefix + '.' + name
            value = doc.get(name, MISSING) if isinstance(doc, dict) else MISSING
            if isinstance(rule, dict):
                walk_object(rule, value, path)
            elif isinstance(rule, list):
                if len(rule) != 1 or not isinstance(rule[0], dict):
                    raise Gap(f'unsupported list template at {path}')
                if is_empty(value):
                    continue
                if not isinstance(value, list):
                    messages.append(message(step['messages']['type'], path, rules['arrayTypeLabel']))
                    findings.append((path, 'array'))
                    continue
                for index, element in enumerate(value):
                    walk_object(rule[0], element, f'{path}[{index}]')
            elif isinstance(rule, str):
                check(rule, value, path)
            else:
                raise Gap(f'unsupported template rule at {path}')

    def check(rule, value, path):
        parts = rule.split(rules['separator'])
        mark = parts[0].strip()
        if mark == rules['notApplicable']:
            return
        if mark not in (rules['mandatory'], rules['conditional']):
            raise Gap(f'unknown template mark at {path}')
        if is_empty(value):
            if mark == rules['mandatory']:
                messages.append(message(step['messages']['mandatory'], path, None))
                findings.append((path, 'missing:' + (parts[1].strip() if len(parts) > 1 else '')))
            return
        label = parts[1].strip() if len(parts) > 1 else ''
        kind = rules['types'].get(label)
        if kind is None:
            raise Gap(f'unknown template type at {path}')
        if not accepts(kind, value):
            messages.append(message(step['messages']['type'], path, label))
            findings.append((path, 'type:' + label))
    walk_object(template, document, '')
    return messages, findings


def accepts(kind, value):
    if kind == 'string':
        return isinstance(value, str)
    if kind == 'number':
        return is_number(value)
    if kind == 'integer':
        return isinstance(value, int) and not isinstance(value, bool) or isinstance(value, float) and value == int(value)
    if kind == 'boolean':
        return isinstance(value, bool)
    if kind == 'date':
        if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
            return False
        try:
            date.fromisoformat(value)
            return True
        except ValueError:
            return False
    raise Gap(f'unknown template kind {kind}')


SAMPLE_BY_KIND = {'string': 'v', 'number': 1, 'integer': 1, 'date': '2026-01-01', 'boolean': True}


# ------------------------------------------------------------------------------------------------------------- the run
class Run:
    """One execution of an operation by the model. `misses` are lookups that found no element; `mismatch` is the first decision whose
    natural branch differs from the requested one."""

    def __init__(self, model, docs, answers, statuses, choices, flags):
        self.model, self.ir, self.op = model, model.ir, model.op
        self.request = copy.deepcopy(docs['request'])
        self.params = copy.deepcopy(docs['params'])
        self.answers, self.statuses, self.choices, self.flags = answers, statuses, choices, flags
        self.vars, self.origin = {}, {}
        self.reached, self.calls, self.misses, self.branches = [], [], [], []
        self.mismatch = None
        self.cache = {}
        self.current = None

    # value references -------------------------------------------------------------------------------------------
    def value(self, ref, template_use=False, wrapped=False):
        if isinstance(ref, dict):
            if 'lookup' in ref:
                return self.lookup(ref['lookup'], template_use or wrapped)
            if 'json' in ref:
                return parse(self.value(ref['json'], template_use, True))
            return self.expression(ref)
        if ref == 'null':
            return None
        if ref == 'now':
            return NOW.isoformat()
        if ref.startswith('bool:'):
            return ref == 'bool:true'
        if ref.startswith('literal:'):
            return ref[8:]
        if ref.startswith('int:'):
            return int(ref[4:])
        if ref == 'request':
            return self.request
        root, _, rest = ref.partition('.')
        if root == 'request':
            return get(self.request, rest)
        if root == 'params':
            return get(self.params, rest)
        if root == 'header':
            return 'v'
        if root == 'property':
            return self.model.properties[rest]
        name, _, path = rest.partition('.')
        return get(self.vars.get(name, MISSING), path)

    def expression(self, ref):
        """Model of the generated Expressions class (IR 1.2)."""
        name, operands = next(iter(ref.items()))
        if name == 'nowPlusMinutes':
            amount = integer(self.value(operands))
            return MISSING if amount is None else (NOW + timedelta(minutes=amount)).isoformat()
        values = [self.value(item) for item in operands]
        if name == 'concat':
            parts = [text(v) for v in values if text(v) is not None]
            return ''.join(parts) if parts else MISSING
        if name == 'add':
            numbers = [integer(v) for v in values]
            return MISSING if any(n is None for n in numbers) else sum(numbers)
        if name == 'coalesce':
            return next((v for v in values if not is_empty(v)), MISSING)
        return [None if v is MISSING else v for v in values]

    def lookup(self, lk, as_document):
        source = self.value(lk['from'])
        key = text(self.value(lk['key']))
        found = MISSING
        if key is not None:
            for item in items(source, lk['list']):
                if text(get(item, lk['keyField'])) == key:
                    found = get(item, lk['valueField'])
                    break
        if found is MISSING:
            self.misses.append({'step': self.current, 'lookup': lk, 'key': key, 'document': as_document})
        return found

    def target(self, ref):
        root, _, rest = ref.partition('.')
        if root == 'request':
            return self.request, rest
        name, _, path = rest.partition('.')
        holder = self.vars.get(name, MISSING)
        if not isinstance(holder, dict):
            raise Gap(f'variable {name} is not a JSON object')
        return holder, path

    def store(self, name, value, origin=None):
        self.vars[name] = value
        self.origin[name] = origin

    # steps ------------------------------------------------------------------------------------------------------
    def execute(self):
        responses = {r['id']: r for r in self.ir['responses']}
        try:
            end = self.steps(self.op['steps'])
            if end is None:
                end = self.op['defaultResponse']
            response = responses[end]
            body = {}
            for field in response['fields']:
                put(body, field['name'], self.value(field['value']))
            return {'kind': 'response', 'status': response['httpStatus'], 'body': body, 'response': end}
        except Failure as failure:
            return {'kind': 'error', 'code': failure.code, 'step': failure.step, 'cause': failure.cause}

    def steps(self, steps):
        for step in steps:
            if step['kind'] == 'decision':
                end = self.decision(step)
            else:
                self.current = step['id']
                self.reached.append(step['id'])
                end = getattr(self, 'step_' + step['kind'].replace('-', '_'))(step)
            if end is not None:
                return end
        return None

    def fail(self, code, step, **cause):
        raise Failure(code, step['id'], cause)

    def step_require_fields(self, step):
        for field in step['fields']:
            if is_empty(self.value(field)):
                self.fail(step['error'], step, kind='required', ref=field)

    def step_allowed_values(self, step):
        value = self.value(step['field'])
        if not is_empty(value) and not matches(value, step['values']):
            self.fail(step['error'], step, kind='allowed', ref=step['field'], values=step['values'])

    def step_require_when(self, step):
        if matches(self.value(step['when']['field']), [step['when']['equals']]) and is_empty(self.value(step['field'])):
            self.fail(step['error'], step, kind='required', ref=step['field'])

    def step_set_default(self, step):
        root, path = self.target(step['target'])
        if is_empty(get(root, path)):
            put(root, path, self.value(step['value']))

    def step_map_value(self, step):
        source = text(self.value(step['source']))
        if source not in step['mapping']:
            self.fail(step['unmappedError'], step, kind='unmapped', ref=step['source'], values=list(step['mapping']))
        self.store(step['store'], step['mapping'][source])

    def step_assign(self, step):
        value = self.value(step['value'])
        self.store(step['store'], value, self.origin_of(step['value']))

    def origin_of(self, ref):
        if isinstance(ref, str) and ref.startswith('var.'):
            name, _, path = ref[4:].partition('.')
            origin = self.origin.get(name)
            if origin:
                return (origin[0], '.'.join(p for p in (origin[1], path) if p))
        return None

    def step_build_document(self, step):
        template = parse(self.value(step['template'], template_use=True))
        if not isinstance(template, dict):
            self.fail(step['templateMissingError'], step, kind='template-missing')
        document = copy.deepcopy(template)
        for fill in step['fills']:
            put(document, fill['target'], self.value(fill['value']))
        self.store(step['store'], document)

    def step_template_validate(self, step):
        template = parse(self.value(step['template'], template_use=True))
        if not isinstance(template, dict):
            self.fail(step['templateMissingError'], step, kind='template-missing')
        target = self.value(step['target'])
        messages, findings = template_findings(step, template, target)
        if messages:
            self.fail(step['error'], step, kind='template', ref=step['target'], findings=findings)

    def step_fail(self, step):
        self.fail(step['error'], step, kind='declared')

    def step_sql_insert(self, step):
        self.sql_write(step, step['columns'])

    def step_sql_update(self, step):
        values = [column.get('lookup', {}).get('where', column) for column in step['columns']]
        self.sql_write(step, values + step['where'])

    def sql_write(self, step, values):
        for column in values:
            if 'value' in column:
                bound = self.value(column['value'])
                kind = column.get('type', 'text')
                raw = text(bound)
                if raw is not None and kind == 'integer' and integer(bound) is None:
                    self.fail('__retype__', step, kind='retype', ref=column['value'], value=1)
                if raw is not None and kind == 'timestamp' and not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?', raw.strip()):
                    raise Gap('a non ISO-8601 value bound as TIMESTAMP is a runtime fault')
        if step.get('store'):
            self.store(step['store'], 1)

    def step_sql_select(self, step):
        for item in step.get('where') or []:
            for key in ('value', 'upper'):
                if key not in item:
                    continue
                bound = self.value(item[key])
                raw = text(bound)
                if raw is None:
                    continue
                if item['type'] == 'integer' and integer(bound) is None:
                    self.fail('__retype__', step, kind='retype', ref=item[key], value=1)
                if item['type'] == 'date' and not re.fullmatch(r'\d{4}-\d{2}-\d{2}', raw.strip()):
                    self.fail('__retype__', step, kind='retype', ref=item[key], value='2026-01-01')
        self.store(step['store'], [{}])

    def step_respond(self, step):
        return step['response']

    def decision(self, step):
        cond = step['condition']
        value = self.value(cond['value'])
        operator = cond['operator']
        if operator in ('empty', 'not-empty'):
            result = is_empty(value) == (operator == 'empty')
        elif operator in COMPARISONS:
            left, right = decimal(value), decimal(self.value(cond['against']))
            result = left is not None and right is not None and {
                'less-than': left < right, 'less-or-equal': left <= right, 'greater-than': left > right, 'greater-or-equal': left >= right}[operator]
        else:
            result = matches(value, cond['values']) == (operator in ('equals', 'in'))
        wanted = self.choices.get(step['id'])
        if wanted is not None and wanted != result and self.mismatch is None:
            self.mismatch = step
        self.branches.append((step['id'], result))
        if result:
            return self.steps(step['then'])
        return self.steps(step.get('else') or [])

    def step_remote_call(self, step):
        query = tuple((name, text(self.value(ref))) for name, ref in (step.get('query') or {}).items())
        variables = tuple((name, text(self.value(ref))) for name, ref in (step.get('pathVariables') or {}).items())
        if step.get('body') is not None:
            self.value(step['body'])
        for item in step.get('headers') or []:
            self.value(item['value'])
        key = (step['dependency'], step['method'], step['path'], variables, tuple((n, v) for n, v in query if v is not None))
        if step.get('cache') and key in self.cache:
            self.store(step['store'], self.cache[key], (step['id'], ''))
            return None
        status = self.statuses.get(step['id'], continue_status(step))
        if status >= 500:
            if not step.get('failureStore'):
                raise Gap('technical answers are covered by the runtime tests')
            body = copy.deepcopy(self.answers.get(step['id'], {}))
            self.calls.append({'step': step['id'], 'dependency': step['dependency'], 'method': step['method'], 'path': step['path'],
                               'status': status, 'body': copy.deepcopy(body)})
            message = text(get(body, 'message')) or ''
            self.store(step['store'], None)
            self.store(step['failureStore'], {'kind': 'INTERNAL', 'message': f'HTTP {status} {message}'})
            if step.get('statusStore'):
                self.store(step['statusStore'], None)
            return None
        body = copy.deepcopy(self.answers.get(step['id'], {}))
        self.calls.append({'step': step['id'], 'dependency': step['dependency'], 'method': step['method'], 'path': step['path'],
                           'status': status, 'body': copy.deepcopy(body)})
        self.store(step['store'], body, (step['id'], ''))
        if step.get('statusStore'):
            self.store(step['statusStore'], status)
        if step.get('failureStore'):
            self.store(step['failureStore'], None)
        branch = next((o for o in step['outcomes'] if status in o['statuses']), step['otherwise'])
        if branch['then'] == 'fail':
            self.fail(branch['error'], step, kind='remote', status=status)
        if branch['then'] == 'continue' and step.get('cache'):
            self.cache[key] = body
        return branch['response'] if branch['then'] == 'respond' else None


# --------------------------------------------------------------------------------------------------------- synthesis
class Model:
    def __init__(self, ir, op):
        self.ir, self.op = ir, op
        self.properties = {p['name']: f'value{index}' for index, p in enumerate(ir.get('externalProperties') or [], 1)}
        self.paths = referenced_paths(op, ir)
        self.allowed = {}
        for step in walk(op['steps']):
            if step['kind'] == 'allowed-values':
                self.allowed.setdefault(step['field'], step['values'])

    def object_path(self, root, path):
        return any(r == root and p.startswith(path + '.') for r, p in self.paths)

    def synthesize(self, spec):
        """(scenario dict | None). spec: label, choices, statuses, pins {(root, path): value | MISSING}, target step id, flags."""
        docs = {'request': {}, 'params': {}}
        answers, pins, done = {}, set(spec.get('pins') or {}), set()
        choices = dict(spec.get('choices') or {})
        for (root, path), value in (spec.get('pins') or {}).items():
            if value is MISSING:
                delete(docs[root], path)
            else:
                assign(docs[root], path, value)
        last = None
        for _ in range(MAX_REPAIRS):
            run = Run(self, docs, answers, spec.get('statuses') or {}, choices, spec.get('flags') or {})
            try:
                end = run.execute()
            except Gap:
                return None
            last = (run, end, copy.deepcopy(docs))
            snapshot = copy.deepcopy((docs, answers, pins, choices))
            repair = self.next_repair(run, end, docs, answers, pins, choices, spec)
            if repair is None or repair in done:
                docs, answers, pins, choices = snapshot      # the inputs of the last run are the scenario inputs
                break
            done.add(repair)
        else:
            return None
        run, end, inputs = last
        if end['kind'] == 'error' and end['code'] == '__retype__':
            return None                     # a typed SQL binding the inputs cannot satisfy would be a runtime fault: no scenario
        return {'label': spec['label'], 'request': inputs['request'], 'params': inputs['params'], 'calls': run.calls,
                'reached': run.reached, 'branches': run.branches, 'end': end}

    def next_repair(self, run, end, docs, answers, pins, choices, spec):
        flags = spec.get('flags') or {}
        if end['kind'] == 'error' and end['code'] == '__retype__':
            return self.write(end['cause']['ref'], end['cause']['value'], run, docs, answers, pins)
        for miss in run.misses:
            if flags.get(miss['step']) == 'template-missing':
                continue
            repaired = self.repair_lookup(miss, run, docs, answers, pins, flags)
            if repaired:
                return repaired
        if run.mismatch is not None:
            step = run.mismatch
            repaired = self.repair_decision(step, run, docs, answers, pins, choices[step['id']])
            if repaired:
                return repaired
            choices.pop(step['id'])
            return ('unattainable', step['id'])
        if end['kind'] == 'error' and end['step'] != spec.get('target'):
            return self.repair_failure(end, run, docs, answers, pins)
        return None

    # repairs ----------------------------------------------------------------------------------------------------
    def write(self, ref, value, run, docs, answers, pins):
        """Set the input behind a value reference; returns a hashable repair id or None when the reference is not an input."""
        if not isinstance(ref, str):
            return None
        root, _, rest = ref.partition('.')
        if root in ('request', 'params') and rest:
            if (root, rest) in pins:
                return None
            if value is None:
                value = {} if self.object_path(root, rest) else 'v'
            assign(docs[root], rest, value)
            return (root, rest, json.dumps(value, sort_keys=True))
        if root == 'var':
            origin = run.origin_of(ref)
            if origin:
                step_id, path = origin
                if not path:
                    return None
                body = answers.setdefault(step_id, {})
                assign(body, path, 'v' if value is None else value)
                return ('answer', step_id, path, json.dumps(value, sort_keys=True))
        return None

    def repair_lookup(self, miss, run, docs, answers, pins, flags):
        lk = miss['lookup']
        if miss['key'] is None:
            return self.write(lk['key'], 'k', run, docs, answers, pins)
        origin = run.origin_of(lk['from']) if isinstance(lk['from'], str) else None
        if origin is None:
            return None
        step_id, inner = origin
        body = answers.setdefault(step_id, {})
        list_path = '.'.join(p for p in (inner, lk['list']) if p)
        value = '{}' if miss['document'] else 'v'
        if flags.get(miss['step']) == 'template-reject':
            value = self.rejecting_template(miss['step'])
        if not list_path:
            if get(body, lk['keyField']) is MISSING:
                assign(body, lk['keyField'], miss['key'])
            elif text(get(body, lk['keyField'])) != miss['key']:
                return None
            assign(body, lk['valueField'], value)
            return ('lookup', step_id, '', lk['valueField'], miss['key'])
        current = get(body, list_path)
        if not isinstance(current, list):
            current = []
            assign(body, list_path, current)
        existing = next((e for e in current if isinstance(e, dict) and text(get(e, lk['keyField'])) == miss['key']), None)
        if existing is None:
            existing = {}
            assign(existing, lk['keyField'], miss['key'])
            current.append(existing)
        elif get(existing, lk['valueField']) is not MISSING:
            return None
        assign(existing, lk['valueField'], value)
        return ('lookup', step_id, list_path, lk['keyField'], miss['key'], lk['valueField'])

    def rejecting_template(self, step_id):
        step = next(s for s in walk(self.op['steps']) if s['id'] == step_id)
        if step['kind'] != 'template-validate':
            return '{}'
        rules = step['rules']
        label = next(iter(rules['types']))
        return json.dumps({'templateProbe': rules['mandatory'] + rules['separator'] + label}, separators=(',', ':'))

    def repair_decision(self, step, run, docs, answers, pins, wanted):
        cond = step['condition']
        ref = cond['value']
        operator = cond['operator']
        if operator in COMPARISONS:
            return None                      # numeric comparisons are not steered by synthetic inputs (reported uncovered when unreachable)
        if operator in ('empty', 'not-empty'):
            make_empty = wanted == (operator == 'empty')
            value = MISSING if make_empty else None
        else:
            match = wanted == (operator in ('equals', 'in'))
            if match:
                value = cond['values'][0]
            else:
                others = [v for v in self.allowed.get(ref, []) if v not in cond['values']]
                value = others[0] if others else 'other'
        if value is MISSING:
            root, _, rest = ref.partition('.') if isinstance(ref, str) else ('', '', '')
            if root not in ('request', 'params') or not rest or (root, rest) in pins:
                return None
            delete(docs[root], rest)
            pins.add((root, rest))
            return (root, rest, 'deleted')
        repaired = self.write(ref, value, run, docs, answers, pins)
        if repaired and repaired[0] in ('request', 'params'):
            pins.add((repaired[0], repaired[1]))
        return repaired

    def repair_failure(self, end, run, docs, answers, pins):
        cause = end['cause']
        kind = cause.get('kind')
        if kind == 'required':
            return self.write(cause['ref'], None, run, docs, answers, pins)
        if kind in ('allowed', 'unmapped'):
            return self.write(cause['ref'], cause['values'][0], run, docs, answers, pins)
        if kind == 'template':
            for path, finding in cause['findings']:
                if '[' in path:
                    continue
                label = finding.split(':', 1)[1]
                step = next(s for s in walk(self.op['steps']) if s['id'] == end['step'])
                if finding == 'array':
                    continue
                sample = SAMPLE_BY_KIND.get(step['rules']['types'].get(label), 'v')
                ref = cause['ref'] if isinstance(cause['ref'], str) else None
                if ref is None:
                    return None
                repaired = self.write(ref + '.' + path if ref != 'request' else 'request.' + path, sample, run, docs, answers, pins)
                if repaired:
                    return repaired
        return None


def assign(doc, path, value):
    parts = path.split('.')
    node = doc
    for part in parts[:-1]:
        if not isinstance(node.get(part), dict):
            node[part] = {}
        node = node[part]
    node[parts[-1]] = value


def delete(doc, path):
    parts = path.split('.')
    node = doc
    for part in parts[:-1]:
        node = node.get(part) if isinstance(node, dict) else None
        if not isinstance(node, dict):
            return
    node.pop(parts[-1], None)


def specs(ir, op):
    """Deterministic scenario requests: the natural path, every decision branch, every non-continue remote outcome and `otherwise`,
    every declared rejection and the template failures of lookup-provided templates."""
    parents = ancestry(op['steps'])
    out = [{'label': 'Default'}]

    def reach(step_id, extra=None):
        return {**{d: b for d, b in parents[step_id]}, **(extra or {})}
    for step in walk(op['steps']):
        name = safe_camel(step['id'])
        kind = step['kind']
        if kind == 'decision':
            out.append({'label': f'{name}Then', 'choices': reach(step['id'], {step['id']: True})})
            out.append({'label': f'{name}Else', 'choices': reach(step['id'], {step['id']: False})})
        elif kind == 'remote-call':
            for outcome in step['outcomes']:
                status = outcome['statuses'][0]
                if status != continue_status(step):
                    out.append({'label': f'{name}Status{status}', 'choices': reach(step['id']), 'statuses': {step['id']: status}})
            out.append({'label': f'{name}Otherwise', 'choices': reach(step['id']), 'statuses': {step['id']: undeclared_status(step)}})
            if step.get('failureStore'):
                out.append({'label': f'{name}TechnicalFailure', 'choices': reach(step['id']), 'statuses': {step['id']: TECHNICAL_STATUS}})
        elif kind == 'require-fields':
            for index, field in enumerate(step['fields']):
                pin = input_path(field)
                if pin:
                    out.append({'label': f'{name}Missing{index + 1}', 'choices': reach(step['id']), 'pins': {pin: MISSING}, 'target': step['id']})
        elif kind == 'allowed-values':
            pin = input_path(step['field'])
            if pin:
                out.append({'label': f'{name}Rejected', 'choices': reach(step['id']), 'pins': {pin: 'invalid-value'}, 'target': step['id']})
        elif kind == 'require-when':
            pin, when = input_path(step['field']), input_path(step['when']['field'])
            if pin and when:
                out.append({'label': f'{name}Missing', 'choices': reach(step['id']), 'pins': {pin: MISSING, when: step['when']['equals']},
                            'target': step['id']})
        elif kind == 'map-value':
            pin = input_path(step['source']) if isinstance(step['source'], str) else None
            if pin:
                out.append({'label': f'{name}Unmapped', 'choices': reach(step['id']), 'pins': {pin: 'unmapped-value'}, 'target': step['id']})
        elif kind in ('template-validate', 'build-document'):
            out.append({'label': f'{name}TemplateMissing', 'choices': reach(step['id']), 'flags': {step['id']: 'template-missing'}, 'target': step['id']})
            if kind == 'template-validate':
                out.append({'label': f'{name}TemplateRejected', 'choices': reach(step['id']), 'flags': {step['id']: 'template-reject'}, 'target': step['id']})
    return out


def input_path(ref):
    if isinstance(ref, str):
        root, _, rest = ref.partition('.')
        if root in ('request', 'params') and rest:
            return (root, rest)
    return None


def safe_camel(text):
    parts = re.split(r'[^A-Za-z0-9]+', text)
    camel = ''.join(p[:1].upper() + p[1:] for p in parts if p)
    return re.sub(r'[A-Z]{2,}', lambda m: m.group(0)[0] + m.group(0)[1:].lower(), camel)


def scenarios(ir, op):
    """(kept scenarios, uncovered [(step id, reason)]). Kept scenarios are unique by their end and reached steps."""
    model = Model(ir, op)
    kept, seen = [], set()
    for spec in specs(ir, op):
        scenario = model.synthesize(spec)
        if scenario is None:
            continue
        end = scenario['end']
        signature = (json.dumps({k: v for k, v in end.items() if k != 'cause'}, sort_keys=True, default=str), tuple(scenario['reached']),
                     tuple(scenario['branches']), tuple((c['step'], c['status']) for c in scenario['calls']))
        if signature in seen:
            continue
        seen.add(signature)
        kept.append(scenario)
    reached = {s for scenario in kept for s in scenario['reached']}
    taken = {b for scenario in kept for b in scenario['branches']}
    uncovered = []
    for step in walk(op['steps']):
        if step['kind'] == 'decision':
            missing = [branch for branch, present in (('then', True), ('else', False))
                       if (step['id'], present) not in taken and (present or step.get('else'))]
            if missing:
                uncovered.append((step['id'], f'decision: branch(es) {missing} cannot be selected from request data, declared literals or '
                                              'dependency answers derived from the IR alone'))
        elif step['id'] not in reached:
            uncovered.append((step['id'], f'{step["kind"]}: no scenario derivable from the IR alone reaches this step (its inputs or branch '
                                          'cannot be selected from request data, declared literals or dependency answers)'))
    return kept, uncovered
