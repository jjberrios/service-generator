# Generated code quality policy (Sonar-style rules, 100% coverage target)

Applies to every generated or manually maintained service. Sonar is NOT queried
during generation; these are preventive rules checked statically and by reviewing
the generated code. Never claim a Sonar result, coverage percentage or Quality Gate
as passed without real tool evidence (`not-verified` otherwise).

## Preventive code rules

- No literal string duplicated 3 or more times in a class (java:S1192): extract a
  `private static final` constant (or reuse an existing one).
- In tests, use static imports for Mockito (`mock`, `when`, `verify`, `never`,
  `doReturn`, `verifyNoInteractions`, `inOrder`, `times`, ...) and JUnit assertions
  (java:S8924); do not call `Mockito.x(...)`.
- In `assertThrows`/`assertDoesNotThrow` lambdas keep a single invocation that can
  throw (java:S5778): build arguments and DTOs in local variables before the lambda.
- Checkstyle (D-014 for claro-spring-ms/1.0.1) also applies to `src/test/java`: no
  magic numbers in tests either. Only the values the project's `checkstyle.xml`
  ignores (normally -1, 0, 1, 2) may appear inline; any other number (indexes such as
  `setString(3, ...)`, counts, ids, timeouts) must be a named `private static final`
  constant. Read the ignore list from the project's checkstyle.xml. Because the
  manual javac/JUnit run does not execute Checkstyle, report it as `unverified`
  until a real Checkstyle run (the CI `mvn verify`) passes.
- No unused imports, variables, private methods or parameters; no commented-out code.
- No catch of generic exceptions that swallow errors silently; no `System.out`,
  `printStackTrace`; use the archetype logging.
- Avoid cognitive complexity > 15 per method; split long methods into small private
  helpers (java:S3776) and never nest ternaries (java:S3358): use `if` chains.
- Every test method has at least one assertion (java:S2699); use `assertDoesNotThrow`
  when the expected outcome is only "no exception".
- Do not repeat the `@ApiResponses` wrapper: declare repeated `@ApiResponse`
  annotations directly (java:S1710).
- Do not annotate overridden parameters with `@Nullable` when the package is
  `@NonNullApi` (java:S2638); do not leave unused method parameters (java:S1172).
- Fixed paths of a downstream contract (not environment values) are constants marked
  `// NOSONAR - <reason>` (java:S1075) rather than new configuration keys.
- Disabled CSRF is allowed only for a stateless REST API without session cookies (as
  the archetype baseline `SecurityConfig` does); keep it and annotate that exact line
  `// NOSONAR - stateless REST API, <authentication mechanism>` with a comment explaining
  why (java:S4502). A `NOSONAR` always carries its justification, is limited to the
  single line, and is never used to hide other rules or untested logic.
- Keep JaCoCo `excludes` and `sonar.coverage.exclusions` consistent: a class with
  logic (for example a JDBC repository under `repository/`) must not be excluded by
  JaCoCo while Sonar expects coverage for it. Do not edit the frozen archetype
  POM; report the mismatch.
- Never hardcode credentials, tokens, secrets or hosts (security hotspots): use
  external configuration/environment placeholders. No `permitAll` or disabled
  CSRF/security beyond what the archetype baseline and the sources specify; report
  it as a review risk instead of changing it silently.
- Sanitize error responses (no SQL, stack traces, hosts or credentials).
- Every outbound HTTP client must apply both a finite positive connect timeout
  and a finite positive read timeout to the transport actually used. Externalize
  and document the values and units. A pool wait or total operation deadline
  cannot replace either timeout.
- Use parameterized SQL only (`PreparedStatement`/bind parameters); never
  concatenate user input. Identifiers such as schema names must come from a
  validated allowlist pattern.

## Coverage target: 100%

- Every generated production class and every branch (success, each declared error
  status, validation failure, not-found, conflict, persistence/integration failure,
  null/empty/optional paths, equals/hashCode/toString/getters of DTOs when not
  excluded by the archetype JaCoCo configuration) must have a planned test.
- The plan must list, per component, the tests that cover it; a component without a
  planned test must be reported as an explicit coverage gap with its reason, never
  hidden.
- Use only the archetype test stack. Repositories/JDBC code are tested with mocks
  (`JdbcTemplate`, repositories) unless a test database dependency is authorized.
- JaCoCo exclusions are only those already declared by the archetype POM; never add
  exclusions to reach a number.
- Without executing JaCoCo, the register `coverage-scope.yml` stays `not-verified`;
  report the planned coverage honestly (components/rules with and without tests).
- Real 100% verification requires a separately authorized Maven/JaCoCo run.

## Jenkins build name (`nombreDeCompilado`)

- The Jenkinsfile value must be the lowercase kebab-case technical identifier
  (`orq-journeyEntry` -> `orq-journey-entry`), the same `service_name` /
  `artifact_id` derived by `assemble_project.py`. Never use the original mixed-case
  service name.
- Reason: the pipeline library uses it as the container image repository (podman
  rejects uppercase: "repository name must be lowercase") and as the Sonar
  `projectKey` (a key differing only by case from an existing project is rejected).
- The same value must be used in the image reference of `config/` manifests.
- When migrating an existing project whose Sonar key had uppercase letters, the
  Sonar key must be renamed by a Sonar administrator; report it, never work around it.

## Where it is enforced

- `implementation-planner` plans tests for all branches and records gaps.
- `service-generator` reports gaps and rule risks in the final report.
- Any direct manual edit (authorized maintenance) follows the same rules.
