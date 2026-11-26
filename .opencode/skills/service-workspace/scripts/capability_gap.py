"""Early, deterministic capability-gap report for the rest-orchestration-ir backend (read-only, never blocks supported features).

Scans only the already resolved authoritative endpoint detail (`sparx-authoritative-endpoint-detail.yml`) and lists Sparx
activities whose declared type/operation/connection the IR cannot express, so a gap is known right after target authority
instead of after planning. Findings are indicators for the owning specialist; they never choose or invent behavior.
The result is cached by the content hash of the scanned file.
"""
import hashlib
import json
import re
from pathlib import Path

import yaml

DETAIL = 'sparx-authoritative-endpoint-detail.yml'
CACHE = Path('analysis') / 'capability-gap.json'
VERSION = 2
# IR 1.2 persistence is `sql-insert` and `sql-select` only (rest_orchestration_ir.STEP_KEYS); everything else listed here has no step kind.
SQL_VERB = re.compile(r'\b(SELECT|UPDATE|DELETE|MERGE|CALL|EXEC(?:UTE)?)\b', re.I)
FEATURES = (
    ('transaction-locking', re.compile(r'bloqueo|for\s+update|\block(?:ing)?\b|rollback|transacci[oó]n(?:al)?\b', re.I),
     'transactions/row locking (no IR step kind)'),
    ('retry-policy', re.compile(r'reintento|retry|backoff', re.I), 'retry/backoff policy (IR remote-call has none)'),
    ('iteration', re.compile(r'\bpara cada\b|\bfor each\b|iterar|\bbucle\b|\bloop\b', re.I), 'iteration over collections (no loop step)'),
    ('async-messaging', re.compile(r'\bkafka\b|\bJMS\b|\brabbit|\bcola de\b|\bqueue\b|as[ií]ncron', re.I), 'asynchronous/messaging (not expressible)'),
    ('file-io', re.compile(r'\bsftp\b|\bftp\b|archivo|\bfile\b', re.I), 'file/FTP IO (not expressible)'),
)


def _descriptors(node, out):
    if isinstance(node, dict):
        descriptor = node.get('descriptor')
        if isinstance(descriptor, dict) and any(k in descriptor for k in ('type', 'operation', 'connection')):
            out.append(descriptor)
        for value in node.values():
            _descriptors(value, out)
    elif isinstance(node, list):
        for value in node:
            _descriptors(value, out)


def _scan(document):
    gaps = {}

    def add(feature, detail, where):
        entry = gaps.setdefault(feature, {'feature': feature, 'detail': detail, 'where': []})
        if where not in entry['where']:
            entry['where'].append(where)
    for operation in document.get('operations') or []:
        label = f'{operation.get("method")} {operation.get("path")}'
        found = []
        _descriptors(operation, found)
        for descriptor in found:
            name = str(descriptor.get('name') or '').strip()
            kind = str(descriptor.get('type') or '').upper()
            verb = str(descriptor.get('operation') or '')
            connection = str(descriptor.get('connection') or '')
            where = f'{label} :: {name or kind or "?"}'
            if kind == 'QUERY' or re.match(r'\s*BD\s*:', connection, re.I):
                found_verbs = {m.group(1).upper() for m in SQL_VERB.finditer(verb + ' ' + name)}
                for sql in sorted(found_verbs - {'INSERT', 'SELECT'}):
                    add(f'sql-{sql.lower()}', f'persistence {sql} (IR 1.2 supports sql-insert and sql-select only)', where)
            text = ' '.join((name, verb))
            for feature, pattern, detail in FEATURES:
                if pattern.search(text):
                    add(feature, detail, where)
    return sorted(gaps.values(), key=lambda g: g['feature'])


def report(ws_dir):
    """Return {'status', 'gaps'}; status is 'none', 'gaps', or 'not-available' (no resolved endpoint detail yet)."""
    ws_dir = Path(ws_dir)
    source = ws_dir / DETAIL
    if not source.is_file():
        return {'status': 'not-available', 'gaps': []}
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    cache = ws_dir / CACHE
    try:
        cached = json.loads(cache.read_text(encoding='utf-8'))
        if cached.get('sha256') == digest and cached.get('version') == VERSION:
            return cached['result']
    except (OSError, ValueError, KeyError):
        pass
    loader = getattr(yaml, 'CSafeLoader', yaml.SafeLoader)
    gaps = _scan(yaml.load(source.read_text(encoding='utf-8', errors='replace'), Loader=loader) or {})
    result = {'status': 'gaps' if gaps else 'none', 'gaps': gaps}
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({'version': VERSION, 'sha256': digest, 'result': result}), encoding='utf-8')
    except OSError:
        pass
    return result


def summary(result):
    if result['status'] != 'gaps':
        return result['status']
    return '; '.join(f'{g["feature"]} x{len(g["where"])}' for g in result['gaps'])
