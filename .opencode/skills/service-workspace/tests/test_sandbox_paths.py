"""Containment through the sandbox runner links (symlinks or Windows junctions): accepted inside runner link targets, rejected on every escape."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import yaml

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(SCRIPTS))
import sandbox_paths as sp  # noqa: E402
import workspace as wsm  # noqa: E402


class SandboxPathTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name).resolve() / 'repo'
        self.outside = Path(tmp.name).resolve() / 'outside'
        (self.repo / 'input/sparx').mkdir(parents=True)
        (self.repo / 'input/sparx/page.htm').write_text('<p>page</p>', encoding='utf-8')
        self.ws = self.repo / '.factory/services/example-service'
        self.ws.mkdir(parents=True)
        (self.ws / 'sparx-spec.yml').write_text('{}', encoding='utf-8')
        self.outside.mkdir()
        (self.outside / 'secret.yml').write_text('secret: true', encoding='utf-8')
        self.box = self.repo / '.factory/.sandboxes/example-service/run1'
        self.box.mkdir(parents=True)
        wsm.make_link(self.box / '.factory', self.ws)
        wsm.make_link(self.box / 'input', self.repo / 'input')
        self.addCleanup(self.drop)

    def drop(self):
        for child in list(self.box.iterdir()) if self.box.is_dir() else []:
            if sp.is_link(child):
                child.unlink() if child.is_symlink() else child.rmdir()

    def test_runner_links_are_followed_into_their_own_targets(self):
        self.assertEqual(sp.resolve(self.box / '.factory/sparx-spec.yml', self.box), self.box.resolve() / '.factory/sparx-spec.yml')
        self.assertTrue(sp.contained(self.box / 'input/sparx/page.htm', self.box))
        self.assertEqual(sp.relative(self.box / 'input/sparx/page.htm', self.box), 'input/sparx/page.htm')
        self.assertEqual(sp.resolve(self.box / 'input/sparx', self.box), self.box.resolve() / 'input/sparx')

    def test_escapes_are_rejected(self):
        self.assertFalse(sp.contained(self.box / 'input/../../../../../../outside/secret.yml', self.box))
        self.assertFalse(sp.contained(self.outside / 'secret.yml', self.box))
        with self.assertRaises(ValueError):
            sp.relative(self.outside / 'secret.yml', self.box)
        # a nested link inside a link target that points outside the repository stays an escape
        wsm.make_link(self.repo / 'input/sparx/escape', self.outside)
        self.addCleanup(lambda: (self.repo / 'input/sparx/escape').unlink() if (self.repo / 'input/sparx/escape').is_symlink() else (self.repo / 'input/sparx/escape').rmdir())
        self.assertFalse(sp.contained(self.box / 'input/sparx/escape/secret.yml', self.box))

    def test_links_outside_a_runner_sandbox_or_repository_are_not_trusted(self):
        plain = self.repo / 'plain'
        plain.mkdir()
        wsm.make_link(plain / 'input', self.repo / 'input')
        self.addCleanup(lambda: (plain / 'input').unlink() if (plain / 'input').is_symlink() else (plain / 'input').rmdir())
        self.assertFalse(sp.contained(plain / 'input/sparx/page.htm', plain))
        wsm.make_link(self.box / 'output', self.outside)
        self.assertNotIn('output', sp.sandbox_links(self.box))
        self.assertFalse(sp.contained(self.box / 'output/secret.yml', self.box))

    def test_runner_creates_exactly_the_trusted_links(self):
        self.assertEqual(sp.RUNNER_LINKS, ('.factory', 'input', 'archetypes', 'output', '.opencode'))
        source = (SCRIPTS / 'workspace.py').read_text(encoding='utf-8')
        self.assertIn('for name in sandbox_paths.RUNNER_LINKS', source)


class RunnerExtractionTests(unittest.TestCase):
    """A Sparx source-extraction script resolves an embedded document through the real runner sandbox links."""

    def test_extract_endpoint_detail_through_the_runner(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp).resolve()
            wsm.make_link(repo / '.opencode', REPO / '.opencode')
            try:
                pages = repo / 'input/sparx/EARoot/EA1'
                pages.mkdir(parents=True)
                (repo / 'input/sparx/linkdocs').mkdir()
                (repo / 'input/sparx/linkdocs/doc.htm').write_text('<table><tr><td>Campo</td><td>Tipo</td></tr><tr><td>a</td><td>String</td></tr></table>', encoding='utf-8')
                (pages / 'EA1.htm').write_text('<html><body><iframe src="../../linkdocs/doc.htm"></iframe></body></html>', encoding='utf-8')
                ws = wsm.Workspace(repo, 'example-service')
                ws.ensure()
                script = repo / '.opencode/skills/parse-sparx/scripts/extract_endpoint_detail.py'
                done = wsm.run_script(ws, script, ['input/sparx', '.factory/detail.yml', '--page', 'input/sparx/EARoot/EA1/EA1.htm'], timeout=300)
                self.assertEqual(done.returncode, 0, done.stderr[-2000:])
                detail = yaml.safe_load((ws.dir / 'detail.yml').read_bytes())
                embedded = detail['pages'][0]['embeddedContent']
                self.assertEqual([e['resolvedFile'] for e in embedded], ['input/sparx/linkdocs/doc.htm'])
            finally:
                link = repo / '.opencode'
                link.unlink() if link.is_symlink() else link.rmdir()


if __name__ == '__main__':
    unittest.main()
