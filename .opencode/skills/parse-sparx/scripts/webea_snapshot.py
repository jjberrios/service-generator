#!/usr/bin/env python3
"""Manifest/validation/refresh planning for WebEA snapshots (stdlib only).

capture.json (written by the capturer agent):
  {"baseUrl": str, "service": str, "resolution": {"method": "elements|packages", "guid": str,
   "path": str, "discarded": [..]}, "elements": [{"guid", "file", "modified", "packagePath"}],
   "discrepancies": [..]}
"""
import argparse
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlparse

METHODS = {"elements", "packages"}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def check_capture(cap, base):
    errors = []
    if not urlparse(cap.get("baseUrl", "")).hostname:
        errors.append("baseUrl missing or invalid")
    res = cap.get("resolution") or {}
    if res.get("method") not in METHODS:
        errors.append("resolution.method must be elements|packages")
    if not res.get("guid"):
        errors.append("resolution.guid missing")
    elems = cap.get("elements") or []
    if not elems:
        errors.append("no elements captured")
    seen = set()
    for e in elems:
        g = e.get("guid")
        if not g or g in seen:
            errors.append(f"missing or duplicate guid: {g}")
        seen.add(g)
        f = (base / e.get("file", "")).resolve()
        if base.resolve() not in f.parents or not f.is_file():
            errors.append(f"element file missing or outside snapshot: {e.get('file')}")
    if res.get("guid") and res["guid"] not in seen:
        errors.append("resolved service GUID not among captured elements")
    return errors


def build(base):
    base = Path(base)
    cap = load(base / "capture.json")
    errors = check_capture(cap, base)
    if errors:
        return errors, None
    elements = []
    for e in cap["elements"]:
        elements.append({**e, "sha256": sha256(base / e["file"])})
    assets = {}
    selected_assets = cap.get("assetFiles")
    if selected_assets is not None and (
        not isinstance(selected_assets, dict)
        or any(not isinstance(selected_assets.get(field), list)
               or any(not isinstance(name, str) for name in selected_assets[field])
               for field in ("images", "documents", "sequenceEndpointScope"))
    ):
        return ["assetFiles must list images, documents and sequenceEndpointScope paths"], None
    for directory in ("images", "documents"):
        assets[directory] = {}
        candidates = (base / directory).rglob("*")
        if selected_assets is not None:
            candidates = [base / name for name in selected_assets[directory]]
            if any(not p.is_file() or p.absolute() != p.resolve()
                   or (base / directory).resolve() not in p.resolve().parents for p in candidates):
                return [f"unsafe or missing selected {directory} evidence"], None
        for p in sorted(candidates):
            if p.is_file():
                if base.resolve() not in p.resolve().parents:
                    return [f"asset outside snapshot: {p.name}"], None
                assets[directory][p.relative_to(base).as_posix()] = sha256(p)
    manifest = {
        "baseUrl": cap["baseUrl"], "service": cap.get("service"),
        "resolution": cap["resolution"], "elements": elements,
        **assets, "discrepancies": cap.get("discrepancies", []),
    }
    scope_evidence = {}
    scope_paths = (base.glob("scope-endpoint-*.json") if selected_assets is None else
                   [base / name for name in selected_assets["sequenceEndpointScope"]])
    for path in sorted(scope_paths):
        if (path.parent != base or not path.name.startswith("scope-endpoint-") or path.suffix != ".json"
                or path.is_symlink() or not path.is_file()):
            return [f"unsafe scope evidence: {path.name}"], None
        scope_evidence[path.name] = sha256(path)
    if scope_evidence:
        manifest["sequenceEndpointScope"] = scope_evidence
    data = json.dumps(manifest, indent=2, ensure_ascii=False).encode("utf-8")
    path = base / "manifest.json"
    if not path.is_file() or path.read_bytes() != data:
        with tempfile.NamedTemporaryFile(dir=base, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(data)
        try:
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
    return [], manifest


def validate(base):
    base = Path(base)
    errors = []
    mf = base / "manifest.json"
    if not mf.is_file():
        return ["manifest.json missing"]
    m = load(mf)
    for e in m.get("elements", []):
        p = base / e["file"]
        if not p.is_file():
            errors.append(f"missing: {e['file']}")
        elif sha256(p) != e["sha256"]:
            errors.append(f"hash mismatch: {e['file']}")
    for directory in ("images", "documents"):
        for rel, h in m.get(directory, {}).items():
            p = base / rel
            if not p.is_file() or base.resolve() not in p.resolve().parents or sha256(p) != h:
                errors.append(f"asset missing or changed: {rel}")
    for rel, digest in m.get("sequenceEndpointScope", {}).items():
        p = base / rel
        if (p.parent != base or not p.name.startswith("scope-endpoint-") or p.suffix != ".json"
                or p.is_symlink() or not p.is_file() or sha256(p) != digest):
            errors.append(f"scope evidence missing, unsafe or changed: {rel}")
    return errors


def refresh_plan(base, current):
    """Compare a complete bounded observation; legacy timestamp lists are hints only."""
    manifest = load(Path(base) / "manifest.json")
    observed = load(current)
    legacy = isinstance(observed, list)
    if legacy:
        observed = {"elements": observed}
    else:
        from webea_generation import guid
        for field in ("guid", "architectureGuid"):
            expected = manifest["resolution"].get(field)
            actual = observed["resolution"].get(field)
            if bool(expected) != bool(actual) or (expected and guid(expected) != guid(actual)):
                raise ValueError(f"WebEA observation does not match the captured {field}")
        if observed.get("baseUrl") != manifest["baseUrl"] or observed.get("complete") is not True:
            raise ValueError("refresh requires a complete bounded observation of the same WebEA model")

    def by_guid(items):
        normalized = {item["guid"].strip("{}").casefold(): item for item in items}
        if len(normalized) != len(items):
            raise ValueError("duplicate WebEA observation GUID")
        return normalized

    previous = by_guid(manifest["elements"])
    current_rows = by_guid(observed["elements"])
    missing = sorted(previous.keys() - current_rows.keys())
    added = sorted(current_rows.keys() - previous.keys())
    changed, unverified, reused = [], [], []
    for key in sorted(previous.keys() & current_rows.keys()):
        old, new = previous[key], current_rows[key]
        target = changed if old.get("modified") != new.get("modified") else unverified
        if new.get("sha256"):
            target = reused if new["sha256"] == old["sha256"] else changed
        target.append(old["guid"])
    assets = {}
    if not legacy:
        for field in ("documents", "images", "sequenceEndpointScope"):
            before, after = manifest.get(field, {}), observed[field]
            assets[field] = {
                "added": sorted(after.keys() - before.keys()),
                "removed": sorted(before.keys() - after.keys()),
                "changed": sorted(key for key in before.keys() & after.keys() if before[key] != after[key]),
            }
    return {
        "recapture": changed,
        "revalidate": unverified,
        "unchangedByHash": reused,
        "newInWebEA": [current_rows[key]["guid"] for key in added],
        "notFoundInWebEA": [previous[key]["guid"] for key in missing],
        "assets": assets,
        "completeObservation": not legacy,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for n in ("build", "validate", "prepare-generation"):
        sub.add_parser(n).add_argument("snapshot")
    r = sub.add_parser("refresh-plan")
    r.add_argument("snapshot")
    r.add_argument("current")
    a = ap.parse_args(argv)
    if a.cmd == "build":
        errs, m = build(a.snapshot)
        print(json.dumps({"ok": not errs, "errors": errs, "elements": len(m["elements"]) if m else 0}))
        return 1 if errs else 0
    if a.cmd == "validate":
        errs = validate(a.snapshot)
        print(json.dumps({"ok": not errs, "errors": errs}))
        return 1 if errs else 0
    if a.cmd == "prepare-generation":
        from webea_generation import write_projection
        repo = Path.cwd().resolve()
        snapshot = (repo / a.snapshot).resolve()
        try:
            relative = snapshot.relative_to(repo)
            if len(relative.parts) != 4 or relative.parts[:2] != ("input", "sparx") or relative.name != "snapshot":
                raise ValueError("expected input/sparx/<service>/snapshot")
            _, root = write_projection(snapshot)
            print(root.relative_to(repo).as_posix())
            return 0
        except (ValueError, OSError, KeyError, TypeError, AttributeError) as error:
            print(f"WebEA generation: {error}", file=sys.stderr)
            return 1
    try:
        print(json.dumps(refresh_plan(a.snapshot, a.current)))
        return 0
    except (ValueError, OSError, KeyError, TypeError, AttributeError) as error:
        print(f"WebEA refresh: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
