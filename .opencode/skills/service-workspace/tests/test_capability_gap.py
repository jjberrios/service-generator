import sys
import tempfile
import unittest
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import capability_gap  # noqa: E402
import stage_flow  # noqa: E402


def detail(*descriptors):
    return {'operations': [{'method': 'POST', 'path': '/x', 'activities': [{'normalized': {'descriptor': d}} for d in descriptors]}]}


class CapabilityGapTests(unittest.TestCase):
    def report(self, document):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / capability_gap.DETAIL).write_text(yaml.safe_dump(document), encoding='utf-8')
            first = capability_gap.report(tmp)
            self.assertEqual(first, capability_gap.report(tmp))  # served from the hash-keyed cache
            return first

    def test_supported_insert_select_and_rest_have_no_gap(self):
        result = self.report(detail({'type': 'QUERY', 'operation': 'INSERT', 'connection': 'BD: X', 'name': 'Registrar'},
                                    {'type': 'QUERY', 'operation': 'SELECT', 'connection': 'BD: X', 'name': 'Leer'},
                                    {'type': 'Consumo de servicio REST', 'operation': 'GET', 'connection': '/a', 'name': 'Consultar'}))
        self.assertEqual(result['status'], 'none')

    def test_update_is_supported_but_locking_and_delete_are_reported(self):
        result = self.report(detail({'type': 'QUERY', 'operation': 'SELECT', 'connection': 'BD: X', 'name': 'Leer'},
                                    {'type': 'QUERY', 'operation': 'UPDATE con bloqueo', 'connection': 'BD: X', 'name': 'Actualizar'},
                                    {'type': 'QUERY', 'operation': 'DELETE', 'connection': 'BD: X', 'name': 'Eliminar'}))
        features = {g['feature'] for g in result['gaps']}
        self.assertEqual({'sql-delete', 'transaction-locking'}, features)

    def test_missing_detail_is_not_available(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(capability_gap.report(tmp)['status'], 'not-available')

    def test_compact_line_when_nothing_changed(self):
        report = {'service': 's', 'status': 'current', 'stages': [{'stage': 'planning', 'outcome': 'reused'}], 'preflight': {'checks': {}}}
        self.assertEqual(stage_flow.format_compact(report, {'executed': 0, 'totalSeconds': 0.1}),
                         's: current | 1 stages, 1 reused, 0 executed, 0.10s | nothing changed')


if __name__ == '__main__':
    unittest.main()
