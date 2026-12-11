"""Read a verified WebEA snapshot into the structural Sparx index format."""

import hashlib
import json
from pathlib import PurePosixPath


def _read(root, relative):
    path = PurePosixPath(relative)
    if (path.as_posix() != relative or path.is_absolute() or ".." in path.parts
            or "\\" in relative or ":" in relative):
        raise ValueError(f"invalid snapshot path: {relative!r}")
    resolved = (root / relative).resolve()
    if root not in resolved.parents or not resolved.is_file():
        raise ValueError(f"missing file or path outside snapshot: {relative!r}")
    return resolved.read_bytes()


def _guid(value):
    if not isinstance(value, str) or not value.strip().strip("{}"):
        raise ValueError("missing WebEA GUID")
    return value.strip().strip("{}").casefold()


def build_webea_index(root, repo, page_key_for, evidence_id):
    """Index only manifested files; keep locators relative to their original JSON."""
    source = root.relative_to(repo).as_posix()
    manifest_bytes = _read(root, "manifest.json")
    manifest = json.loads(manifest_bytes)
    resolution = manifest["resolution"]
    if resolution["method"] not in ("elements", "packages") or not resolution["path"]:
        raise ValueError("missing WebEA resolution evidence")
    elements, verified = {}, {"manifest.json": hashlib.sha256(manifest_bytes).hexdigest()}

    def verified_file(relative, expected, directory):
        if not relative.startswith(directory + "/") or relative in verified:
            raise ValueError(f"unexpected or duplicate WebEA file: {relative!r}")
        data = _read(root, relative)
        actual = hashlib.sha256(data).hexdigest()
        if actual != expected:
            raise ValueError(f"WebEA hash mismatch: {relative}")
        verified[relative] = actual
        return data

    for item in manifest["elements"]:
        relative = item["file"]
        element = json.loads(verified_file(relative, item["sha256"], "elements"))
        if isinstance(element, str):
            element = json.loads(element)
        guid = _guid(item["guid"])
        if (guid in elements or _guid(element["guid"]) != guid
                or not isinstance(element["name"], str) or not element["name"].strip()):
            raise ValueError(f"duplicate or inconsistent WebEA element: {relative}")
        elements[guid] = relative, element
    target = elements[_guid(resolution["guid"])][1]
    if target["name"].casefold() != manifest["service"].casefold() or target.get("stereotype") != "Servicio":
        raise ValueError("WebEA resolution does not identify the manifested service")
    images = manifest.get("images", {})
    for relative, digest in sorted(images.items()):
        verified_file(relative, digest, "images")

    pages = []
    for relative, element in sorted(elements.values(), key=lambda item: item[0]):
        file = f"{source}/{relative}"
        key = page_key_for(relative)

        def evidence(evidence_type, position, locator, **values):
            return {"evidenceId": evidence_id(key, evidence_type, position), "sourcePage": file,
                    "locator": locator, **values}

        links = []
        for field in ("usage", "relationships"):
            for position, link in enumerate(element.get(field, [])):
                guid = link.get("targetGuid") if field == "relationships" else link.get("guid")
                match = elements.get(_guid(guid)) if guid else None
                links.append(evidence(
                    "link", len(links), f"/{field}/{position}",
                    text=link.get("target") if field == "relationships" else link.get("name"),
                    href=None, target=f"{source}/{match[0]}" if match else None,
                    kind="internal-page", resolved=match is not None, targetGuid=guid,
                ))
        notes, text = [], []
        if element.get("notes") not in (None, "", "No Contents"):
            block = evidence("text", 0, "/notes", text=element["notes"])
            text.append(block)
            notes.append(evidence("note", 0, "/notes", textBlockEvidenceId=block["evidenceId"]))
        assets = []
        for position, image in enumerate(element.get("images", [])):
            path = image["file"]
            if path not in images:
                raise ValueError(f"unmanifested diagram image: {path}")
            assets.append(evidence("image", position, f"/images/{position}", source=path,
                                   target=f"{source}/{path}", kind="local-asset",
                                   resolved=True, captureKind=image.get("kind")))
        pages.append({
            "id": element["guid"], "evidenceKey": key, "file": file,
            "title": element["name"], "objectTitle": element["name"],
            "elementName": element["name"], "elementType": element.get("type"),
            "stereotype": element.get("stereotype"), "packageName": element.get("packagePath"),
            "breadcrumbText": element.get("packagePath"), "links": links,
            "notes": notes, "textBlocks": text, "imageReferences": assets,
            "properties": [
                evidence("property", i, f"/taggedValues/{i}", label=tag["name"], notes=tag.get("notes"))
                for i, tag in enumerate(element.get("taggedValues", []))
            ],
            **{field: [] for field in (
                "breadcrumb", "anchors", "headings", "tables", "visualMetadata", "legends",
                "lifecycleStates", "operations", "activities", "processes", "diagrams",
                "imageMaps", "parentCandidates", "children",
            )},
            "parent": None, "webea": element,
        })
    fingerprint = hashlib.sha256(json.dumps(verified, sort_keys=True).encode()).hexdigest()
    links = [link for page in pages for link in page["links"]]
    return {
        "source": {"path": source, "kind": "webea", "fingerprint": fingerprint,
                   "fileCount": len(verified), "resolution": resolution,
                   "discrepancies": manifest.get("discrepancies", [])},
        "statistics": {"htmlFiles": 0, "indexedPages": len(pages), "internalLinks": len(links),
                       "unresolvedLinks": sum(not link["resolved"] for link in links),
                       "externalLinks": 0, "warnings": 0, "errors": 0},
        "pages": pages, "relationships": [], "validation": {"warnings": [], "errors": []},
    }
