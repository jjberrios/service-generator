"""Deterministic materializer of the generic REST-orchestration backend (`plan.pattern: rest-orchestration-ir`, profile claro-spring-ms / legacy JPA baseline).

Selected by the SHAPE of the plan (its pattern and its closed `restOrchestration` IR), never by the service name. Reads ONLY the workspace plan (bound to
the workspace service-spec, generation parameters, planning input and archetype fingerprint) plus the archetype templates. Same controls as the other
backends: consistency gate recomputed by the caller, IR revalidated, assembly of the archetype technical files (POM baseline untouched, D-012; ActivityLogger
and ConstanApi from the archetype, D-013; checkstyle.xml shipped, D-014; application.properties only when absent, D-015), file protection, per-file guard
and a hashed manifest written last. No JPA entity/repository is generated (the IR declares no persistence; the D-011 baseline dependencies stay in the POM).
Same plan + archetype => identical bytes (UTF-8, LF, ASCII Java). IR 1.2 adds, only when declared, native SQL INSERT steps through the JPA EntityManager
(persistence/SqlWriter, no entity/repository), bounded expressions, explicit outbound headers and technical continuation of remote calls.
"""
from pathlib import Path
import hashlib
import sys
import yaml

HERE = Path(__file__).resolve().parent
SKILLS = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(SKILLS / 'service-workspace' / 'scripts'))
sys.path.insert(0, str(SKILLS / 'plan-service-implementation' / 'scripts'))
import assemble_project as ap  # noqa: E402
import file_protection as fp  # noqa: E402
import workspace as wsm  # noqa: E402
import build_implementation_plan as planner_base  # noqa: E402
import rest_orchestration_ir as irm  # noqa: E402
import rest_orchestration_ir_java as gj  # noqa: E402
import rest_orchestration_ir_tests as gt  # noqa: E402
import style_lint  # noqa: E402

PATTERN = irm.PATTERN
VERSION = 'rest-orchestration-ir-materializer-3'
MANIFEST = '.generation-manifest.yml'
MARKER = '    // ================= ACTIVIDADES (LOGS) ================='
GENERATOR_FILES = ['rest_orchestration_ir_java.py', 'rest_orchestration_ir_tests.py', 'rest_orchestration_ir_scenarios.py', 'rest_orchestration_ir_materializer.py',
                   'remote_orchestration_java.py']
PLAN_FILES = ['rest_orchestration_ir.py']


class Failure(RuntimeError):
    def __init__(self, kind, message, details=None):
        super().__init__(f'{kind}: {message}')
        self.kind, self.details = kind, details or {}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def is_pattern(plan):
    return isinstance(plan, dict) and isinstance(plan.get('plan'), dict) and plan['plan'].get('pattern') == PATTERN


def component_type(path):
    name = path.rsplit('/', 1)[-1]
    if path == gj.EXTERNAL_DOC:
        return 'external-configuration-documentation'
    if path.startswith('src/test/'):
        return 'rest-orchestration-test'
    if name == 'ExternalProperties.java':
        return 'external-configuration-properties'
    if '/controller/impl/' in path:
        return 'controller-implementation'
    if '/controller/' in path:
        return 'contract-api-interface'
    if '/service/impl/' in path:
        return 'application-service-implementation'
    if '/service/' in path:
        return 'application-service-contract'
    if name == 'GlobalExceptionHandler.java':
        return 'central-contract-error-advice'
    if name == 'ErrorCatalog.java':
        return 'error-catalogue'
    if name == 'RequestHeaders.java':
        return 'request-headers-model'
    if name.endswith('Flow.java'):
        return 'rest-orchestration-flow'
    return 'rest-orchestration-runtime'


def generate(plan):
    """Pure generation: ({relative path: text}, activity constants, coverage rows, uncovered rows)."""
    try:
        ir = irm.validate(plan.get('restOrchestration'))
    except irm.IRError as error:
        raise Failure('unsupported', str(error), {'unsupported': [{'path': 'implementation-plan.yml', 'componentType': 'restOrchestration', 'reason': p} for p in error.problems]}) from error
    plan = {**plan, 'restOrchestration': ir}
    main, constants = gj.build_main(plan)
    tests, cov, gaps = gt.build_tests(plan)
    overlap = set(main) & set(tests)
    if overlap:
        raise Failure('invalid-plan', f'duplicate generated paths {sorted(overlap)}')
    return {**main, **tests}, constants, cov, gaps


def load_plan(ws, repo):
    plan_file = ws.dir / 'implementation-plan.yml'
    if not plan_file.is_file():
        raise Failure('invalid-plan', 'the workspace has no implementation-plan.yml')
    raw = plan_file.read_bytes()
    plan = yaml.safe_load(raw)
    if not is_pattern(plan) or plan['plan'].get('mode') != 'full' or (plan.get('generation') or {}).get('functionalGenerationReady') is not True:
        raise Failure('invalid-plan', 'the plan is not a ready full rest-orchestration-ir plan')
    svc = plan.get('service') or {}
    if svc.get('name') != ws.service or svc.get('outputDirectory') != f'output/{ws.service}':
        raise Failure('invalid-plan', 'the plan belongs to another service or output directory')
    spec_file = ws.dir / 'service-spec.yml'
    if not spec_file.is_file() or plan['inputs']['serviceSpec']['artifactSha256'] != sha(spec_file.read_bytes()):
        raise Failure('stale-plan', 'the plan was not built from the current service-spec of this workspace')
    arch = plan['inputs']['archetype']
    root = repo / arch['path']
    if not root.is_dir() or planner_base.archetype_fingerprint(root) != arch['fingerprint']:
        raise Failure('stale-plan', 'the archetype differs from the one used for planning')
    for key, filename in (('generationParameters', 'generation-parameters.yml'), ('planningInput', 'full-planning-input.yml')):
        binding = plan['inputs'].get(key)
        artifact = ws.dir / filename
        if not isinstance(binding, dict) or not artifact.is_file() or binding.get('sha256') != sha(artifact.read_bytes()):
            raise Failure('stale-plan', f'{filename} is missing or changed since planning')
    params = yaml.safe_load((ws.dir / 'generation-parameters.yml').read_bytes())
    if params.get('version') != 2 or params.get('service') != ws.service or not isinstance(params.get('values'), dict) or params.get('unresolved'):
        raise Failure('invalid-plan', 'generation-parameters.yml must be version 2, belong to this service, contain values and carry no unresolved entry')
    spec = yaml.safe_load(spec_file.read_bytes())
    if spec.get('pattern') != PATTERN or spec.get('restOrchestration') != plan.get('restOrchestration'):
        raise Failure('stale-plan', 'the plan IR differs from the service-spec restOrchestration IR')
    if (spec.get('readiness') or {}).get('functionalGenerationReady') is not True:
        raise Failure('invalid-plan', 'the service-spec is not functionally ready; its rest-orchestration blockers stay open')
    return plan, raw, spec


def render(repo, ws, plan):
    out_dir = repo / plan['service']['outputDirectory']
    generated, constants, cov, gaps = generate(plan)
    planned = {f['path'] for f in plan['files']['generate']} - {MANIFEST}
    if planned != set(generated):
        raise Failure('invalid-plan', 'the planned file inventory differs from the generated components',
                      {'missing': sorted(planned - set(generated))[:10], 'unplanned': sorted(set(generated) - planned)[:10]})
    try:
        assembly = ap.render(plan, repo, ws.dir, out_dir)
    except ap.AssemblyError as error:
        raise Failure(error.kind, str(error).split(': ', 1)[-1], error.details) from error
    payload = {path: item['bytes'] for path, item in assembly['files'].items()}
    constants_path = f'src/main/java/{plan["service"]["packagePath"]}/utils/ConstanApi.java'
    if constants_path not in payload:
        raise Failure('invalid-plan', 'the archetype ConstanApi template was not assembled')
    text = payload[constants_path].decode('utf-8')
    if MARKER not in text:
        raise Failure('invalid-plan', 'ConstanApi has no ACTIVIDADES (LOGS) marker')
    payload[constants_path] = gj.rj.ascii_escape(text.replace(MARKER, MARKER + '\n' + gj.activity_constants(constants) + '\n', 1)).encode('utf-8')
    for path, content in generated.items():
        if path in payload:
            raise Failure('invalid-plan', f'{path}: duplicate generator and assembler ownership')
        payload[path] = content.encode('utf-8')
    if 'runtime_configmap_properties' not in assembly['report']['markerParameters']:
        add_property_placeholders(assembly, plan['restOrchestration'])
    return out_dir, assembly, payload, cov, gaps


def add_property_placeholders(assembly, ir):
    """D-015: placeholders of the IR external properties go ONLY into an application.properties the assembler creates (absent file); an existing one
    is never read or modified (its path is then listed as retained and the values are documented instead)."""
    props = ir.get('externalProperties') or []
    created = assembly.get('createOnly') or {}
    if not props or ap.EXAMPLE not in created:
        return
    text = created[ap.EXAMPLE].decode('utf-8').rstrip('\n')
    lines = ['', '# ===== Externalized service configuration (rest-orchestration IR externalProperties; values supplied at deployment) =====']
    lines += [f'{p["property"]}=${{{p["env"]}}}' for p in props]
    created[ap.EXAMPLE] = (text + '\n' + '\n'.join(lines) + '\n').encode('utf-8')


def external_configuration(ir, assembly):
    """Report rows of every value the deployment must supply (names and placeholders only, never values)."""
    created = ap.EXAMPLE in (assembly.get('createOnly') or {})
    mirrored = 'runtime_configmap_properties' in assembly['report']['markerParameters']
    status = ('placeholder-in-created-application.properties' if created else
              'missing-properties-added; existing-values-preserved' if mirrored else
              'not-written: application.properties exists and is never read or modified (D-015); provide it in the environment configuration')
    dependencies = [f'orchestration.dependencies.{gj.re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "-", d["id"]).lower()}.base-url (dependency {d["service"]})' for d in ir['dependencies']]
    if gj.uses_sql(ir) or gj.uses_select(ir):
        dependencies.append('spring.datasource.url / username / password (database of the IR sql-insert/sql-select steps; D-011 baseline datasource)')
    properties = [{'name': p['name'], 'property': p['property'], 'placeholder': gj.placeholder(p), 'env': p['env'], 'required': p['required'],
                   'evidence': p['evidence'], 'applicationProperties': status} for p in ir.get('externalProperties') or []]
    out = {'required': dependencies, 'note': 'Runtime values are supplied externally; generated configuration contains placeholders.'}
    if properties:
        out['properties'] = properties
        out['documentation'] = gj.EXTERNAL_DOC
    return out


def preventive_lint(repo, plan, payload):
    checkstyle = repo / plan['inputs']['archetype']['path'] / 'template' / 'src' / 'main' / 'resources' / 'checkstyle.xml'
    ignore = style_lint.ignored_numbers(checkstyle)
    findings = []
    for path, data in sorted(payload.items()):
        if path.endswith('.java'):
            findings += style_lint.lint_text(path, data.decode('utf-8'), ignore)
    return {'kind': 'preventive-style-lint', 'findings': len(findings), 'byRule': {r: sum(1 for f in findings if f['rule'] == r) for r in sorted({f['rule'] for f in findings})},
            'sample': findings[:20], 'checkstyleOfficial': 'not-verified'}


def _materialize_checked(repo, service, dry_run=False):
    from artifact_integrity import prepare, publish, protected, write_atomic, IntegrityError
    import test_support as ts
    repo = Path(repo).resolve()
    ws = wsm.Workspace(repo, service)
    plan, plan_bytes, spec = load_plan(ws, repo)
    out_dir, assembly, payload, cov, gaps = render(repo, ws, plan)
    try:
        to_write, unchanged = prepare(out_dir, ws.dir, payload)
    except fp.ProtectedFileError as error:
        raise Failure('protected-files', str(error), getattr(error, 'details', {})) from error
    except IntegrityError as error:
        raise Failure('invalid-plan', str(error)) from error
    previous = yaml.safe_load((out_dir / MANIFEST).read_bytes()) if (out_dir / MANIFEST).is_file() else {}
    rows = {r['path']: {k: v for k, v in r.items() if k != 'path'} for r in (previous or {}).get('fileInventory', []) if not protected(r['path']) and (out_dir / r['path']).is_file()}
    for path, data in payload.items():
        rows[path] = {'sha256': sha(data), 'action': 'create', 'componentType': 'project-assembly' if path in assembly['files'] else component_type(path)}
    tree = sha(''.join(f'{p}\0{r["sha256"]}\n' for p, r in sorted(rows.items())).encode('utf-8'))
    generator = sha(b''.join((HERE / name).read_bytes().replace(b'\r\n', b'\n') for name in GENERATOR_FILES)
                    + b''.join((SKILLS / 'plan-service-implementation' / 'scripts' / name).read_bytes().replace(b'\r\n', b'\n') for name in PLAN_FILES))
    manifest = {'schemaVersion': 1, 'materializer': VERSION, 'complete': True, 'service': service,
                'inputs': {'implementationPlanSha256': sha(plan_bytes), 'serviceSpecSha256': sha((ws.dir / 'service-spec.yml').read_bytes()), 'generatorSha256': generator,
                           'archetypeFingerprint': plan['inputs']['archetype']['fingerprint'], 'assembly': {'assembler': ap.VERSION, 'parametersSha256': assembly['report']['parametersSha256']}},
                'fileInventory': [{'path': p, **rows[p]} for p in sorted(rows)], 'unsupportedComponents': [], 'payloadTreeSha256': tree}
    manifest_bytes = yaml.safe_dump(manifest, sort_keys=False, allow_unicode=True, width=200).encode('utf-8')
    ir = plan['restOrchestration']
    report = {'schemaVersion': 1, 'materializer': VERSION, 'service': service, 'status': 'complete', 'written': sorted(to_write), 'unchanged': sorted(unchanged), 'unsupported': [],
              'payloadTreeSha256': tree, 'manifestSha256': sha(manifest_bytes), 'dryRun': dry_run, 'assembly': assembly['report'],
              'externalConfiguration': external_configuration(ir, assembly),
              'preventiveStyleLint': preventive_lint(repo, plan, payload),
              'verification': {'maven': 'not-executed', 'checkstyle': 'unverified', 'jacoco': 'not-verified', 'note': 'static generation only; no compilation, no remote calls, no deployment'}}
    if dry_run:
        return report
    publish(out_dir, ws.dir, payload, manifest_bytes)
    ap.apply_properties(out_dir, assembly)
    for rel, data in (assembly.get('createOnly') or {}).items():
        if not (out_dir / rel).exists():
            write_atomic(out_dir / rel, data)
    trace = gt.traceability(plan, cov, gaps)
    pom = out_dir / 'pom.xml'
    pom_text = pom.read_text(encoding='utf-8')
    tests = sorted({path.rsplit('/', 1)[-1][:-5] for path in payload if path.startswith('src/test/') and path.endswith('.java')})
    scope_plan = {**plan, 'files': {'generate': [{'path': p, 'componentType': r['componentType']} for p, r in sorted(rows.items())]}}
    evidence_file = ws.dir / ts.EVIDENCE
    evidence = yaml.safe_load(evidence_file.read_bytes()) if evidence_file.is_file() else None
    official_file = ws.dir / ts.OFFICIAL
    official = yaml.safe_load(official_file.read_bytes()) if official_file.is_file() else None
    scope = ts.coverage_scope(scope_plan, pom_text, cov, tests, trace, evidence, tree, official)
    write_atomic(ws.dir / 'tests-traceability.yml', yaml.safe_dump(trace, sort_keys=False, allow_unicode=True, width=200).encode('utf-8'))
    write_atomic(ws.dir / 'coverage-scope.yml', yaml.safe_dump(scope, sort_keys=False, allow_unicode=True, width=200).encode('utf-8'))
    register = {'schemaVersion': 1, 'service': service, 'kind': 'rest-orchestration-ir-assumptions',
                'assumptions': [{'id': a.get('id'), 'statement': a.get('statement'), 'status': 'assumption-not-confirmed-by-sources'} for a in plan.get('assumptions') or []],
                'unresolved': ir.get('unresolved') or []}
    if plan.get('limitations'):
        register['limitations'] = plan['limitations']
    write_atomic(ws.dir / 'assumptions-register.yml', yaml.safe_dump(register, sort_keys=False, allow_unicode=True, width=200).encode('utf-8'))
    write_atomic(ws.dir / 'materialization-report.yml', yaml.safe_dump(report, sort_keys=False, allow_unicode=True, width=200).encode('utf-8'))
    return report


def preflight(repo, service, plan, add):
    """Rows for the feasibility report: each operation, every planned component and the in-memory preview (nothing is written)."""
    import full_materializer as fm
    for op in (plan.get('restOrchestration') or {}).get('operations') or []:
        add(op.get('operationId'), 'operation', 'supported', 'rest-orchestration-ir pattern: closed declarative IR rendered step by step')
    try:
        report = _materialize_checked(repo, service, True)
    except Failure as error:
        raise fm.MaterializationError(error.kind, str(error).split(': ', 1)[-1], error.details) from error
    for path in sorted(report['written'] + report['unchanged']):
        add(path, 'component', 'supported', 'generated by rest_orchestration_ir_materializer (in-memory preview)')
    return report
