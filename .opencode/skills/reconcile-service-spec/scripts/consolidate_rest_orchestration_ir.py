"""Consolidate the interpreted REST-orchestration IR into the reconciled service-spec (pattern `rest-orchestration-ir`).

Run through the sandbox runner (`workspace_cli.py run <service> <this script>`): `.factory/` is the service workspace. Inputs:
`.factory/service-spec.yml` (reconcile_specs.py output, sparx-only or OpenAPI contract) and `.factory/rest-orchestration-ir.yml` (written by the Sparx
interpretation with evidence). The IR is validated against the closed vocabulary, every evidence literal is grounded in its bound and hash-checked
target-local source, and the IR operations/headers/parameters must equal the reconciled contract exactly. Open IR items or a not strictly ready base
spec stay blockers (`readiness.functionalGenerationReady: false`); nothing is invented or defaulted. Requires a CLEARED consistency gate.
"""
from pathlib import Path
import copy
import hashlib
import sys

import yaml

SKILLS = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SKILLS / 'service-workspace' / 'scripts'))
sys.path.insert(0, str(SKILLS / 'plan-service-implementation' / 'scripts'))
import rest_orchestration_ir as irm  # noqa: E402

IR_FILE = 'rest-orchestration-ir.yml'
KEYS = ('pattern', 'restOrchestration', 'restOrchestrationSource')


class ConsolidationError(ValueError):
    pass


def sha(data):
    return hashlib.sha256(data).hexdigest()


def contract_shape(spec):
    """{(method, path): (operationId, header {name: required}, path names, query {name: required}, has body)} from the reconciled contract."""
    shapes = {}
    for op in spec.get('operations') or []:
        contract = op.get('contract') or {}
        params = contract.get('parameters') or {}
        headers = {str(p.get('name')).lower(): bool(p.get('required')) for p in params.get('header') or []}
        shapes[(op.get('method'), op.get('path'))] = (op.get('operationId'), headers, sorted(p.get('name') for p in params.get('path') or []),
                                                      {p.get('name'): bool(p.get('required')) for p in params.get('query') or []}, bool(contract.get('requestBody')))
    return shapes


def check_contract(ir, spec):
    problems = []
    shapes = contract_shape(spec)
    ir_ops = {(op['method'], op['path']): op for op in ir['operations']}
    if set(ir_ops) != set(shapes):
        problems.append(f'IR operations {sorted(ir_ops)} differ from the reconciled contract operations {sorted(shapes)}')
    headers = {h['name']: h['required'] for h in ir['headers']}
    for key, op in sorted(ir_ops.items()):
        if key not in shapes:
            continue
        operation_id, contract_headers, path_names, query, body = shapes[key]
        if op['operationId'] != operation_id:
            problems.append(f'{key}: IR operationId {op["operationId"]!r} differs from the contract {operation_id!r}')
        if contract_headers != headers:
            problems.append(f'{key}: IR headers {headers} differ from the contract headers {contract_headers}')
        params = op.get('parameters') or {}
        if sorted(params.get('path') or []) != path_names:
            problems.append(f'{key}: IR path parameters differ from the contract')
        if {q['name']: q['required'] for q in params.get('query') or []} != query:
            problems.append(f'{key}: IR query parameters differ from the contract')
        if (op['requestBody'] == 'json-object') != body:
            problems.append(f'{key}: IR requestBody differs from the contract')
    return problems


def consolidate(factory: Path, repo: Path):
    """(service-spec, ready, blockers) for the workspace `factory`; `repo` is the root that holds input/sparx."""
    state = yaml.safe_load((factory / 'service-generation-state.yml').read_bytes()) or {}
    service = state.get('targetService')
    spec_bytes = (factory / 'service-spec.yml').read_bytes()
    spec = yaml.safe_load(spec_bytes) or {}
    base = {k: v for k, v in spec.items() if k not in KEYS}
    base['readiness'] = {k: v for k, v in (spec.get('readiness') or {}).items() if k not in ('functionalGenerationReady', 'restOrchestrationBlockers')}
    if (base.get('service') or {}).get('name') != service:
        raise ConsolidationError('service-spec.yml does not belong to the checkpoint target service')
    ir_bytes = (factory / IR_FILE).read_bytes()
    try:
        ir = irm.validate(yaml.safe_load(ir_bytes))
    except irm.IRError as error:
        raise ConsolidationError(str(error)) from error
    if ir['service'] != service:
        raise ConsolidationError(f'IR service {ir["service"]!r} is not the target service {service!r}')
    attachments = factory / 'sparx-attachments.yml'
    if attachments.is_file():
        allowed = {b['path'] for b in (yaml.safe_load(attachments.read_bytes()) or {}).get('sourceBindings', [])}
        foreign = sorted(b['path'] for b in ir['sourceBindings'] if b['path'] not in allowed)
        if foreign:
            raise ConsolidationError(f'IR cites sources outside the target-local attachment closure: {foreign[:5]}')
    try:
        irm.verify_evidence(ir, repo)
    except irm.IRError as error:
        raise ConsolidationError(str(error)) from error
    problems = check_contract(ir, base)
    if problems:
        raise ConsolidationError('; '.join(problems))
    ready, blockers = irm.readiness(ir, base.get('readiness'))
    out = copy.deepcopy(base)
    out['pattern'] = irm.PATTERN
    out['restOrchestration'] = ir
    out['restOrchestrationSource'] = {'path': f'.factory/{IR_FILE}', 'sha256': sha(ir_bytes)}
    out['readiness'] = {**out['readiness'], 'functionalGenerationReady': ready, 'restOrchestrationBlockers': blockers}
    return out, ready, blockers


def main(argv=None) -> int:
    import gate_guard
    code = gate_guard.enforce()
    if code is not None:
        return code
    root = Path.cwd().resolve()
    from artifact_integrity import write_atomic
    try:
        spec, ready, blockers = consolidate(root / '.factory', root)
    except (ConsolidationError, KeyError, TypeError, OSError, yaml.YAMLError) as error:
        print(f'consolidate_rest_orchestration_ir.py: {type(error).__name__}: {error}', file=sys.stderr)
        return 2
    write_atomic(root / '.factory' / 'service-spec.yml', yaml.safe_dump(spec, sort_keys=False, allow_unicode=True, width=200).encode('utf-8'))
    print({'pattern': irm.PATTERN, 'operations': len(spec['restOrchestration']['operations']), 'functionalGenerationReady': ready, 'blockers': [b['id'] for b in blockers]})
    return 0 if ready else 2


if __name__ == '__main__':
    sys.exit(main())
