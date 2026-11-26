"""Content-hash stage reuse, idempotent writes, per-stage timing and the single fast flow (synthetic repository, no real service data)."""
from pathlib import Path
from unittest.mock import patch
import shutil
import sys
import tempfile
import unittest
import yaml

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(SCRIPTS.parents[1] / 'materialize-full-service' / 'scripts'))
import artifact_integrity as ai  # noqa: E402
import stage_cache as sc  # noqa: E402
import stage_flow  # noqa: E402
import workspace as wsm  # noqa: E402

SERVICE = 'demo-svc'
REAL_REPO = Path(__file__).resolve().parents[4]
ARCH = 'archetypes/claro-spring-ms/v1.0.1'

TRANSFORM = '''import sys
from pathlib import Path
src, dst = Path(sys.argv[1]), Path(sys.argv[2])
optional = Path('.factory/optional.yml')
extra = optional.read_text() if optional.exists() else ''
if src.read_text().startswith('fail'):
    print('technical failure', file=sys.stderr)
    sys.exit(2)
dst.write_text(src.read_text().upper() + extra)
print('wrote', dst.name)
'''
JOIN = '''import sys
from pathlib import Path
Path(sys.argv[3]).write_text(Path(sys.argv[1]).read_text() + chr(10) + Path(sys.argv[2]).read_text())
'''
READ_STATE = '''from pathlib import Path
import yaml
state = yaml.safe_load(Path('.factory/service-generation-state.yml').read_text())
Path('.factory/mode.txt').write_text(str((state.get('inputs') or {}).get('contractMode')))
'''


class StageCacheTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.repo = self.tmp / 'repo'
        for folder in ('.factory', 'input', 'output', 'archetypes'):
            (self.repo / folder).mkdir(parents=True)
        scripts = self.repo / '.opencode' / 'skills' / 'demo-skill' / 'scripts'
        scripts.mkdir(parents=True)
        (scripts / 'transform.py').write_text(TRANSFORM, encoding='utf-8')
        (scripts / 'read_state.py').write_text(READ_STATE, encoding='utf-8')
        self.script = scripts / 'transform.py'
        self.ws = wsm.Workspace(self.repo, SERVICE).ensure()
        self.ws.set_state(schemaVersion=1, inputs={'contractMode': 'openapi'})
        (self.ws.dir / 'a.txt').write_text('alpha')
        (self.ws.dir / 'c.txt').write_text('gamma')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_stage(self, src='a.txt', dst='b.txt', script=None):
        return stage_flow.run_stage(self.ws, script or self.script, [f'.factory/{src}', f'.factory/{dst}'] if script is None else [])

    def test_unchanged_stage_is_reused_and_writes_nothing(self):
        done, outcome = self.run_stage()
        self.assertEqual((0, 'executed'), (done.returncode, outcome))
        self.assertEqual('ALPHA', (self.ws.dir / 'b.txt').read_text())
        before = (self.ws.dir / 'b.txt').stat().st_mtime_ns
        with patch.object(wsm, 'run_script', side_effect=AssertionError('must not execute')):
            done, outcome = self.run_stage()
        self.assertEqual('reused', outcome)
        self.assertIn('wrote b.txt', done.stdout)                         # recorded output is replayed
        self.assertEqual(before, (self.ws.dir / 'b.txt').stat().st_mtime_ns)

    def test_only_a_changed_input_or_output_reruns(self):
        self.run_stage()
        (self.ws.dir / 'unrelated.yml').write_text('x')                  # not consumed by the stage
        self.assertEqual('reused', self.run_stage()[1])
        (self.ws.dir / 'a.txt').write_text('beta')
        self.assertEqual('executed', self.run_stage()[1])
        self.assertEqual('BETA', (self.ws.dir / 'b.txt').read_text())
        (self.ws.dir / 'b.txt').write_text('tampered')                    # a produced output changed afterwards
        self.assertEqual('executed', self.run_stage()[1])
        self.assertEqual('BETA', (self.ws.dir / 'b.txt').read_text())

    def test_probed_optional_input_invalidates_when_it_appears(self):
        self.run_stage()
        (self.ws.dir / 'optional.yml').write_text('+opt')
        self.assertEqual('executed', self.run_stage()[1])
        self.assertEqual('ALPHA+opt', (self.ws.dir / 'b.txt').read_text())

    def test_checkpoint_bookkeeping_does_not_invalidate_but_inputs_do(self):
        script = self.script.parent / 'read_state.py'
        self.assertEqual('executed', self.run_stage(script=script)[1])
        self.ws.set_state(status='in-progress', currentPhase='planning', completedPhases=['x'])
        self.assertEqual('reused', self.run_stage(script=script)[1])
        self.ws.set_state(inputs={'contractMode': 'sparx-only'})
        self.assertEqual('executed', self.run_stage(script=script)[1])
        self.assertEqual('sparx-only', (self.ws.dir / 'mode.txt').read_text())

    def test_unchanged_failure_is_reported_once_not_retried(self):
        (self.ws.dir / 'a.txt').write_text('fail please')
        self.assertEqual((2, 'failed'), (lambda d: (d[0].returncode, d[1]))(self.run_stage()))
        with patch.object(wsm, 'run_script', side_effect=AssertionError('must not retry')):
            done, outcome = self.run_stage()
        self.assertEqual((2, 'failed-unchanged'), (done.returncode, outcome))
        (self.ws.dir / 'a.txt').write_text('fixed')
        self.assertEqual('executed', self.run_stage()[1])

    def test_timing_is_recorded_per_stage(self):
        self.run_stage()
        self.run_stage()
        state = self.ws.state()
        entry = next(iter(state['stages'].values()))
        self.assertEqual({'stage', 'key', 'command', 'outcome', 'reason', 'startedAt', 'endedAt', 'durationSeconds', 'inputsSha256', 'inputCount', 'outputs'},
                         set(entry))
        self.assertEqual('reused', entry['outcome'])
        self.assertEqual([{'path': '.factory/b.txt', 'sha256': sc.sha(b'ALPHA')}], entry['outputs'])
        report = sc.summary(state)
        self.assertEqual((0, 1), (report['executed'], report['reused']))   # latest execution per command
        self.assertIn('total', sc.format_summary(report))

    def test_flow_reuses_everything_then_reruns_only_dependents(self):
        shutil.copytree(REAL_REPO / ARCH, self.repo / ARCH)
        self.ws.set_state(archetype={'path': ARCH}, inputs={'contractMode': 'sparx-only'})
        self.run_stage('a.txt', 'b.txt')                                  # A: a -> b
        self.run_stage('b.txt', 'd.txt')                                  # B: b -> d (depends on A)
        self.run_stage('c.txt', 'e.txt')                                  # C: c -> e (independent)
        report = stage_flow.flow(self.ws)
        self.assertEqual('current', report['status'], report)
        self.assertEqual(['reused'] * 3, [s['outcome'] for s in report['stages']])
        self.assertEqual(3, report['timing']['reused'])
        (self.ws.dir / 'a.txt').write_text('changed')
        report = stage_flow.flow(self.ws)
        self.assertEqual('updated', report['status'])
        self.assertEqual(['executed', 'executed', 'reused'], [s['outcome'] for s in report['stages']])
        self.assertEqual('CHANGED', (self.ws.dir / 'd.txt').read_text())

    def test_flow_stops_when_changed_source_evidence_reaches_a_specialist_artifact(self):
        shutil.copytree(REAL_REPO / ARCH, self.repo / ARCH)
        self.ws.set_state(archetype={'path': ARCH}, inputs={'contractMode': 'sparx-only'})
        scripts = self.script.parent
        shutil.copy(self.script, scripts / 'extract_endpoint_detail.py')  # pre-gate, source-derived evidence
        (scripts / 'consolidate_demo.py').write_text(JOIN, encoding='utf-8')
        (self.ws.dir / 'semantic.yml').write_text('meaning')               # specialist-authored, no recorded producer
        stage_flow.run_stage(self.ws, scripts / 'extract_endpoint_detail.py', ['.factory/a.txt', '.factory/b.txt'])
        stage_flow.run_stage(self.ws, scripts / 'consolidate_demo.py', ['.factory/b.txt', '.factory/semantic.yml', '.factory/spec.txt'])
        self.assertEqual('current', stage_flow.flow(self.ws)['status'])
        (self.ws.dir / 'a.txt').write_text('new evidence')
        report = stage_flow.flow(self.ws)
        self.assertEqual('needs-specialist', report['status'])
        self.assertEqual(['executed', 'stopped'], [s['outcome'] for s in report['stages']])
        self.assertIn('.factory/semantic.yml', report['nextAction'])
        self.assertEqual('ALPHA\nmeaning', (self.ws.dir / 'spec.txt').read_text())   # downstream not regenerated

    def test_flow_preflight_fails_fast_and_flags_unchanged_failure(self):
        first = stage_flow.flow(self.ws)                                   # no archetype selected, no OpenAPI file
        self.assertEqual('preflight-blocked', first['status'])
        self.assertEqual({'openapi', 'archetype'}, {b['check'] for b in first['preflight']['blockers']})
        second = stage_flow.flow(self.ws)
        self.assertTrue(second['nextAction'].startswith('UNCHANGED technical failure'))


class IdempotentWriteTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_identical_content_is_not_rewritten(self):
        target = self.tmp / 'x.yml'
        self.assertTrue(ai.write_atomic(target, b'one'))
        with patch.object(ai.os, 'replace', side_effect=AssertionError('rewrote identical bytes')):
            self.assertFalse(ai.write_atomic(target, b'one'))
        self.assertTrue(ai.write_atomic(target, b'two'))
        self.assertEqual(b'two', target.read_bytes())

    def test_publish_of_an_unchanged_payload_writes_nothing(self):
        output, workspace = self.tmp / 'out', self.tmp / 'ws'
        output.mkdir()
        workspace.mkdir()
        payload = {'src/A.java': b'class A {}\n', 'pom.xml': b'<project/>\n'}
        manifest = yaml.safe_dump({'fileInventory': [{'path': p, 'sha256': sc.sha(d)} for p, d in sorted(payload.items())]}).encode()
        ai.publish(output, workspace, payload, manifest)
        with patch.object(ai.os, 'replace', side_effect=AssertionError('unchanged output was rewritten')):
            ai.publish(output, workspace, payload, manifest)
        changed = {**payload, 'src/A.java': b'class A { int x; }\n'}
        manifest2 = yaml.safe_dump({'fileInventory': [{'path': p, 'sha256': sc.sha(d)} for p, d in sorted(changed.items())]}).encode()
        with patch.object(ai.os, 'replace', wraps=ai.os.replace) as replaced:
            ai.publish(output, workspace, changed, manifest2)
        self.assertEqual(2, replaced.call_count)                          # the changed file and the manifest only

    def test_style_lint_reuses_unchanged_files(self):
        import style_lint
        out = self.tmp / 'svc'
        java = out / 'src/main/java/demo'
        java.mkdir(parents=True)
        (java / 'A.java').write_text('package demo;\n\npublic class A {\n    int x = 42;\n}\n', encoding='utf-8')
        (java / 'B.java').write_text('package demo;\n\npublic class B {\n}\n', encoding='utf-8')
        cache = self.tmp / 'lint.json'
        first = style_lint.lint_project(out, cache_file=cache)
        self.assertEqual(first, style_lint.lint_project(out))             # identical with or without the memo
        with patch.object(style_lint, 'lint_text', side_effect=AssertionError('relinted unchanged file')):
            self.assertEqual(first, style_lint.lint_project(out, cache_file=cache))
        (java / 'B.java').write_text('package demo;\n\npublic class B {\n    int y = 77;\n}\n', encoding='utf-8')
        with patch.object(style_lint, 'lint_text', wraps=style_lint.lint_text) as linted:
            style_lint.lint_project(out, cache_file=cache)
        self.assertEqual(['src/main/java/demo/B.java'], [c.args[0] for c in linted.call_args_list])


if __name__ == '__main__':
    unittest.main()
