# Generic REST-orchestration backend (`rest-orchestration-ir`, IR v1 / v1.1 / v1.2)

A generic, plan-driven backend for HTTP services of the `claro-spring-ms` archetype
(v1.0.1, legacy JPA profile baseline) whose behavior is an orchestration of remote
REST calls without their own persistence. It is selected by the **shape of the plan**
(`plan.pattern: rest-orchestration-ir` carrying a valid closed IR), never by the
service name. Services already handled by a typed backend (`TYPED_BACKEND_SERVICES`),
the single-entity FULL model, `remote-orchestration`, BFF, JDBC or batch keep their
current backend: typed dispatch by name runs first and is unchanged.

Generic does not mean inventive: the IR is a closed vocabulary. Every element carries
evidence; anything outside the vocabulary stops with an explicit `IRError`
(`unsupported step kind ...`, `unsupported attribute(s) ...`) and nothing is rendered
as a placeholder. Open source questions stay in `unresolved` and keep the service
functionally not ready.

## Pipeline

1. Gate CLEARED (sparx-only or OpenAPI), semantic review and resume authorization as usual.
2. `sparx-analyzer` writes `.factory/rest-orchestration-ir.yml` (IR below) from the
   authoritative branch and its attachments, citing literals.
   In sparx-only mode `reconcile_specs.py` (run through `workspace_cli.py run <service> ...`)
   reconciles `sparx-http-contract.yml` with a target-local `sparx-spec.yml` without
   whole-export semantic units: when `sparx-spec.yml#/traceability/sourceUnits` is empty,
   its `evidenceIds` must belong to `.factory/sparx-authoritative-endpoint-detail.yml`
   (bound by `sparx-spec.yml#/authority/detailSha256`) and every `<binding>#<literal>`
   in its `evidence` lists is grounded in the hash-checked sources declared by
   `rest-orchestration-ir.yml#/sourceBindings` (target attachment closure only). The
   result records `traceability.sparx.evidenceModel: target-local-endpoint-detail`.
3. `workspace_cli.py run <service> .opencode/skills/reconcile-service-spec/scripts/consolidate_rest_orchestration_ir.py`
   validates the IR, grounds every evidence literal in its bound, hash-checked source
   (only sources of the target-local `sparx-attachments.yml` closure), checks that the
   IR operations, operationIds, headers (name + required), path/query parameters and
   body equal the reconciled contract, and writes `service-spec.yml` with
   `pattern: rest-orchestration-ir`, `restOrchestration`, `restOrchestrationSource` and
   `readiness.functionalGenerationReady` / `readiness.restOrchestrationBlockers`.
   Ready only when the IR `unresolved` list is empty AND the reconciled spec is
   `strictImplementationReady` (else `implementationReady`).
4. `workspace_cli.py run <service> .opencode/skills/plan-service-implementation/scripts/rest_orchestration_ir_plan.py <service> --archetype archetypes/claro-spring-ms/v1.0.1`
   (or from the repository root) writes `full-planning-input.yml`,
   `generation-parameters.yml` and `implementation-plan.yml` (version 3, `plan.pattern:
   rest-orchestration-ir`, the IR copied into `plan.restOrchestration`, exact file inventory).
5. `workspace_cli.py materialize <service>` -> `full_materializer` -> `feasibility_preflight`
   -> `rest_orchestration_ir_materializer` (gate recomputed, IR revalidated, plan/spec/
   parameters/archetype hashes checked, file protection, manifest last).

## Archetype decisions respected (claro-spring-ms 1.0.1)

- D-012: the POM is assembled from the template untouched; the backend adds no
  dependency (Spring `RestClient` from `spring-boot-starter-web`, Jackson, Lombok,
  validation and test starters are baseline).
- D-011: JPA/Oracle/Hikari baseline dependencies stay in the POM; no entity or repository is
  generated. IR 1.2 `sql-insert`, `sql-select` and `sql-update` execute native statements through the
  baseline JPA `EntityManager` (no added dependency).
- D-013: `ActivityLogger`/`ConstanApi` come from the archetype; one `ACT_<OP>_<STEP>`
  constant per IR step (value = the step `activity`) is inserted after the
  `ACTIVIDADES (LOGS)` marker; every step runs inside `inicioActividad`/`finActividad`;
  `RequestHeaders` record with the declared roles; `[txId] ` / `[SIN-TRANSACTION] `
  prefix; the service logs the body with `logContenido`. Request headers travel in the
  `FlowContext` (built by the controller), so the independent validator checks these
  obligations for this pattern instead of the literal `RequestHeaders` in the service
  implementation: record with the planned roles, built in every controller entry,
  prefix derived from it and passed with it to every `FlowContext`, `logContenido` with
  the prefix per operation, activity markers in `Activities`, and every step constant in
  `ConstanApi` used by its flow. Other patterns keep their unchanged check.
- D-015: `application.properties` is created only when absent (assembler). IR 1.1
  external property placeholders are appended only to that newly created file.
- D-014: generated main and test Java is written for the reference `checkstyle.xml`
  (no magic numbers, braces, operator/comma wrap, line length); the preventive
  `style_lint` result is in `materialization-report.yml`. Only the official Maven
  Checkstyle run can pass the gate (reported `unverified`).

## IR v1 (`service-spec.yml#/restOrchestration`)

Evidence entries are `"<bindingId>#<literal text>"`; the literal must occur in the
visible text of the bound source (accents, case and whitespace ignored, >= 5 chars).

```yaml
irVersion: 1
kind: rest-orchestration-ir
service: <target service>                 # workspace/target name
sourceBindings: [{id: S1, path: input/sparx/..., sha256: <hex>}]
headers:                                  # inbound headers = contract header params; all forwarded when a call says forwardHeaders
  - {name: x-correlation-id, required: true, evidence: [...]}
requestHeaders: {transactionId: <header>, userId: <header>, applicationName: <header>, evidence: [...]}   # D-013 roles (>= 1)
contractErrors: {missingHeader: <functional code>, malformedBody: <functional code>, evidence: [...]}
errorResponse: {message: <literal>, typeSource: exception-class, errorListField: <camelCase|null>, errorJoin: <text>, evidence: [...]}
errors:                                   # catalogue; detail placeholders {field} {detail} {service}
  - {code: IDF1, category: functional, httpStatus: 400, detail: "...", evidence: [...]}
  - {code: IDT1, category: technical, technicalKind: timeout|unavailable|internal, httpStatus: 504, detail: "...", evidence: [...]}
dependencies: [{id: <lowerCamel>, service: <remote service name>, evidence: [...]}]
responses:                                # success answers (< 400)
  - {id: ok, httpStatus: 200, fields: [{name: data.reference, value: <valueRef>}], evidence: [...]}
operations:
  - {operationId, method, path, requestBody: json-object|null, parameters: {path: [names], query: [{name, required}]},
     steps: [...], defaultResponse: <response id, required unless the flow always ends>, evidence: [...]}
unresolved: [{id, description}]           # non-empty => not functionally ready
```

Exactly one technical error per `technicalKind` is mandatory (dependency timeouts,
unavailability, HTTP >= 500/uncontrolled failures and unexpected faults use them).

### Value references

`request` / `request.<dotted.path>` (numeric segments index arrays), `params.<name>`,
`header.<name>` (declared), `var.<name>[.<path>]` (defined on every path before use),
`literal:<text>`, `int:<digits>`, `bool:true|false`, `null`,
`{lookup: {from, list, keyField, key, valueField}}` (first element of `from.list`
whose `keyField` equals `key`), `{json: <ref>}` (JSON document held by a text value),
and (IR 1.1 only) `property.<name>` (a declared external property).

### IR v1.1: externalized runtime configuration (backward compatible)

`irVersion: '1.1'` (YAML `1.1` is normalized to the text `'1.1'`) accepts everything of
IR 1 plus the optional top-level section `externalProperties`. IR 1 documents stay valid
and generate exactly the same files; `externalProperties` in an IR 1 document is rejected.

```yaml
irVersion: '1.1'
externalProperties:
  - name: propKeyRucEmisor                      # lowerCamel, unique; referenced as property.propKeyRucEmisor
    property: emission.company-defaults.ruc-emisor-key   # dotted kebab-case Spring path, unique;
                                                # not under orchestration.dependencies./spring./server./logging./management.
    env: PROP_KEY_RUC_EMISOR                    # UPPER_SNAKE environment variable, unique
    required: true                              # true: no default, startup fails without a value
    description: optional single-line text
    evidence: ["S8#propKeyRucEmisor"]           # grounded like every other element
```

There is no value/default attribute (closed shape): values are deployment
prerequisites and are never taken from documentation or invented. A property is a value
reference only (lookup keys, `assign`, `set-default` values, fills, query/path values,
response fields); it is not an assignable or validated field. Typical use: the key of a
configuration lookup whose literal key is not documented, e.g.
`{lookup: {from: var.config, list: data, keyField: configKey, key: property.propKeyRucEmisor, valueField: configValue}}`.

Generation: `configuration/ExternalProperties` (`@Component`, constructor `@Value`
injection of `${<property>:${<ENV>}}` when required, `${<property>:${<ENV>:}}` when
optional; `get(name)` returns the text, `MissingNode` when an optional value is blank,
and rejects undeclared names), flows that use a property receive it by constructor,
`ExternalPropertiesTest`, and `EXTERNAL-CONFIGURATION.md` (names, Spring paths,
environment variables, required flag, evidence and the dependency endpoint properties).
`<property>=${<ENV>}` lines are appended to `src/main/resources/application.properties`
only when the assembler creates that file (D-015); an existing file is never read or
modified and `materialization-report.yml#/externalConfiguration/properties` then reports
each property as `not-written` (to be provided in the environment configuration).

### IR v1.2: persistence writes, bounded expressions, per-call headers (backward compatible)

`irVersion: '1.2'` (YAML `1.2` is normalized to `'1.2'`) accepts everything of IR 1.1 plus the
constructs below; using any of them in an IR 1/1.1 document is an `IRError`, and IR 1/1.1
documents generate exactly the same files as before (the 1.2 runtime is rendered only for 1.2).

- Step `sql-insert` `{table, columns: [{column, value, type?: text|integer|timestamp} | {column, sql: SYSDATE}],
  technical: {timeout, unavailable, internal}, store?}`: one `INSERT INTO <table> (...) VALUES (...)` with the
  literal identifiers of the Sparx SQL, values bound as positional parameters (`timestamp` = ISO-8601 local
  date-time text) and the `SYSDATE` keyword kept literally when the source says so. Rendered as
  `persistence/SqlInsert` + `persistence/SqlWriter` (JPA `EntityManager` native query of the D-011 baseline,
  `@Transactional` per statement, no entity/repository/added dependency). Query timeouts, persistence/data-access
  failures and other faults raise the declared technical codes (any technical catalogue code per kind, so a
  source that maps every database failure to 503 is representable). `store` keeps the update count.
- Step `sql-update` adds a mandatory, nonempty `where: [{column, value, type: text|integer}]` list
  (equality predicates joined with `AND`) and optional `onEmpty` (a catalogued functional error when
  no rows change). Each assignment can additionally use `lookup: {table, column, where: {column,
  value, type: text|integer, upperCaseColumn?}}` instead of `value` or `sql`. The lookup is a scalar
  subquery; `upperCaseColumn: true` wraps the lookup filter column in `UPPER` and leaves the bound
  value unchanged. Table and column identifiers are validated literals. The same JPA writer
  runs the update in a transaction and `store` optionally keeps the affected-row count.
- Value expressions `{concat: [refs]}` (texts of present operands), `{add: [refs]}` (integer sum, absent when an
  operand is not an integer), `{coalesce: [refs]}` (first non-empty), `{list: [refs]}` (JSON array),
  `{nowPlusMinutes: ref}` and `now` (injectable `Clock`, ISO-8601 local date-time, seconds precision).
- Decision comparisons `less-than | less-or-equal | greater-than | greater-or-equal` with `against: <ref>`
  (numeric; false when either side is not a number).
- `remote-call` options: `headers: [{name, value}]` (explicit outbound headers, absent values not sent; may be
  combined with or replace `forwardHeaders`), `failureStore: <var>` (a timeout, unavailability or HTTP >= 500 does
  NOT raise the technical error: the flow continues with `{kind, message}` stored there and `store` = null),
  `statusStore: <var>` (answered HTTP status). An outcome/`otherwise` `fail` may use a technical code.
  A token acquisition is an ordinary `remote-call` whose answer is used later, e.g.
  `Authorization: {concat: ['literal:Bearer ', 'var.token.access_token']}`; credentials are `externalProperties`.
- `errorResponse.bodyPaths: {status|code|subType|type|message|detail: <dotted body path>}` writes the error body
  at the contract paths (`ErrorResponse` with `@JsonValue`); without it the flat body is unchanged.
- `assumptions` / `limitations`: `[{id, statement, evidence?}]`. Assumptions are conservative delegated choices;
  limitations are documented source gaps that are NOT implemented (e.g. sequential execution per business key
  without a documented locking mechanism, an integration the vocabulary cannot represent). Both are copied to the
  plan, `assumptions-register.yml` and `EXTERNAL-CONFIGURATION.md`; open questions that must block stay in
  `unresolved`.

Tests: `ExpressionsTest`, `RemoteContinuationTest`, `SqlInsertTest`, `SqlUpdateTest` and `SqlSelectTest` for their respective persistence steps; flow tests use a
mocked `SqlWriter` and a fixed clock (2026-01-01T00:00:00Z); `<step>TechnicalFailure` scenarios cover calls with
`failureStore`; numeric comparisons are not steered by synthetic inputs (unreachable branches are reported).

### Step kinds (closed set; every step has `id`, `kind`, `activity`, `evidence`; decisions have no activity)

| kind | attributes | runtime semantics |
|---|---|---|
| `require-fields` | `fields` (path refs), `error` | absent/null/blank -> error with `{field}` |
| `allowed-values` | `field`, `values`, `error` | present value not in literals -> error (numbers by value) |
| `require-when` | `field`, `when {field, equals}`, `error` | conditional mandatory |
| `remote-call` | `dependency`, `method`, `path`, `pathVariables?`, `query?`, `body?`, `forwardHeaders`, `outcomes [{statuses, then: continue/fail/respond, error?, response?}]`, `otherwise`, `technical {timeout, unavailable, internal}`, `cache? {ttlMinutes, staleOnTechnicalFailure}` (GET only), `store` | answer body stored in `var.<store>`; statuses >= 500, timeouts and connection failures are technical; with `cache` a fresh answer is reused for the TTL and, if declared, the last cached answer is used on a technical failure (logged), otherwise the declared IDT is raised |
| `template-validate` | `template`, `target`, `rules {separator, ignorePrefix, mandatory, conditional, notApplicable, arrayTypeLabel, types {label: string/number/integer/date/boolean}}`, `messages {mandatory: "{path}", type: "{path} {type}"}`, `error`, `templateMissingError` | template objects walked recursively, keys with `ignorePrefix` skipped, a list template `[elementTemplate]` applied element-wise; all findings accumulated, joined with `errorJoin` in the detail and returned in `errorListField`; unknown marks/types/shapes are configuration faults (internal error) |
| `set-default` | `target` (request/var path), `value` | write only when absent/blank |
| `map-value` | `source`, `mapping {text: text}`, `store`, `unmappedError` | declared equivalence |
| `assign` | `store`, `value` | |
| `build-document` | `template`, `fills [{target, value}]`, `store`, `templateMissingError` | private copy of an object template, then the declared fills |
| `decision` | `condition {value, operator: equals/not-equals/in/not-in/empty/not-empty, values?}`, `then`, `else?` | |
| `fail` | `error` | last step of its list |
| `respond` | `response` | last step of its list |

### Not supported in IR v1 / v1.1 / v1.2 (stop with `IRError`, never approximated)

Persistence outside the bounded IR 1.2 steps (entities, repositories, DELETE, MERGE, or arbitrary SQL), loops/iterations over remote calls,
parallel calls, retries/backoff, compensation/rollback chains, messaging (Kafka, events),
file/batch I/O, arithmetic or date calculations other than the IR 1.2 expressions, string formatting,
custom per-call header mapping before IR 1.2, SOAP/non-JSON bodies, distributed locks,
typed DTO generation from schemas (bodies are `JsonNode`), list-level obligation marks
inside validation templates, response headers, multiple success statuses chosen at
run time other than declared responses, and per-operation header sets (headers are
global to the IR). Archetypes other than `claro-spring-ms` are rejected by the planner.

## Generated components

`orchestration/` runtime (`JsonPaths`, `Values`, `Checks`, `TemplateRules`,
`TemplateValidator`, `Steps`, `FlowContext`, `Activities`, `Branch`, `RemoteCall`,
`RemoteExecutor`, `ResponseCache`) and one `<Operation>Flow` per operation; `client/`
(`RemoteGateway`, `RemoteGateways`, `RemoteResponse`, `TechnicalFailure`);
`configuration/` (`ClientConfig`: mandatory
`orchestration.dependencies.<kebab-id>.base-url`, fixed `connect-timeout-seconds=1` / `read-timeout-seconds=3` (archetype D-030, static, not environment variables); `ClockConfig`; IR 1.1 `ExternalProperties` when declared); `exception/` (`ServiceOperationException`,
`ErrorCatalog`, `GlobalExceptionHandler`); `dto/` (`RequestHeaders`, `ErrorResponse`);
`controller/` + `controller/impl/`; `service/` + `service/impl/`.

Tests (JUnit 5/Mockito, no Spring context): runtime tests, `ErrorCatalogTest` (one
per code), `GlobalExceptionHandlerTest`, a standalone MockMvc controller contract test
(delegation, malformed body, missing required header), a service-implementation test
(delegation to every flow; covers the D-013 body logging) and one flow-scenario test per
operation. Scenarios (`rest_orchestration_ir_scenarios.py`) are derived from the IR only:
a Python model of the generated runtime executes the operation on synthetic inputs built
by a repair loop that satisfies only the IR's own checks (required fields `"v"`/`{}`,
declared literals, mapped values, lookup elements keyed by the value the flow will use,
including `property.<name>` test values, `"{}"` for templates/documents, decision
literals). Kept scenarios: the natural path, every decision branch, every non-continue
remote outcome and `otherwise`, every declared rejection, missing/rejecting
lookup-provided templates. Each test runs the real `RemoteExecutor` over one mocked
`RemoteGateway` per dependency and asserts the declared response (status and scalar
fields) or the catalogued error code computed by the model; a scenario the model cannot
predict (configuration fault, unexpected exception) is dropped, and steps/branches no
scenario reaches are listed `uncovered` with the reason in `tests-traceability.yml`.
`coverage-scope.yml` is static (`not-verified`): JaCoCo, Maven and Checkstyle are never
claimed.

## Known gap against archetype decision D-027

SQL steps (insert/update/select) are executed by generated `SqlWriter`/`SqlReader` through `EntityManager` native queries with bound parameters and unqualified tables. The D-027 layout of `claro-spring-ms/1.0.1` (entities, Spring Data repositories with static named-parameter `@Query`, record DTOs, mapper, controller/service interface+Impl, `exception` package) is NOT rendered by this backend: the IR has no entity or primary-key metadata and a faithful migration needs a new, evidenced IR extension. The plan reports it as `persistenceModel.conventionGap` (documented-not-implemented). A service that needs the D-027 layout is maintained manually under explicit authorization (as dom-orderout) until a backend is extended.

