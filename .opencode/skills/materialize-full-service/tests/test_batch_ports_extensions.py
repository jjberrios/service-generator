"""ports-flow extensions (transforms, REST headers/path/response envelope): contract validation of a minimal IR."""
import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
for sub in ('plan-service-implementation', 'materialize-full-service', 'service-workspace'):
    sys.path.insert(0, str(ROOT / '.opencode' / 'skills' / sub / 'scripts'))

import batch_shell_contract as contract  # noqa: E402

HASH = 'a' * 64


def base():
    ev = ['b#texto de prueba']
    return {
        'version': 1, 'scope': 'ports-flow', 'properties': [], 'connections': [], 'steps': [],
        'sourceBindings': [{'id': 'b', 'path': 'input/sparx/x.htm', 'sha256': HASH}],
        'omittedBehavior': [{'id': 'prog', 'description': 'externo', 'evidence': ev, 'accepted': True}],
        'dtos': [{'name': 'Item', 'evidence': ev, 'fields': [{'name': 'k', 'type': 'Integer'}, {'name': 'amount', 'type': 'Double'}]},
                 {'name': 'Grupo', 'evidence': ev, 'fields': [{'name': 'k', 'type': 'Integer'}, {'name': 'items', 'type': 'List<Item>'}]}],
        'ports': [{'id': 'Api', 'kind': 'rest', 'evidence': ev, 'methods': [
            {'name': 'listar', 'params': [], 'returns': 'List<Item>', 'evidence': ev}]}],
        'flow': [
            {'id': 'listar', 'kind': 'call', 'port': 'Api', 'method': 'listar', 'args': [], 'onFailure': 'abort', 'result': 'lista', 'evidence': ev},
            {'id': 'agrupar', 'kind': 'group-by', 'source': 'lista', 'key': 'k', 'group': 'Grupo', 'itemsField': 'items', 'into': 'grupos', 'evidence': ev}],
        'outcomes': {'success': 'idf0', 'generalFailure': 'idt3', 'evidence': ev},
        'adapters': [{'port': 'Api', 'evidence': ev, 'methods': [
            {'name': 'listar', 'httpMethod': 'GET', 'path': '/v1/items/{id}', 'query': [], 'body': [], 'assumed': True, 'evidence': ev,
             'pathParams': [{'token': '{id}', 'from': 'x'}]}]}],
    }


def bad(mutate):
    batch = base()
    mutate(batch)
    return batch


class PortsFlowExtensions(unittest.TestCase):
    def validate(self, batch):
        return contract.validate(batch)

    def test_group_by_is_accepted_and_accepted_limitations_detected(self):
        batch = base()
        batch['adapters'][0]['methods'][0].update(path='/v1/items', pathParams=[], headers=[
            {'name': 'user_key', 'userKey': True}, {'name': 'x-request-id', 'now': {'format': 'yyyyMMdd'}}], responsePath='data.items')
        self.validate(batch)
        self.assertTrue(contract.limitations_accepted(batch))
        self.assertIn('rest.user.key', [p['key'] for p in contract.adapter_properties(batch)])

    def test_path_token_without_param_is_rejected(self):
        batch = base()
        batch['adapters'][0]['methods'][0]['pathParams'] = []
        with self.assertRaises(ValueError):
            self.validate(batch)

    def test_group_key_type_mismatch_is_rejected(self):
        with self.assertRaises(ValueError):
            self.validate(bad(lambda b: b['flow'][1].update(key='amount')))

    def test_unknown_transform_target_and_bad_items_field_are_rejected(self):
        with self.assertRaises(ValueError):
            self.validate(bad(lambda b: b['flow'][1].update(itemsField='k')))
        with self.assertRaises(ValueError):
            self.validate(bad(lambda b: b['flow'][1].update(source='nada')))

    def test_dto_list_field_must_reference_declared_dto(self):
        batch = base()
        batch['dtos'][1]['fields'][1]['type'] = 'List<Otro>'
        with self.assertRaises(ValueError):
            self.validate(batch)

    def test_header_needs_exactly_one_form(self):
        batch = base()
        batch['adapters'][0]['methods'][0].update(path='/v1/items', pathParams=[], headers=[{'name': 'h', 'value': 'v', 'userKey': True}])
        with self.assertRaises(ValueError):
            self.validate(batch)

    def test_not_accepted_limitations_keep_scope_incomplete(self):
        batch = copy.deepcopy(base())
        del batch['omittedBehavior'][0]['accepted']
        self.assertFalse(contract.limitations_accepted(batch))


if __name__ == '__main__':
    unittest.main()
