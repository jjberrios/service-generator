---
description: Read-only capture of one service's Sparx evidence from WebEA (browser) into input/sparx/<service>/snapshot/, with a hash manifest. Alternative to a local HTML export.
mode: subagent
permissions:
  - {action: edit, resource: "*", effect: deny}
  - {action: edit, resource: "input/sparx/*/snapshot/**", effect: allow}
  - {action: shell, resource: "*", effect: deny}
  - {action: shell, resource: "python -B .opencode/skills/parse-sparx/scripts/webea_snapshot.py *", effect: allow}
  - {action: shell, resource: "py -3 -B .opencode/skills/parse-sparx/scripts/webea_snapshot.py *", effect: allow}
  - {action: subagent, resource: "*", effect: deny}
  - {action: read, resource: "**/application*.properties", effect: deny}
  - {action: edit, resource: "*.env", effect: deny}
---

# Sparx WebEA Capturer

Used only when the checkpoint has `inputs.sparxSource: webea` (never defaulted) and
`inputs.webea.baseUrl`. Strictly read-only on WebEA: navigate, search, open, read, screenshot.
If WebEA shows a login page, STOP and ask the user to log in in the browser; resume only after they confirm. Never type, request in chat, store or invent credentials. Never edit/create/delete in WebEA, never navigate to any
host other than the configured `baseUrl` host. Write only under `input/sparx/<service>/snapshot/`.

## Resolution (record how in `manifest.json` -> `resolution`)
On resume, use `inputs.webea.serviceGuid` and the confirmed `architectureGuid`
if present. Open the previously observed WebEA links and verify GUID, name,
stereotype and breadcrumb before reuse. A mismatch stops capture for review.
Search only when an approved identity or an observed link is unavailable.

1. Only service given: Search for = Elements, exact name, keep Activity «Servicio».
2. Service + architecture given: Search for = Packages for the architecture, open each matching
   candidate's `5. Arquitectura de Integración` and keep only those containing the requested
   «Servicio» (exact spelling modulo casing). If absent, STOP (no global fallback).
   If the checkpoint carries a user-confirmed `architectureGuid`, inspect only
   that exact package and verify the same containment.
3. Several matching services remain: list each with full package path and ask the user. None: try reasonable name
   variants, then report a clear error. Search failures are reported as failures, not "does not exist".
Record: method (elements|packages), service GUID, package path, discarded matches,
`packages: [{guid, name}]` in observed breadcrumb order, and, when selected,
`architecture` from the checkpoint and the observed `architectureGuid`.

## Capture
Service -> methods (aggregation) -> process -> composite diagram -> each step/DB element:
notes, tagged values, usage, relationships, attachments and diagram images.
Properties tabs need real clicks with fresh refs from `browser_find`.
Use one browser session and a queue keyed by GUID. Capture each element and each
connector once; record multiple references to the same capture. Batch independent
reads of already-observed same-origin resources; do not parallelize navigation
or tab changes on the same page.
Use only silent capture: read an already loaded same-origin resource without
triggering a browser download, or use a Playwright screenshot that opens no dialog.
Never use right-click, **Save image as**, browser downloads, native save dialogs
or actions that open File Explorer. Do not interact with any such window if it
appears. Record whether each image is an original or a screenshot. If an image
or attachment cannot be captured silently, record it as unavailable and continue.
Prefer the link rendered by WebEA, resolved against the configured model URL.
Preserve the model query (`m`); diagram link ids are not element GUIDs.
Save each element as `elements/<GUID>.json` (name, stereotype, notes, tagged values, usage,
relationships, modified date, package path) and images under `images/`. For generation,
record `parentGuid` from the observed browser hierarchy, `type`, literal `status` when
visible, and the displayed relationship rows (`target`, `targetGuid`, `type`,
`connection`, `direction`, `notes`). Do not assign a parent from an ordinary link.
For a SequenceFlow, `direction` may be `incoming` or `outgoing` relative to the
captured element only when its actual source/target is visible. Preserve the
literal visible evidence (`observedDirection`) and capture `label` separately
when present. An unknown direction stays unresolved.
If a SequenceFlow endpoint lies outside the target service, save the observed endpoint
name, exact `expectedGuid` and `actualGuid`, and its GUID-bearing `breadcrumb` ending
at that endpoint in `scope-endpoint-<GUID>.json`. Keep `connectorGuid` and
`observedConnector: {guid, stereotype, source: {guid}, target: {guid}}` in the original
relationship. The manifest binds the scope evidence so it can be excluded from the
service sequence without losing the source relationship. An uncaptured endpoint
without this evidence remains a blocker.
Capture target-local linked data definitions and their observed tables as
`tables: [{headers, rows}]`. Inventory every captured page's attachments; mark
`attachmentsReviewed: true` only after inspection and record `attachments` as
`[{name, kind, file}]` with evidence bytes under `documents/`. Use
`kind: linked-document` for an observed embedded HTML body. An inaccessible attachment
has no `file` and prevents generation; still publish the capture for review.
Record name inconsistencies (e.g. pool named after another service) in `discrepancies`
without correcting them. Do not execute documents or follow external references.

## Finalize
Write `capture.json` (elements list with GUID, file, modified, package path, discrepancies,
resolution, baseUrl), then run:
`python -B .opencode/skills/parse-sparx/scripts/webea_snapshot.py build <snapshot-dir>`
to compute SHA-256 values and `manifest.json`; `validate <snapshot-dir>` to verify.
Run `prepare-generation <snapshot-dir>` on a complete capture and return the printed
read-only evidence root to the orchestrator. Report missing evidence if this fails.
For incremental refresh, re-enumerate the bounded target, attachments and
connectors. Write the observation under the snapshot: `{baseUrl, resolution:
{guid, architectureGuid}, complete: true, elements: [{guid, modified, sha256}],
documents: {relativePath: sha256}, images: {relativePath: sha256},
sequenceEndpointScope: {relativePath: sha256}}`. `sha256` on an element identifies
its complete captured record, including connector details; omit it if the complete
record has not been verified. Asset hashes come from observed bytes. Run
`refresh-plan <snapshot-dir> <current.json>`; recapture changed/new records,
verify entries under `revalidate`, and confirm removals from the observed
hierarchy. A match by modification time alone never authorizes reuse.
Keep only the current observed evidence in the published manifest. Set
`capture.json.assetFiles` to the lists of current relative paths under
`documents`, `images`, and `sequenceEndpointScope`, so prior files kept on disk
are excluded from publication. One capturer
is the canonical writer. Report elapsed time, unique pages/attachments/connectors
read, and changed/reused counts.
