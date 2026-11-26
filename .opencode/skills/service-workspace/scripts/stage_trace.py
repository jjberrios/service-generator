"""Read/write recorder used for content-hash stage reuse (see stage_cache.py).

Self-contained on purpose: as a child wrapper it must not put its own directory on
the script's import path. `python stage_trace.py <trace.json> <script.py> [args...]`
runs the pipeline script exactly as `python <script.py> [args...]` would, and writes
the raw absolute paths it opened for reading/writing, the directories it listed and
the paths it probed (stat/exists) to <trace.json>. Nothing is hashed here and no
authority is granted; the parent decides what the trace means.
"""
import json
import os
import sys

_WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC


class Recorder:
    def __init__(self):
        self.reads, self.writes, self.listings, self.probes = set(), set(), set(), set()

    def as_dict(self, cwd=None):
        return {'cwd': cwd or os.getcwd(), 'reads': sorted(self.reads), 'writes': sorted(self.writes),
                'listings': sorted(self.listings), 'probes': sorted(self.probes)}


_ACTIVE = []
_INSTALLED = False


def _text(path):
    if isinstance(path, int) or path is None:
        return None
    try:
        return os.path.abspath(os.fsdecode(path))
    except (TypeError, ValueError):
        return None


def _hook(event, args):
    if not _ACTIVE:
        return
    try:
        if event == 'open':
            path, mode, flags = (tuple(args) + (None, None, None))[:3]
            text = _text(path)
            if text is None:
                return
            writing = bool(flags & _WRITE_FLAGS) if isinstance(flags, int) else any(c in (mode or '') for c in 'wax+')
            for rec in _ACTIVE:
                (rec.writes if writing else rec.reads).add(text)
        elif event == 'os.rename':
            for path in args[:2]:
                text = _text(path)
                if text:
                    for rec in _ACTIVE:
                        rec.writes.add(text)
        elif event in ('os.remove', 'os.rmdir', 'artifact.write'):
            text = _text(args[0])
            if text:
                for rec in _ACTIVE:
                    rec.writes.add(text)
        elif event in ('os.listdir', 'os.scandir'):
            text = _text(args[0] if args and args[0] not in (None, '', b'') else '.')
            if text:
                for rec in _ACTIVE:
                    rec.listings.add(text)
    except Exception:  # an audit hook must never break the audited program
        pass


def _probe(function):
    def wrapper(path, *args, **kwargs):
        if _ACTIVE:
            text = _text(path)
            if text:
                for rec in _ACTIVE:
                    rec.probes.add(text)
        return function(path, *args, **kwargs)
    wrapper.__wrapped__ = function
    return wrapper


def install():
    """Install the process-wide hook once; it is inert unless a recorder is active."""
    global _INSTALLED
    if _INSTALLED:
        return
    sys.addaudithook(_hook)
    os.stat, os.lstat = _probe(os.stat), _probe(os.lstat)
    for name in ('exists', 'isfile', 'isdir', 'lexists'):
        if hasattr(os.path, name):
            setattr(os.path, name, _probe(getattr(os.path, name)))
    _INSTALLED = True


def start() -> Recorder:
    install()
    rec = Recorder()
    _ACTIVE.append(rec)
    return rec


def stop(rec: Recorder) -> Recorder:
    if rec in _ACTIVE:
        _ACTIVE.remove(rec)
    return rec


def main() -> int:
    if len(sys.argv) < 3:
        print('usage: stage_trace.py <trace.json> <script.py> [args...]', file=sys.stderr)
        return 2
    trace_file, script = sys.argv[1], os.path.abspath(sys.argv[2])
    sys.argv = [script, *sys.argv[3:]]
    sys.path[0] = os.path.dirname(script)
    import runpy
    import traceback
    cwd = os.getcwd()
    rec = start()
    code = 0
    try:
        runpy.run_path(script, run_name='__main__')
    except SystemExit as done:
        if done.code is None:
            code = 0
        elif isinstance(done.code, int):
            code = done.code
        else:
            print(done.code, file=sys.stderr)
            code = 1
    except BaseException:  # noqa: BLE001 - reproduce the interpreter's uncaught-exception behavior
        traceback.print_exc()
        code = 1
    finally:
        stop(rec)
        sys.stdout.flush()
        sys.stderr.flush()
    with open(trace_file, 'w', encoding='utf-8') as stream:
        json.dump(rec.as_dict(cwd), stream)
    return code


if __name__ == '__main__':
    sys.exit(main())
