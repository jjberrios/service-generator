"""Project a bounded, verified WebEA capture into the Sparx evidence reader's format."""

import hashlib
from html import escape
import json
import posixpath
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit
from uuid import UUID

from webea_index import _read


VIEW = "generation-view"
TOC = "js/data/webea.json"
MANIFEST = "manifest.json"
_projection_cache = None


def guid(value):
    return str(UUID(value))


def table(header, rows):
    cells = "".join(f"<th>{escape(value)}</th>" for value in header)
    body = "".join("<tr>" + "".join(f"<td>{value}</td>" for value in row) + "</tr>" for row in rows)
    return f"<table><tr>{cells}</tr>{body}</table>"


def is_sequence(value):
    return "".join(value.casefold().split()) == "sequenceflow"


def endpoint_url(value):
    url = urlsplit(value)
    if url.scheme not in ("http", "https") or not url.hostname or url.username or url.password or url.fragment:
        raise ValueError("invalid WebEA model URL")
    return url


def verified_snapshot(snapshot):
    raw = _read(snapshot, MANIFEST)
    manifest = json.loads(raw)
    files = {}
    entries = {field: manifest.get(field, {}) for field in ("images", "documents")}
    entries["elements"] = {item["file"]: item["sha256"] for item in manifest["elements"]}
    if len(entries["elements"]) != len(manifest["elements"]):
        raise ValueError("duplicate captured WebEA element file")
    for directory, expected in entries.items():
        for name, digest in expected.items():
            if not name.startswith(directory + "/"):
                raise ValueError(f"unexpected WebEA capture path: {name}")
            data = _read(snapshot, name)
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError(f"WebEA capture hash mismatch: {name}")
            files[name] = data
    for name, digest in manifest.get("sequenceEndpointScope", {}).items():
        if PurePosixPath(name).name != name or not name.startswith("scope-endpoint-") or not name.endswith(".json"):
            raise ValueError(f"unexpected WebEA scope evidence path: {name}")
        data = _read(snapshot, name)
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"WebEA scope evidence hash mismatch: {name}")
        files[name] = data
    return manifest, hashlib.sha256(raw).hexdigest(), files


def external_endpoint_scope(manifest, files, target, records):
    scopes = {}
    for name in manifest.get("sequenceEndpointScope", {}):
        record = json.loads(files[name])
        if isinstance(record, str):
            record = json.loads(record)
        endpoint = guid(record["actualGuid"])
        breadcrumb = record["breadcrumb"]
        lineage = [guid(item["guid"]) for item in breadcrumb]
        if (len(lineage) < 2 or lineage[-1] != endpoint or target in lineage or endpoint in records
                or endpoint != guid(record["expectedGuid"]) or endpoint in scopes
                or breadcrumb[-1]["name"] != record["name"]):
            raise ValueError(f"WebEA evidence does not identify a distinct out-of-scope endpoint: {name}")
        scopes[endpoint] = {"name": record["name"], "breadcrumb": breadcrumb, "evidence": name}
    return scopes


def external_sequence_proven(owner, endpoint, relationship):
    observed = relationship.get("observedConnector") or {}
    direction = relationship.get("direction")
    if direction not in {"incoming", "outgoing"} or not is_sequence(observed.get("stereotype") or ""):
        return False
    source, target = (endpoint, owner) if direction == "incoming" else (owner, endpoint)
    return (
        guid(observed["guid"]) == guid(relationship["connectorGuid"])
        and guid(observed["source"]["guid"]) == source
        and guid(observed["target"]["guid"]) == target
    )


def projection(snapshot):
    global _projection_cache
    manifest, digest, files = verified_snapshot(snapshot)
    if _projection_cache is None or _projection_cache[0] != digest:
        _projection_cache = (digest, render_projection(manifest, digest, files))
    return manifest, dict(_projection_cache[1])


def render_projection(manifest, digest, files):
    resolution = manifest["resolution"]
    if not resolution.get("path") or resolution.get("method") not in ("elements", "packages"):
        raise ValueError("WebEA service resolution is missing")
    endpoint_url(manifest["baseUrl"])
    records = {}
    pages = {}
    for item in manifest["elements"]:
        element = json.loads(files[item["file"]])
        key = guid(item["guid"])
        if key in records or key != guid(element["guid"]) or not element["name"].strip():
            raise ValueError(f"duplicate or inconsistent WebEA element: {item['file']}")
        records[key] = element

    target = guid(resolution["guid"])
    scopes = external_endpoint_scope(manifest, files, target, records)
    service = records[target]
    if service["name"].casefold() != manifest["service"].casefold() or service["stereotype"] != "Servicio":
        raise ValueError("WebEA resolution does not identify the requested «Servicio»")
    packages = []
    package_id = "0"
    package_guids = set()
    for package in resolution["packages"]:
        key = guid(package["guid"])
        if key in package_guids or not package["name"].strip():
            raise ValueError("duplicate or unnamed WebEA package")
        package_guids.add(key)
        packages.append({"id": package_id, "guid": key, "name": package["name"], "page": "", "tocFile": "webea.json"})
        package_id += ".1"
    if not packages:
        raise ValueError("WebEA resolution has no observed package hierarchy")
    package_id = packages[-1]["id"]
    if resolution.get("architecture"):
        architecture = guid(resolution["architectureGuid"])
        chain = [package["guid"] for package in packages]
        if resolution["method"] != "packages" or architecture not in chain or (
            chain.index(architecture) + 1 >= len(chain)
            or packages[chain.index(architecture) + 1]["name"] != "5. Arquitectura de Integración"
        ):
            raise ValueError("WebEA service is outside the selected integration package")

    elements = []
    target_pages = {
        key: f"EARoot/{'references' if element.get('referenceOnly') else 'target'}/{key}.htm"
        for key, element in records.items()
    }
    for key, element in sorted(records.items()):
        parent = guid(element["parentGuid"])
        lineage = {key}
        ancestor = parent
        while ancestor in records and ancestor not in lineage:
            lineage.add(ancestor)
            ancestor = guid(records[ancestor]["parentGuid"])
        reference = element.get("referenceOnly")
        if not reference and (ancestor != packages[-1]["guid"] or (key != target and target not in lineage)):
            raise ValueError(f"WebEA element does not have observed target-local ownership: {key}")
        if reference and (key == target or target in lineage or not any(
            not owner.get("referenceOnly") and any(
                rel.get("targetGuid") and guid(rel["targetGuid"]) == key for rel in owner.get("relationships", [])
            ) for owner in records.values()
        )):
            raise ValueError(f"WebEA reference is not explicitly linked from the target: {key}")
        if element.get("attachmentsReviewed") is not True:
            raise ValueError(f"WebEA attachments have not been inventoried: {key}")
        owner_package = "0.0" if reference else package_id
        elements.append({
            "id": f"{owner_package}:{key}", "package": owner_package, "name": element["name"],
            "rawName": element["name"], "stereotype": element.get("stereotype"), "tocType": element["type"],
            "page": target_pages[key], "ownId": key, "parentId": parent, "guid": key, "tocFile": "webea.json",
        })
        pages[target_pages[key]] = render_page(key, element, target_pages, files, scopes)

    if guid(service["parentGuid"]) != packages[-1]["guid"]:
        raise ValueError("WebEA service parent differs from its observed package")
    for name, data in files.items():
        if name.startswith(("images/", "documents/")):
            pages[name] = data
    pages[TOC] = json.dumps({
        "source": "webea", "snapshotSha256": digest, "resolution": resolution,
        "packages": packages, "elements": elements,
        **({"externalSequenceEndpoints": scopes} if scopes else {}),
    }, ensure_ascii=False, sort_keys=True, indent=2).encode("utf-8")
    return pages


def render_page(key, element, target_pages, files, scopes):
    label = " ".join(part for part in (element["name"], element["type"],
                                     f'«{element["stereotype"]}»' if element.get("stereotype") else "") if part)
    props = {"UUID": key, "Name": element["name"], "Type": element["type"],
             "Stereotype": element.get("stereotype"), "Status": element.get("status"),
             "Modified": element.get("modified")}
    blocks = [
        f'<!doctype html><meta charset="utf-8"><title>{escape(label)}</title><h1 class="ObjectTitle">{escape(label)}</h1>',
        '<table class="ObjectDetails">' + "".join(f"<tr><td>{name}:</td><td>{escape(value)}</td></tr>"
                           for name, value in props.items() if value) + "</table>",
    ]
    if element.get("notes"):
        blocks.append(f'<div class="ObjectDetailsNotes">{escape(element["notes"])}</div>')
    relations = []
    flows = []
    external_flows = []
    directory = posixpath.dirname(target_pages[key])
    for rel in element.get("relationships", []):
        name = rel["target"]
        related = guid(rel["targetGuid"]) if rel.get("targetGuid") else None
        title = escape(name)
        href = ""
        if related in target_pages:
            href = posixpath.relpath(target_pages[related], directory)
            title = f'<a href="{href}">{title}</a>'
        if is_sequence(rel["connection"]):
            if rel.get("direction") and not rel.get("observedDirection"):
                raise ValueError(f"WebEA sequence direction lacks observed evidence: {key}: {name}")
            if related in target_pages:
                flows.append([escape(related), escape(rel.get("direction") or ""), escape(rel.get("label") or "")])
            elif (related in scopes and scopes[related]["name"] == name
                  and external_sequence_proven(key, related, rel)):
                external_flows.append([escape(value) for value in (
                    related, name, rel.get("connectorGuid") or "", rel.get("observedDirection") or "",
                    scopes[related]["evidence"],
                )])
            else:
                raise ValueError(f"WebEA sequence has an uncaptured endpoint: {key}: {name}")
        relations.append([title, *(escape(rel.get(field) or "") for field in ("type", "connection", "direction", "notes")),
                          escape(href)])
    if relations:
        blocks.append(table(("Object", "Type", "Connection", "Direction", "Notes", "WebEA target path"), relations))
    if flows:
        blocks.append(table(("WebEA SequenceFlow target GUID", "Direction", "Label"), flows))
    if external_flows:
        blocks.append(table(("WebEA out-of-scope SequenceFlow GUID", "Target", "Connector GUID",
                             "Observed direction", "Scope evidence"), external_flows))
    for observed in element.get("tables", []):
        blocks.append(table(observed["headers"], [[escape(cell) for cell in row] for row in observed["rows"]]))
    embedded_count = 0
    for attachment in element["attachments"]:
        name = attachment.get("file")
        if not name or not name.startswith("documents/") or name not in files:
            raise ValueError(f"WebEA attachment could not be verified: {key}: {attachment.get('name')}")
        href = escape(posixpath.relpath(name, directory), quote=True)
        if attachment.get("kind") == "linked-document":
            embedded_count += 1
            if PurePosixPath(name).suffix.lower() not in (".htm", ".html") or embedded_count > 1:
                raise ValueError(f"unsupported WebEA embedded document layout: {key}")
            blocks.append(f'<iframe src="{href}"></iframe>')
        else:
            blocks.append(f'<a href="{href}">{escape(attachment["name"])}</a>')
    return "\n".join(blocks).encode("utf-8")


def projection_path(root, relative):
    path = root / relative
    if path.resolve() != path or root not in path.parents:
        raise ValueError(f"unsafe WebEA generation view path: {relative}")
    return path


def write_projection(snapshot):
    manifest, files = projection(snapshot)
    root = view_root(snapshot, files)
    for relative, data in files.items():
        path = projection_path(root, relative)
        if not path.is_file() or path.read_bytes() != data:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    return manifest, root


def view_root(snapshot, files):
    return snapshot / VIEW / hashlib.sha256(files[TOC]).hexdigest()


def verify_projection(snapshot):
    manifest, files = projection(snapshot)
    root = view_root(snapshot, files)
    for relative, data in files.items():
        if _read(root, relative) != data:
            raise ValueError(f"WebEA generation view is stale: {relative}")
    if {path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file()} != files.keys():
        raise ValueError("WebEA generation view contains files outside the current capture")
    return manifest, root


def workspace_source(repo, service, inputs):
    relative = f"input/sparx/{service}/snapshot"
    if inputs.get("sparx") != relative:
        raise ValueError(f"WebEA requires inputs.sparx = {relative}")
    config = inputs.get("webea") or {}
    base_url = config.get("baseUrl", "")
    endpoint_url(base_url)
    snapshot = (repo / relative).resolve()
    if snapshot != repo.resolve() / relative:
        raise ValueError("WebEA snapshot escapes its configured path")
    if not (snapshot / MANIFEST).is_file():
        raise ValueError(f"{relative}/manifest.json missing; capture with @sparx-webea-capturer")
    manifest, root = verify_projection(snapshot)
    if manifest["service"] != service or manifest["baseUrl"] != base_url:
        raise ValueError("WebEA capture belongs to another service or model URL")
    if manifest["resolution"].get("architecture") != config.get("architecture"):
        raise ValueError("WebEA capture belongs to another architecture")
    if config.get("architectureGuid") and guid(config["architectureGuid"]) != guid(manifest["resolution"]["architectureGuid"]):
        raise ValueError("WebEA capture belongs to another architecture GUID")
    if config.get("serviceGuid") and guid(config["serviceGuid"]) != guid(manifest["resolution"]["guid"]):
        raise ValueError("WebEA capture belongs to another service GUID")
    return root.relative_to(repo.resolve()).as_posix()
