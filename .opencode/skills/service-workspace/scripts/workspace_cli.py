"""Command line for service workspaces, the consistency gate, migration, file protection and the sandbox runner.

  workspace_cli.py list
  workspace_cli.py resolve-sparx <path>                       (repo-relative Sparx export root: input/sparx/PROYECT, input/sparx or sparx)
  workspace_cli.py init <service>
  workspace_cli.py status <service>
  workspace_cli.py migrate-archive <service> <archive-dir>
  workspace_cli.py migrate-root
  workspace_cli.py flow <service>                             (FIRST command of every invocation: fail-fast preflight + gate currency +
                                                              content-hash reuse/re-execution of the recorded stages + timing summary)
  workspace_cli.py timings <service>                          (per-stage executed|reused counts and seconds of the latest executions)
  workspace_cli.py run <service> <script> [args...]           (existing pipeline scripts against the workspace; post-gate scripts need a cleared gate;
                                                              reused without executing when every consumed input and produced output is unchanged)
  workspace_cli.py gate-evaluate <service>                    (audit + gate; reused only when every consumed file is byte-identical)
  workspace_cli.py gate-resolve <service> <item-id> --disposition D --justification T --approved-by NAME [--scope S ...] [--decision ID]
  workspace_cli.py gate-authorize <service> --by NAME --statement "user words"
  workspace_cli.py gate-check <service>                       (exit 3 unless CLEARED)
  workspace_cli.py resume <service>                           (re-evaluates; a blocked service stays blocked)
  workspace_cli.py preflight <service>                        (read-only YAML feasibility; exit 4 unless all mandatory requirements supported)
  workspace_cli.py capability-check <service>                 (early read-only backend profile check, no gate required)
  workspace_cli.py question-triage <service> --input <file.yml> (workspace-relative issue list; routing only, never approval)
  workspace_cli.py materialize <service> [--supported-only] [--dry-run] [--no-assemble]   (deterministic FULL materializer; gate and file protection enforced inside;
                                                              writes only changed files, then one static validation; nothing at all when unchanged)
  workspace_cli.py validate <service>                         (generic validator + preventive lint once per output content; Checkstyle stays unverified)
  workspace_cli.py protect-check <service> --plan <implementation-plan.yml>   (exit 3 when manual content would be overwritten)
  workspace_cli.py protect-authorize <service> <relative-path> --by NAME --reason TEXT
  workspace_cli.py decision-request-create <service> --proposal <workspace-relative.yml>
  workspace_cli.py decision-request-list <service>
  workspace_cli.py decision-request-show <service> <request-id>
  workspace_cli.py decision-request-context <service> [--purpose PURPOSE | --request REQUEST_ID]
  workspace_cli.py decision-request-status <service> <request-id>
  workspace_cli.py decision-request-stale <service>
  workspace_cli.py set-sparx-alias <service> --sparx-name NAME --statement "verbatim user words" --recorded-by WHO
                                                              (explicit target/Sparx «Servicio» name alias; clears no gate, records no review)

Decision requests are proposals only. Legacy approval commands are retired;
use the separate manual review_cli.py. Model B does NOT close H-02.
"""
from pathlib import Path
import argparse
import json
import subprocess
import sys
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import consistency_gate as gate  # noqa: E402
import file_protection as fp  # noqa: E402
import migrate_legacy as mig  # noqa: E402
import workspace as wsm  # noqa: E402


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('list')
    sub.add_parser('resolve-sparx').add_argument('path')
    for name in ('init', 'status', 'gate-evaluate', 'gate-check', 'resume', 'preflight', 'capability-check', 'flow', 'timings', 'validate', 'sparx-source'):
        sub.add_parser(name).add_argument('service')
    qt = sub.add_parser('question-triage')
    qt.add_argument('service')
    qt.add_argument('--input', required=True)
    m = sub.add_parser('migrate-archive')
    m.add_argument('service')
    m.add_argument('archive')
    sub.add_parser('migrate-root')
    lc = sub.add_parser('lifecycle')
    lc.add_argument('service')
    r = sub.add_parser('run')
    r.add_argument('--runner-timeout', type=float, default=900,
                   help='Seconds for child execution (1..86400); place before service/script')
    r.add_argument('service')
    r.add_argument('script')
    r.add_argument('args', nargs=argparse.REMAINDER)
    g = sub.add_parser('gate-resolve')
    g.add_argument('service')
    g.add_argument('item')
    g.add_argument('--disposition', required=True, choices=gate.DISPOSITIONS)
    g.add_argument('--justification', required=True)
    g.add_argument('--approved-by', required=True)
    g.add_argument('--scope', action='append')
    g.add_argument('--decision')
    a = sub.add_parser('gate-authorize')
    a.add_argument('service')
    a.add_argument('--by', required=True)
    a.add_argument('--statement', required=True)
    mz = sub.add_parser('materialize')
    mz.add_argument('--no-assemble', action='store_true')
    mz.add_argument('service')
    mz.add_argument('--supported-only', action='store_true')
    mz.add_argument('--dry-run', action='store_true')
    pc = sub.add_parser('protect-check')
    pc.add_argument('service')
    pc.add_argument('--plan', type=Path, required=True)
    pa = sub.add_parser('protect-authorize')
    pa.add_argument('service')
    pa.add_argument('path')
    pa.add_argument('--by', required=True)
    pa.add_argument('--reason', required=True)
    al = sub.add_parser('set-sparx-alias')
    al.add_argument('service')
    al.add_argument('--sparx-name', required=True)
    al.add_argument('--statement', required=True)
    al.add_argument('--recorded-by', required=True)
    import decision_context as dc
    for name in ('decision-request-create', 'decision-request-prepare', 'decision-request-list', 'decision-request-show',
                 'decision-request-context', 'decision-request-status', 'decision-request-stale'):
        cmd = sub.add_parser(name)
        cmd.add_argument('service')
        if name == 'decision-request-create':
            cmd.add_argument('--proposal', required=True)
        if name == 'decision-request-prepare':
            cmd.add_argument('--kind', choices=('gate', 'historical', 'overwrite'), default='gate')
            cmd.add_argument('--decision')
            cmd.add_argument('--path')
        if name in ('decision-request-show', 'decision-request-status'):
            cmd.add_argument('request_id')
        if name == 'decision-request-context':
            choice = cmd.add_mutually_exclusive_group(required=True)
            choice.add_argument('--purpose', choices=dc.PURPOSES)
            choice.add_argument('--request')
    args = parser.parse_args(argv)
    repo = Path.cwd().resolve()
    try:
        if args.command == 'list':
            print(yaml.safe_dump(wsm.list_services(repo)))
            return 0
        if args.command == 'resolve-sparx':
            print(wsm.resolve_sparx_root(repo, args.path))
            return 0
        if args.command == 'migrate-root':
            print(yaml.safe_dump(mig.migrate_root_active(repo), allow_unicode=True))
            return 0
        ws = wsm.Workspace(repo, args.service)
        if args.command.startswith('decision-request-'):
            return decision_command(args, ws)
        if args.command == 'init':
            ws.ensure()
            (ws.dir / 'consistency').mkdir(exist_ok=True)
            ws.set_state(schemaVersion=1, status=ws.state().get('status', 'idle'))
            print(ws.dir)
        elif args.command in ('capability-check', 'question-triage'):
            import lifecycle
            from artifact_integrity import safe_path
            try:
                if args.command == 'capability-check':
                    out = lifecycle.capability_check(repo, args.service)
                    code = 0 if out['supported'] else 4
                else:
                    doc = lifecycle.gc.load_mapping(safe_path(ws.dir, args.input))
                    if not isinstance(doc.get('issues'), list) or not all(isinstance(i, dict) for i in doc['issues']):
                        raise ValueError('issues must be a list of mappings')
                    out = lifecycle.triage(doc['issues'])
                    code = 0
            except (ValueError, KeyError, TypeError, OSError) as error:
                print(f'workspace_cli: technical-check: {error}', file=sys.stderr)
                return 4
            print(yaml.safe_dump(out, allow_unicode=True, sort_keys=False))
            return code
        elif args.command == 'lifecycle':
            import lifecycle
            state = ws.state()
            path = (state.get('archetype') or {}).get('path')
            out = {'service': lifecycle.service_lifecycle(repo, args.service, gate)}
            if path:
                out['archetype'] = lifecycle.archetype_lifecycle(repo, path)
            print(yaml.safe_dump(out, allow_unicode=True, sort_keys=False))
        elif args.command == 'status':
            print(yaml.safe_dump({'workspace': ws.dir.relative_to(repo).as_posix(), 'state': ws.state(), 'gate': gate.load(gate.paths(ws.dir)['gate'])}, allow_unicode=True, sort_keys=False))
        elif args.command == 'sparx-source':
            inputs = ws.state().get('inputs') or {}
            if inputs.get('sparxSource') == 'webea':
                from webea_generation import workspace_source
                try:
                    print(workspace_source(repo, ws.service, inputs))
                except (ValueError, OSError, KeyError, TypeError, AttributeError) as error:
                    raise wsm.WorkspaceError(str(error)) from error
            else:
                print(wsm.resolve_sparx_root(repo, inputs.get('sparx') or ''))
        elif args.command == 'migrate-archive':
            print(yaml.safe_dump(mig.migrate_archived_run(repo, Path(args.archive), args.service)))
        elif args.command == 'run':
            import stage_flow
            done, outcome = stage_flow.run_stage(ws, Path(args.script), args.args, timeout=args.runner_timeout)
            _emit(sys.stdout, done.stdout)
            _emit(sys.stderr, done.stderr)
            if outcome != 'executed':
                print(f'workspace_cli: stage {outcome} (content-hash match; nothing executed)', file=sys.stderr)
            return done.returncode
        elif args.command == 'gate-evaluate':
            import stage_flow
            result, _ = stage_flow.gate_evaluate(ws)
            print(yaml.safe_dump({k: result[k] for k in ('status', 'counts', 'evaluationHash')} | {'blocking': [{k: i[k] for k in ('id', 'category', 'element')} for i in result['blocking']], 'topics': result['topics'], 'coveredByDecision': [{'id': i['id'], 'decision': i['coveredBy']['decisionId']} for i in result['coveredByDecision']], 'coverageProblems': result['coverageProblems']}, allow_unicode=True, sort_keys=False))
            return 0 if result['status'] == gate.CLEARED else 3
        elif args.command == 'gate-resolve':
            entry = gate.record_resolution(ws.dir, repo, ws.service, args.item, args.disposition, args.justification, args.approved_by, args.scope, args.decision)
            print(yaml.safe_dump(entry, allow_unicode=True))
        elif args.command == 'gate-authorize':
            print(yaml.safe_dump(gate.authorize(ws.dir, repo, ws.service, args.by, args.statement), allow_unicode=True))
            ws.refresh_gate()
        elif args.command == 'gate-check':
            import stage_flow
            stage_flow.gate_check(ws)
            print('CLEARED')
        elif args.command == 'resume':
            import stage_flow
            result = ws.resume(lambda: stage_flow.sc.StageCache(ws).call('consistency-gate', ['gate-evaluate'],
                                                                         lambda: gate.evaluate(ws.dir, ws.repo, ws.service))[0])
            print(json.dumps({'resumable': result['resumable'], 'status': result['gate']['status']}))
            return 0 if result['resumable'] else 3
        elif args.command == 'flow':
            import stage_flow
            report = stage_flow.flow(ws)
            timing = report.pop('timing')
            _emit(sys.stdout, stage_flow.format_compact(report, timing) + '\n')
            return 0 if report['status'] in ('current', 'updated') else 3 if report['status'] in ('blocked', 'needs-specialist') else 4
        elif args.command == 'timings':
            import stage_cache
            _emit(sys.stdout, stage_cache.format_summary(stage_cache.summary(ws.state())) + '\n')
        elif args.command == 'preflight':
            scripts = Path(__file__).resolve().parents[2] / 'materialize-full-service' / 'scripts'
            sys.path.insert(0, str(scripts))
            import full_materializer  # initializes shared backend imports
            import feasibility_preflight
            report = feasibility_preflight.evaluate(repo, args.service)
            print(yaml.safe_dump(report, allow_unicode=True, sort_keys=False))
            return 0 if report['feasible'] else 4
        elif args.command == 'materialize':
            import stage_flow
            done, outcome = stage_flow.materialize(ws, supported_only=args.supported_only, dry_run=args.dry_run, assemble=not getattr(args, 'no_assemble', False))
            _emit(sys.stdout, done.stdout)
            _emit(sys.stderr, done.stderr)
            if outcome != 'executed':
                print(f'workspace_cli: materialization {outcome} (plan/spec/parameters/archetype/output unchanged; nothing written)', file=sys.stderr)
            if done.returncode != 0 or args.dry_run:
                return done.returncode
            checked, checked_outcome = stage_flow.validate(ws)
            _emit(sys.stdout, f'static-validation: {checked_outcome} exit={checked.returncode}\n')
            if checked.returncode != 0:
                _emit(sys.stderr, checked.stdout[-4000:] + checked.stderr[-2000:])
            return checked.returncode
        elif args.command == 'validate':
            import stage_flow
            done, outcome = stage_flow.validate(ws)
            _emit(sys.stdout, done.stdout)
            _emit(sys.stderr, done.stderr)
            if outcome != 'executed':
                print(f'workspace_cli: static validation {outcome} (output and inputs unchanged)', file=sys.stderr)
            return done.returncode
        elif args.command == 'protect-check':
            plan = yaml.safe_load(args.plan.read_bytes())
            out_dir = repo / plan['service']['outputDirectory']
            decisions = fp.evaluate(out_dir, [{'path': f['path'], 'action': f['action']} for f in plan['files']['generate']], ws.dir)
            blocked = fp.blocked(decisions)
            print(yaml.safe_dump({'blocked': [{k: d[k] for k in ('path', 'state', 'reason')} for d in blocked], 'excludedUntouched': sum(d['decision'] == 'skip-excluded' for d in decisions)}, allow_unicode=True))
            return 3 if blocked else 0
        elif args.command == 'protect-authorize':
            out_dir = repo / (ws.state().get('outputDirectory') or f'output/{ws.service}')
            print(yaml.safe_dump(fp.authorize_overwrite(out_dir, args.path, ws.dir, args.by, args.reason), allow_unicode=True))
        elif args.command == 'set-sparx-alias':
            import service_identity
            try:
                state = service_identity.record(ws, args.sparx_name, args.statement, args.recorded_by, service_identity.load_authority(ws.dir))
            except service_identity.AliasError as error:
                print(f'workspace_cli: AliasError: {error}', file=sys.stderr)
                return 3
            inputs = state['inputs']
            print(yaml.safe_dump({'service': ws.service, service_identity.ALIAS: inputs[service_identity.ALIAS],
                                  service_identity.PROVENANCE: inputs[service_identity.PROVENANCE]}, allow_unicode=True, sort_keys=False))
        return 0
    except subprocess.TimeoutExpired:
        print('workspace_cli: pipeline script timed out; inspect run metadata before retrying', file=sys.stderr)
        return 124
    except (gate.GateError, wsm.WorkspaceError, mig.MigrationError, fp.ProtectedFileError) as error:
        print(f'workspace_cli: {type(error).__name__}: {error}', file=sys.stderr)
        return 3


def _emit(stream, text):
    if not text:
        return
    try:
        stream.write(text)
    except UnicodeEncodeError:
        stream.flush()
        stream.buffer.write(text.encode('utf-8', errors='replace'))
    stream.flush()


def decision_command(args, ws):
    """Proposal-only CLI branch; intentionally never refreshes gate/checkpoint."""
    import decision_context as dc
    import decision_requests as dr
    from artifact_integrity import safe_path, protected
    from generation_context import load_mapping
    try:
        command = args.command.removeprefix('decision-request-')
        code = 0
        if command == 'prepare':
            import review_proposals
            out = review_proposals.prepare(ws.repo, ws.service, args.kind, decision_id=args.decision, path=args.path)
        elif command == 'create':
            if protected(args.proposal):
                raise dc.DecisionError('protected-proposal-path')
            proposal = load_mapping(safe_path(ws.dir, args.proposal))
            out = dr.create(ws.repo, ws.service, proposal)
        elif command in ('list', 'stale'):
            out = dr.list_requests(ws.repo, ws.service, stale_only=command == 'stale')
        elif command == 'show':
            out = dr.read(ws.repo, ws.service, args.request_id)
        elif command == 'status':
            out = dr.status(ws.repo, ws.service, args.request_id)
            code = 0 if out['validity'] == 'current' else 4
        elif args.request:
            out = dr.read(ws.repo, ws.service, args.request)['context']
        else:
            out = dc.build(ws.repo, ws.service, args.purpose)
        print(yaml.safe_dump(out, sort_keys=True, allow_unicode=True, width=100))
        return code
    except (ValueError, OSError, TypeError, KeyError, AttributeError, RecursionError, yaml.YAMLError) as error:
        print(f'decision-request: {type(error).__name__}: {error}', file=sys.stderr)
        return 3


if __name__ == '__main__':
    sys.exit(main())
