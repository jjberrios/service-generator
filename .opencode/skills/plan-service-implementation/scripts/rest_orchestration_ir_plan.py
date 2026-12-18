"""Planner of the generic REST-orchestration backend: writes `full-planning-input.yml`, `generation-parameters.yml` and `implementation-plan.yml`
of a service workspace from its `service-spec.yml` (pattern `rest-orchestration-ir`, closed IR in `restOrchestration`) and an explicitly selected
claro-spring-ms archetype.

Usage (repository root):            python -B rest_orchestration_ir_plan.py <service> --archetype archetypes/claro-spring-ms/v1.0.1
Usage (sandbox runner, .factory/):  workspace_cli.py run <service> .opencode/skills/plan-service-implementation/scripts/rest_orchestration_ir_plan.py <service> --archetype ...
The planned inventory is exactly the set of files the deterministic materializer generates; the plan carries the validated IR so materialization never
rereads Sparx. Requires a CLEARED consistency gate and a functionally ready spec; it never edits the archetype and invents no behavior.
"""
from pathlib import Path
import argparse
import copy
import hashlib
import sys
import yaml

HERE = Path(__file__).resolve().parent
SKILLS = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(SKILLS / 'service-workspace' / 'scripts'))
sys.path.insert(0, str(SKILLS / 'materialize-full-service' / 'scripts'))
import build_implementation_plan as planner_base  # noqa: E402
import rest_orchestration_ir as irm  # noqa: E402

SUPPORTED_ARCHETYPES = ('claro-spring-ms',)
VALUES = {'application_log_level': 'INFO', 'corporate_logger_level': 'INFO', 'http_log_level': 'INFO', 'root_log_level': 'INFO', 'log_time_zone': 'UTC', 'java_version': '21', 'spring_boot_version': '3.4.1'}


class PlanningError(ValueError):
    pass


def sha(data):
    return hashlib.sha256(data).hexdigest()


def dump(doc):
    return yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=200).encode('utf-8')


def default_package(service):
    """D-008: com.claro.<normalized-service-identity>.support, hyphen components as package segments, no prefix removed."""
    import workspace as wsm
    parts = [p for p in wsm.technical_identifier(service).split('-') if p]
    return 'com.claro.' + '.'.join(parts) + '.support'


def build(ws_dir: Path, repo: Path, service: str, archetype: str):
    """(planning input, generation parameters, plan). Pure apart from reading the workspace spec and the archetype."""
    import rest_orchestration_ir_materializer as rim
    import workspace as wsm
    arch_root = repo / archetype
    manifest = yaml.safe_load((arch_root / 'archetype.yml').read_bytes()) or {}
    identity = manifest.get('archetype') or {}
    if identity.get('id') not in SUPPORTED_ARCHETYPES:
        raise PlanningError(f'the rest-orchestration-ir backend supports archetypes {SUPPORTED_ARCHETYPES}; {identity.get("id")!r} is unsupported')
    spec_bytes = (ws_dir / 'service-spec.yml').read_bytes()
    spec = yaml.safe_load(spec_bytes) or {}
    if spec.get('pattern') != irm.PATTERN or (spec.get('service') or {}).get('name') != service:
        raise PlanningError('service-spec.yml is not a rest-orchestration-ir specification of this service')
    ir = irm.validate(spec.get('restOrchestration'))
    if ir != spec['restOrchestration']:
        raise PlanningError('the service-spec IR is not normalized; reconsolidate it')
    if (spec.get('readiness') or {}).get('functionalGenerationReady') is not True:
        blockers = (spec.get('readiness') or {}).get('restOrchestrationBlockers') or []
        raise PlanningError('the specification is not ready for functional generation; open blockers: ' + ', '.join(str(b.get('id')) for b in blockers))
    fingerprint = planner_base.archetype_fingerprint(arch_root)
    package = (spec.get('service') or {}).get('package') or default_package(service)
    application_class = (spec.get('service') or {}).get('applicationClass') or (rim.gj.upper_camel(wsm.technical_identifier(service)) + 'Application')
    technical = wsm.technical_identifier(service)
    values = {'base_package': package, 'base_package_path': package.replace('.', '/'), 'group_id': package, 'project_version': '1.0.0-SNAPSHOT',
              'application_class': application_class, **VALUES, 'service_name': technical, 'artifact_id': technical}
    planning = {'version': 1, 'kind': 'full-planning-input', 'target': {'service': service, 'archetype': archetype, 'output_directory': f'output/{service}'},
                'pattern': irm.PATTERN, 'selection': 'plan shape: service-spec pattern rest-orchestration-ir with a valid closed IR (not the service name)'}
    params = {'version': 2, 'mode': 'full', 'service': service, 'values': values,
              'inputs': {'serviceSpec': {'sha256': sha(spec_bytes)}, 'archetype': {'path': archetype, 'fingerprint': fingerprint}},
              'readiness': {'functionalGenerationReady': True}, 'unresolved': [], 'validation': {'errors': []}}
    plan = {'plan': {'version': 3, 'mode': 'full', 'pattern': irm.PATTERN, 'patternVersion': ir['irVersion']},
            'service': {'name': service, 'package': package, 'packagePath': package.replace('.', '/'), 'groupId': package, 'projectVersion': '1.0.0-SNAPSHOT',
                        'javaVersion': '21', 'springBootVersion': '3.4.1', 'outputDirectory': f'output/{service}', 'applicationClass': application_class},
            'inputs': {'serviceSpec': {'path': f'.factory/services/{service}/service-spec.yml', 'artifactSha256': sha(spec_bytes)},
                       'archetype': {'path': archetype, 'fingerprint': fingerprint},
                       'generationParameters': {'path': f'.factory/services/{service}/generation-parameters.yml', 'sha256': sha(dump(params))},
                       'planningInput': {'path': f'.factory/services/{service}/full-planning-input.yml', 'sha256': sha(dump(planning))}},
            'generation': {'functionalGenerationReady': True, 'scope': 'full', 'unsupported': []},
            'readiness': {'deploymentGenerationAuthorized': False},
            'api': {'operations': [{'operationId': op['operationId'], 'method': op['method'], 'path': op['path'], 'actionKind': 'rest-orchestration-ir'}
                                   for op in ir['operations']]},
            'models': [], 'persistenceModel': {'storage': 'none', 'reason': 'the IR declares no persistence; every integration is a declared remote call (D-011 baseline dependencies kept, no entity/repository generated)'},
            'activityLogging': {'requestHeaders': {'roles': {r: ir['requestHeaders'][r] for r in irm.ROLES if r in ir['requestHeaders']}}},
            'technicalChoices': {'http-client': {'mechanism': 'Spring RestClient (spring-boot-starter-web baseline, no added dependency) with JSON trees; base URLs are mandatory external configuration',
                                                  'timeoutDefaultMs': 5000,
                                                  'justification': 'D-020: set connect and read timeouts separately via orchestration.dependencies.<id>.connect-timeout-seconds and .read-timeout-seconds; fixed static archetype values (D-030): 1 s and 3 s, not environment variables'},
                                 'cache': {'mechanism': 'process-local ConcurrentHashMap keyed by dependency, method, path and parameters; TTL and stale fallback only where the IR declares them'},
                                 'mavenAdditions': {'dependencies': [], 'note': 'no dependency beyond the approved POM baseline (D-012)'},
                                 'naming': {'basePackage': 'service-spec service.package when present, else D-008 com.claro.<identity>.support',
                                            'applicationClass': 'service-spec service.applicationClass when present, else UpperCamel(technical identifier) + Application (internal Java name)'}},
            'restOrchestration': copy.deepcopy(ir), 'assumptions': [{'id': a['id'], 'statement': a['statement']} for a in ir.get('assumptions') or []],
            'files': {'generate': []}}
    if ir.get('limitations'):
        plan['limitations'] = [{'id': item['id'], 'statement': item['statement'], 'status': 'documented-not-implemented'} for item in ir['limitations']]
    if rim.gj.uses_sql(ir) or rim.gj.uses_select(ir):
        steps = [s for op in ir['operations'] for s in rim.gj.walk_steps(op['steps'])]
        written, read = rim.gj.persistence_tables(steps)
        tables = sorted(written | read)
        verbs = '/'.join(verb.upper() for verb in ('insert', 'update', 'select') if any(s['kind'] == f'sql-{verb}' for s in steps))
        storage = 'native-sql-insert' if verbs == 'INSERT' else 'native-sql'
        components = ', '.join(component for component, used in (
            ('persistence/SqlWriter', rim.gj.uses_sql(ir)), ('persistence/SqlReader', rim.gj.uses_select(ir))) if used)
        plan['persistenceModel'] = {'storage': storage, 'tables': tables,
                                    'mechanism': f'JPA EntityManager native {verbs} ({components})' +
                                                 ' of the D-011 baseline (Spring Data JPA/Hibernate/Oracle/HikariCP); '
                                                 'no entity or repository; table/column identifiers and SYSDATE literally from the IR, values bound as parameters',
                                    'connection': 'spring.datasource.* external configuration of the archetype baseline (never read or written by the generator)',
                                    'conventionGap': {'decision': 'claro-spring-ms/1.0.1 D-027',
                                                      'statement': 'this backend renders SQL through EntityManager native queries built from the IR; the D-027 layout '
                                                                   '(Spring Data repositories with static named-parameter @Query, entities, records, mapper) is not rendered because the IR carries no entity or key metadata',
                                                      'status': 'documented-not-implemented'}}
        plan['technicalChoices']['persistence'] = {'mechanism': plan['persistenceModel']['mechanism'], 'transaction': 'one @Transactional statement per IR persistence step',
                                                   'mavenAdditions': 'none (spring-boot-starter-data-jpa and the Oracle driver are baseline, D-012)'}
    if ir.get('externalProperties'):
        plan['technicalChoices']['externalConfiguration'] = {
            'mechanism': '@Value constructor injection in configuration/ExternalProperties: ${<property>:${<ENV>}} (required) or ${<property>:${<ENV>:}} (optional); '
                         'values are supplied at deployment and never invented',
            'applicationProperties': 'placeholders <property>=${<ENV>} are appended only when application.properties is created by the generator (D-015); an existing file is never read or modified',
            'documentation': 'EXTERNAL-CONFIGURATION.md in the generated project and externalConfiguration in materialization-report.yml',
            'properties': [{k: p[k] for k in ('name', 'property', 'env', 'required')} for p in ir['externalProperties']]}
    generated, _, _, _ = rim.generate(copy.deepcopy(plan))
    plan['files']['generate'] = [{'path': path, 'action': 'create', 'componentType': rim.component_type(path), 'generationOrder': index, 'dependencies': []}
                                 for index, path in enumerate(sorted(generated))]
    plan['files']['generate'].append({'path': rim.MANIFEST, 'action': 'create', 'componentType': 'generation-provenance-manifest', 'generationOrder': len(generated), 'dependencies': []})
    return planning, params, plan


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('service')
    parser.add_argument('--archetype', required=True)
    args = parser.parse_args(argv)
    cwd = Path.cwd().resolve()
    import consistency_gate as gate
    import workspace as wsm
    from artifact_integrity import write_atomic
    state_file = cwd / '.factory' / 'service-generation-state.yml'
    sandbox = state_file.is_file() and (yaml.safe_load(state_file.read_bytes()) or {}).get('targetService') == args.service
    ws_dir = cwd / '.factory' if sandbox else wsm.Workspace(cwd, args.service).dir
    try:
        gate.check_cleared(ws_dir, cwd, args.service)
        planning, params, plan = build(ws_dir, cwd, args.service, args.archetype)
    except gate.GateError as error:
        print(f'GATE BLOCKED ({error.status}): {error}. No planning is allowed.', file=sys.stderr)
        return 3
    except (PlanningError, irm.IRError, KeyError, TypeError, OSError, yaml.YAMLError) as error:
        print(f'rest_orchestration_ir_plan.py: {type(error).__name__}: {error}', file=sys.stderr)
        return 2
    write_atomic(ws_dir / 'full-planning-input.yml', dump(planning))
    write_atomic(ws_dir / 'generation-parameters.yml', dump(params))
    write_atomic(ws_dir / 'implementation-plan.yml', dump(plan))
    if not sandbox:
        wsm.Workspace(cwd, args.service).set_state(archetype={'path': args.archetype})
    print({'pattern': irm.PATTERN, 'planned': len(plan['files']['generate']), 'archetype': args.archetype})
    return 0


if __name__ == '__main__':
    sys.exit(main())
