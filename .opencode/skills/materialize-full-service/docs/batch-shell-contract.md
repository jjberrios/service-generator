# Batch shell backend v1

Profile: `batch-shell-jar-spring-xml-log4j-sftp-junit4`.

The selected versioned archetype owns all technical choices. This backend preserves
its Java 8 / Spring XML / log4j / JUnit4+Mockito / shaded JAR templates and utilities.
It does not reread the reference, enable/freeze an archetype, analyze raw Sparx prose,
execute Maven, connect to SFTP or fabricate a Swagger contract.

## Workspace inputs

`.factory/services/<service>/service-spec.yml`:

- `service: {name: <service>, profile: batch-shell}`.
- `readiness.strictImplementationReady: true` and
  `readiness.functionalCodeGenerationReady: true`. No blockers, incomplete operations,
  unresolved evidence/conflicts, HTTP operations or inactive operations.
- `batch`: the normalized IR below, exactly equal to `sparx-spec.yml#/batch`.
  This is a backend input schema, not an automatic raw-Sparx interpreter.

`service-generation-state.yml`: `targetService` and `archetype.path` select the
approved baseline. It must independently have `identity.generationEnabled: true`.
The real `claro-java-8-shell/v1.0.0` remains disabled pending explicit authorization;
only synthetic test copies enable it.

`full-planning-input.yml` contains only:

```yaml
target:
  service: batch-example
  archetype: archetypes/claro-java-8-shell/v1.0.0
  output_directory: output/batch-example
template_parameters:
  GROUP_ID: pe.com.claro.shell
  ARTIFACT_ID: SH_Example
  PROJECT_VERSION: 1.0.0
  BASE_PACKAGE: pe.com.claro.shell.example
  MAIN_CLASS: ExampleMain
  SERVICE_INTERFACE: ExampleService
  PROPERTIES_FILE_BASENAME: Example
```

The two remaining archetype parameters (`BASE_PACKAGE_PATH`, `SERVICE_FIELD`) use
the declared derivations. No guessed coordinates or environment defaults.

## Closed normalized IR (`batch.version: 1`)

Every property, connection, step and outcome has a nonempty `evidence` list such as
`[ea#activity42]`. Every reference must resolve to a source binding id. The binding
contains `{id: ea, path: input/sparx/.../page.htm, sha256: <64 hex chars>}`.
Paths must be relative, inside the Sparx root, with current hashes. The semantic
review is responsible for verifying the meaning of the cited fragment; hashes alone
do not prove semantic correctness.

Required sections:

- `sourceBindings`: nonempty list of `{id, path, sha256}`.
- `properties`: list of `{key, field, secret: true|false, evidence}`. Keys are dotted
  lowercase names; fields are distinct Java identifiers. All values come from the
  environment operator, never the planner or inline Java. Generic reference keys
  (`log4j.file.dir`, `idf*/idt*.codigo/mensaje`) already exist in the template.
- `connections`: list of `{id, username, host, port, password, credentialMode,
  evidence}`. The four connection fields reference declared property keys.
  Password properties must be secret. Only explicitly specified
  `credentialMode: resolved-external` is supported: a usable credential is supplied
  externally. **This does not implement or bypass a specified SOAP decryptor**;
  encrypted/decryption flows fail as unsupported.
- `outcomes`: `{success, sftpFailure, generalFailure, evidence}`. Each outcome names
  an existing external property group (`idf0`, `idf1`, `idt1`, `idt2`, `idt3`).
  No invented numeric codes/messages, HTTP statuses or process exit codes.
- `steps`: nonempty ordered list. Every step has unique Java-identifier `id`, `kind`,
  `evidence` and exactly the following fields (unknown fields/kinds block):

| kind | Additional required fields |
| --- | --- |
| `connect`, `disconnect` | `connection` id |
| `list-mtime`, `list-name` | `connection`, `remoteDirectory`, `date`, `dateFormat`, `onFailure: abort`, `emptyPolicy: success|abort` |
| `for-each` | `list` (prior list step id), nonempty `steps` |
| `download`, `upload` | `connection`, `remoteDirectory`, `localDirectory`, `filename`, `onFailure: abort` |

Directory/date/format/filename operands reference non-secret property keys, except
`filename: $item` inside a loop. Upload reads `localDirectory + filename`; the extracted
utility uses directory concatenation, so operators must provide the required trailing
separator. List date semantics and technical risks are those of the extracted utility
(including current-date fallback for an empty date); the reviewer must confirm that
the target behavior matches. A filename-list uses substring matching, not a regex.

Connect precedes use; disconnect ends use. No connection lifecycle changes or nested
lists/loops inside loops. Unused connection declarations block. Remaining connections
are closed in `finally`. Null listing / unsuccessful transfers abort according to the
explicit policy; outcomes are logged and not propagated, as in the reference.

No raw Java snippets, arbitrary expressions, SOAP/decryption, persistence, retries,
new file filters, midnight business windows, branching or inferred error policy.
Unknown requirements stop the whole generation, never become stubs or empty success.

## Non-HTTP flow (package 7: no OpenAPI, no gate cycle)

1. Authority without OpenAPI: `python .opencode/skills/parse-sparx/scripts/resolve_target_authority.py input/sparx <ws>/sparx-target-authority.yml --target <exact Sparx element name> --non-http` (exactly one of `--openapi` / `--non-http`). The gate rejects an authority that was not produced this way (`kind: sparx-target-authority`, no OpenAPI source). The authority target is the Sparx element name; the gate compares it with the service name ignoring case/punctuation.
2. The normalized candidate is `<ws>/sparx-spec.yml` (`service`, `batch`, optional `warnings`). The gate evaluates this candidate, so it can be CLEARED **before** `service-spec.yml` exists.
3. After the gate is CLEARED, run `workspace_cli.py run <service> .opencode/skills/reconcile-service-spec/scripts/consolidate_batch_spec.py`: it copies the approved IR into `service-spec.yml` (readiness and `unresolved: {}` added; no behavior added) and is refused while the gate is not CLEARED.
4. Evidence is grounded: each entry is `<bindingId>#<literal text>` and the literal (case/accent/whitespace insensitive, at least 5 characters) must occur in the visible text of the bound Sparx page (`batch_evidence.py`, enforced by the gate). A slug or paraphrase fails. Grounding proves the words exist in the cited source, not that the interpretation is right: that is still the semantic review.
5. Planning and materialization are unchanged.

## Non-HTTP consistency gate

`sparx-target-authority.yml` must have the correct target and a resolved selection.
`consistency/batch-review.yml` must have:

```yaml
reviewed: true
reviewedBy: <semantic reviewer>
reviewedAgainst:
  sparxSpecSha256: <hash>
  authoritySha256: <hash>
  archetypeSha256: <hash of selected archetype.yml>
findings: []
```

When `service-spec.yml` already exists its `service` and `batch` must equal the candidate's.

Pending findings block; resolve them against authoritative evidence and review again.
The backend never fills this review or approves it automatically. Human authorization
uses the existing `workspace_cli.py gate-authorize <service> --by ... --statement ...`
and is bound to the evaluation hash. Source changes invalidate release. An existing
`openapi-spec.yml` blocks instead of being silently ignored. The gate reports HTTP
comparison as **not applicable**, not passed.

## Commands and outputs

Run the usual workspace sandbox planner with `--mode full --planning-input
.factory/full-planning-input.yml`, then `workspace_cli.py materialize <service>`.
The parameter resolver dispatches to the same backend. `--dry-run` writes nothing;
partial/Java-only modes are not supported for this profile.

The plan binds spec, planning input, parameter bytes and archetype fingerprint.
Before writing, the materializer recomputes the plan from bound inputs, validates
the exact inventory, rejects obsolete tracked files requiring migration, validates
paths/symlinks and applies `file_protection`/`guard_write`. Manual/untracked/user-owned
files are never overwritten without content-bound approval. Local
`application*.properties` files are never enumerated, read or generated.

All declared templates plus service implementation and JUnit4/Mockito tests are
materialized. Tests mock the protected SFTP factory, verify success, connection
failure, per-step SFTP failures and connection cleanup. No real network is used.
Generated tests are not claimed executed by materialization.

Workspace outputs include `required-properties.yml`, `assumptions-register.yml`,
`tests-traceability.yml`, `materialization-report.yml`; output has the hash manifest.
Values/secrets are operator-required; no local property files or missing external
JARs/log4j configuration are invented. The static validator checks batch through a
side-effect-free materialization preview. Checkstyle is N/A, not passed; compilation,
Maven, tests and JaCoCo remain unverified/not-run without actual evidence.

Regression fixture and safety tests: `tests/test_batch_shell.py` (temporary synthetic
repositories only). The optional javac/JUnit test skips if local dependencies are
missing; it never invokes Maven or downloads artifacts. No legacy JPA/JDBC rules are
applied to this profile.

A separate JDK parser test validates all rendered Java at source level 8 without
resolving dependencies. This is syntax-only evidence, never compilation/runtime proof.

## Scopes structure-only and ports-flow (SH-D-022, SH-D-023)

Both scopes require explicit `omittedBehavior` (`id` Java identifier, `description`, grounded `evidence`), declare no `properties`,
`connections` or `steps` and keep readiness honest: `scaffoldImplementationReady: true`, functional/strict `false` and `blockers` equal to the
omitted ids. The `sftp-transfer` and `credential-decrypt-soap` modules are pruned when unused (no unused code, SH-D-019).

- `structure-only`: `outcomes = {generalFailure, evidence}`; `run()` logs the configured failure outcome and never simulates success.
- `ports-flow`: adds `dtos` (String/Integer/Long/Boolean fields), `ports` (`db|rest|mail` with typed methods) and `flow`:
  `call` (`port`, `method`, `args`, optional `result`, `onFailure` = `abort` | `skip-item` | `log`), `for-each` (no nesting; `abort` is
  not allowed inside; each item is isolated with `skip-item`) and `if` (`<` over Integer operands or `present` over a dto variable). Every declared
  port method must be used. `outcomes = {success, generalFailure, evidence}`.
  Generated: `dto/*`, `port/<Port>` + `port/<Port>Impl` (the adapter throws `OperacionNoImplementadaException`; no SQL, HTTP, mail,
  URL or scheduling is implemented), the service flow and JUnit4/Mockito tests derived from every condition path and every failure policy
  (at most 16 paths; contradictory operand constraints are a technical error).

## Nested loops, guards and compound conditions (SH-D-027)

`for-each` may nest to depth 2 (`skip-item` applies at any loop depth; `abort` only outside loops). The `guard` step (only inside a `for-each`) skips the current item when its condition is false. Conditions (`if`, `guard`) are simple `{left, op, right?}` or exactly one of `all`/`any` over at least two simple ones. Operators: `<` (Integer), `present` (dto variable), `nonempty` (list variable), `equals` (Integer/Long/String with literal `right`), `true` (Boolean). Tests are derived per condition path (max 16; contradictory constraints on one operand are a technical error). REST methods may return `Boolean` with optional `okStatus` (extra accepted HTTP codes besides 2xx); any communication error yields `false`.

## Adapters (ports-flow, SH-D-024)

`batch.adapters` (optional, ports-flow only) gives each port a concrete implementation: `db` methods declare `sql`, `bind` (`arg` or `arg.field`), `result` (none|scalar|single|list) and `columns`; `rest` methods declare `httpMethod` (GET|POST|PATCH), `path`, `query` and `body` items (`json` plus exactly one of `from` or literal `value`); `mail` methods declare `placeholders`. Every method is `assumed: true` with Sparx literal evidence and each adapter implements all methods of its port. Generated: `util/ConexionBd` (plain JDBC, external driver), `util/RestClienteHttp` (Apache HttpClient + Jackson), `<Port>Impl` adapters, JUnit4/Mockito tests for db and rest (not mail). Environment values (`bd.*`, `rest.<port>.url`, `rest.timeout.ms`, `mail.*`) are blank external properties listed in `required-properties.yml`; extra POM dependencies are justified additions (baseline never pruned). Assumptions are recorded in `assumptions-register.yml`; readiness stays partial and scheduling is external. No Maven, network or runtime verification.

## Profile `batch-shell-jar-spring-xml-log4j-rest-soap-sftp-junit4` (archetype `claro-java-shell-payment`)

Registered in `archetype_contract.CAPABILITIES` (`inputKind: batch`, `@@TOKEN@@`, same planner/materializer modules as
the profile above, which is unchanged). Selected only by the archetype's own `generation.profile`; the archetype is never
defaulted and keeps its human gate (`approved`/`generationEnabled` must be true; the backend never flips them).

- **Feature modules** `rest-json-client`, `credential-decrypt-soap`, `sftp-transfer` are implemented for this profile only
  (`batch_shell_contract.PAYMENT_FEATURES`; `features_of` does not depend on the archetype's `backendSupport` text for it).
  A `defaultEnabled` module outside that set stops planning (`archetype feature modules not implemented by this backend`).
- **Template-owned code**: the REST client (`client/<REST_CLIENT_CLASS>` + its test), SOAP proxy, SFTP module, `Constantes`,
  `PropertiesExterno`, Spring XML and POM come from the archetype template through `batch-archetype-template` entries (no
  Python-generated client, `mavenAdditions` is always `[]`, nothing is pruned). Parameters: `GROUP_ID ARTIFACT_ID
  PROJECT_VERSION BASE_PACKAGE MAIN_CLASS SERVICE_INTERFACE PROPERTIES_FILE_BASENAME REST_CLIENT_CLASS` (explicit);
  `BASE_PACKAGE_PATH SERVICE_FIELD` derived. Template classes are exempt from the unused-class check (always-on by archetype
  decision); service-owned classes are not.
- **Template-bound keys** `rest.connect.timeout.ms`, `rest.read.timeout.ms`, `ws.ebsConsultaClavesWS.*` (and fields such as
  `propCodigoAplicacion`) are always required in `required-properties.yml`/`config/*.properties`; a service property cannot
  redeclare them.
- **Closed IR** (`batch.version: 1`), four shapes (the fourth, `ports-flow`, is described in its own section below):
  1. `scope: structure-only` (same rules as above: `omittedBehavior`, `outcomes.generalFailure`, empty
     properties/connections/steps, honest readiness). Renders the template + wiring + a service whose `run` logs the
     configured failure outcome (`PENDIENTE`, never simulated success) + a JUnit4 test without runner.
  2. no `scope` (full flow): the bounded SFTP IR above (`connect`, `disconnect`, `list-mtime`, `list-name`, `for-each`,
     `download`, `upload`; connections `resolved-external` or `decrypted-soap`). `decrypted-soap` renders the payment proxy
     contract: `desencriptar` throws `Exception`, a null/non-`WS_EXITO` result becomes `IllegalStateException` handled by the
     general-failure outcome (no `WSException` exists in this archetype); the application code field is
     `propCodigoAplicacion`.
  Service tests follow the archetype convention (JUnit4 + programmatic Mockito `mock`/`spy`, reflection injection, no runner).
  3. no `scope` + **flow dialect** (below): the same IR extended with REST calls, SOAP-decrypt authentication, dates, value files,
     text-file generation, record loops, final steps and mail-as-REST. Detected by `batch_shell_flow.is_extended` (any
     new step kind, `item` on a loop, or the top-level keys `variables`/`finalSteps`/`failureAssignments`); an IR that uses none of
     them keeps the original SFTP walker byte-for-byte.
- **Explicitly unsupported (stop, never invented)**: any step kind outside both lists, `variant`, mail other than
  a `rest-call` with attachments *in the flow dialect* (SMTP mail exists only through `ports-flow`, below), persistence outside
  `ports-flow`, nested loops in the flow dialect, free expressions, Java snippets.

### Flow dialect (`batch_shell_flow.py` validates, `batch_shell_flow_java.py`/`batch_shell_flow_tests.py` render)

Top-level additions (payment profile only; every item carries `evidence` grounded like any other step): `variables`,
`finalSteps` (executed in Java `finally`, i.e. from every exit, early or normal), `failureAssignments`. `connections` may be empty
when no SFTP step exists. Connections are still used from `connect` and closed in `finally`.

```yaml
variables:                       # hoisted run-scoped variables (Java locals named v_<name>)
  - {name: msId, type: string, evidence: [..]}
  - {name: userKey, type: string, secret: true, evidence: [..]}     # secret: only as a header value, never logged/written
  - {name: correl, type: integer, initial: 1, evidence: [..]}        # integer/decimal require an explicit initial value
  # types: string | integer | decimal (BigDecimal) | boolean | json | list (JSON array)
failureAssignments:              # applied in the catch blocks before the final steps
  - {target: estado, value: {literal: 1}, evidence: [..]}
  - {target: obs, value: {failureDetail: true}, evidence: [..]}      # "Proceso detenido: <step id> - HTTP <status>|<ExceptionClass>"
```

Variables must be assigned before use (textual order, final steps see the main section; variables filled by
`failureAssignments` count as assignable and stay `null` => empty text in records). Naming: `v_` variables, `f_/w_/a_` file handles,
`it_` loop items; no collisions with generated locals.

**Value forms** (exactly one key; used by every step operand): `{literal: text|int|bool}`, `{property: key}` (declared, non-secret),
`{variable: name}`, `{field: {of: <loop item|json variable>, path: a.b, as: string|integer|decimal|boolean}}`,
`{concat: [v, v, ...]}` (null => ""), `{leftpad: {value: v, width: 5, pad: '0'}}` (null => ""), `{now: yyyyMMdd|yyyy-MM-dd|yyyyMM|yyyyMMddHHmmssss}`
(injectable `Clock`, `SimpleDateFormat`; `yyyyMMddHHmmssss` has four `s`, as in the reference).
**Condition**: `{left: v, op: equals|not-equals|present, right: literal}`. Failure policy (`onFailure`): `fail-outcome` (general or SFTP
outcome, final steps still run), `continue` (log `Paso <id> fallido (...)` and go on), `next-item` (only inside `for-each`).
Final steps must declare `continue`.

New steps (all also need `id`, `kind`, `evidence`; minimal examples):

```yaml
- {id: marca, kind: compute-date, op: now, format: yyyyMMddHHmmssss, target: msId}
- {id: corte, kind: compute-date, op: cutoff, dayVariable: diaCorte, format: yyyy-MM-dd, whenDayMissing: today, target: fechaCorte}
  # current year-month + day (padded to 2); non numeric / invalid-for-month / null day => today. format: yyyy-MM-dd | yyyyMMdd
- {id: per, kind: compute-date, op: period, source: fechaCorte, previousMonthDays: [1, 2], target: periodo, dayTarget: dia}
  # yyyyMM of source; day in previousMonthDays => previous month (January => December of the previous year); dayTarget = dd
- {id: compacta, kind: compute-date, op: reformat, source: fechaCorte, format: yyyyMMdd, target: fechaCompacta}   # ISO date -> yyyyMMdd | yyyyMM
- {id: ruta, kind: assign, target: rutaFinal, value: {concat: [{property: fin.ruta.destino}, {literal: /}, {variable: periodo}, {literal: /}, {variable: dia}]}}

- id: auth                       # ms authentication through the template SOAP proxy (desencriptar)
  kind: soap-decrypt
  encryptedUser: fin.enc.user    # secret properties
  encryptedPassword: fin.enc.clave
  idTransaccion: {variable: msId}
  outputs: {userApp: userApp, userKey: userKey}      # string variables declared secret: true; usable as headers (x-request-id / user_key)
  onFailure: fail-outcome        # fail-outcome | continue

- id: leer                       # single value from an SFTP file (remote dir + name, local dir + name: operators supply the trailing separator)
  kind: read-value-file
  connection: Source
  remoteDirectory: fin.ruta.origen      # property key (above) or a string value form: {concat: [{property: fin.ruta.origen}, {literal: /}]}
  filename: fin.archivo.fecha
  localDirectory: fin.dir.local
  target: diaCorte               # first line, trimmed
  fallback: {none: true}         # literal: text | property: key | none: true  (used on ANY failure: no connection, download, unreadable, blank)

- id: obtenerCuotas
  kind: rest-call                # template client exchange(method, url, query, headers, body, connectMs, readMs); timeouts from rest.*.timeout.ms
  method: GET                    # GET | POST (POST requires body, GET forbids it)
  url: fin.cuotas.url            # non-secret external property, or a closed string value form, e.g.
                                 # {concat: [{property: fin.agreement.url}, {literal: /}, {field: {of: cuota, path: agreementCodeId, as: string}}]}
                                 # (properties stay declared non-secret external; variables must be assigned earlier; secrets only in headers)  headers: [{name: x-request-id, value: {variable: msId}}, {name: user_key, value: {variable: userKey}}]
  query: [{name: fechaCorte, value: {variable: fechaCorte}}]          # null value => parameter omitted by the client
  body:                          # JSON tree: object | array | attachments | any value form (leaf)
    object:
      - {name: cutoffDate, value: {variable: fechaCorte}}
      - {name: billingControl, value: {array: [{object: [{name: processedQuotes, value: {variable: cant}}]}]}}
  success: {status: [200], arraySizeGreaterThan: {path: data, value: 0}}   # status: 2xx list. Body-based checks/extract need exactly [200]
  extract: [{path: data, as: list, target: cuotas}]                   # path a.b[0].c; as: list|json|string|integer|decimal|boolean
  onFailure: fail-outcome        # fail-outcome | continue | next-item

- id: cuotasLoop                 # loop over a list variable (json items); the SFTP-list loop keeps `list: <list step id>` without `item`
  kind: for-each
  list: cuotas
  item: cuota
  steps:
    - id: esCliente
      kind: if
      condition: {left: {field: {of: cuota, path: isClient, as: string}}, op: equals, right: S}
      then: [ ... ]              # optional else: [ ... ]

- {id: abrirCab, kind: open-file, directory: fin.dir.local, filename: {literal: cabecera.txt}, separator: fin.separador, onFailure: fail-outcome}
- id: registrar                  # one line per call: fields joined by the separator property, UTF-8, System.lineSeparator()
  kind: write-record
  file: abrirCab
  fields: [{concat: [{literal: COB}, {leftpad: {value: {variable: correl}, width: 5, pad: '0'}}]}, {field: {of: cuota, path: importe, as: decimal}}]
  after: [{increment: correl}, {add: {variable: total, value: {field: {of: cuota, path: importe, as: decimal}}}}]  # run after the write succeeded
  onFailure: next-item           # a null decimal in `add` fails the step (never treated as zero)
- {id: cerrarCab, kind: close-file, file: abrirCab}     # marks the file available (attachments only include available files)
- id: subir
  kind: put-file                 # SFTP upload of a local file; local path = new File(localDirectory, filename)
  connection: Source
  localDirectory: {property: fin.dir.local}
  remoteDirectory: {variable: rutaFinal}               # any string value form
  filename: {literal: cabecera.txt}
  onFailure: continue            # fail-outcome | continue | next-item
- id: resultado                  # open + one line + close + available, atomically; usable from finalSteps
  kind: result-file
  directory: fin.dir.local       # property key or a string value form
  filename: {concat: [{literal: resultado-}, {now: yyyyMMdd}, {literal: .txt}]}
  separator: fin.separador       # property key or a string value form, e.g. {variable: separador} (string variable assigned earlier via assign/extract); also applies to open-file/write-record
  fields: [{variable: fechaCorte}, {variable: estado}, {variable: obs}]     # null => empty text
  onFailure: continue
- id: correo                     # mail ONLY as a REST call with attachments (no other mail mechanism)
  kind: rest-call
  method: POST
  url: fin.correo.url
  headers: [{name: x-request-id, value: {variable: msId}}]
  body:
    object:
      - name: listaArchivosAdjuntos
        value: {attachments: {files: [abrirCab, resultado], wrapper: archivoAdjunto, nameField: nombre, contentField: archivo}}
  success: {status: [200]}
  onFailure: continue
```

`attachments` renders `[{archivoAdjunto: {nombre: <file name>, archivo: <base64 bytes>}}, ...]` only for referenced files that are
available (closed/written successfully) at call time. `if` takes `condition`, `then`, optional `else`; connect/disconnect stay at
section level. `finalSteps` is a second ordered section run after the catch blocks: pending writers are closed and open
connections are released first, so it must `connect` again before SFTP use; every final step is individually guarded
(`continue`), so a failure never hides the outcome nor the remaining final steps. Old kinds (`connect`, `disconnect`, `list-*`,
`download`, `upload`, SFTP `for-each`) keep their original shape; `connect` may add `onFailure: continue`, and any SFTP step on a
connection that failed to open fails according to its policy.

Template client limits that shape the IR (no client duplication): it only returns a body for HTTP 200 (other 2xx raise
`HttpResponseException`, accepted when the status is listed in `success.status`, with no body) and requires every header to be non
blank. Generated tests (JUnit4 + programmatic Mockito, no runner) mock the template REST client, SOAP proxy and SFTP manager,
derive sample JSON from the IR (extract paths, loop item fields, condition literals), assert only unconditional top-level steps,
exercise each `fail-outcome`/`continue` path, the date rules (`periodo`, `fechaCorte`), `rellenarIzquierda` and `registro`. Nothing
is claimed executed by materialization; an ad-hoc javac+JUnit run against the real jars (SOAP client/SFTP manager stubbed) passed.
- Planning/materialization commands are the generic ones: `python -B .opencode/skills/service-workspace/scripts/workspace_cli.py
  run <service> ...` / `materialize <service>` with `archetype: archetypes/claro-java-shell-payment/v1.0.0` in
  `full-planning-input.yml`. The gate, preflight, guard_write and manual-file protection are shared and unchanged.
  Structure-only output is reported `structure-only-incomplete` and is blocked by the FULL preflight like the other profile.

## ports-flow extensions (SH-D-028, sh-financing-conciliation)

Backward-compatible additions to `ports-flow` (nothing changes for IRs that do not use them):

- DTO field types: `Double` and `List<Dto>` (declared dto).
- In-memory flow steps (closed, typed, evidence-bound): `group-by` (`source`, `key`, `group`, `itemsField`, `into`), `match` (`group` item var, `itemsField`, `other` list, `key`, `into`, `intoDto`, `map` of `{to, from: group|item|other.<field>}`) and `diff-filter` (`source`, `left`, `right`, `into`, `intoDto`, `map` from `item.<field>`; keeps items whose two fields differ). Types of mapped fields must match.
- REST adapter methods: `headers` (`value` | `now: {format, plusDays}` | `userKey: true` -> secret external property `rest.user.key`), `pathParams` (`{token}` -> argument ref), `responsePath` (dotted JSON path to read the dto/list from an envelope), query `now`, body `now`, body `list` + `items` (array of objects from a list argument) and body `differs` (text chosen by comparing two refs). `RestClienteHttp` gains header overloads only when some method declares headers.
- `omittedBehavior[].accepted: true`: every omitted item is an explicit, documented limitation accepted under delegation; the plan reports it and preflight/materializer treat the scope as complete (`limitations_accepted`). Without it the scope stays `ports-flow-incomplete` and blocks.
- Test derivation: conditions/loops over transform results are dynamic (their branches are not path-verified); call-result conditions keep full path derivation.
Not implemented (stays an omitted limitation): SOAP decrypt/auth, SOAP audit, scheduling.

## Payment profile `ports-flow` (PSH-D-010..014; archetype `claro-java-shell-payment`, sh_batch_invoiceUpdateError)

The payment profile accepts `scope: ports-flow` **only with explicit `adapters`** (no adapter that merely raises
`OperacionNoImplementadaException` is shipped for this archetype). The IR, validation, flow dialect (`call`, `for-each` up to depth 2,
`if`, `guard`, `group-by`/`match`/`diff-filter`), DTOs, ports (`db|rest|mail`) and adapter shapes are the ones documented in
"Scopes structure-only and ports-flow", "Nested loops, guards..." and "Adapters" above; only what differs for this profile is listed:

- **REST (PSH-D-013)**: no second HTTP stack. `util/RestClienteHttp` is a generated facade over the archetype REST client
  (`client/<REST_CLIENT_CLASS>.exchange(...)`): `ejecutar` returns the body text (null on 404/empty/2xx without body),
  `ejecutarEstado` returns the HTTP status (the template client raises `HttpResponseException(status)` for every non-200, so
  `201/204` are visible to `okStatus`/2xx checks). Timeouts come from the template keys `rest.connect.timeout.ms` /
  `rest.read.timeout.ms` (no per-port `rest.<port>.timeout.ms`); only `rest.<port>.url` (non-secret) is added per REST port. A POST/PATCH without
  `body` items sends `{}`. The POM is not changed for REST (jackson-databind/httpclient are baseline).
- **Persistence (PSH-D-010/011)**: plain JDBC (`util/ConexionBd`, `DriverManager`, keys `bd.url`, `bd.user`, `bd.password` secret). The
  driver is an external prerequisite (never invented, no dependency added). SQL, binds and column mapping are IR-owned (`assumed: true`,
  Sparx-literal evidence, recorded in `assumptions-register.yml`). Optional `lock: true` on a `db` method (`result: single|list`, its own `sql`
  must contain `FOR UPDATE`) switches `ConexionBd` to a **run-scoped transaction**: one thread-bound connection with auto-commit off shared by
  every db adapter; the service calls `confirmar()` after the flow, `revertir()` in the general-failure catch and `cerrar()` in `finally`.
  Per-item `skip-item`/`log` failures keep the transaction open (statement-level errors do not abort an Oracle transaction; other engines are
  unverified); the lock is held until the end of the run. Without `lock` the original one-connection-per-call adapters are generated.
- **Mail (PSH-D-012)**: `mail` port + adapter (subject/to/cc/bcc/bodyFormat/body come from the configuration DTO returned by a previous call;
  `placeholders` replace `{token}` text). SMTP through `javax.mail:1.6.2`, the **only** POM addition of this profile (justified, appended after
  the baseline dependencies, reported in `mavenAdditions`/`assumptions-register.yml`). Keys `mail.smtp.host/port/user`, `mail.smtp.password`
  (secret), `mail.from` are external. No recipient/subject/body is ever invented by the backend.
- **Placeholders (PSH-D-014)**: any string in the IR containing `<<REQUIRED...` (for example a SQL text, path or description still to be
  supplied) stops planning with `unresolved <<REQUIRED:...>> placeholder at <path>`. `<<REQUIRED:key>>` values are only produced in
  `config/<PROPERTIES_FILE_BASENAME>.properties` for environment keys.
- **Config/deployment**: `config/<PROPERTIES_FILE_BASENAME>.properties` and `config/log4j.properties` are template-owned
  (`batch-archetype-template`, planned once; PSH-D-009). The generator appends the service/adapter keys as `<<REQUIRED:key>>` lines. Every
  `<<REQUIRED:name>>` under `config/` that is not a property key (today `LOG_DIR`) is reported as `pendingDeploymentParameters` in
  `materialization-report.yml` and `required-properties.yml`.
- **Tests (PSH-D-014)**: JUnit 4 + programmatic Mockito (`mock(...)`, reflection `inject`, no `@RunWith`/`@Mock`/`@InjectMocks`): derived
  path tests of the flow, failure-policy tests, db and rest adapter tests (mail adapter is not unit-tested), lock mode asserts
  `confirmar`/`revertir`/`cerrar`. The same derivation limits as ports-flow apply (at most 16 paths). PSH-D-016: an `any` condition is a disjunction (the first disjunct compatible with the scenario is exercised), `equals` negations are exclusions (else-if chains on one operand are satisfiable), `all` of different `equals` on one operand stays a contradiction, and above 16 paths the tests degrade to representative paths (condition polarities and calls covered) with a `// Nota:` comment instead of failing.
- **Scheduling stays external**: declare it as an `omittedBehavior` item with `accepted: true`; readiness remains partial
  (`scaffoldImplementationReady: true`, functional/strict `false`, `blockers` = omitted ids) and the result is reported complete by the
  FULL preflight only when every omitted item is accepted.
- **Embedded JSON configuration (PSH-D-015)**: closed flow step `parse-json` (see the section below) reads a `String` that holds a JSON
  document into typed dto fields; helper `util/JsonEmbebido` + `JsonEmbebidoTest` are generated only when a step uses it, on the
  baseline `jackson-databind` (no POM change).
- **Not supported (stop)**: arbitrary JSON expressions or nested object/list-of-object targets, retry
  schedulers/`RETRYDELAY` semantics (express them in the spec-owned SQL), transactions spanning REST calls, per-item commits, mail
  attachments in `ports-flow`, SQL generation.

### `parse-json` (PSH-D-015, payment profile only)

```yaml
- id: parseCfg
  kind: parse-json
  source: cfg.configValue          # String variable or <dtoVar>.<String field>
  into: retryCfg                   # new variable, typed as intoDto
  intoDto: RetryConfig             # declared dto; its fields may be String | Integer | Boolean | List<Integer>
  fields:                          # at least one; each target field once
    - {to: maxAttempts, json: maxAttempts, required: true}
    - {to: delays, json: retryDelaysMinutesByAttempt, required: true}      # List<Integer>
    - {to: subject, json: mail.subject, required: false}                  # dotted path; optional -> null
  onFailure: abort                 # abort (outside for-each) | skip-item (inside for-each)
  evidence: [ea#...]
```

`List<Integer>` is accepted as a dto field type only in this profile and cannot be bound to columns or REST/SQL arguments. Wrong type,
missing required field, invalid or empty JSON fail the step (messages carry only the JSON path). Generated tests: `JsonEmbebidoTest`
(typed reads, optional, required, wrong type, invalid, no content leak); the flow test stubs the source with a valid JSON built
from the declared fields, and for an `abort` step whose source is a call result it adds failure tests (invalid JSON, missing required
field -> general failure). Other profiles reject `parse-json`; conditions on its result are dynamic (branches not path-verified).

Capability limits registered for the profile (`archetype_contract.CAPABILITIES`): `structure-only-or-bounded-sftp-ir-v1`,
`flow-dialect-rest-soap-sftp-files-v1`, `ports-flow-db-rest-mail-v1`, `rest-through-archetype-client-facade`,
`jdbc-external-driver-run-scoped-lock-transaction`, `mail-smtp-javax-mail`, `soap-decryption-only-with-archetype-feature`,
`scheduling-external`, `unresolved-required-placeholder-stops-planning`, `embedded-json-in-string-parse-json-v1` (the former `rest-flow-steps-unsupported`, `no-persistence`,
`no-mail` no longer apply). `stage_flow`/`capability_gap.py` only inspect the HTTP rest-orchestration endpoint detail and report
`not-available` for batch services: batch gaps surface through `batch_shell_contract.validate` at the gate/planning stage.
Tests: `tests/test_batch_shell_payment_ports.py` (profile gating, placeholders, lock, REST facade, mail dependency, test convention,
guarded materialization) and `tests/test_batch_shell_payment.py`.
