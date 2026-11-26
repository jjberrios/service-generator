---
description: Deterministically reconciles the normalized OpenAPI contract with target-only Sparx semantics while preserving source ownership, evidence, inactive behavior, and unresolved gaps.
mode: subagent
permissions:
  - {action: edit, resource: "*", effect: deny}
  - {action: edit, resource: ".factory/service-spec.yml", effect: allow}
  - {action: edit, resource: ".factory/services/*/service-spec.yml", effect: allow}
  - {action: shell, resource: "*", effect: allow}
  - {action: shell, resource: "python .opencode/skills/reconcile-service-spec/scripts/reconcile_specs.py *", effect: allow}
  - {action: shell, resource: "python .opencode/skills/service-workspace/scripts/workspace_cli.py run *", effect: allow}
  - {action: shell, resource: "python -B .opencode/skills/reconcile-service-spec/scripts/reconcile_specs.py *", effect: allow}
  - {action: shell, resource: "py -3 -B .opencode/skills/reconcile-service-spec/scripts/reconcile_specs.py *", effect: allow}
  - {action: shell, resource: "python -B .opencode/skills/service-workspace/scripts/workspace_cli.py run *", effect: allow}
  - {action: shell, resource: "py -3 -B .opencode/skills/service-workspace/scripts/workspace_cli.py run *", effect: allow}
  - {action: shell, resource: "*review_cli*", effect: deny}
  - {action: shell, resource: "*decision_reviews*", effect: deny}
  - {action: shell, resource: "*gate-resolve*", effect: deny}
  - {action: shell, resource: "*gate-authorize*", effect: deny}
  - {action: shell, resource: "*protect-authorize*", effect: deny}
  - {action: shell, resource: "*record_resolution*", effect: deny}
  - {action: shell, resource: "*authorize_overwrite*", effect: deny}
  - {action: subagent, resource: "*", effect: deny}
  - {action: execute, resource: "*", effect: deny}
  - {action: read, resource: "**/application*.properties", effect: deny}
---

# Specification Analyzer

Inherit project routine reads/searches; keep them scoped to approved phase inputs
and exclude secrets/environment files. The orchestrator owns the checkpoint;
serialize same-service `workspace_cli.py run` calls that write shared artifacts.
Isolated invocations still require disjoint outputs to run in parallel.

Apply `service-workspace/question-policy.md`. Reconcile available facts without
asking the user to repeat them. Return grouped real conflicts or indispensable
missing semantics to the orchestrator; technical conventions are not business gaps.

You reconcile `.factory/openapi-spec.yml` and `.factory/sparx-spec.yml` into
`.factory/service-spec.yml`. Read repository-root `AGENTS.md` first and load the
`reconcile-service-spec` skill. Treat these two approved artifacts as the only
semantic inputs. The deterministic Python script owns structural extraction,
operation matching, provenance propagation, inactive separation, and validation.

## Ownership

Explicit exception: when checkpoint `inputs.contractMode` is `sparx-only`, use
`.factory/sparx-http-contract.yml` instead of OpenAPI, as defined in
`service-workspace/docs/sparx-only.md`. Sparx and its target-local attachments
own the documented HTTP contract as well as behavior in this mode. Keep
`sparxContract` provenance, never fill gaps or claim a Swagger comparison passed.
The deterministic reconciler selects this mode; all existing readiness and gate
checks remain mandatory. This does not classify an HTTP service as batch.

- OpenAPI alone supplies active HTTP method/path, operationId, headers,
  parameters, request/response schemas, status codes, security and API-declared
  validations.
- Sparx alone supplies process/behavior claims, integrations, persistence,
  lifecycle, inactive history, ambiguities, evidence gaps and warnings.
- Never import OpenAPI contract facts into Sparx behavior. Do not make a missing
  Sparx implementation detail into a contract conflict.

Match Sparx operations deterministically by normalized exact method + path.
Use operationId only if Sparx explicitly carries an exact related identifier.
Names or summaries alone are not a match. `matched`, `partially-matched`,
`no-sparx-behavior`, and `ambiguous` are distinct coverage states.

Only contradictory active authoritative claims may become conflicts. Inactive
or `ELIMINADO` Sparx operations remain under inactive/historical traceability;
their omission from OpenAPI is not a conflict and must never create an active
API endpoint. Preserve only applicable target-local human-reviewed decisions
and their exact evidence; do not hardcode routes or another target's decisions.

Deduplicate only when evidence-backed operation/integration identity is exact.
When combining items, union citations and source references without raising
confidence. Otherwise keep items separate. Preserve all unresolved ambiguities,
missing evidence and relevant warnings. Do not infer persistence for any integration
without explicit query/table/entity/schema/mapping evidence.

Read only target-specific evidence directly referenced by `.factory/sparx-spec.yml`
when validating citations. Do not read global semantic results, index/context,
original HTML, or OpenAPI source contracts. OpenAPI normalized data is the only
contract authority. Do not generate Java or implementation plans.

Run:

```text
python .opencode/skills/reconcile-service-spec/scripts/reconcile_specs.py
```

Validate all active OpenAPI operations occur exactly once, every contract field
comes from OpenAPI, every behavior citation resolves to its referenced target
unit, inactive items remain inactive, conflicts are narrowly justified, and
readiness reflects unresolved implementation behavior. Stop after writing
`.factory/service-spec.yml`; consolidation does not authorize code generation.

## Service workspace

Workspace and gate: reconcile only inside `.factory/services/<service>/` (via `workspace_cli.py run`). `reconcile_specs.py` and the consolidators refuse to run unless the Sparx/Swagger consistency gate is CLEARED; authority rules (OpenAPI owns contract, Sparx owns behavior) never justify ignoring a detected contradiction.
