"""Generic validator of a generated service, driven by its implementation plan (no fixed class names or counts).

Checks: expected inventory vs disk, unplanned Java, manifest integrity (rows, hashes, tree hash, input hashes), Java structure (package vs path,
type name vs file, imports), planned JPA/Spring components, corporate logging components, correspondence with the approved spec/decisions
(inactive operations never generated), and that no Java exists while the consistency gate is not cleared. It also embeds the preventive style
lint but NEVER states the official Checkstyle gate as passed: that stays `unverified` until maven-checkstyle-plugin runs.
`application*.properties` is never read, hashed or reported.
"""
from pathlib import Path
import argparse
import hashlib
import re
import sys
import yaml

HERE = Path(__file__).resolve().parent
SKILLS = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(SKILLS / 'service-workspace' / 'scripts'))
sys.path.insert(0, str(SKILLS / 'plan-service-implementation' / 'scripts'))
import consistency_gate as gate  # noqa: E402
import file_protection as fp  # noqa: E402
import style_lint  # noqa: E402
import test_support as ts  # noqa: E402
import validation_evidence as ve  # noqa: E402
import renderers as rd  # noqa: E402

MANIFEST = '.generation-manifest.yml'
REST_IR_PATTERN = 'rest-orchestration-ir'


def rest_orchestration_logging(plan: dict, out: Path, sources: dict) -> list[str]:
    """D-013 obligations of the rest-orchestration-ir backend, where request headers travel in the flow context instead of the service signature.

    Verified on the generated sources (not weakened): the RequestHeaders record carries the planned roles and is built in every controller
    entry point, the transaction prefix (`[txId] ` / `[SIN-TRANSACTION] `) is derived from it and passed with it in the FlowContext, the service
    logs every received body through ActivityLogger.logContenido with that prefix, the activity runner wraps steps in inicioActividad/finActividad,
    and every IR step activity is a ConstanApi constant used by its flow through the activity runner.
    """
    import rest_orchestration_ir_java as gj
    base = f'src/main/java/{plan["service"]["packagePath"]}/'
    problems = []

    def text_of(rel):
        if rel in sources:
            return sources[rel]
        path = out / rel
        return path.read_text(encoding='utf-8') if path.is_file() else None

    by_kind = {}
    for entry in plan['files']['generate']:
        by_kind.setdefault(entry['componentType'], []).append(entry['path'])
    ir = plan.get('restOrchestration') or {}
    operations = [op['operationId'] for op in ir.get('operations') or []]
    roles = [r for r in ('transactionId', 'userId', 'applicationName') if r in (ir.get('requestHeaders') or {})]
    records = [text_of(p) for p in by_kind.get('request-headers-model', [])]
    if not records or not all(t and 'record RequestHeaders(' in t and all(f'String {r}' in t for r in roles) for t in records):
        problems.append('RequestHeaders record with the planned roles is missing')
    logger = text_of(base + 'utils/ActivityLogger.java')
    if not logger or not all(m in logger for m in ('inicioActividad', 'finActividad', 'logContenido')):
        problems.append('archetype ActivityLogger (inicioActividad/finActividad/logContenido) is missing')
    context = text_of(base + 'orchestration/FlowContext.java')
    if not context or 'RequestHeaders requestHeaders()' not in context or 'String menTran()' not in context:
        problems.append('FlowContext does not carry RequestHeaders and the transaction prefix')
    for rel in by_kind.get('controller-implementation', []):
        t = text_of(rel) or ''
        entries = len(re.findall(r'new RequestHeaders\(', t))
        if entries < len(operations):
            problems.append(f'{rel}: RequestHeaders is not built in every operation entry ({entries}/{len(operations)})')
        if '"[SIN-TRANSACTION] "' not in t or ('transactionId' in roles and not re.search(r'"\["\s*\+\s*\w+\s*\+\s*"\] "', t)):
            problems.append(f'{rel}: transaction prefix [txId] / [SIN-TRANSACTION] is not derived from RequestHeaders')
        if len(re.findall(r'new FlowContext\([^;]*\brequestHeaders\b[^;]*\bmenTran\b', t)) < len(operations):
            problems.append(f'{rel}: RequestHeaders and the transaction prefix are not passed to every flow context')
    for rel in by_kind.get('application-service-implementation', []):
        t = text_of(rel) or ''
        logged = len(re.findall(r'ActivityLogger\.logContenido\(log,\s*ctx\.menTran\(\)', t))
        if logged < len(operations):
            problems.append(f'{rel}: request body is not logged with logContenido and the transaction prefix for every operation ({logged}/{len(operations)})')
    activities = text_of(base + 'orchestration/Activities.java')
    if not activities or 'ActivityLogger.inicioActividad(' not in activities or 'ActivityLogger.finActividad(' not in activities:
        problems.append('activity runner does not mark inicioActividad/finActividad')
    constants = text_of(base + 'utils/ConstanApi.java') or ''
    names = gj.Names(plan)

    def walk(steps):
        for step in steps or []:
            yield step
            yield from walk(step.get('then'))
            yield from walk(step.get('else'))
    for op in ir.get('operations') or []:
        flow = text_of(f'{base}orchestration/{names.flows[op["operationId"]]}.java') or ''
        for step in walk(op.get('steps')):
            if step.get('kind') == 'decision':
                continue
            name = f'ACT_{gj.constant(op["operationId"])}_{gj.constant(step["id"])}'
            if f'String {name} = {gj.rj.ascii_escape(gj.jstr(step["activity"]))};' not in constants:
                problems.append(f'ConstanApi lacks activity {name} = {step["activity"]!r}')
            if not re.search(rf'Activities\.(?:run|call)\(log,\s*menTran,\s*ConstanApi\.{name}\b', flow):
                problems.append(f'{op["operationId"]}: step {step["id"]} does not run inside its activity markers ({name})')
    return problems


def lint_cache(repo: Path, service: str) -> Path | None:
    """Per-file preventive-lint memo (content-hash keyed): only new or changed Java is linted again. None without a workspace."""
    workspace = Path(repo) / '.factory' / 'services' / service
    return workspace / 'stage-cache' / 'style-lint.json' if workspace.is_dir() else None


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def tree_hash(rows: dict) -> str:
    return sha(''.join(f'{p}\0{h}\n' for p, h in sorted(rows.items())).encode('utf-8'))


def java_structure(rel: str, text: str) -> list[str]:
    problems = []
    package = re.search(r'^\s*package\s+([\w.]+)\s*;', text, re.M)
    if not package:
        problems.append('missing package declaration')
    else:
        try:
            if package.group(1) != rd.package_of(rel):
                problems.append(f'package {package.group(1)} does not match the path')
        except rd.Unsupported:
            problems.append('java file outside src/main/java or src/test/java')
    stem = rel.rsplit('/', 1)[-1].removesuffix('.java')
    if not re.search(rf'\b(?:class|interface|record|enum|@interface)\s+{re.escape(stem)}\b', text):
        problems.append(f'no type named {stem}')
    code = '\n'.join(style_lint.strip_code(text.split('\n')))
    if code.count('{') != code.count('}'):
        problems.append('unbalanced braces')
    seen = set()
    for m in re.finditer(r'^\s*import\s+(?:static\s+)?([\w.]+)(\.\*)?\s*;', text, re.M):
        if m.group(2):
            problems.append('star import')
        elif m.group(1) in seen:
            problems.append(f'duplicate import {m.group(1)}')
        seen.add(m.group(1))
    return problems


def validate_typed_backend(repo: Path, service: str, backend) -> dict:
    """Generic checks for a service generated by a typed-model backend (no plan/spec): manifest integrity, Java structure, evidence/generator currency, gate."""
    ws, out = repo / '.factory' / 'services' / service, repo / 'output' / service
    violations, checks = [], {}

    def check(name, ok, detail=None):
        checks[name] = bool(ok)
        if not ok:
            violations.append({'check': name, 'detail': detail})

    manifest_path = out / MANIFEST
    manifest = yaml.safe_load(manifest_path.read_bytes()) if manifest_path.is_file() else None
    check('manifestPresent', manifest is not None, MANIFEST)
    rows = {r['path']: r for r in (manifest or {}).get('fileInventory') or []}
    java_on_disk = sorted(p.relative_to(out).as_posix() for sub in ('src/main/java', 'src/test/java') if (out / sub).is_dir() for p in (out / sub).rglob('*.java'))
    if manifest is not None:
        check('manifestComplete', manifest.get('complete') is True and not manifest.get('unsupportedComponents'), 'manifest is partial or lists unsupported components')
        mismatches = [p for p, r in rows.items() if not fp.is_excluded(p)
                      and (not (out / p).is_file() or sha((out / p).read_bytes()) != r['sha256'])]
        check('manifestRowsMatchDisk', not mismatches, mismatches[:10])
        check('manifestTreeHash', manifest.get('payloadTreeSha256') == tree_hash({p: r['sha256'] for p, r in rows.items()}))
        check('javaTrackedByManifest', all(p in rows for p in java_on_disk), [p for p in java_on_disk if p not in rows][:10])
        check('applicationPropertiesNotInInventory', not any(fp.is_excluded(p) for p in rows), [p for p in rows if fp.is_excluded(p)])
        inputs = manifest.get('inputs') or {}
        check('generatorCurrent', inputs.get('generatorSha256') == backend.generator_sha(), 'the typed generator changed after generation')
        check('evidenceCurrent', inputs.get('openapiSpecSha256') == sha((ws / 'openapi-spec.yml').read_bytes())
              and inputs.get('sparxEndpointDetailSha256') == sha((ws / 'sparx-authoritative-endpoint-detail.yml').read_bytes()), 'the workspace evidence changed after generation')
    problems = backend.verify_evidence(ws)
    check('typedModelMatchesEvidence', not problems, problems[:5])
    structure = {p: java_structure(p, (out / p).read_text(encoding='utf-8')) for p in java_on_disk}
    check('javaStructure', not any(structure.values()), {p: v for p, v in structure.items() if v})
    sources = {p: (out / p).read_text(encoding='utf-8') for p in java_on_disk}
    check('serviceUsesActivityLogger', any('ActivityLogger.' in t and 'RequestHeaders' in t for p, t in sources.items() if p.endswith('ServiceImpl.java')), 'service does not use ActivityLogger/RequestHeaders')
    check('everyGeneratedTestHasTests', all('@Test' in t for p, t in sources.items() if p.startswith('src/test/') and not p.endswith('ActivityLoggerTest.java')),
          [p for p, t in sources.items() if p.startswith('src/test/') and '@Test' not in t][:10])
    check('assumptionsRegisterPresent', (ws / 'assumptions-register.yml').is_file(), 'a complete generation records where every rule comes from')
    try:
        gate.check_cleared(ws, repo, service)
        gate_state = gate.CLEARED
    except gate.GateError as error:
        gate_state = error.status
    check('javaOnlyWhileGateCleared', gate_state == gate.CLEARED or not java_on_disk, f'{len(java_on_disk)} Java file(s) present while the gate is {gate_state}')
    try:
        preview = backend.materialize(repo, service, dry_run=True)
        check('payloadReproducible', not preview['written'], preview['written'][:10])
    except Exception as error:  # noqa: BLE001  (any failure of the dry run is a validation failure, never a crash)
        check('payloadReproducible', False, f'{type(error).__name__}: {error}')
    lint = style_lint.lint_project(out, cache_file=lint_cache(repo, service)) if out.is_dir() else None
    return {'status': 'passed' if not violations else 'failed', 'service': service, 'complete': bool(manifest and manifest.get('complete')), 'gate': gate_state, 'backend': 'typed-model',
            'checks': checks, 'violations': violations,
            'preventiveStyleLint': {k: lint[k] for k in ('preventiveResult', 'byRule', 'filesChecked')} if lint else None,
            'checkstyleOfficial': 'unverified', 'checkstyleNote': 'Selected baseline quality tool (D-014) unverified; the official gate needs Maven, which requires explicit authorization.',
            'validationScope': {'maven': 'not-executed', 'jacoco': 'not-verified'}, 'applicationPropertiesRead': False}


def validate(repo: Path, service: str) -> dict:
    repo = Path(repo).resolve()
    ws = repo / '.factory' / 'services' / service
    violations, checks = [], {}

    def check(name, ok, detail=None):
        checks[name] = bool(ok)
        if not ok:
            violations.append({'check': name, 'detail': detail})

    plan = yaml.safe_load((ws / 'implementation-plan.yml').read_bytes()) if (ws / 'implementation-plan.yml').is_file() else None
    if plan is None:
        import typed_backends
        typed = typed_backends.load(service)             # typed-model backends have no implementation plan; they get the manifest/structure subset
        if typed is not None:
            return validate_typed_backend(repo, service, typed)
    check('planPresent', plan is not None, 'implementation-plan.yml missing')
    if plan is None:
        return {'status': 'failed', 'checks': checks, 'violations': violations, 'checkstyleOfficial': 'unverified'}
    batch_profile = (plan.get('plan') or {}).get('profile') in ('batch-shell-jar-spring-xml-log4j-sftp-junit4', 'batch-shell-jar-spring-xml-log4j-rest-soap-sftp-junit4')
    rest_ir = (plan.get('plan') or {}).get('pattern') == REST_IR_PATTERN
    from generation_context import resolve_context
    from archetype_contract import normalize
    expected_output = f'output/{service}'
    try:
        context = resolve_context(repo, service=service)
        expected_output = context.output.as_posix()
        contract = normalize(yaml.safe_load((repo / context.archetype / 'archetype.yml').read_bytes()))
        checkstyle_applicability = contract['quality']['checkstyle']['applicability']
    except (ValueError, OSError) as error:
        check('archetypeContract', False, str(error))
        checkstyle_applicability = 'unknown'
    out = repo / plan['service']['outputDirectory']
    check('outputDirectoryBelongsToService', (plan['service']['outputDirectory'] == expected_output or (plan.get('plan', {}).get('profile', '').startswith('batch-shell') and plan['service']['outputDirectory'].startswith('output/') and '/' not in plan['service']['outputDirectory'][7:])) and out.is_dir(), plan['service']['outputDirectory'])
    planned = {f['path']: f for f in plan['files']['generate']}
    manifest_path = out / MANIFEST
    manifest = yaml.safe_load(manifest_path.read_bytes()) if manifest_path.is_file() else None
    check('manifestPresent', manifest is not None, MANIFEST)
    partial = bool(manifest) and manifest.get('complete') is False
    rows = {r['path']: r for r in (manifest or {}).get('fileInventory') or []}
    # inventory: files the plan creates/updates must exist (all of them unless the run was declared partial)
    expected = [p for p, f in planned.items() if f['action'] in ('create', 'update') and p != MANIFEST and not fp.is_excluded(p)]
    if partial:
        unsupported = {u['path'] for u in manifest.get('unsupportedComponents') or []}
        expected = [p for p in expected if p not in unsupported]
        check('partialRunDeclaresUnsupported', bool(unsupported), 'partial manifest without unsupported components')
    missing = [p for p in expected if not (out / p).is_file()]
    check('plannedFilesPresent', not missing, missing[:10])
    java_on_disk = sorted(p.relative_to(out).as_posix() for sub in ('src/main/java', 'src/test/java') if (out / sub).is_dir() for p in (out / sub).rglob('*.java'))
    unplanned = [p for p in java_on_disk if p not in planned and p not in rows]
    check('noUnplannedJava', not unplanned, unplanned[:10])
    # manifest integrity
    if manifest is not None:
        check('manifestRowsMatchDisk', all((out / p).is_file() and sha((out / p).read_bytes()) == r['sha256'] for p, r in rows.items() if not fp.is_excluded(p)),
              [p for p, r in rows.items() if not (out / p).is_file() or sha((out / p).read_bytes()) != r['sha256']][:10])
        check('manifestTreeHash', manifest.get('payloadTreeSha256') == tree_hash({p: r['sha256'] for p, r in rows.items()}))
        plan_file, spec_file = ws / 'implementation-plan.yml', ws / 'service-spec.yml'
        inputs = manifest.get('inputs') or {}
        check('manifestInputsCurrent', inputs.get('implementationPlanSha256') == sha(plan_file.read_bytes()) and spec_file.is_file()
              and inputs.get('serviceSpecSha256') == sha(spec_file.read_bytes()), 'the plan or spec changed after generation')
        check('javaTrackedByManifest', all(p in rows for p in java_on_disk if p in planned and planned[p]['action'] != 'retain'), [p for p in java_on_disk if p in planned and p not in rows][:10])
    # structure of each generated Java file
    sources = {p: (out / p).read_text(encoding='utf-8') for p in java_on_disk}
    problems = {p: java_structure(p, text) for p, text in sources.items()}
    check('javaStructure', not any(problems.values()), {p: v for p, v in problems.items() if v})
    # planned components
    for path, entry in planned.items():
        kind, text = entry['componentType'], sources.get(path)
        if text is None or fp.is_excluded(path):
            continue
        if kind == 'jpa-entity':
            model = plan['persistenceModel']
            ok = '@Entity' in text and f'@Table(name = "{model["table"]}")' in text and all(f'@Column(name = "{f["physicalColumn"]}")' in text and f' {f["property"]};' in text for f in model['fields'])
            ok = ok and text.count('@Id') == 1
            check(f'jpaEntity:{path}', ok, 'entity does not match the planned table and columns')
        elif kind == 'spring-data-jpa-repository':
            check(f'jpaRepository:{path}', 'JpaRepository<' in text and plan['persistenceModel']['entityClass'] in text, 'repository does not extend JpaRepository of the planned entity')
        elif kind == 'activity-constants':
            wanted = [c['constant'] for c in (entry.get('activityConstants') or [])]
            check(f'activityConstants:{path}', all(f'String {c} =' in text for c in wanted), [c for c in wanted if f'String {c} =' not in text])
        elif kind == 'archetype-activity-logger':
            check(f'activityLogger:{path}', all(m in text for m in ('inicioActividad', 'finActividad', 'logContenido')), 'ActivityLogger lacks its corporate methods')
        elif kind == 'request-headers-model':
            check(f'requestHeaders:{path}', 'record ' in text and all(f'String {c}' in text for c in entry.get('components') or []), 'RequestHeaders components differ from the plan')
        elif kind == 'application-service-implementation':
            if rest_ir:
                problems = rest_orchestration_logging(plan, out, sources)
                check(f'serviceLogging:{path}', not problems, problems[:10])
            else:
                check(f'serviceLogging:{path}', 'ActivityLogger.' in text and 'RequestHeaders' in text, 'service does not use ActivityLogger/RequestHeaders')
        elif kind == 'controller-implementation':
            ops = [o['operationId'] for o in (plan.get('api') or {}).get('operations') or []]
            check(f'controllerOperations:{path}', all(f' {o}(' in text for o in ops), [o for o in ops if f' {o}(' not in text])
    if manifest is not None and manifest.get('complete'):
        check('assumptionsRegisterPresent', (ws / 'assumptions-register.yml').is_file(), 'a complete generation records where every rule comes from')
    validation_scope = {}
    generated_tests = [path for path, entry in planned.items() if entry['componentType'] in ('unit-mapping-persistence-test', 'controller-contract-test', 'activity-logging-test')
                       + (('rest-orchestration-test',) if rest_ir else ()) and (out / path).is_file()]
    if generated_tests:
        trace, scope = ws / 'tests-traceability.yml', ws / 'coverage-scope.yml'
        check('testRegistersPresent', trace.is_file() and scope.is_file(), 'generated tests need tests-traceability.yml and coverage-scope.yml')
        check('everyGeneratedTestHasTests', all('@Test' in (out / path).read_text(encoding='utf-8') for path in generated_tests), [p for p in generated_tests if '@Test' not in (out / p).read_text(encoding='utf-8')])
        if trace.is_file() and scope.is_file():
            register = yaml.safe_load(trace.read_bytes()) or {}
            names = {f'{Path(p).stem}#{m}' for p in generated_tests for m in re.findall(r'void (\w+)\(\)', (out / p).read_text(encoding='utf-8'))}
            referenced = {t for r in register.get('rules', []) if r.get('status') == 'covered' for t in r.get('tests', [])}
            check('traceabilityPointsToExistingTests', referenced <= names, sorted(referenced - names)[:10])
            check('uncoveredRulesHaveReasons', all(r.get('reason') for r in register.get('rules', []) if r.get('status') == 'uncovered'), 'uncovered rule without a reason')
            scope_data = yaml.safe_load(scope.read_bytes()) or {}
            tools = scope_data.get('tools') or {}
            old = yaml.safe_load((ws / ts.EVIDENCE).read_bytes()) if (ws / ts.EVIDENCE).is_file() else None
            official = yaml.safe_load((ws / ts.OFFICIAL).read_bytes()) if (ws / ts.OFFICIAL).is_file() else None
            expected = ts.tool_status(old, ve.project_hash(out)[0], scope_data.get('threshold') or {}, official)
            diverging = sorted(k for k in expected if (tools.get(k) or {}).get('status') != expected[k]['status'])
            check('toolStatusesAreHonest', not diverging, f'coverage-scope tool states {diverging} do not match the recorded evidence for the current project tree (no evidence = not-executed/unverified/not-verified; changed project = stale)')
            check('coverageNeverClaimed', scope_data.get('status') == ts.scope_status(expected)[0], 'coverage-scope status must be not-verified unless a fresh Maven build recorded JaCoCo as passed')
            validation_scope.update({'tools': tools, 'pendingTests': scope_data.get('pendingTests'), 'limitations': scope_data.get('limitations'), 'packages': scope_data.get('packages'),
                                     'rules': {k: scope_data['rules'][k] for k in ('covered', 'uncovered')} if scope_data.get('rules') else None, 'componentsWithGeneratedTests': scope_data.get('componentsWithGeneratedTests')})
    # correspondence with approved specification / decisions: inactive operations are never generated
    inactive = [o for o in (plan.get('api') or {}).get('inactiveOperationsExcluded') or []]
    decisions = (yaml.safe_load((ws / 'sparx-reviewed-decisions.yml').read_bytes()) or {}).get('decisions') if (ws / 'sparx-reviewed-decisions.yml').is_file() else []
    if decisions:
        import decision_reviews
        try:
            decisions = list(decision_reviews.approved_decisions(repo, service).values())
        except (ValueError, OSError, KeyError, TypeError) as error:
            check('humanDecisionsCurrentlyReviewed', False, str(error))
            decisions = []
    for d in decisions or []:
        t = d.get('target') or {}
        if t.get('disposition') == 'inactive' and t.get('path'):
            inactive.append({'method': t.get('method'), 'path': t['path']})
    def exposes(o, text):
        verb = str(o.get('method') or '').capitalize()
        if verb:      # the same path may be served by another, active method: look for the mapping of THIS method
            return re.search(rf'@{verb}Mapping\([^)]*"{re.escape(o["path"])}"', text) is not None
        return f'"{o["path"]}"' in text
    leaked = sorted({f'{o.get("method")} {o["path"]}' for o in inactive for text in sources.values() if o.get('path') and exposes(o, text)})
    check('inactiveOperationsNotGenerated', not leaked, leaked)
    # generation only exists behind a cleared gate
    gate_state = None
    try:
        gate.check_cleared(ws, repo, service)
        gate_state = gate.CLEARED
    except gate.GateError as error:
        gate_state = error.status
    check('javaOnlyWhileGateCleared', gate_state == gate.CLEARED or not java_on_disk, f'{len(java_on_disk)} Java file(s) present while the gate is {gate_state}')
    if batch_profile:
        import full_materializer as fm
        try:
            preview = fm.materialize(repo, service, dry_run=True)
            check('batchPlanAndPayloadCurrent', not preview['written'], preview['written'])
        except (fm.MaterializationError, gate.GateError, ValueError, OSError) as error:
            check('batchPlanAndPayloadCurrent', False, str(error))
        validation_scope = {'maven': 'not-executed', 'compilation': 'not-verified', 'tests': 'not-executed', 'jacoco': 'not-verified'}
    delivery_present = None
    try:
        import assemble_project as _ap
        arch_dir = repo / context.archetype
        required_delivery = _ap.required_delivery_files(arch_dir, arch_dir / 'template') if not batch_profile else []
        if required_delivery:
            absent = [r for r in required_delivery if not (out / r).is_file()]
            check('requiredDeliveryFilesPresent', not absent, absent)
            delivery_present = {r: (out / r).is_file() for r in required_delivery}
    except (NameError, OSError, ValueError, KeyError, ImportError):
        pass
    lint = style_lint.lint_project(out, cache_file=lint_cache(repo, service)) if out.is_dir() and checkstyle_applicability in ('required', 'present') else None
    status = 'passed' if not violations else 'failed'
    return {'status': status, 'service': service, 'complete': not partial, 'gate': gate_state, 'checks': checks, 'violations': violations,
            'preventiveStyleLint': {k: lint[k] for k in ('preventiveResult', 'byRule', 'filesChecked')} if lint else None,
            'checkstyleOfficial': 'not-applicable' if checkstyle_applicability == 'not-applicable' else 'unverified',
            'checkstyleNote': 'not-present-in-reference' if checkstyle_applicability == 'not-applicable' else 'Selected baseline quality tool unverified; execution requires explicit authorization.',
            'validationScope': validation_scope or None, 'applicationPropertiesRead': False, 'requiredDeliveryFiles': delivery_present}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('service')
    parser.add_argument('--write-report', action='store_true')
    args = parser.parse_args(argv)
    repo = Path.cwd().resolve()
    result = validate(repo, args.service)
    if args.write_report:
        (repo / '.factory' / 'services' / args.service / 'generated-service-validation.yml').write_text(yaml.safe_dump(result, sort_keys=False, allow_unicode=True, width=200), encoding='utf-8')
    print(yaml.safe_dump(result, sort_keys=False, allow_unicode=True, width=200))
    return 0 if result['status'] == 'passed' else 1


if __name__ == '__main__':
    sys.exit(main())
