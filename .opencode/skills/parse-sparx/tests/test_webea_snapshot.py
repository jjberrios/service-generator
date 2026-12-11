import json
import sys
import tempfile
import unittest
from pathlib import Path
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import webea_snapshot as ws  # noqa: E402


def make(tmp):
    (tmp / 'elements').mkdir()
    (tmp / 'elements' / 'G1.json').write_text('{"name":"svc"}', encoding='utf-8')
    cap = {'baseUrl': 'http://h:81', 'service': 'svc', 'resolution': {'method': 'elements', 'guid': 'G1'},
           'elements': [{'guid': 'G1', 'file': 'elements/G1.json', 'modified': 'd1'}]}
    (tmp / 'capture.json').write_text(json.dumps(cap), encoding='utf-8')


class WebeaSnapshotTests(unittest.TestCase):
    def test_build_validate_and_refresh(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            make(tmp)
            errs, m = ws.build(tmp)
            self.assertEqual(errs, [])
            self.assertEqual(ws.validate(tmp), [])
            cur = tmp / 'cur.json'
            cur.write_text('[{"guid":"G1","modified":"d2"}]', encoding='utf-8')
            self.assertEqual(ws.refresh_plan(tmp, cur)['recapture'], ['G1'])
            cur.write_text('[{"guid":"G1","modified":"d1"}]', encoding='utf-8')
            self.assertEqual(ws.refresh_plan(tmp, cur)['revalidate'], ['G1'])
            (tmp / 'elements' / 'G1.json').write_text('{}', encoding='utf-8')
            self.assertTrue(ws.validate(tmp))

    def test_refresh_compares_bytes_and_reports_added_and_removed_evidence(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            make(tmp)
            cap = ws.load(tmp / 'capture.json')
            target, removed, added = (str(UUID(int=i)) for i in range(1, 4))
            cap['resolution']['guid'] = target
            cap['elements'][0]['guid'] = target
            (tmp / 'elements' / 'removed.json').write_text('{}', encoding='utf-8')
            cap['elements'].append({'guid': removed, 'file': 'elements/removed.json'})
            (tmp / 'capture.json').write_text(json.dumps(cap), encoding='utf-8')
            (tmp / 'documents').mkdir()
            (tmp / 'documents' / 'a.htm').write_text('old', encoding='utf-8')
            _, manifest = ws.build(tmp)
            observation = {
                'baseUrl': manifest['baseUrl'], 'resolution': cap['resolution'], 'complete': True,
                'elements': [{'guid': target, 'modified': 'd1', 'sha256': 'a' * 64}, {'guid': added}],
                'documents': {'documents/a.htm': 'b' * 64}, 'images': {}, 'sequenceEndpointScope': {},
            }
            cur = tmp / 'cur.json'
            cur.write_text(json.dumps(observation), encoding='utf-8')
            result = ws.refresh_plan(tmp, cur)
            self.assertEqual(result['recapture'], [target])
            self.assertEqual(result['newInWebEA'], [added])
            self.assertEqual(result['notFoundInWebEA'], [removed])
            self.assertEqual(result['assets']['documents']['changed'], ['documents/a.htm'])
            observation['elements'][0]['sha256'] = manifest['elements'][0]['sha256']
            cur.write_text(json.dumps(observation), encoding='utf-8')
            self.assertEqual(ws.refresh_plan(tmp, cur)['unchangedByHash'], [target])
            cap['assetFiles'] = {'documents': [], 'images': [], 'sequenceEndpointScope': []}
            (tmp / 'capture.json').write_text(json.dumps(cap), encoding='utf-8')
            errors, updated = ws.build(tmp)
            self.assertEqual(errors, [])
            self.assertEqual(updated['documents'], {})
            self.assertTrue((tmp / 'documents' / 'a.htm').is_file())

    def test_rejects_bad_resolution_and_escape(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            make(tmp)
            cap = json.loads((tmp / 'capture.json').read_text())
            cap['resolution']['method'] = 'global'
            cap['elements'][0]['file'] = '../x.json'
            (tmp / 'capture.json').write_text(json.dumps(cap))
            errs, _ = ws.build(tmp)
            self.assertGreaterEqual(len(errs), 2)


if __name__ == '__main__':
    unittest.main()
