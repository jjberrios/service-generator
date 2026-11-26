"""Content-hash stage reuse and per-stage timing for the service pipeline (generic: no service, profile or script-specific rules).

A stage execution is identified by its command (script + arguments, or a named in-process call). While it runs, stage_trace records
every file it actually opened, wrote, listed or probed. The cache record stores the SHA-256 of each consumed input, the listing or
probe state of each directory/path it inspected, and the hash of each output it wrote, together with a fingerprint of the pipeline
code. A later identical command is REUSED (not executed) only when the code fingerprint, every recorded input and every recorded
output still match byte for byte; otherwise it is executed again. Dependent stages therefore rerun exactly when something they
consumed changed, independent stages stay reused. Nothing is decided from timestamps, file existence alone or a stored status.

Only successful executions (exit code 0, or an explicitly cacheable in-process result) are stored. Local environment configuration
(`application*.properties`) is never hashed or read here. The checkpoint is fingerprinted without its progress/timing fields, so
bookkeeping does not invalidate the stages that read it. Records live in `<workspace>/stage-cache/`; the checkpoint keeps the
summary (`stages`: inputs digest, outputs and hashes, start/end/duration and executed|reused) and `lastRun` for the timing report.
"""
from pathlib import Path
import datetime
import hashlib
import json
import os
import subprocess
import sys
import sysconfig
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import stage_trace  # noqa: E402
from artifact_integrity import protected, write_atomic  # noqa: E402

VERSION = 1
CACHE_DIR = 'stage-cache'
STATE_FILE = 'service-generation-state.yml'
# Progress/bookkeeping fields of the checkpoint. They never select behavior, so they are excluded from its fingerprint.
VOLATILE_STATE = frozenset({'stages', 'lastRun', 'status', 'currentPhase', 'completedPhases', 'phaseRecords', 'consistencyGate', 'blockers',
                            'pendingQuestion', 'nextRequiredAction', 'failure', 'output', 'assumptions', 'openIssues', 'notes', 'updatedAt'})
IGNORED_WS = ('runs/', CACHE_DIR + '/', '.checkpoint.lock')
IGNORED_REPO = ('.factory/.locks/', '.factory/.sandboxes/', '.git/')
SANDBOX_LINKS = ('.factory', 'input', 'archetypes', 'output', '.opencode')

# Pipeline stage of a command, derived from the script name only (never from the service).
STAGE_OF = (('normalize_openapi', 'openapi-normalization'), ('index_sparx', 'sparx-index'), ('resolve_target_authority', 'target-authority'),
            ('sparx_attachments', 'attachment-review'), ('build_authoritative_endpoint_detail', 'endpoint-details'),
            ('extract_endpoint_detail', 'endpoint-details'), ('extract_process_sequence', 'endpoint-details'), ('select_sparx_context', 'slicing'),
            ('slice_', 'slicing'), ('reconcile_specs', 'reconciliation'), ('consolidate_', 'reconciliation'), ('compile_', 'reconciliation'),
            ('resolve_generation_parameters', 'parameters'), ('_plan', 'planning'), ('build_implementation_plan', 'planning'),
            ('full_materializer', 'materialization'), ('validate_generated_service', 'static-validation'), ('style_lint', 'static-validation'),
            ('select_target', 'interpretation'), ('build_stage2b', 'interpretation'), ('orchestration_', 'interpretation'),
            ('compare_target_gap', 'interpretation'))
ORDER = ('preflight', 'openapi-normalization', 'sparx-index', 'target-authority', 'attachment-review', 'endpoint-details', 'slicing', 'interpretation',
         'consistency-gate', 'reconciliation', 'planning', 'parameters', 'materialization', 'static-validation')


def stage_of(script: str) -> str:
    name = Path(script).stem
    for marker, stage in STAGE_OF:
        if marker in name:
            return stage
    return name


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def digest(obj) -> str:
    return sha(json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str).encode('utf-8'))


def now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%fZ')


def code_fingerprint(repo: Path) -> str:
    """All pipeline code plus interpreter version and SERVICE_* variables: any change invalidates every record."""
    rows = []
    for path in sorted((Path(repo) / '.opencode' / 'skills').glob('*/scripts/*.py')):
        rows.append((path.relative_to(repo).as_posix(), sha(path.read_bytes())))
    env = sorted((k, v) for k, v in os.environ.items() if k.upper().startswith('SERVICE_'))
    return digest({'v': VERSION, 'code': rows, 'python': sys.version, 'env': env})


class PathMap:
    """Translate raw traced paths to stable logical paths (`.factory/...` = this workspace, other repo-relative paths) and back."""

    def __init__(self, repo: Path, ws_dir: Path, box: Path | None = None):
        self.repo, self.ws_dir = Path(repo).resolve(), Path(ws_dir).resolve()
        self.box = Path(box).resolve() if box else None
        self.skip = [os.path.normcase(str(Path(p).resolve())) for p in
                     {sys.prefix, sys.base_prefix, sys.exec_prefix, tempfile.gettempdir(), *sysconfig.get_paths().values()} if p]

    @staticmethod
    def _under(text: str, root: Path) -> str | None:
        root_text = os.path.normcase(str(root))
        low = os.path.normcase(text)
        if low == root_text:
            return ''
        if low.startswith(root_text + os.sep):
            return text[len(root_text) + 1:].replace('\\', '/')
        return None

    def logical(self, raw: str) -> str | None:
        text = os.path.normpath(raw)
        if '__pycache__' in text:
            return None
        rel = self._under(text, self.box) if self.box else None
        if rel is not None:
            head = rel.split('/', 1)[0]
            if head not in SANDBOX_LINKS:
                return None
            logical = rel
        elif (rel := self._under(text, self.ws_dir)) is not None:
            logical = '.factory/' + rel if rel else '.factory'
        elif (rel := self._under(text, self.repo)) is not None:
            logical = rel or '.'
        else:
            low = os.path.normcase(text)
            if any(low == s or low.startswith(s + os.sep) for s in self.skip):
                return None
            return text.replace('\\', '/')
        if logical.startswith('.factory/') and any(logical[len('.factory/'):].startswith(p) for p in IGNORED_WS):
            return None
        if any(logical.startswith(p) for p in IGNORED_REPO) or logical in ('.factory/services', '.factory/.locks', '.factory/.sandboxes'):
            return None
        return logical

    def real(self, logical: str) -> Path:
        if logical == '.factory':
            return self.ws_dir
        if logical.startswith('.factory/'):
            return self.ws_dir / logical[len('.factory/'):]
        if os.path.isabs(logical):
            return Path(logical)
        return self.repo / logical


def _file_sig(logical: str, real: Path) -> str:
    if protected(logical):
        return 'protected'                      # never read or hashed
    try:
        if real.is_dir():
            return 'dir'
        data = real.read_bytes()
    except FileNotFoundError:
        return 'missing'
    except OSError as error:
        return f'error:{type(error).__name__}'
    if real.name == STATE_FILE:
        import yaml
        try:
            state = yaml.safe_load(data) or {}
        except yaml.YAMLError:
            return sha(data)
        if isinstance(state, dict):
            return 'state:' + digest({k: v for k, v in state.items() if k not in VOLATILE_STATE})
    return sha(data)


def _listing_sig(logical: str, real: Path) -> str:
    try:
        names = sorted(p.name for p in real.iterdir())
    except FileNotFoundError:
        return 'missing'
    except NotADirectoryError:
        return 'not-a-directory'
    except OSError as error:
        return f'error:{type(error).__name__}'
    if logical == '.factory':
        names = [n for n in names if n not in ('runs', CACHE_DIR, '.checkpoint.lock')]
    names = [n for n in names if not (n.startswith('.') and n.endswith('.tmp')) and n != '__pycache__']
    return sha('\n'.join(names).encode('utf-8'))


def _probe_sig(real: Path) -> str:
    return 'dir' if real.is_dir() else 'file' if real.is_file() else 'missing'


def signature(kind: str, logical: str, real: Path) -> str:
    return {'file': _file_sig, 'ls': _listing_sig}[kind](logical, real) if kind != 'stat' else _probe_sig(real)


def fingerprint_trace(trace: dict, mapping: PathMap) -> tuple[dict, dict]:
    """(inputs, outputs). Inputs: files read but not written, listings, probes; outputs: files written that exist at the end."""
    def logical_set(items):
        out = {}
        for raw in items:
            logical = mapping.logical(raw)
            if logical is not None:
                out[logical] = raw
        return out
    writes = logical_set(trace.get('writes') or [])
    reads = {k: v for k, v in logical_set(trace.get('reads') or []).items() if k not in writes}
    inputs, outputs = {}, {}
    for logical in sorted(reads):
        inputs['file:' + logical] = signature('file', logical, mapping.real(logical))
    for logical in sorted(logical_set(trace.get('listings') or [])):
        inputs['ls:' + logical] = signature('ls', logical, mapping.real(logical))
    for logical in sorted(logical_set(trace.get('probes') or [])):
        if logical not in reads and logical not in writes:
            inputs['stat:' + logical] = signature('stat', logical, mapping.real(logical))
    for logical in sorted(writes):
        real = mapping.real(logical)
        if real.is_file():
            outputs[logical] = signature('file', logical, real)
    return inputs, outputs


def changed_entry(record: dict, mapping: PathMap, code: str) -> str | None:
    """None when the record is current; otherwise the first reason it is not."""
    if record.get('version') != VERSION or record.get('codeFingerprint') != code:
        return 'pipeline code changed'
    for key, expected in (record.get('inputs') or {}).items():
        kind, logical = key.split(':', 1)
        if signature(kind, logical, mapping.real(logical)) != expected:
            return f'input changed: {logical}'
    for logical, expected in (record.get('outputs') or {}).items():
        if signature('file', logical, mapping.real(logical)) != expected:
            return f'output changed: {logical}'
    return None


class StageCache:
    def __init__(self, ws):
        self.ws = ws
        self.repo = Path(ws.repo)
        self.dir = Path(ws.dir) / CACHE_DIR
        self._code = None

    @property
    def code(self) -> str:
        if self._code is None:
            self._code = code_fingerprint(self.repo)
        return self._code

    def key(self, parts) -> str:
        return digest({'service': self.ws.service, 'command': list(parts)})[:32]

    def load(self, key: str) -> dict | None:
        path = self.dir / f'{key}.json'
        try:
            return json.loads(path.read_text(encoding='utf-8')) if path.is_file() else None
        except (OSError, ValueError):
            return None

    def save(self, key: str, record: dict):
        if not Path(self.ws.dir).is_dir():
            return                                  # never create a workspace as a side effect of caching
        self.dir.mkdir(parents=True, exist_ok=True)
        write_atomic(self.dir / f'{key}.json', json.dumps(record, sort_keys=True, ensure_ascii=False).encode('utf-8'))

    def current(self, key: str, mapping: PathMap) -> tuple[dict | None, str]:
        record = self.load(key)
        if record is None:
            return None, 'no previous execution'
        reason = changed_entry(record, mapping, self.code)
        return (record, 'unchanged') if reason is None else (None, reason)

    # -------------------------------------------------------------------------------------------------- checkpoint summary
    def note(self, stage: str, key: str, command: list, outcome: str, started: str, seconds: float, record: dict | None, reason: str):
        entry = {'stage': stage, 'key': key, 'command': [str(c) for c in command], 'outcome': outcome, 'reason': reason,
                 'startedAt': started, 'endedAt': now(), 'durationSeconds': round(seconds, 3),
                 'inputsSha256': digest((record or {}).get('inputs') or {}) if record else None,
                 'inputCount': len((record or {}).get('inputs') or {}),
                 'outputs': [{'path': p, 'sha256': h} for p, h in sorted(((record or {}).get('outputs') or {}).items())]}

        def update(state):
            stages = state.get('stages') if isinstance(state.get('stages'), dict) else {}
            stages[key] = entry
            state['stages'] = stages
            run = state.get('lastRun') if isinstance(state.get('lastRun'), list) else []
            run = [r for r in run if r.get('key') != key] + [{k: entry[k] for k in ('stage', 'key', 'outcome', 'durationSeconds', 'startedAt')}]
            state['lastRun'] = run[-200:]
        try:
            if Path(self.ws.dir).is_dir():
                self.ws._update_state(update)
        except Exception:  # timing bookkeeping never changes a stage result
            pass
        return entry

    # ------------------------------------------------------------------------------------------------------------ execution
    def run_child(self, stage: str, parts: list, spawn, *, box_for=None):
        """Reuse or execute a child command. spawn(trace_file) -> CompletedProcess; box_for() returns the sandbox root used (or None).

        A failed execution is recorded too: the same command with byte-identical inputs is NOT retried (outcome `failed-unchanged`),
        so an unchanged technical failure is reported once instead of looping. Busy locks and timeouts are never recorded."""
        key = self.key(parts)
        started, clock = now(), time.monotonic()
        mapping = PathMap(self.repo, self.ws.dir)
        previous = self.load(key)
        record, reason = self.current(key, mapping)
        if record is not None:
            outcome = 'failed-unchanged' if record.get('returncode') else 'reused'
            self.note(stage, key, parts, outcome, started, time.monotonic() - clock, record, reason)
            return subprocess.CompletedProcess(parts, record['returncode'], record.get('stdout', ''), record.get('stderr', '')), outcome
        fd, trace_file = tempfile.mkstemp(prefix='stage-trace-', suffix='.json')
        os.close(fd)
        try:
            done = spawn(trace_file)
            try:
                trace = json.loads(Path(trace_file).read_text(encoding='utf-8'))
            except (OSError, ValueError):
                trace = None
        finally:
            try:
                os.unlink(trace_file)
            except OSError:
                pass
        record = None
        transient = done.returncode == 124 or 'busy' in (done.stderr or '').lower()
        if trace is not None and not transient:
            box = box_for() if box_for else None
            inputs, outputs = fingerprint_trace(trace, PathMap(self.repo, self.ws.dir, box))
            record = {'version': VERSION, 'stage': stage, 'command': [str(p) for p in parts], 'codeFingerprint': self.code, 'inputs': inputs,
                      'outputs': outputs, 'returncode': done.returncode, 'stdout': done.stdout or '', 'stderr': done.stderr or '', 'executedAt': now(),
                      'firstExecutedAt': (previous or {}).get('firstExecutedAt') or now(),
                      'previousOutputs': (previous or {}).get('outputs')}
            self.save(key, record)
        self.note(stage, key, parts, 'executed' if done.returncode == 0 else 'failed', started, time.monotonic() - clock, record, reason)
        return done, 'executed' if done.returncode == 0 else 'failed'

    def call(self, stage: str, parts: list, function, *, cacheable=lambda result: True):
        """Reuse or execute an in-process call; the result must be YAML-serializable. Exceptions propagate and are never cached."""
        import yaml
        key = self.key(parts)
        started, clock = now(), time.monotonic()
        mapping = PathMap(self.repo, self.ws.dir)
        previous = self.load(key)
        record, reason = self.current(key, mapping)
        if record is not None:
            self.note(stage, key, parts, 'reused', started, time.monotonic() - clock, record, reason)
            return yaml.safe_load(record['result']), 'reused'
        rec = stage_trace.start()
        try:
            result = function()
        finally:
            stage_trace.stop(rec)
        record = None
        if cacheable(result):
            inputs, outputs = fingerprint_trace(rec.as_dict(), mapping)
            record = {'version': VERSION, 'stage': stage, 'command': [str(p) for p in parts], 'codeFingerprint': self.code, 'inputs': inputs,
                      'outputs': outputs, 'returncode': 0, 'result': yaml.safe_dump(result, allow_unicode=True, sort_keys=False), 'executedAt': now(),
                      'firstExecutedAt': (previous or {}).get('firstExecutedAt') or now(), 'previousOutputs': (previous or {}).get('outputs')}
            self.save(key, record)
        self.note(stage, key, parts, 'executed', started, time.monotonic() - clock, record, reason)
        return result, 'executed'

    def records(self) -> list[dict]:
        """Live records in first-execution order; a record whose every output was later produced by another command is superseded."""
        rows = []
        for path in sorted(self.dir.glob('*.json')) if self.dir.is_dir() else []:
            record = self.load(path.stem)
            if isinstance(record, dict) and record.get('version') == VERSION:
                rows.append({**record, 'key': path.stem})
        rows.sort(key=lambda r: (str(r.get('firstExecutedAt') or r.get('executedAt') or ''), r['key']))
        latest = {}
        for row in sorted(rows, key=lambda r: str(r.get('executedAt') or '')):
            for out in row.get('outputs') or {}:
                latest[out] = row['key']
        return [r for r in rows if not r.get('outputs') or any(latest.get(o) == r['key'] for o in r['outputs'])]


def trace_command(script: Path, args: list, trace_file: str) -> list:
    return [sys.executable, '-B', str(Path(__file__).resolve().parent / 'stage_trace.py'), trace_file, str(script), *args]


def summary(state: dict, *, since: str | None = None) -> dict:
    """Per-stage timing of the latest executions (optionally only those started at/after `since`)."""
    rows = [r for r in (state.get('lastRun') or []) if isinstance(r, dict) and (since is None or str(r.get('startedAt', '')) >= since)]
    stages = {}
    for row in rows:
        item = stages.setdefault(row['stage'], {'stage': row['stage'], 'executed': 0, 'reused': 0, 'failed': 0, 'seconds': 0.0})
        item[row['outcome'] if row['outcome'] in ('executed', 'reused') else 'failed'] += 1
        item['seconds'] = round(item['seconds'] + float(row.get('durationSeconds') or 0), 3)
    ordered = sorted(stages.values(), key=lambda s: (ORDER.index(s['stage']) if s['stage'] in ORDER else len(ORDER), s['stage']))
    return {'stages': ordered, 'executed': sum(s['executed'] for s in ordered), 'reused': sum(s['reused'] for s in ordered),
            'failed': sum(s['failed'] for s in ordered), 'totalSeconds': round(sum(s['seconds'] for s in ordered), 3)}


def format_summary(report: dict) -> str:
    lines = [f"{'stage':<24}{'executed':>9}{'reused':>8}{'seconds':>10}"]
    for row in report['stages']:
        lines.append(f"{row['stage']:<24}{row['executed']:>9}{row['reused']:>8}{row['seconds']:>10.3f}")
    lines.append(f"{'total':<24}{report['executed']:>9}{report['reused']:>8}{report['totalSeconds']:>10.3f}")
    return '\n'.join(lines)
