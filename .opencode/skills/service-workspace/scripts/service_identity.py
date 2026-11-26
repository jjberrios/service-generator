"""Explicit, evidence-bound alias between a target service name and its Sparx «Servicio» element name.

A workspace/target service (Maven artifact, output folder, checkpoint `targetService`) may be named differently from the Sparx
service element (for example target `dom-emission-cpe`, Sparx «Servicio» `emission-cpe`). The relation is NEVER inferred
(no fuzzy, case or prefix matching): it exists only when the checkpoint records

    inputs:
      sparxServiceName: <exact Sparx element name>
      sparxServiceNameProvenance:
        kind: explicit-user-instruction
        statement: <verbatim user words naming the target or the Sparx element>
        recordedBy: <who recorded it>
        sparxElement: {name: <alias>, guid: <element guid>, page: <element page>}

and the resolved target authority selects exactly that element (name, guid and page). Without the alias the authority
target name must equal the target service name exactly, as before. Recording the alias clears no gate and records no review.
"""
from pathlib import Path
import re

ALIAS = 'sparxServiceName'
PROVENANCE = 'sparxServiceNameProvenance'
KIND = 'explicit-user-instruction'
NAME = re.compile(r'^[A-Za-z][A-Za-z0-9]*(?:[-_.][A-Za-z0-9]+)*$')


class AliasError(ValueError):
    pass


def _require(condition, message):
    if not condition:
        raise AliasError(message)


def declared(state, service):
    """The validated explicit alias of `service`, or None when the checkpoint declares none."""
    inputs = (state or {}).get('inputs') or {}
    alias = inputs.get(ALIAS)
    if alias is None and PROVENANCE not in inputs:
        return None
    _require(isinstance(alias, str) and NAME.match(alias), f'inputs.{ALIAS} must be an exact Sparx element name')
    _require(alias != service, f'inputs.{ALIAS} equals the target service name; remove the redundant alias')
    provenance = inputs.get(PROVENANCE)
    _require(isinstance(provenance, dict) and provenance.get('kind') == KIND, f'inputs.{PROVENANCE}.kind must be {KIND}')
    statement = provenance.get('statement')
    _require(isinstance(statement, str) and statement.strip(), f'inputs.{PROVENANCE}.statement must hold the verbatim user instruction')
    lowered = statement.lower()
    _require(service.lower() in lowered or alias.lower() in lowered,
             'the recorded user statement names neither the target service nor the Sparx element')
    _require(isinstance(provenance.get('recordedBy'), str) and provenance['recordedBy'].strip(), f'inputs.{PROVENANCE}.recordedBy is required')
    element = provenance.get('sparxElement')
    _require(isinstance(element, dict) and element.get('name') == alias and element.get('guid') and element.get('page'),
             f'inputs.{PROVENANCE}.sparxElement must bind the alias to an exact Sparx element (name, guid, page)')
    return alias


def sparx_name(state, service):
    """Exact Sparx «Servicio» name expected for `service`: the explicit alias, else the service name itself."""
    return declared(state, service) or service


def selected_service_element(authority):
    selection = (authority or {}).get('selection') or {}
    branch_id = selection.get('authoritativeBranchRootId')
    for branch in (authority or {}).get('branches') or []:
        if branch.get('branchRootId') == branch_id:
            return branch.get('service') or {}
    return {}


def check_authority(state, service, authority):
    """Raise AliasError unless the authority target is the target service itself or its explicit, element-bound alias."""
    alias = declared(state, service)
    target = ((authority or {}).get('target') or {}).get('name')
    expected = alias or service
    _require(target == expected, f'Sparx authority target {target!r} differs from the expected exact name {expected!r}'
             + ('' if alias else f'; declare an explicit inputs.{ALIAS} alias only on a user instruction'))
    if alias:
        element = selected_service_element(authority)
        bound = state['inputs'][PROVENANCE]['sparxElement']
        _require(element.get('name') == alias and element.get('guid') == bound['guid'] and element.get('page') == bound['page'],
                 'the aliased Sparx element differs from the authoritative service element (name, guid or page)')
    return expected


def digest_fields(state, service):
    """Identity fields bound into gate evaluation hashes; empty without alias so existing hashes are unchanged."""
    alias = declared(state, service)
    return {ALIAS: alias, PROVENANCE: state['inputs'][PROVENANCE]} if alias else {}


def record(ws, alias, statement, recorded_by, authority):
    """Write only the alias and its provenance into the checkpoint of workspace `ws` (workspace.Workspace).

    The authority must already be resolved for the alias; nothing else (gate, reviews, phases) is changed."""
    service = ws.service
    _require(isinstance(authority, dict) and authority.get('kind') == 'sparx-target-authority', 'a resolved sparx-target-authority.yml is required')
    _require((authority.get('selection') or {}).get('status') == 'resolved', 'the Sparx target authority is not resolved')
    element = selected_service_element(authority)
    _require(((authority.get('target') or {}).get('name')) == alias and element.get('name') == alias,
             f'the resolved authority does not select a Sparx service element named exactly {alias!r}')
    provenance = {'kind': KIND, 'statement': statement, 'recordedBy': recorded_by,
                  'sparxElement': {'name': alias, 'guid': element.get('guid'), 'page': element.get('page')}}

    def update(state):
        inputs = dict(state.get('inputs') or {})
        inputs[ALIAS] = alias
        inputs[PROVENANCE] = provenance
        declared({'inputs': inputs}, service)
        state['inputs'] = inputs
    return ws._update_state(update)


def load_authority(ws_dir):
    import yaml
    path = Path(ws_dir) / 'sparx-target-authority.yml'
    return yaml.safe_load(path.read_bytes()) if path.is_file() else None
