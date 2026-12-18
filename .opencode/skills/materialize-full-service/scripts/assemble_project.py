"""Deterministic Maven project assembler: completes the generated Java with the technical files of the approved archetype.

It is a pure function of (implementation plan, workspace generation parameters, archetype template). `full_materializer.materialize` calls it
behind the consistency gate and file protection; every file it renders is written through `guard_write` and recorded with its hash in
`.generation-manifest.yml`, exactly like the generated Java.

Assembled (archetype template, token substitution only; the POM and the Checkstyle/JaCoCo rules are never edited):
  build   pom.xml, settings.xml, .gitignore, .gitattributes, .mvn/wrapper/maven-wrapper.properties, mvnw, mvnw.cmd, src/main/resources/checkstyle.xml, src/main/resources/logback.xml
  java    <application class>, configuration/swagger/SwaggerConfig, configuration/security/SecurityConfig, security/filter/JwtRequestFilter, security/service/JwtValidatorService(+Impl)
  deploy  Dockerfile, Jenkinsfile, config/*.j2  -- always (no authorization); missing deployment values are reported and declared Jinja files keep CI variables

Also created when absent (D-015, never tracked, never read or overwritten once it exists): src/main/resources/application.properties built only from archetype.yml#/runtime/application_properties; secrets are ${ENV} placeholders.
Never assembled into the payload: src/main/resources/application*.properties (local environment configuration: not read, not compared, not overwritten),
and the template files that the materializer already generates from the plan (ActivityLogger, ConstanApi, ActivityLoggerTest).

Parameters: plan.service (name, package, packagePath, groupId, projectVersion, applicationClass) and `values` of the workspace `generation-parameters.yml`.
Derivations follow approved decisions only: group_id = base_package and the default version 1.0.0-SNAPSHOT (D-010), artifact_id = service name.
A missing required parameter or an unresolved token stops the assembly before anything is written.
"""
import fnmatch
import hashlib
import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
SKILLS = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SKILLS / 'service-workspace' / 'scripts'))
sys.path.insert(0, str(SKILLS / 'plan-service-implementation' / 'scripts'))
import file_protection as fp  # noqa: E402
import pom_baseline  # noqa: E402

VERSION = 'assemble-project-2'
EXAMPLE = 'src/main/resources/application.properties'
BLOCKS = (('APPLICATION', ('server.', 'spring.threads.', 'spring.application.', 'spring.autoconfigure.')), ('LOGGING', ('logging.',)), ('SWAGGER', ('springdoc.',)),
          ('ACTUATOR', ('management.',)), ('DATA SOURCE', ('spring.datasource.url', 'spring.datasource.username', 'spring.datasource.password', 'spring.datasource.driver')),
           ('HIKARI', ('spring.datasource.hikari.',)), ('JPA / HIBERNATE', ('spring.jpa.', 'app.datasource.')), ('JWT TOKEN', ('security.jwt.',)), ('SPRING CLOUD', ('spring.cloud.',)))
TOKEN = re.compile(r'__[A-Z0-9_]+__')
WRAPPER_IDENTIFIERS = {'__MVNW_ARG0_NAME__', '__MVNW_CMD__', '__MVNW_ERROR__'}       # variables of the unmodified official Maven Wrapper script
MARKER_TOKENS = {'__EXTERNAL_SECRET_ADDITIONAL_DATA__', '__SPECIFICATION_OWNED_APPLICATION_PROPERTIES__',
                 '__ORACLE_CONFIGMAP_PROPERTIES__', '__RUNTIME_CONFIGMAP_PROPERTIES__'}
CONFIGMAP = 'config/configmap.yml.j2'
DEPLOYMENT = ('Dockerfile', 'Jenkinsfile', 'config/*')
PLANNED_BASELINES = {'build-baseline': 'pom.xml', 'logging-baseline': 'src/main/resources/logback.xml'}
JAVA_TOKEN_PATH = 'src/main/java/__BASE_PACKAGE_PATH__/'
LEVELS = {'TRACE', 'DEBUG', 'INFO', 'WARN', 'ERROR', 'OFF'}
FORMS = {
    'service_name': (r'[a-z][a-z0-9]*(-[a-z0-9]+)*', 'lowercase kebab-case'),
    'artifact_id': (r'[a-z][a-z0-9]*(-[a-z0-9]+)*', 'lowercase kebab-case'),
    'base_package': (r'[a-z][a-z0-9]*(\.[a-z][a-z0-9]*)*', 'lowercase dot-separated Java package'),
    'group_id': (r'[a-z][a-z0-9]*(\.[a-z][a-z0-9]*)*', 'Maven groupId'),
    'project_version': (r'\d+\.\d+\.\d+(-[A-Za-z0-9.]+)?', 'Maven version'),
    'application_class': (r'[A-Z][A-Za-z0-9]*Application', 'UpperCamelCase ending in Application'),
    'container_port': (r'\d{1,5}', 'integer 1-65535'),
    'log_time_zone': (r'[A-Za-z][A-Za-z0-9_+\-/]*', 'Java time-zone identifier'),
    'time_zone': (r'[A-Za-z][A-Za-z0-9_+\-/]*', 'Java time-zone identifier'),
}
LEVEL_PARAMS = ('root_log_level', 'application_log_level', 'corporate_logger_level', 'http_log_level')


class AssemblyError(RuntimeError):
    def __init__(self, kind: str, message: str, details=None):
        super().__init__(f'{kind}: {message}')
        self.kind, self.details = kind, details or {}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def parameter_table(archetype_dir: Path) -> dict:
    """{token: parameter name} from archetype.yml#/parameters (the archetype owns the token vocabulary)."""
    data = yaml.safe_load((archetype_dir / 'archetype.yml').read_bytes())
    return {p['token']: p['name'] for p in data.get('parameters', []) if p.get('token')}


def technical_identifier(name):
    """Lowercase kebab-case technical identifier (dom-cpeRequest -> dom-cpe-request); None and lowercase names pass through."""
    if not isinstance(name, str):
        return name
    text = re.sub(r'(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])', '-', name)
    return re.sub(r'-{2,}', '-', text).lower()


def resolve_parameters(plan: dict, ws_dir: Path) -> tuple[dict, dict]:
    """(values, provenance). Plan/derived values first; the workspace generation-parameters `values` fill the rest; a disagreement is a conflict, never a silent choice."""
    svc = plan['service']
    path = Path(ws_dir) / 'generation-parameters.yml'
    parameters = (yaml.safe_load(path.read_bytes()) or {}) if path.is_file() else {}
    supplied = parameters.get('values') or {
        item['name']: item['value'] for item in parameters.get('resolved', [])
        if item.get('name') and item.get('value') is not None
    }
    derived = {'service_name': (technical_identifier(svc.get('name')), 'plan.service.name (lowercase-kebab technical identifier)'), 'base_package': (svc.get('package'), 'plan.service.package'),
               'base_package_path': (svc.get('packagePath'), 'plan.service.packagePath'),
               'artifact_id': (technical_identifier(svc.get('name')), 'plan.service.name (artifact id = lowercase-kebab service name)'),
               'group_id': (svc.get('groupId') or svc.get('package'), 'plan.service.groupId, else base_package (D-010)'),
               'project_version': (svc.get('projectVersion') or '1.0.0-SNAPSHOT', 'plan.service.projectVersion, else the approved default (D-010)')}
    if svc.get('applicationClass'):
        derived['application_class'] = (svc['applicationClass'], 'plan.service.applicationClass')
    values, provenance, conflicts = {}, {}, []
    for name, (value, source) in derived.items():
        if value is None:
            continue
        values[name], provenance[name] = value, source
        if name in supplied and str(supplied[name]) != str(value):
            conflicts.append({'parameter': name, 'plan': value, 'generationParameters': supplied[name]})
    for name, value in supplied.items():
        if name not in values and value is not None:
            values[name], provenance[name] = value, 'workspace generation-parameters.yml#/values'
    if conflicts:
        raise AssemblyError('parameter-conflict', 'the plan and the workspace generation parameters disagree; nothing was written', {'conflicts': conflicts})
    return values, provenance


def check_forms(values: dict, used: set):
    bad = []
    for name in sorted(used):
        value = values.get(name)
        if value is None or name in ('external_secret_additional_data', 'specification_owned_application_properties'):
            continue
        text = str(value)
        if text.startswith('<<REQUIRED:'):
            continue
        if name in FORMS and not re.fullmatch(FORMS[name][0], text):
            bad.append({'parameter': name, 'value': text, 'expected': FORMS[name][1]})
        elif name == 'container_port' and not 1 <= int(text) <= 65535:
            bad.append({'parameter': name, 'value': text, 'expected': 'integer 1-65535'})
        elif name in LEVEL_PARAMS and text.upper() not in LEVELS:
            bad.append({'parameter': name, 'value': text, 'expected': 'one of ' + ', '.join(sorted(LEVELS))})
    if bad:
        raise AssemblyError('invalid-parameter', 'a parameter value does not have the archetype valid form; nothing was written', {'invalid': bad})


def uses_database(plan: dict) -> bool:
    persistence = plan.get('persistenceModel') or {}
    return bool(persistence.get('table') or persistence.get('tables') or plan.get('databaseRequired'))


def properties_rows(archetype_dir: Path, values: dict, *, database_enabled=True, deployment=False) -> tuple[dict, dict]:
    data = yaml.safe_load((archetype_dir / 'archetype.yml').read_bytes())
    config = (data.get('runtime') or {}).get('application_properties')
    if not config:
        raise AssemblyError('missing-archetype-config', 'archetype.yml does not define runtime.application_properties; nothing was written')
    names = {p['token']: p['name'] for p in data.get('parameters', []) if p.get('token')}
    missing = []

    def fill(text):
        for token in sorted(set(TOKEN.findall(str(text)))):
            name = names.get(token)
            if name is None:
                raise AssemblyError('unknown-token', 'archetype.yml runtime.application_properties uses an undeclared token', {'tokens': [token]})
            if values.get(name) is None:
                missing.append({'parameter': name, 'token': token, 'neededBy': [EXAMPLE]})
            else:
                text = str(text).replace(token, str(values[name]))
        return text
    rows = {}
    for key, value in (config.get('static') or {}).items():
        rows[key] = str(value).lower() if isinstance(value, bool) else str(value)
    for key, value in (config.get('parameterized') or {}).items():
        rows[fill(key)] = fill(value)
    fallbacks = {} if deployment else (config.get('development_fallbacks') or {})
    for key, env in (config.get('environment_only') or {}).items():
        default = ':' + fallbacks[key] if key in fallbacks else ''
        rows[key] = '${' + env + default + '}'
    if config.get('conditional_oracle') and not database_enabled:
        rows = {key: value for key, value in rows.items()
                if key != 'management.health.db.enabled'
                and not key.startswith(('spring.datasource.', 'spring.jpa.', 'app.datasource.'))}
        rows['spring.autoconfigure.exclude'] = config['conditional_oracle']['no_database_auto_configuration']
    if deployment and 'spring.datasource.url' in rows and config.get('conditional_oracle'):
        rows['spring.datasource.url'] = config['conditional_oracle']['configmap_url']
    if missing:
        raise AssemblyError('missing-parameter', 'required parameters are not defined; nothing was written. Provide them (approved values) and run again', {'missing': missing})
    return rows, config


def reconcile_properties(existing: bytes, rows: dict, retired: list) -> bytes | None:
    """Development application.properties: adds missing archetype keys and drops retired ones; values already present are never changed."""
    text = existing.decode('utf-8')
    newline = '\r\n' if '\r\n' in text else '\n'
    lines = text.splitlines()
    present = {}
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith(('#', '!')) and ('=' in stripped or ':' in stripped):
            present[re.split(r'[=:]', stripped, maxsplit=1)[0].strip()] = True
    kept = [line for line in lines if not (line.strip() and not line.strip().startswith(('#', '!')) and re.split(r'[=:]', line.strip(), maxsplit=1)[0].strip() in retired)]
    added = [f'{k}={rows[k]}' for k in sorted(rows) if k not in present]
    if added:
        if kept and kept[-1].strip():
            kept.append('')
        kept += ['# ===== Added by service-generator (missing archetype keys) ====='] + added
    result = newline.join(kept).rstrip('\r\n') + newline
    return None if result == text else result.encode('utf-8')


def apply_properties(out_dir, assembly: dict) -> None:
    """Writes the reconciled application.properties computed by render() (atomic, only when it changed)."""
    import os
    import tempfile
    for rel, data in ((assembly or {}).get('reconcile') or {}).items():
        target = Path(out_dir) / rel
        fd, tmp = tempfile.mkstemp(dir=target.parent, prefix='.reconcile-')
        with os.fdopen(fd, 'wb') as handle:
            handle.write(data)
        os.replace(tmp, target)


def properties_example(archetype_dir: Path, values: dict, *, database_enabled=True, integrations=None) -> bytes:
    """Development properties from the archetype, including its approved local defaults."""
    rows, _ = properties_rows(archetype_dir, values, database_enabled=database_enabled)
    lines = ['# Development configuration generated from archetype.yml#/runtime/application_properties.',
              '# Export the required environment variables. Development defaults are not deployment configuration.', '']
    lines += property_blocks(rows)
    if integrations:
        lines += ['# ===== INTEGRATIONS =====', *(f'{key}={value}' for key, value in sorted(integrations.items()))]
    text = '\n'.join(lines).rstrip('\n') + '\n'
    if unresolved(text):
        raise AssemblyError('unresolved-tokens', 'the example still contains tokens', {'tokens': unresolved(text)})
    return text.encode('utf-8')


def property_blocks(rows: dict) -> list[str]:
    lines = []
    placed = set()
    for block, prefixes in BLOCKS:
        keys = sorted(k for k in rows if k.startswith(prefixes) and k not in placed)
        if keys:
            lines.append(f'# ===== {block} =====')
            lines += [f'{k}={rows[k]}' for k in keys]
            lines.append('')
            placed.update(keys)
    rest = sorted(set(rows) - placed)
    if rest:
        raise AssemblyError('unknown-config-key', 'archetype configuration keys do not belong to a known baseline block; nothing was written', {'keys': rest})
    return lines


def integration_properties(plan: dict, timeouts: dict | None = None) -> dict:
    """Only include property names consumed by the selected HTTP backend."""
    timeouts = timeouts or {}
    rows = {}
    if plan.get('plan', {}).get('variant') == 'rest-client-v1':
        for item in plan['integrations'].values():
            prefix = item['propertyPrefix']
            rows[prefix + '.base-url'] = None
            rows[prefix + '.connect-timeout'] = None
            rows[prefix + '.read-timeout'] = None
            if item.get('cache'):
                rows[prefix + '.refresh-cache-ms'] = item['cache']['refreshMs']
    ir = plan.get('restOrchestration') or {}
    for dep in ir.get('dependencies', []):
        name = re.sub(r'(?<=[a-z0-9])(?=[A-Z])', '-', dep['id']).lower()
        prefix = f'orchestration.dependencies.{name}'
        rows[prefix + '.base-url'] = None
        rows[prefix + '.' + timeouts.get('connect_key_suffix', 'connect-timeout-seconds')] = timeouts.get('connect_seconds', 1)
        rows[prefix + '.' + timeouts.get('read_key_suffix', 'read-timeout-seconds')] = timeouts.get('read_seconds', 3)
    for item in ir.get('externalProperties', []):
        key = item['property']
        if key in rows:
            raise AssemblyError('duplicate-integration-property', f'{key} is already configured by a planned HTTP client')
        rows[key] = '${' + item['env'] + ('' if item['required'] else ':') + '}'
    remote_clients = plan['orchestration']['clients'] if plan.get('plan', {}).get('pattern') == 'remote-orchestration' else {}
    for service, client in remote_clients.items():
        prefix = 'agreement-orquestation.' + service.replace('_', '-')
        rows[prefix + '.base-url'] = None
        rows[prefix + '.timeout-ms'] = 5000
        for operation, metadata in client['operations'].items():
            name = re.sub(r'(?<=[a-z0-9])(?=[A-Z])', '-', operation).lower()
            rows[f'{prefix}.{name}-path'] = metadata['path']
    return rows


def runtime_configmap(archetype_dir: Path, values: dict, integrations: dict, database_enabled: bool) -> tuple[str, dict]:
    baseline, _ = properties_rows(archetype_dir, values, database_enabled=database_enabled, deployment=True)
    lines = property_blocks(baseline)
    if integrations:
        lines.append('# ===== INTEGRATIONS =====')
    jinja = {
        match.group(1): {'files': [CONFIGMAP], 'property': key, 'expression': value}
        for key, value in baseline.items()
        if (match := re.fullmatch(r'\{\{\s*configs\.(\w+)\s*\}\}', value))
    }
    for key, value in sorted(integrations.items()):
        if key in baseline:
            raise AssemblyError('duplicate-configmap-property', f'{key} also belongs to the archetype runtime baseline')
        if value is None:
            name = re.sub(r'[^a-zA-Z0-9_]', '_', key)
            value = '{{configs.' + name + '}}'
            if name in jinja:
                raise AssemblyError('duplicate-configmap-parameter', f'{key} maps to an already used configs variable: {name}')
            jinja[name] = {'files': [CONFIGMAP], 'property': key, 'expression': value}
        lines.append(f'{key}={value}')
    return '\n'.join(lines).rstrip('\n'), jinja


def oracle_configmap(config: dict, database_enabled: bool) -> str:
    oracle = config['conditional_oracle']
    if not database_enabled:
        return 'spring.autoconfigure.exclude=' + oracle['no_database_auto_configuration']
    static = config['static']
    env = config['environment_only']
    lines = ['# ===== DATA SOURCE =====',
             f"spring.datasource.driver-class-name={static['spring.datasource.driver-class-name']}",
             f"spring.datasource.url={oracle['configmap_url']}",
             'spring.datasource.username=${' + env['spring.datasource.username'] + '}',
             'spring.datasource.password=${' + env['spring.datasource.password'] + '}',
             '# ===== JPA / HIBERNATE =====']
    for key, value in static.items():
        if key.startswith(('spring.jpa.', 'app.datasource.')):
            lines.append(f'{key}={str(value).lower() if isinstance(value, bool) else value}')
    return '\n'.join(lines)


def template_files(template_dir: Path) -> list[str]:
    from artifact_integrity import template_paths
    return template_paths(template_dir.parent)


def is_deployment(rel: str) -> bool:
    return any(fnmatch.fnmatch(rel, pattern) for pattern in DEPLOYMENT)


def required_delivery_files(archetype_dir: Path, template_dir: Path) -> list[str]:
    """Delivery files the archetype declares (delivery.docker/jenkins/kubernetes) as template-relative paths; they are always generated, never gated."""
    data = yaml.safe_load((archetype_dir / 'archetype.yml').read_bytes()) or {}
    delivery = data.get('delivery') or {}
    required = []
    if (delivery.get('docker') or {}).get('included'):
        required.append('Dockerfile')
    if delivery.get('jenkins'):
        required.append('Jenkinsfile')
    for artifact in (delivery.get('kubernetes') or {}).get('artifacts') or []:
        required.append(str(artifact).removeprefix('template/'))
    required.extend(item['path'] for item in delivery.get('bundled_libraries', []))
    if required:
        required += ['.mvn/wrapper/maven-wrapper.properties', 'mvnw', 'mvnw.cmd']
    return sorted(set(required))


def derive_deployment_values(values: dict, provenance: dict):
    """Pure functions of the service identity only; environment/organization values are never derived."""
    name = values.get('service_name')
    if not name:
        return
    for key, value in (('config_map_name', f'{name}-config'), ('secret_name', f'{name}-secret'), ('image_repository', name)):
        if values.get(key) is None:
            values[key], provenance[key] = value, 'derived from the service name'


def database_secret_data(vault_path: str) -> str:
    items = []
    for key in ('DB_USERNAME', 'DB_PASSWORD'):
        items.append(f'- secretKey: {key}\n  remoteRef:\n    key: {vault_path}\n    property: {key}')
    return '\n'.join(items)


def substitute(raw: bytes, mapping: dict, markers: dict) -> bytes:
    text = raw.decode('utf-8')
    for token, value in markers.items():
        if token == '__EXTERNAL_SECRET_ADDITIONAL_DATA__' and str(value).strip() == '[]':
            value = ''
        lines = text.split('\n')
        out = []
        for line in lines:
            if token in line:
                if value and str(value).strip():
                    indent = re.match(r'\s*', line).group(0)
                    out.extend(indent + part for part in str(value).rstrip('\n').split('\n'))
                continue
            out.append(line)
        text = '\n'.join(out)
    for token in sorted(mapping, key=len, reverse=True):
        text = text.replace(token, str(mapping[token]))
    return text.encode('utf-8')


def unresolved(text: str) -> list[str]:
    return sorted(t for t in set(TOKEN.findall(text)) if t not in WRAPPER_IDENTIFIERS)


def render(plan: dict, repo: Path, ws_dir: Path, out_dir: Path, *, delivery_only=False) -> dict:
    """Pure rendering. Returns {'files': {path: {bytes, source, group}}, 'retainedExisting': [...], 'report': {...}}; raises AssemblyError before anything is written."""
    arch = plan['inputs']['archetype']
    template_dir = Path(repo) / arch['path'] / 'template'
    archetype_dir = Path(repo) / arch['path']
    tokens = parameter_table(archetype_dir)
    document = yaml.safe_load((archetype_dir / 'archetype.yml').read_bytes())
    jinja = (document.get('delivery') or {}).get('jinja_config') or {}
    jinja_files = set(jinja.get('files', []))
    expressions = jinja.get('expressions') or {}
    delivery_config = document.get('delivery') or {}
    runtime_properties = (document.get('runtime') or {}).get('application_properties') or {}
    database_enabled = not runtime_properties.get('conditional_oracle') or uses_database(plan)
    vault_variable = (delivery_config.get('jenkins') or {}).get('vault_environment_variable')
    libraries = {item['path']: item['sha256']
                 for item in (document.get('delivery') or {}).get('bundled_libraries', [])}
    values, provenance = resolve_parameters(plan, ws_dir)
    planned_paths = {fp.norm(f['path']) for f in plan['files']['generate'] if f.get('action') in ('create', 'update')
                     and f.get('componentType') not in (*PLANNED_BASELINES, 'existing-technical-baseline', 'runtime-database-configuration', 'generation-provenance-manifest')}
    baseline_entries = {f['path']: f for f in plan['files']['generate'] if f.get('componentType') in PLANNED_BASELINES}
    package_path = values.get('base_package_path') or str(values.get('base_package', '')).replace('.', '/')
    recorded = fp.generated_hashes(out_dir)
    selected, skipped = [], []
    for rel in template_files(template_dir):
        if delivery_only and not (is_deployment(rel) or rel in libraries):
            continue
        target = rel.replace('__BASE_PACKAGE_PATH__', package_path).replace('__APPLICATION_CLASS__', str(values.get('application_class', '__APPLICATION_CLASS__')))
        if fp.is_excluded(target) or fp.is_excluded(rel):
            skipped.append({'path': target, 'reason': 'local environment configuration (application*.properties) is excluded by policy; it is never read, copied or written'})
        elif rel.endswith('configuration/jpa/SchemaConfig.java') and not database_enabled:
            skipped.append({'path': target, 'reason': 'JPA schema configuration applies only to services with Oracle persistence (D-030)'})
        elif target in planned_paths:
            skipped.append({'path': target, 'reason': 'generated by the materializer from the plan'})
        else:
            selected.append((rel, target))
    required = required_delivery_files(Path(repo) / arch['path'], template_dir)
    if delivery_only:
        required = [path for path in required if is_deployment(path) or path in libraries]
    absent = sorted(r for r in required if not any(rel == r for rel, _ in selected) and not (template_dir / r).is_file())
    if absent:
        raise AssemblyError('missing-delivery-template', 'the archetype declares delivery files that its template does not contain; nothing was written', {'files': absent})
    # parameters actually required by the selected files
    needed, token_files = set(), {}
    raw_by_rel = {}
    for rel, target in selected:
        raw = (template_dir / rel).read_bytes()
        raw_by_rel[rel] = raw
        if rel in libraries:
            if sha(raw) != libraries[rel]:
                raise AssemblyError('library-digest-mismatch', f'{rel}: bytes differ from the approved archetype')
            continue
        for token in unresolved(raw.decode('utf-8')) + unresolved(rel):
            token_files.setdefault(token, []).append(target)
    unknown = sorted(t for t in token_files if t not in tokens)
    if unknown:
        raise AssemblyError('unknown-token', 'the archetype template uses tokens that archetype.yml does not declare; nothing was written', {'tokens': unknown})
    values = dict(values)
    base_values = dict(values)
    provenance = dict(provenance)
    derive_deployment_values(values, provenance)
    if database_enabled and values.get('external_secret_additional_data') is None and '__EXTERNAL_SECRET_ADDITIONAL_DATA__' in token_files:
        vault_path = values.get('vault_secret_path') or expressions.get('vault_secret_path') or '{{ configs.vault_secret_path }}'
        values['external_secret_additional_data'] = database_secret_data(vault_path)
        provenance['external_secret_additional_data'] = 'derived (D-029): DB_USERNAME and DB_PASSWORD for a service with Oracle persistence'
    mirror_configmap = '__RUNTIME_CONFIGMAP_PROPERTIES__' in token_files
    integrations = integration_properties(plan, (document.get('outbound_http') or {}).get('static_timeouts')) if mirror_configmap else {}
    development_integrations = {
        key: '${' + re.sub(r'[^a-zA-Z0-9_]', '_', key).upper() + '}' if value is None else value
        for key, value in integrations.items()
    }
    configmap_inputs = {}
    if mirror_configmap:
        configmap, configmap_inputs = runtime_configmap(archetype_dir, base_values, integrations, database_enabled)
        values['runtime_configmap_properties'] = configmap
        provenance['runtime_configmap_properties'] = 'archetype runtime properties and planned integrations'
    elif runtime_properties.get('conditional_oracle'):
        values['oracle_configmap_properties'] = oracle_configmap(runtime_properties, database_enabled)
        provenance['oracle_configmap_properties'] = 'archetype runtime configuration and planned persistence'
    for name, default in ((delivery_config.get('docker') or {}).get('reference_defaults') or {}).items():
        if values.get(name) is None:
            values[name], provenance[name] = default, 'archetype reference delivery default'
    missing, pending = [], {}
    for token, files in sorted(token_files.items()):
        name = tokens[token]
        needed.add(name)
        if name not in values or values[name] is None:
            if all(is_deployment(f) for f in files):
                if token in MARKER_TOKENS:
                    values[name], provenance[name] = '', 'not supplied: marker removed'
                elif name == 'vault_name' and vault_variable and set(files) == {'Jenkinsfile'}:
                    values[name], provenance[name] = '', f'provided by Jenkins environment: {vault_variable}'
                    pending[name] = {'token': token, 'files': ['Jenkinsfile'], 'environmentVariable': vault_variable}
                else:
                    values[name], provenance[name] = f'<<REQUIRED:{name}>>', 'pending: environment/organization specific value, never invented'
                    pending[name] = {'token': token, 'files': sorted(set(files))}
                    templated_files = sorted(set(files) & jinja_files)
                    if templated_files:
                        pending[name]['jinja'] = {
                            'expression': expressions.get(name, '{{ configs.' + name + ' }}'),
                            'files': templated_files,
                        }
                continue
            missing.append({'parameter': name, 'token': token, 'neededBy': sorted(set(files))[:6]})
    if missing:
        raise AssemblyError('missing-parameter', 'required parameters are not defined in the plan or in the workspace generation-parameters.yml (#/values); nothing was written. Provide them (approved values) and run again',
                            {'missing': missing})
    check_forms(values, needed)
    mapping = {token: values[tokens[token]] for token in token_files if token not in MARKER_TOKENS}
    markers = {token: values[tokens[token]] for token in token_files if token in MARKER_TOKENS}
    files, retained = {}, []
    for rel, target in selected:
        planned = baseline_entries.get(target)
        if planned and planned['action'] == 'retain' and (Path(out_dir) / target).is_file():
            retained.append({'path': target, 'reason': 'explicit retain action of the implementation plan'})
            continue
        raw = raw_by_rel[rel]
        file_mapping = mapping
        if target in jinja_files:
            file_mapping = dict(mapping)
            for item in pending.values():
                jinja_value = item.get('jinja')
                if jinja_value and target in jinja_value['files']:
                    file_mapping[item['token']] = jinja_value['expression']
        data = raw if rel in libraries else substitute(raw, file_mapping, markers)
        if mirror_configmap and rel == CONFIGMAP:
            keys = re.findall(r'(?m)^([\w.-]+)=', data.decode('utf-8'))
            if len(keys) != len(set(keys)):
                raise AssemblyError('duplicate-configmap-property', f'{CONFIGMAP} has repeated property keys')
        if planned and planned.get('mavenAdditions'):
            data = pom_baseline.insert_additions(data.decode('utf-8'), planned['mavenAdditions']).encode('utf-8')
        if target.endswith('.java'):
            data = data.decode('utf-8').replace('\r\n', '\n').encode('utf-8')
        left = [] if rel in libraries else unresolved(data.decode('utf-8'))
        if left:
            raise AssemblyError('unresolved-tokens', f'{target} still contains tokens after substitution; nothing was written', {'file': target, 'tokens': left})
        existing = Path(out_dir) / target
        if planned and planned.get('expectedSha256') and sha(data) != planned['expectedSha256']:
            raise AssemblyError('baseline-mismatch', f'{target}: assembler bytes do not match the planner expectedSha256; nothing was written')
        explicit_write = planned and planned['action'] in ('create', 'update')
        if not delivery_only and existing.is_file() and fp.norm(target) not in recorded and not explicit_write:
            retained.append({'path': target, 'reason': 'exists in the output and is not tracked by the generation manifest: kept as is (never overwritten)'})
            continue
        group = 'deployment' if is_deployment(rel) or rel in libraries else 'java' if target.endswith('.java') else 'build'
        files[target] = {'bytes': data, 'source': f'{arch["path"]}/template/{rel}', 'group': group, 'sha256': sha(data)}
    example_target = fp.norm(EXAMPLE)
    create_only = {}
    reconcile = {}
    if not delivery_only:
        existing_props = Path(out_dir) / example_target
        if existing_props.exists():
            rows, config = properties_rows(archetype_dir, base_values, database_enabled=database_enabled)
            rows.update(development_integrations)
            merged = reconcile_properties(existing_props.read_bytes(), rows, config.get('retired_keys') or []) if config.get('reconcile_existing') else None
            if merged is not None:
                reconcile[example_target] = merged
            retained.append({'path': example_target, 'reason': 'exists in the output: development configuration, existing values kept; missing archetype keys added and retired keys removed' if config.get('reconcile_existing') else 'exists in the output: kept as is'})
        else:
            create_only[example_target] = properties_example(archetype_dir, base_values, database_enabled=database_enabled,
                                                              integrations=development_integrations)
    report = {'assembler': VERSION, 'archetype': arch['path'], 'parameters': {k: values[k] for k in sorted(needed) if k not in {tokens[t] for t in markers}},
              'parameterSources': {k: provenance.get(k, 'unknown') for k in sorted(needed)}, 'markerParameters': sorted(tokens[t] for t in markers),
              'files': [{'path': p, 'group': files[p]['group'], 'source': files[p]['source']} for p in sorted(files)], 'retainedExisting': retained, 'notAssembled': skipped,
              'deploymentArtifacts': 'assembled' if any(f['group'] == 'deployment' for f in files.values()) else 'not-declared-by-archetype',
               'requiredDeliveryFiles': sorted(required), 'pendingDeploymentParameters': {k: pending[k] for k in sorted(pending)},
              'applicationProperties': {'status': 'create-when-absent-reconcile-when-present', 'path': EXAMPLE, 'note': 'src/main/resources/application.properties is development configuration: created when absent; when present only missing archetype keys are added and retired keys removed, existing values are never changed (supersedes the D-015 read/overwrite exclusion by user authorization). '
                                          'Use environment-only variables for credentials; deployment uses the same baseline without development fallbacks.'}}
    if configmap_inputs:
        report['configMapInputs'] = configmap_inputs
    report['parametersSha256'] = sha(yaml.safe_dump({k: str(values[k]) for k in sorted(needed)}, sort_keys=True).encode('utf-8'))
    return {'files': files, 'createOnly': create_only, 'reconcile': reconcile, 'retainedExisting': retained, 'report': report}


def main(argv=None) -> int:
    import argparse
    parser = argparse.ArgumentParser(description='Checks the assembly parameters of a service without writing anything.')
    parser.add_argument('service')
    args = parser.parse_args(argv)
    repo = Path.cwd().resolve()
    ws = repo / '.factory' / 'services' / args.service
    plan = yaml.safe_load((ws / 'implementation-plan.yml').read_bytes())
    try:
        result = render(plan, repo, ws, repo / plan['service']['outputDirectory'])
    except AssemblyError as error:
        print(f'assemble_project: {error}', file=sys.stderr)
        print(yaml.safe_dump(error.details, allow_unicode=True), file=sys.stderr)
        return 3
    print(yaml.safe_dump({k: v for k, v in result['report'].items() if k != 'files'}, allow_unicode=True, sort_keys=False))
    print(f'{len(result["files"])} file(s) would be assembled')
    return 0


if __name__ == '__main__':
    sys.exit(main())
