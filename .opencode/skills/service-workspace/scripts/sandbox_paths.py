"""Path containment that understands the directory links of the sandbox runner (POSIX symlinks or Windows junctions).

`workspace.run_script` executes pipeline scripts with a fresh sandbox `<repo>/.factory/.sandboxes/<service>/<run-id>` as working directory;
its only entries are directory links (`RUNNER_LINKS`) to the service workspace and to repository roots. `Path.resolve()` follows those links
(Python 3.12 also follows junctions on Windows), so a naive `path.resolve().is_relative_to(cwd.resolve())` rejects every legitimate input.

`resolve(path, root)` keeps the containment guarantee instead of dropping it: a path is accepted only when its fully resolved location is
inside `root`, or inside the resolved target of one of the runner links placed directly under a runner sandbox root, and that target lies
in the repository that owns the sandbox. Links anywhere else, nested links escaping a link target, `..` escapes and arbitrary roots keep
being rejected (None). Outside a runner sandbox the behavior is exactly the previous `resolve()` + `is_relative_to` check.
"""
from pathlib import Path
import os
import stat

RUNNER_LINKS = ('.factory', 'input', 'archetypes', 'output', '.opencode')
SANDBOX_PARTS = ('.factory', '.sandboxes')


def is_junction(path: Path) -> bool:
    probe = getattr(os.path, 'isjunction', None)
    if probe is not None:
        return probe(path)
    if os.name == 'nt':
        try:
            return bool(Path(path).lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
        except (FileNotFoundError, AttributeError):
            return False
    return False


def is_link(path: Path) -> bool:
    path = Path(path)
    return path.is_symlink() or is_junction(path)


def sandbox_links(root) -> dict:
    """{link name: resolved target} of the runner links directly under a runner sandbox root; {} for any other root."""
    root = Path(os.path.abspath(root))
    if is_link(root):
        return {}
    real = root.resolve()
    if len(real.parts) < 5 or tuple(real.parts[-4:-2]) != SANDBOX_PARTS:
        return {}
    repo = real.parents[3]
    links = {}
    for name in RUNNER_LINKS:
        link = real / name
        if is_link(link):
            target = link.resolve()
            # A runner link always points into the repository that owns the sandbox; anything else is not trusted.
            if target != repo and target.is_relative_to(repo) and not target.is_relative_to(real):
                links[name] = target
    return links


def resolve(path, root):
    """Resolved `path` expressed under `root.resolve()` (through a runner link when needed), or None when it escapes `root`."""
    real_root = Path(root).resolve()
    real = Path(path).resolve()
    if real.is_relative_to(real_root):
        return real
    best = None
    for name, target in sandbox_links(root).items():
        if real.is_relative_to(target) and (best is None or len(target.parts) > len(best[1].parts)):
            best = (name, target)
    if best is None:
        return None
    return real_root / best[0] / real.relative_to(best[1])


def contained(path, root) -> bool:
    return resolve(path, root) is not None


def relative(path, root) -> str:
    """POSIX path of `path` relative to `root` after containment; ValueError when it escapes (like Path.relative_to)."""
    mapped = resolve(path, root)
    if mapped is None:
        raise ValueError(f'{path} escapes {root}')
    return mapped.relative_to(Path(root).resolve()).as_posix()
