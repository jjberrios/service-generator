"""Single fast flow for every service (HTTP with Swagger, HTTP sparx-only, non-HTTP batch): fail-fast preflight, content-hash stage
reuse, idempotent materialization, one static validation and a per-stage timing summary. No modes and no service-specific rules.

Executors (also used by workspace_cli `run`, `gate-evaluate`, `resume`, `gate-check`, `materialize`, `validate`):
  run_stage        pipeline skill script in the workspace sandbox, reused when every consumed input and produced output is unchanged
  gate_evaluate    consistency gate (all gate kinds), reused only when every file it consumed is byte-identical; mirrored in the checkpoint
  gate_check       same, read-only; raises GateError unless CLEARED
  materialize      guarded deterministic materializer (gate, preflight, file protection and guard_write stay inside it)
  validate         generic validator + preventive style lint, once per output content; official Checkstyle stays `unverified`

`flow(ws)` is what an invocation runs first: preflight (inputs, archetype/profile backend capability, gate state), then replays the
recorded deterministic stages in their original order. Unchanged stages are reused; changed ones are re-executed; the flow stops at a
blocked gate, at a failure (reported once, never retried while unchanged), or when an upstream change reaches a hand-authored
(specialist/semantic) artifact that must be refreshed by its owner. Maven, tests, Checkstyle and JaCoCo are never run here.
"""
from pathlib import Path
import os
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import consistency_gate as gate  # noqa: E402
import stage_cache as sc  # noqa: E402
import workspace as wsm  # noqa: E402

SKILLS = Path(__file__).resolve().parents[2]
MATERIALIZER = SKILLS / 'materialize-full-service' / 'scripts' / 'full_materializer.py'
VALIDATOR = SKILLS / 'materialize-full-service' / 'scripts' / 'validate_generated_service.py'
# Human/approval records are bound by their own hashes inside the gate; they are not specialist-derived artifacts.
HUMAN_OWNED = ('.factory/decision-reviews/', '.factory/decision-requests/', '.factory/consistency/')


def _child_env():
    return {**os.environ, 'PYTHONIOENCODING': 'utf-8'}


def run_stage(ws, script, args, *, timeout=900):
    script = wsm.check_runnable(ws, Path(script))
    if wsm.skill_of(script) in wsm.POST_GATE_SKILLS:
        gate_check(ws)
    boxes = {}
    cache = sc.StageCache(ws)
    try:
        rel = script.relative_to(ws.repo).as_posix()
    except ValueError:
        rel = script.as_posix()

    def spawn(trace_file):
        return wsm.run_script(ws, script, list(args), timeout=timeout, trace_file=trace_file, on_box=lambda b: boxes.setdefault('box', b),
                              gate_checked=True)
    return cache.run_child(sc.stage_of(script.name), ['run', rel, *args], spawn, box_for=lambda: boxes.get('box'))


def gate_evaluate(ws):
    cache = sc.StageCache(ws)
    outcome = {}

    def evaluate():
        result, outcome['value'] = cache.call('consistency-gate', ['gate-evaluate'], lambda: gate.evaluate(ws.dir, ws.repo, ws.service))
        return result
    result = ws.refresh_gate(evaluate)
    return result, outcome.get('value', 'executed')


def gate_check(ws):
    cache = sc.StageCache(ws)
    result, _ = cache.call('consistency-gate', ['gate-check'], lambda: _strip(gate.check_cleared(ws.dir, ws.repo, ws.service)))
    return result


def _strip(result):
    return {k: v for k, v in (result or {}).items() if k != '_registry'}


def _child(ws, stage, parts, script, args):
    cache = sc.StageCache(ws)

    def spawn(trace_file):
        return subprocess.run(sc.trace_command(script, args, trace_file), cwd=ws.repo, capture_output=True, text=True, encoding='utf-8',
                              errors='replace', env=_child_env())
    return cache.run_child(stage, parts, spawn)


def materialize(ws, *, supported_only=False, dry_run=False, assemble=True):
    flags = (['--supported-only'] if supported_only else []) + (['--dry-run'] if dry_run else []) + ([] if assemble else ['--no-assemble'])
    return _child(ws, 'materialization', ['materialize', *flags], MATERIALIZER, [ws.service, *flags])


def validate(ws):
    return _child(ws, 'static-validation', ['validate'], VALIDATOR, [ws.service, '--write-report'])


# ------------------------------------------------------------------------------------------------------------------- preflight
def preflight(ws) -> dict:
    """Cheap fail-fast checks before any expensive interpretation. Returns {'ok', 'blockers', 'checks'}; never asks business questions."""
    started, clock = sc.now(), time.monotonic()
    blockers, checks = [], {}
    try:
        state = ws.state()
    except wsm.WorkspaceError as error:
        state, _ = {}, blockers.append({'check': 'checkpoint', 'kind': 'invalid input', 'detail': str(error)})
    inputs = state.get('inputs') or {}
    mode = inputs.get('contractMode')
    openapi = inputs.get('openapi')
    if mode == 'openapi' or (openapi and mode != 'sparx-only'):
        path = ws.repo / str(openapi or '')
        ok = bool(openapi) and str(openapi).replace('\\', '/').startswith('input/contracts/') and path.is_file()
        checks['openapi'] = 'ok' if ok else 'missing'
        if not ok:
            blockers.append({'check': 'openapi', 'kind': 'invalid input', 'detail': f'OpenAPI not found under input/contracts: {openapi!r}'})
    else:
        checks['openapi'] = 'not-applicable' if mode in ('sparx-only', None) else 'unknown'
    source = inputs.get('sparxSource')
    if source is not None and source not in ('export', 'webea'):
        blockers.append({'check': 'sparxSource', 'kind': 'invalid input', 'detail': f'inputs.sparxSource must be export|webea, got {source!r}'})
    elif source == 'webea':
        from webea_generation import workspace_source
        try:
            checks['sparx'] = workspace_source(ws.repo, ws.service, inputs)
            checks['sparxSource'] = 'webea-snapshot'
        except (ValueError, OSError, KeyError, TypeError, AttributeError) as error:
            checks['sparx'] = 'not-verified'
            blockers.append({'check': 'sparxSource', 'kind': 'invalid input', 'detail': str(error)})
    elif source == 'export':
        checks['sparxSource'] = 'export'
    if source != 'webea' and inputs.get('sparx'):
        try:
            checks['sparx'] = wsm.resolve_sparx_root(ws.repo, inputs['sparx'])
        except wsm.WorkspaceError as error:
            blockers.append({'check': 'sparx', 'kind': 'invalid input', 'detail': str(error)})
    elif source != 'webea':
        checks['sparx'] = 'not-recorded'
    if not (state.get('archetype') or {}).get('path'):
        blockers.append({'check': 'archetype', 'kind': 'invalid input', 'detail': 'no archetype selected in the checkpoint (never defaulted)'})
    else:
        import lifecycle
        try:
            capability = lifecycle.capability_check(ws.repo, ws.service)
            checks['backend'] = 'supported' if capability['supported'] else 'unsupported'
            if not capability['supported']:
                blockers.append({'check': 'backend', 'kind': 'technical failure', 'detail': capability['reason']})
        except (ValueError, KeyError, TypeError, OSError) as error:
            blockers.append({'check': 'backend', 'kind': 'technical failure', 'detail': f'{type(error).__name__}: {error}'})
    if not blockers:
        if (ws.dir / 'sparx-target-authority.yml').is_file() or (ws.dir / 'sparx-spec.yml').is_file() or (ws.dir / 'service-spec.yml').is_file():
            try:
                result, _ = gate_evaluate(ws)
                checks['gate'] = result['status']
            except gate.GateError as error:
                checks['gate'] = error.status
        else:
            checks['gate'] = 'not-yet-applicable'
    if not blockers and checks['openapi'] != 'unknown':
        import capability_gap
        gap = capability_gap.report(ws.dir)
        checks['capabilityGap'] = capability_gap.summary(gap)
        if gap['gaps']:
            checks['capabilityGapDetail'] = [{'feature': g['feature'], 'detail': g['detail'], 'where': g['where'][:4]} for g in gap['gaps']]
    ok = not blockers
    _note_preflight(ws, ok, blockers, started, time.monotonic() - clock)
    return {'ok': ok, 'blockers': blockers, 'checks': checks}


def _note_preflight(ws, ok, blockers, started, seconds):
    cache = sc.StageCache(ws)
    fingerprint = sc.digest(blockers)
    entry = cache.note('preflight', 'preflight', ['preflight'], 'executed' if ok else 'failed', started, seconds, None, 'always checked')
    repeated = False
    try:
        def update(state):
            nonlocal repeated
            failure = state.get('failure') if isinstance(state.get('failure'), dict) else None
            if ok:
                if failure and failure.get('stage') == 'preflight':
                    state['failure'] = None
                return
            repeated = bool(failure and failure.get('fingerprint') == fingerprint)
            state['failure'] = {'stage': 'preflight', 'fingerprint': fingerprint, 'blockers': blockers,
                                'repeated': repeated, 'recordedAt': entry['endedAt']}
        ws._update_state(update)
    except Exception:
        pass
    return repeated


# ----------------------------------------------------------------------------------------------------------------------- replay
def _execute(ws, record):
    command = record['command']
    kind = command[0]
    if kind == 'run':
        done, outcome = run_stage(ws, ws.repo / command[1], command[2:])
        return done.returncode == 0, outcome, (done.stderr or '').strip()[-400:]
    if kind == 'materialize':
        flags = command[1:]
        done, outcome = materialize(ws, supported_only='--supported-only' in flags, dry_run='--dry-run' in flags, assemble='--no-assemble' not in flags)
        return done.returncode == 0, outcome, (done.stderr or '').strip()[-400:]
    if kind == 'validate':
        done, outcome = validate(ws)
        return done.returncode == 0, outcome, (done.stdout or '').strip()[-400:] if done.returncode else ''
    if kind == 'gate-evaluate':
        result, outcome = gate_evaluate(ws)
        return result['status'] == gate.CLEARED, outcome, '' if result['status'] == gate.CLEARED else f'gate {result["status"]}'
    if kind == 'gate-check':
        try:
            cache = sc.StageCache(ws)
            _, outcome = cache.call('consistency-gate', ['gate-check'], lambda: _strip(gate.check_cleared(ws.dir, ws.repo, ws.service)))
            return True, outcome, ''
        except gate.GateError as error:
            return False, 'failed', str(error)
    return False, 'failed', f'unknown recorded command {kind!r}'


def flow(ws) -> dict:
    """Preflight, then reuse or re-execute every recorded deterministic stage in order. Never runs Maven/tests/Checkstyle/JaCoCo."""
    since = sc.now()
    check = preflight(ws)
    report = {'service': ws.service, 'preflight': check, 'stages': [], 'status': None, 'nextAction': None}
    if not check['ok']:
        state = ws.state()
        repeated = bool((state.get('failure') or {}).get('repeated'))
        report.update(status='preflight-blocked', nextAction=('UNCHANGED technical failure: do not retry until an input changes; ' if repeated else '')
                      + '; '.join(b['detail'] for b in check['blockers']))
        return _finish(ws, report, since)
    cache = sc.StageCache(ws)
    records = cache.records()
    if check['checks'].get('sparxSource') == 'webea-snapshot':
        root = check['checks']['sparx']
        authority = gate.load(ws.dir / 'sparx-target-authority.yml') or {}
        if authority and (authority.get('target') or {}).get('sourceRoot') != root:
            report.update(status='needs-specialist', nextAction=f'WebEA capture changed; refresh authority and target evidence using {root}')
            return _finish(ws, report, since)
        view_prefix = root.rsplit('/', 1)[0] + '/'
        records = [record for record in records if not any(
            arg.startswith(view_prefix) and not (arg == root or arg.startswith(root + '/'))
            for arg in record['command']
        )]
    produced = {o for r in records for o in (r.get('outputs') or {})}
    if not records:
        report.update(status='no-recorded-stages', nextAction='run the pipeline stages through workspace_cli (run, gate-evaluate, materialize, validate); '
                      'they are recorded and later reused')
        return _finish(ws, report, since)
    upstream_changed, changed_any = [], []
    known = {}
    for r in records:
        known.update({k.split(':', 1)[1]: v for k, v in (r.get('inputs') or {}).items() if k.startswith('file:')})
    for r in records:
        known.update(r.get('outputs') or {})
    mapping = sc.PathMap(ws.repo, ws.dir)
    # A failed invocation later superseded by a successful run of the same stage/script is history, not a stage to replay.
    succeeded_after = set()
    superseded = set()
    for record in reversed(records):
        signature = (record['stage'], tuple(record['command'][:2]))
        if record.get('returncode') and signature in succeeded_after:
            superseded.add(record['key'])
        elif not record.get('returncode'):
            succeeded_after.add(signature)
    for record in records:
        if record['key'] in superseded:
            report['stages'].append({'stage': record['stage'], 'command': ' '.join(record['command'][:2]), 'outcome': 'skipped',
                                     'reason': 'failed invocation superseded by a later successful run of the same stage'})
            continue
        clock = time.monotonic()
        reason = sc.changed_entry(record, mapping, cache.code)
        if reason is None and not record.get('returncode') and not record['command'][0].startswith('gate'):
            sc.StageCache(ws).note(record['stage'], record['key'], record['command'], 'reused', sc.now(), time.monotonic() - clock, record, 'unchanged')
            report['stages'].append({'stage': record['stage'], 'command': ' '.join(record['command'][:2]), 'outcome': 'reused'})
            continue
        authored = sorted(k.split(':', 1)[1] for k in record.get('inputs') or {} if k.startswith('file:.factory/')
                          and k.split(':', 1)[1] not in produced and not k.split(':', 1)[1].startswith(HUMAN_OWNED)
                          and not k.endswith(sc.STATE_FILE))
        if upstream_changed and authored and reason is not None:
            report['stages'].append({'stage': record['stage'], 'command': ' '.join(record['command'][:2]), 'outcome': 'stopped', 'reason': reason})
            report.update(status='needs-specialist', nextAction=f'upstream outputs changed ({", ".join(upstream_changed[:5])}); have the owning specialist '
                          f'confirm/refresh {", ".join(authored[:5])} before {record["stage"]}')
            return _finish(ws, report, since)
        ok, outcome, detail = _execute(ws, record)
        after = (cache.load(record['key']) or {}).get('outputs') or {}
        produced |= set(after)
        changed_any += sorted(p for p, h in after.items() if known.get(p) != h)
        if record['stage'] in sc.ORDER and sc.ORDER.index(record['stage']) < sc.ORDER.index('consistency-gate'):
            # Source-derived evidence changed: specialist-authored semantic artifacts may now be stale. Post-gate outputs
            # (plan, reports) never invalidate them.
            upstream_changed += sorted(p for p, h in after.items() if known.get(p) != h)
        known.update(after)
        report['stages'].append({'stage': record['stage'], 'command': ' '.join(record['command'][:2]), 'outcome': outcome,
                                 **({'reason': reason} if reason else {}), **({'detail': detail} if detail else {})})
        if not ok:
            report.update(status='blocked' if record['command'][0].startswith('gate') else 'failed',
                          nextAction=('UNCHANGED technical failure: do not retry until an input changes. ' if outcome == 'failed-unchanged' else '') + detail)
            return _finish(ws, report, since)
    executed = [s for s in report['stages'] if s['outcome'] == 'executed']
    report.update(status='updated' if changed_any else 'current', changedOutputs=sorted(set(changed_any)) or None,
                  nextAction='downstream stages consumed the new outputs; report the changed files' if changed_any else None)
    if executed and not changed_any:
        report['note'] = f'{len(executed)} stage(s) re-executed after an input/code change and produced byte-identical outputs'
    return _finish(ws, report, since)


def _finish(ws, report, since):
    state = ws.state()
    report['timing'] = sc.summary(state, since=since)
    return report


def format_compact(report, timing) -> str:
    """One line when nothing changed; otherwise one line per non-reused stage plus blockers, gaps and the next action."""
    stages = report.get('stages') or []
    reused = sum(1 for s in stages if s['outcome'] == 'reused')
    unchanged = report['status'] == 'current' and stages and all(s['outcome'] in ('reused', 'skipped') for s in stages)
    lines = [f"{report['service']}: {report['status']} | {len(stages)} stages, {reused} reused, {timing.get('executed', 0)} executed, "
             f"{timing.get('totalSeconds', 0):.2f}s{' | nothing changed' if unchanged else ''}"]
    preflight = report.get('preflight') or {}
    checks = preflight.get('checks') or {}
    for blocker in preflight.get('blockers') or []:
        lines.append(f"  blocker {blocker['check']}: {blocker['detail']}")
    if checks.get('gate') and checks['gate'] != 'CLEARED':
        lines.append(f"  gate: {checks['gate']}")
    for gap in checks.get('capabilityGapDetail') or []:
        lines.append(f"  capability-gap {gap['feature']}: {gap['detail']} @ {'; '.join(gap['where'])}")
    for s in stages:
        if s['outcome'] not in ('reused', 'skipped'):
            lines.append(f"  {s['stage']}: {s['outcome']}{' - ' + s['reason'] if s.get('reason') else ''}{' - ' + s['detail'] if s.get('detail') else ''}")
    if report.get('nextAction'):
        lines.append(f"  next: {report['nextAction']}")
    return '\n'.join(lines)
