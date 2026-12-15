# Service Generator

## Purpose

This repository generates new Java/Spring microservices from:

- a reusable corporate microservice archetype
- an OpenAPI/Swagger contract
- Sparx Enterprise Architect HTML exports

The reference project is used only to extract and version the reusable archetype.
It must not be re-analyzed for every generated service.

## Repository Structure

- `input/reference/`
  Contains reference projects used to extract an archetype.

- `input/contracts/`
  Contains OpenAPI/Swagger specifications.

- `input/sparx/`
  Contains Sparx Enterprise Architect HTML exports.

- `archetypes/`
  Contains versioned reusable archetypes.

- `.factory/`
  Contains intermediate generated specifications and analysis artifacts.

- `.opencode/agents/`
  Contains OpenCode agents.

- `.opencode/skills/`
  Contains reusable agent skills.

- `output/`
  Contains generated microservices.

## Current Archetype

The initial archetype is:

`archetypes/claro-spring-ms/v1.0.1`

It is extracted from:

`input/reference/ms-individual`

The reference project is a source for architecture and engineering conventions only.

Do not copy business-specific implementation from the reference project into the
archetype.

Examples of business-specific content that must not become part of the archetype:

- Individual entities
- Individual repositories
- Individual-specific endpoints
- biometric business rules
- project-specific database tables
- project-specific DTOs

## Source Responsibilities

### Services without Swagger and Sparx attachments

The Sparx export for this project may be rooted directly at `input/sparx/`;
`PROJECT`/`PROYECT` is not mandatory. Resolve the actual export root, never
append a subfolder by convention.

Swagger is optional for a service explicitly identified as having none.
For HTTP use checkpoint `inputs.contractMode: sparx-only` and the separately
evidenced `sparx-http-contract.yml` (see
`.opencode/skills/service-workspace/docs/sparx-only.md`). Sparx and its selected
target-local attachments own documented contract and behavior in this mode;
never invent missing fields or manufacture an OpenAPI artifact. A supplied but
missing/invalid Swagger is an error, not automatic fallback. Absence of Swagger
does not mean batch. When Swagger exists, its normal ownership and two-source
comparison remain unchanged.

For EVERY service with Sparx, WITH or WITHOUT Swagger, always review attached
and linked documents of the selected service, not just diagrams
or the first embedded HTML body. Preserve exact document/section/quote and byte
hashes; unreadable, missing or contradictory indispensable evidence blocks the
affected behavior. Never execute documents or fetch external references. The
source-only HTTP gate reports `not-applicable-no-swagger`, not a successful audit;
live evidence, semantic review, explicit resume authorization, readiness and
technical backend checks remain mandatory.

### Archetype

Defines:

- Java and Spring Boot baseline
- project structure
- package organization
- build conventions
- dependency baseline
- testing conventions
- quality tooling
- approved technical baselines
- reusable deployment patterns

### OpenAPI

Defines the external API contract:

- HTTP methods
- paths
- headers
- request parameters
- request schemas
- response schemas
- HTTP status codes
- declared validations

### Sparx

Defines functional and integration behavior:

- business flows
- processing steps
- integrations
- decisions
- persistence interactions
- error conditions
- sequencing
- explicit diagram lifecycle/status legends and mappings when source-observable

Lifecycle state must come from an explicit status/tagged value or a visual
mapping grounded in an explicit Sparx legend/equivalent metadata. Never infer a
state from color alone. Preserve the literal state and source evidence; an
explicit inactive state remains historical evidence and is not active contract
behavior.

## Generation Principle

New services must be generated from:

Archetype + OpenAPI + Sparx

The reference project must not participate in normal service generation once the
archetype has been extracted and approved.

### Generation Readiness

Readiness has two distinct gates:

- `strictImplementationReady` means the active contract and required behavior,
  mappings, persistence, and integrations are sufficiently specified, with no
  unresolved blocker requiring invented behavior. `implementationReady` remains
  an alias of this strict gate.
- `scaffoldImplementationReady` means a compile-oriented structural scaffold can
  be generated using only the complete active contract, approved archetype-owned
  technical conventions, and evidence-backed behavior, while explicitly omitting
  unresolved functional implementation. It does not mean the service is
  functionally complete.

Scaffold readiness requires a complete contract, known active operations,
inactive operations excluded from generation, an available approved archetype,
and explicit representation of unresolved behavior. The generation path must
support omitting unresolved behavior. If any condition is not established, the
scaffold gate is false.

The safe scaffold scope may include archetype-owned build/project/package
structure, bootstrap/configuration/logging/security/deployment baselines,
contract-derived API interfaces and DTOs, declared contract validation and error
shapes, and empty contract-level test skeletons. Concrete operation behavior,
ports, mappings, repositories, entities, persistence, clients, SQL, and business
tests are excluded unless their existence and semantics are evidence-backed.
Unresolved areas must remain explicit in readiness and any later implementation
plan; they must not be hidden behind placeholders that imply behavior.

## Conflict Handling

### Autonomous technical judgment during service generation

Agents must investigate, resolve and document ordinary engineering choices instead
of asking the user to design the implementation. Apply the shared policy in
`.opencode/skills/service-workspace/question-policy.md` in every specialist.
Source-backed contract names/routes, the selected archetype's implemented database
access mechanism, internal Java names and package organization are not repeated
business questions. Missing analysis requires more bounded analysis, including
attachments, before requesting clarification. No Swagger means use documented
Sparx contract evidence, not guessed public routes or a batch assumption.

The archetype is a technical baseline, not an exhaustive inventory of service
components. Compatible service-specific helpers, adapters and justified dependencies
may be planned autonomously when their functional need is evidenced and the backend
supports them. Record evidence, compatibility and justification in the plan;
preserve baseline files/dependencies and do not revise the frozen archetype. A
technology replacement, invented business semantics or unsupported backend remains
outside this autonomy. Automated Java generation still goes only through the
guarded materializer. Direct maintenance requires the explicit authorization
described below.

Runtime connection values and credentials are external prerequisites, not reasons
to ask for secrets during static generation. Use only the selected profile's
supported external-configuration mechanism; never read local application properties,
invent connection values or claim database execution. If that configuration shape
is unsupported, report a technical limitation, not a database-design question.

Full generation requests cover their bounded analysis, planning, materialization
and static validation phases without repeated permission questions in prose.
Human review/resume gates, manual-file protection and separate execution approvals
remain in force. Check backend profile support before expensive interpretation;
reuse hash-current analysis and do not loop on an unchanged technical failure.

Do not invent behavior when sources conflict.

When a conflict exists:

1. identify the conflicting sources
2. describe the conflicting values
3. stop generation for the affected behavior
4. request clarification

## Safety

Do not modify files inside `input/reference/`.

Do not overwrite an existing archetype version during initial extraction.

Do not modify generated services outside the configured output directory.

Do not commit, push, reset, clean, or alter Git history unless explicitly requested.

## Archetype Governance

Versioned archetypes are maintained under:

`archetypes/`

Each approved archetype version is a persistent generation baseline.

A versioned archetype may contain:

- `archetype.yml`
- `conventions.md`
- `generation-rules.md`
- `decisions.md`
- `template/`

### Human Decisions

Ambiguities discovered while extracting an archetype must not be resolved
silently by an agent.

Human-approved archetype decisions must be recorded in the corresponding:

`archetypes/<archetype>/<version>/decisions.md`

Approved human decisions take precedence over automatic inference from the
reference project.

Agents must preserve approved decisions unless the user explicitly supersedes
them.

A decision approved for one archetype version must not automatically be applied
to another version.

Temporary decisions must be identified as temporary and may be reconsidered in
future archetype versions.

### Reference-Based Extraction Policy

Each archetype is extracted from its own explicitly selected reference project.
Its technical baseline must reflect that project, not the stack of another
archetype or a technology hardcoded in agent instructions. This applies to
runtime, frameworks, build, persistence, logging, tests, quality tooling,
repositories, packaging and delivery.

- Preserve the reference Maven POM baseline: parent, properties, dependency
  management, dependencies, versions, scopes, repositories, plugins, executions,
  quality configuration and profiles. Inventory all declared dependencies and
  identify observed use separately. Do not prune dependencies, modernize versions
  or correct scopes silently. Parameterize service/environment identity and
  exclude secrets and domain-specific content, documenting each transformation;
  do not copy business exclusions as generic quality rules.
- Use the persistence mechanism actually implemented by the reference. Do not
  introduce JPA, Spring Data repositories, entities, Hibernate, HikariCP or any
  other mechanism merely because another archetype uses them. A dependency
  declared in the POM is not proof of an implemented persistence pattern; keeping
  that dependency does not authorize generating such a pattern. Concrete SQL,
  tables, repositories and integration behavior remain specification-owned.
- Extract only the reference's reusable logging structure and conventions. Do
  not impose ActivityLogger, RequestHeaders records or an adaptation from another
  project. If logging is absent, do not add it. Do not copy business activities,
  payloads or validation logic as technical logging utilities. Record observable
  logging risks without silently changing the reference behavior.
- Include Checkstyle only when the selected reference uses it. Preserve the
  observed configuration and scope; do not invent a plugin, ruleset or mandatory
  scope borrowed from another archetype. If it is absent, mark it
  `not-applicable` / `not-present-in-reference`, never `passed` or an unexecuted
  mandatory gate. If it is required but cannot be executed, mark it `unverified`.
  Apply the same evidence-based inclusion principle to other quality tools.
- Runtime, packaging, repository support and delivery conventions come entirely
  from the selected reference. Parameterize variable values and retain explicit
  external prerequisites. Do not replace WAR/WebLogic with a different runtime,
  invent missing tool/server versions or claim the behavior of an unavailable CI
  library. Missing evidence remains unknown or unverified, not an implicit
  approval or a reason to import another stack.

These rules govern new extraction and explicitly authorized revisions. Existing
approved versions and their decisions remain unchanged unless the user requests
their revision. An intentional deviation from a reference needs an explicit
decision recorded for the target version. Static extraction validation does not
prove compilation, runtime compatibility or support by a service materializer.

### Decision Precedence

For archetype extraction and revision, use this precedence:

1. Explicit current user instruction
2. Approved decision in the target archetype's `decisions.md`
3. Repository policy in `AGENTS.md`
4. Reference-project evidence
5. Agent inference

If an approved decision conflicts with reference evidence, report the conflict
rather than silently changing the decision.

### Archetype Lifecycle

A reference project is analyzed to create an archetype.

Once an archetype has been approved and frozen, normal service generation must
use the versioned archetype instead of re-analyzing the original reference
project.

The reference project should only be revisited when:

- creating a new archetype
- intentionally revising the current archetype
- preparing a new archetype version
- validating provenance or an existing extraction decision

### Version Safety

Do not overwrite an existing archetype version during initial extraction.

An existing version may be modified only when the user explicitly requests a
revision of that version.

Changes that intentionally alter the approved generation baseline may require
a new archetype version instead of silently changing an already frozen version.

### Generation Ownership

Unless explicitly overridden by an approved archetype decision:

- OpenAPI owns HTTP contracts.
- OpenAPI owns request and response schemas.
- OpenAPI owns API-level declared validation.
- Sparx owns business processes and behavior.
- Sparx owns integrations and external service behavior.
- Sparx owns persistence behavior.
- OpenAPI and Sparx jointly determine mappings where contract and business
  behavior interact.

The archetype owns:

- runtime and framework baseline
- project structure
- engineering conventions
- reusable technical configuration
- build tooling
- quality tooling
- approved technical baselines
- reusable deployment patterns

The selected archetype owns these choices through its own reference evidence
and approved decisions, subject to the Reference-Based Extraction Policy above.

### Existing claro-spring-ms / 1.0.1 Decisions

The following approved baselines apply specifically to
`archetypes/claro-spring-ms/v1.0.1`, extracted from `input/reference/ms-individual`.
They are not requirements for other archetypes. Preserve them for this existing
version unless its revision is explicitly authorized:

- the Maven POM baseline: the approved reference project's `pom.xml` (parent,
  properties, repositories, dependencies, plugins, quality configuration, profiles)
  is mandatory (decision D-012); generated services add only justified
  service-specific dependencies and never prune baseline items
- persistence technology: Spring Data JPA, Hibernate, Oracle and HikariCP, as
  defined by the approved reference project (decision D-011). It may be replaced
  only by an explicit user instruction or an explicit target technical
  requirement, never because another technology seems simpler.
- activity logging: the reference `ActivityLogger` pattern (decision D-013):
  `utils/ActivityLogger` and `utils/ConstanApi` from the archetype template,
  a `RequestHeaders` record, the transaction prefix (`[txId] ` or
  `[SIN-TRANSACTION] `), activity start/end markers derived from the
  authoritative flow, controller/service request logging, body logging through
  `logContenido` and the reference business/technical error logging. Logging
  must not change statuses or return values, never invents activities, and
  does not add masking the reference lacks (reported as a review risk).
- generated-code style gate: the reference `checkstyle.xml` (decision D-014) is
  mandatory for BOTH `src/main/java` and `src/test/java`. Generation is not
  complete until Checkstyle reports 0 violations; a Java syntax parse never
  substitutes for it, an unexecutable gate is `unverified` (never `passed`), and
  the rules are never weakened, suppressed or excluded for generated code.

Agents must not invent Swagger- or Sparx-owned behavior when generating or
maintaining the archetype.

## Current Phase

The existing approved reusable generation baseline is:

`claro-spring-ms` version `1.0.1`

Its extraction source is:

`input/reference/ms-individual`

Normal service generation reuses the approved versioned baseline. Do not repeat
archetype extraction or reference-project analysis for each service.

Additional archetypes may be extracted from other user-selected reference
projects under separate names/versions. Their own artifacts and decisions define
their status; creating one does not replace or approve a different baseline.

## Sparx vs Swagger Audit

`.opencode/agents/sparx-swagger-validator.md` (skill `audit-sparx-swagger`) is an independent,
read-only auditor. It reuses `parse-openapi`, `parse-sparx` and `interpret-sparx`, compares the
authoritative Sparx branch with the OpenAPI contract and writes a per-service registry
(`reports/inconsistencias/registros/<service>/findings.yml`) and a Word report
(`reports/inconsistencias/<service>_sparx_swagger.docx`). It never modifies OpenAPI, Sparx, reviewed
decisions, `service-spec` or `.factory/`, never generates Java and never runs Maven, Oracle or
deployments. It is invoked independently of `@service-generator`:

```text
@sparx-swagger-validator
Target service: <service>
OpenAPI: input/contracts/<service>.yml
Sparx: input/sparx/PROYECT/
```

## Service Workspaces and Mandatory Consistency Gate

Each service owns an independent workspace `.factory/services/<service>/` (artifacts, decisions, plan, parameters, checkpoint, validation); processing
another service never archives or overwrites it (skill `service-workspace`, `workspace_cli.py`). Legacy artifacts are recovered by copy only
(`migrate-archive`, `migrate-root`) and migrated work is never gate-cleared.

Before any consolidation, planning, scaffold or Java generation, and on every resume, the Sparx vs Swagger consistency gate must be `CLEARED`. It reuses the
`@sparx-swagger-validator` comparison. Verified contradictions, documental differences and indispensable unverified behavior block with status
`BLOCKED_BY_INCONSISTENCIES`; the agent never chooses between Sparx and Swagger and never invents rules. Release needs explicit approved human resolutions
(bound to the exact finding), the semantic review of the prose, and the user's explicit authorization to resume. A generated audit report authorizes nothing.
Existing approved human decisions are respected and referenced, not reopened unless the sources change or a new conflict appears.
Delegation: only when the user explicitly states in the conversation that the agent may take the decisions, `@service-generator` may record
`resolve-finding`/`resume` reviews through `delegated_review.py record` with the verbatim user statement stored in the event (`delegation`);
overwrite and historical reattestation stay manual, business behavior is never invented (conservative option, reported as an assumption). The consolidation, parameter,
planning and materialization scripts enforce the gate themselves.

Automated Java generation uses only the deterministic FULL materializer (skill `materialize-full-service`, `workspace_cli.py materialize <service>`), which recomputes the consistency gate, protects manual files, writes through `guard_write` and stops on unsupported components; `@service-generator` has no direct edit permission on `output/**`. A generic validator and a preventive style lint exist, but only the actual Checkstyle execution can pass a Checkstyle gate required by the selected archetype (D-014 for claro-spring-ms/1.0.1). An archetype whose reference has no Checkstyle has no such mandatory gate; absence is not a pass.

### Explicitly authorized manual maintenance

The interactive coding assistant may directly edit Java in an existing project
under `output/` when the user explicitly authorizes direct editing in the current
conversation and identifies the exact project and change scope. This is manual
maintenance, not generation, and does not require a cleared generation gate.
Touch only files needed for that scope; preserve unrelated user changes, other
endpoints and other copies of the project. Follow the specified source evidence
and do not invent behavior. Do not change inputs, reviews, checkpoints or
generation manifests as part of the manual edit. The orchestrator's permissions
and the generator's gates and file protection remain unchanged; subsequent
generation treats these edits as manual modifications. This exception does not
authorize Maven, database access or deployment.
The following materializer capabilities describe its currently supported technical profile, not requirements to transplant into every extracted archetype. Before using a different archetype, establish backend support for its Java version, templates, persistence and test framework; stop on unsupported profiles instead of rewriting the archetype to match the backend.
For the supported pattern the materializer generates JUnit 5/Mockito tests with a rule traceability register and a static JaCoCo scope report (`tests-traceability.yml`, `coverage-scope.yml`, always `not-verified`); persistence tests need an explicitly authorized test-database dependency.
Declared parameter/DTO constraints are exercised through Bean Validation, audit dates use an injectable `Clock` (system default zone, never SYSDATE), and `coverage-scope.yml` reports tool states honestly (Maven/Checkstyle/JaCoCo never claimed).
The materializer also assembles the archetype technical files into a complete Maven project (`assemble_project.py`; every generated claro-spring-ms Java 21 service includes `.mvn/`, `mvnw`, `mvnw.cmd`, `Dockerfile`, `Jenkinsfile` and `config/` without separate authorization). Missing environment values in `deployment.yml.j2` and `ExternalSecret.yml.j2` remain Jinja expressions declared by the archetype, with additional parameters using `configs`; they are reported in `pendingDeploymentParameters`. The planner, validator and final report must check pending values without inventing them. `validation_evidence.py` records real offline Maven/Checkstyle/JaCoCo results bound to the exact project hash (stale when it changes; Maven runs only with explicit authorization).

Existing output files modified by hand (or listed as user-owned) are preserved; replacing them needs an authorization bound to their exact content.
`src/main/resources/application*.properties` is development configuration and the user authorized the generator to manage it for every service (supersedes the earlier exclusion): it is created from the archetype `runtime.application_properties` when absent; when present, only keys missing from the archetype set are added, archetype `retired_keys` are removed and existing values are never changed. It stays untracked by the generation manifest, secrets remain `${ENV}` placeholders and are never invented. Agents may edit it in `archetypes/**` and `output/**` (see `opencode.jsonc`); other environments' files stay protected.

## Archetype Selection, Contract and Lifecycle

- Service names may be mixed case or lowercase; Maven `artifact_id`/`service_name`
  derive as lowercase kebab-case (`dom-cpeRequest` -> `dom-cpe-request`). The Sparx
  export root may be `input/sparx/` or a subfolder such as `input/sparx/PROYECT/`;
  `workspace_cli.py resolve-sparx <path>` resolves it.
- The archetype is never defaulted: it comes from an explicit instruction or the
  service checkpoint (`generation_context.py`); conflicting sources stop with a
  technical error.
- `archetype_contract.py` normalizes each manifest through a versioned read-only
  adapter and maps its `generation.profile` to a backend capability. A profile
  without backend support fails explicitly; rules of one archetype are never
  borrowed by another.
- `artifact_integrity.py` provides the shared protection, atomic per-file writes
  with manifest last, per-service locking and allowlisted archetype fingerprints.
- `workspace_cli.py lifecycle <service>` reports the separated lifecycle states
  (`question-policy.md`): clear reference evidence, approved decisions and
  unsupported backends are never turned into repeated questions.
- Official Maven tests run only with `SERVICE_GENERATOR_AUTHORIZED_MAVEN_TESTS=1`.

## Read-only Oracle DEV access (BURODB_DEV and GWPDEV)

Agents may query Oracle DEV only through these fixed-destination tools:

- `python -B tools/buro_readonly.py <operation>` for `BURODB_DEV`. The password
  comes from `BURO_DB_PASSWORD` or the git-ignored root `.env` (template
  `.env.example`), which only the script reads.
- `python -B tools/gwpdev_readonly.py <operation>` for `GWPDEV` as `user_reader`.
  The allowed operations are `ping`, `orderout-tables` (visible tables and owners),
  `orderout-catalogs` (bounded catalog codes), and `orderout-fixture` (checks
  selected codes without returning individual records).
  Only the script reads the password from `GWPDEV_DB_PASSWORD` or
  the datasource keys in `output/dom-orderout/src/main/resources/application.properties`.
  It uses that file only if its URL and account match the fixed GWPDEV destination.

Both tools accept only predefined SELECT operations inside `SET TRANSACTION
READ ONLY`: no free SQL, `NEXTVAL`, or `FOR UPDATE`. Never write, alter, delete,
call procedures, consume sequences, or connect to any other database or by any
other tool or ad hoc driver. Never request passwords in chat, store or print
passwords, or read environment/secret files directly. Extending the operations requires
explicit user approval. These rules do not change any Oracle account's grants.

## Generated code quality and coverage

Every generated or manually maintained service follows
`.opencode/skills/service-workspace/code-quality-policy.md`: preventive Sonar-style
rules and a 100% coverage target (a planned test per class and branch; gaps reported
explicitly). Sonar is never queried during generation, and no Sonar/JaCoCo result is
claimed without real evidence.

## Portable OpenCode V2 operation

Project permissions live in `opencode.jsonc`, not in user/global configuration.
See https://opencode.ai/docs/permissions and https://opencode.ai/docs/config.
Rules are ordered, last match wins, and agent rules are appended after project
rules. Routine non-sensitive reads and bounded searches need no approval. Agents
inherit that baseline and narrow mutation/execution scope; do not append a broad
read allow that reopens secrets. Only the extractor may inspect the explicitly
selected reference for extraction/revision/provenance, never normal generation;
it remains read-only and secret/application-property exclusions still apply.

Glob permission resources are requested patterns; grep resources are expressions,
not search paths. Their allow rules do not enforce path exclusions. Agents must
scope searches to permitted roots, exclude reference/secrets/environment files,
and never search the repository wholesale for content. Read denies do not sandbox
shell: use dedicated tools, never shell/Python to evade them. Shell commands have
host authority; no blanket shell or `python *` authorization is appropriate.

Use repository-relative slash paths from the checkout root. Canonical script
invocation is `python -B .opencode/skills/<skill>/scripts/<script>.py ...`;
`py -3 -B` is the Windows launcher equivalent. Only explicitly allowlisted script
commands receive these equivalent spellings, with unchanged arguments/gates.
Legacy `python` examples remain valid; do not invent absolute user paths,
package installation or interpreter `-c` allowlists. Before sharing a checkout,
`python -B tools/doctor.py` performs read-only local prerequisite/config/agent
checks. It installs nothing, reads no global config, uses no network and cannot
prove the effective merged runtime permissions. It does not clear service gates.

A full-service request covers necessary target-local bounded discovery, attachment
review, slicing, interpretation, reconciliation, planning and static validation:
no separate per-stage confirmation. A standalone indexing/slicing request does not
authorize interpretation or generation. Human review, explicit resume authorization,
delegation requirements, manual-file protection and unsupported-backend stops remain.
Independent work may run in parallel only with disjoint outputs and one canonical
writer. Isolated invocations do not authorize concurrent canonical writers:
serialize same-service `workspace_cli.py run` calls that write shared artifacts,
checkpoints, manifests or reviews. Serialize canonical publication.
Normal generation does not run global regression suites or Maven by default.

## Fast single flow (all services)

Every service (HTTP with Swagger, sparx-only HTTP, non-HTTP batch) follows one
flow, without modes or per-service rules. Each invocation starts with
`workspace_cli.py flow <service>`: fail-fast preflight (inputs, archetype/profile
backend capability, gate state), then content-hash reuse of every recorded stage.
Pipeline scripts run through `workspace_cli.py run`, the gate through
`gate-evaluate`/`resume`, generation through `materialize`; each records the
SHA-256 of what it consumed and produced plus start/end/duration and
executed|reused (`stage-cache/`, checkpoint `stages`/`lastRun`, `timings`).
Unchanged stages are reused, changed ones rerun with only their dependents, an
unchanged technical failure is reported once and not retried. Materialization
writes only changed files (none when unchanged) and runs one static validation.
Generation never runs Maven, tests, Checkstyle, JaCoCo or coverage rounds;
required official Checkstyle (D-014) is reported `unverified` and remains a
separately authorized task. Reuse never relaxes the consistency gate, manual-file
protection or the application-properties exclusion.
`flow` prints a compact summary (one line when nothing changed) and, right after
target authority exists, a non-blocking `capability-gap` list of Sparx DB/steps the
rest-orchestration-ir backend cannot express (`capability_gap.py`; indicators only).
Resolve or report a listed gap BEFORE planning; never extend the generator open-ended.
## Service Generation Orchestrator

### Non-HTTP batch backend

The approved `claro-java-8-shell` profile has a bounded full planner/materializer
(`batch_shell_plan.py`, `batch_shell_materializer.py`); its closed normalized Sparx
IR and limits are documented in
`.opencode/skills/materialize-full-service/docs/batch-shell-contract.md`.
It does not impose OpenAPI, Spring Boot, JPA, ActivityLogger or Checkstyle on batch.
`batch_gate.py` marks HTTP comparison not applicable but still requires target-local
resolved Sparx authority, current evidence hashes, semantic review and explicit
human resume authorization. It never manufactures a successful Swagger audit.
Unsupported behavior stops generation. Backend implementation does not itself
enable/freeze an archetype or authorize a real service, Maven or remote execution.

### HTTP service orchestration

Use `.opencode/agents/service-generator.md` to coordinate the existing specialized
agents and skills. The orchestrator resumes from
`.factory/services/<service>/service-generation-state.yml`, validates input/artifact hashes, selects
authoritative target-local evidence, pauses only for blocking source/business
decisions, and requires full readiness before functional planning/materialization.
Do not reuse another target's canonical artifacts or reviewed decisions. Switching
targets never archives or overwrites another service workspace; root checkpoints
are legacy, recovered only by explicit copy-only migration. Preserve outputs.

Minimal invocation:

```text
@service-generator

Target service:
dom-example-service

Archetype:
archetypes/<name>/<version>

OpenAPI:
input/contracts/dom-example-service.yml

Sparx:
input/sparx/PROYECT/

Generate the complete functional service.
```

After a decision or OpenCode restart:

```text
@service-generator
Resume the current service generation from its checkpoint.
Decision for <conflict-id>: <approved resolution>.
```

Unchanged completed phases are reused (byte-identical inputs/outputs, checked by
`workspace_cli.py flow`). Generation reads only the implementation
plan, generation parameters, consolidated service specification and archetype;
it must not reread raw Sparx. The normal stop is production code, planned tests
and static/offline validation. Maven, database access and deployment require
separate explicit authorization. Unsupported technical backend profiles are
reported as stage failures, never hidden behind scaffold output.

## Sparx source: export or WebEA

Either a local export or WebEA can supply the Sparx evidence independently.
Checkpoint field `inputs.sparxSource: export | webea` (never defaulted for new
workspaces). `webea` needs `inputs.webea.baseUrl` and
`inputs.sparx = input/sparx/<service>/snapshot`. `@sparx-webea-capturer` uses the
browser read-only, on the configured host, and writes only under that snapshot.
Resolution: service only -> Elements search («Servicio»); service + architecture
-> Packages search, then its `5. Arquitectura de Integración`; no global fallback.
Multiple qualifying services require selection. `webea_snapshot.py prepare-generation`
derives a verified local evidence view from the capture. `workspace_cli.py
sparx-source <service>` resolves the selected source for the shared authority,
detail and sequence stages. The consistency gate rechecks the capture and its
binding to the authority. Incomplete WebEA evidence blocks affected generation;
it is never filled from an export or from guesses.
