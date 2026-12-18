"""Java of the generic, plan-driven REST-orchestration backend (`plan.pattern: rest-orchestration-ir`, claro-spring-ms 1.0.1).

Pure text generation from the validated IR carried by the plan (`plan.restOrchestration`): a fixed runtime library (templates below,
independent of any service) plus per-plan classes (error catalogue, contract API/controller, service, one flow per operation, client
configuration). Every IR step becomes one explicit Java statement with literal arguments; nothing outside the closed IR is rendered.
Package/imports are added by `finalize`; `__P__` is the base package. ASCII, LF.
"""
import re

import remote_orchestration_java as rj

EXTERNAL = {**rj.EXTERNAL,
            'TextNode': 'com.fasterxml.jackson.databind.node.TextNode', 'LongNode': 'com.fasterxml.jackson.databind.node.LongNode',
            'BooleanNode': 'com.fasterxml.jackson.databind.node.BooleanNode', 'JsonProcessingException': 'com.fasterxml.jackson.core.JsonProcessingException',
            'Iterator': 'java.util.Iterator', 'EnumMap': 'java.util.EnumMap', 'ConcurrentHashMap': 'java.util.concurrent.ConcurrentHashMap',
            'Pattern': 'java.util.regex.Pattern', 'ServletRequestBindingException': 'org.springframework.web.bind.ServletRequestBindingException',
            'PathVariable': 'org.springframework.web.bind.annotation.PathVariable', 'RequestParam': 'org.springframework.web.bind.annotation.RequestParam',
            'GetMapping': 'org.springframework.web.bind.annotation.GetMapping', 'PutMapping': 'org.springframework.web.bind.annotation.PutMapping',
            'PatchMapping': 'org.springframework.web.bind.annotation.PatchMapping', 'DeleteMapping': 'org.springframework.web.bind.annotation.DeleteMapping',
            'EntityManager': 'jakarta.persistence.EntityManager', 'PersistenceContext': 'jakarta.persistence.PersistenceContext',
            'PersistenceException': 'jakarta.persistence.PersistenceException', 'Query': 'jakarta.persistence.Query',
            'DataAccessException': 'org.springframework.dao.DataAccessException', 'Transactional': 'org.springframework.transaction.annotation.Transactional',
            'Timestamp': 'java.sql.Timestamp', 'DateTimeException': 'java.time.DateTimeException', 'LocalTime': 'java.time.LocalTime', 'Clob': 'java.sql.Clob', 'SQLException': 'java.sql.SQLException', 'JsonValue': 'com.fasterxml.jackson.annotation.JsonValue', 'ChronoUnit': 'java.time.temporal.ChronoUnit'}
TEST_EXTRA = {'Test': 'org.junit.jupiter.api.Test', 'ZoneOffset': 'java.time.ZoneOffset', 'MockMvc': 'org.springframework.test.web.servlet.MockMvc',
              'MockMvcBuilders': 'org.springframework.test.web.servlet.setup.MockMvcBuilders', 'IllegalStateException': 'java.lang.IllegalStateException'}
TEST_STATICS = ['org.junit.jupiter.api.Assertions.' + n for n in ('assertEquals', 'assertNull', 'assertThrows', 'assertTrue', 'assertFalse', 'assertSame', 'assertNotNull')] + \
    ['org.mockito.Mockito.' + n for n in ('mock', 'when', 'verify', 'times', 'never')] + ['org.mockito.ArgumentMatchers.' + n for n in ('any', 'argThat')] + \
    ['org.springframework.test.web.servlet.request.MockMvcRequestBuilders.' + n for n in ('get', 'post', 'put', 'patch', 'delete')] + \
    ['org.springframework.test.web.servlet.result.MockMvcResultMatchers.' + n for n in ('status', 'jsonPath')]
PKG = '__P__'
INTERNAL = {}
EXTERNAL_DOC = 'EXTERNAL-CONFIGURATION.md'


def register(suffix, *names):
    for name in names:
        INTERNAL[name] = suffix


register('orchestration', 'JsonPaths', 'Values', 'Checks', 'TemplateRules', 'TemplateValidator', 'Steps', 'FlowContext', 'Activities', 'Branch', 'RemoteCall',
         'RemoteExecutor', 'ResponseCache', 'Expressions')
register('persistence', 'SqlInsert', 'SqlUpdate', 'SqlWriter', 'SqlSelect', 'SqlReader')
register('client', 'RemoteGateway', 'RemoteGateways', 'RemoteResponse', 'TechnicalFailure')
register('configuration', 'ClientConfig', 'ClockConfig', 'ExternalProperties')
register('exception', 'ServiceOperationException', 'ErrorCatalog', 'GlobalExceptionHandler')
register('dto.request', 'RequestHeaders')
register('dto.response', 'ErrorResponse')
register('utils', 'ActivityLogger', 'ConstanApi')


def finalize(pkg, suffix, body, internal, statics=(), extra=None, hoist=False):
    own = pkg + ('.' + suffix if suffix else '')
    code = rj.strip(body)
    words = set(re.findall(r'\b[A-Z][A-Za-z0-9_]*\b', code))
    external = {**EXTERNAL, **(extra or {})}
    imports = set()
    for word in words:
        if word in internal:
            package = pkg + '.' + internal[word]
            if package != own:
                imports.add(f'{package}.{word}')
        elif word in external and not external[word].startswith('java.lang.'):
            imports.add(external[word])
    lines = [f'package {own};', '']
    used = [s for s in statics if re.search(r'(?<![.\w])' + re.escape(s.rsplit('.', 1)[1]) + r'\s*\(', code)]
    if used:
        lines += [f'import static {s};' for s in sorted(used)] + ['']
    if imports:
        lines += [f'import {i};' for i in sorted(imports)] + ['']
    text = '\n'.join(lines) + '\n' + body.strip('\n') + '\n'
    text = text.replace('\r\n', '\n').replace(PKG, pkg)
    text = rj.hoist_numbers(text) if hoist else text
    return rj.ascii_escape(wrap(text))


def wrap(text, limit=180):
    """Long statements are split after top-level commas (comma at end of line, continuation +8), never inside comments or strings."""
    out = []
    for line in text.split('\n'):
        if len(line) <= limit or line.lstrip().startswith(('*', '/')):
            out.append(line)
        else:
            out.extend(rj.split_commas(line, limit))
    return '\n'.join(out)


def jstr(text):
    return '"' + str(text).replace('\\', '\\\\').replace('"', '\\"') + '"'


def upper_camel(name):
    parts = re.split(r'[^A-Za-z0-9]+', name)
    return ''.join(p[:1].upper() + p[1:] for p in parts if p)


def lower_camel(name):
    text = upper_camel(name)
    return text[:1].lower() + text[1:]


def constant(text):
    text = re.sub(r'(?<=[a-z0-9])(?=[A-Z])', '_', text)
    return re.sub(r'[^A-Za-z0-9]+', '_', text).strip('_').upper()


def header_var(name):
    return lower_camel(name)


# ---------------------------------------------------------------------------------------------------------------- runtime
JSON_PATHS = r'''/** Null-safe navigation of Jackson trees by dotted paths (numeric segments index arrays); absent values are MissingNode, never null. */
public final class JsonPaths {
    private static final ObjectMapper MAPPER = new ObjectMapper();

    private JsonPaths() {
    }

    public static ObjectMapper mapper() {
        return MAPPER;
    }

    public static JsonNode get(JsonNode root, String path) {
        JsonNode current = root == null ? MissingNode.getInstance() : root;
        if (path == null || path.isEmpty()) {
            return current;
        }
        for (String segment : path.split("\\.")) {
            current = current.isArray() && isIndex(segment) ? current.path(Integer.parseInt(segment)) : current.path(segment);
        }
        return current;
    }

    /** Sets a value, creating the intermediate objects; an absent value is written as JSON null. */
    public static void set(ObjectNode root, String path, JsonNode value) {
        String[] segments = path.split("\\.");
        ObjectNode current = root;
        for (int index = 0; index < segments.length - 1; index++) {
            JsonNode next = current.get(segments[index]);
            if (next == null || !next.isObject()) {
                next = current.putObject(segments[index]);
            }
            current = (ObjectNode) next;
        }
        current.set(segments[segments.length - 1], value == null || value.isMissingNode() ? NullNode.getInstance() : value);
    }

    /** Absent, null or blank text. */
    public static boolean isEmpty(JsonNode value) {
        if (value == null || value.isMissingNode() || value.isNull()) {
            return true;
        }
        return value.isTextual() && value.asText().isBlank();
    }

    public static String text(JsonNode value) {
        if (value == null || value.isMissingNode() || value.isNull()) {
            return null;
        }
        return value.isValueNode() ? value.asText() : value.toString();
    }

    /** Elements of the array at a path (a single object counts as one element; anything else is empty). */
    public static List<JsonNode> list(JsonNode source, String path) {
        JsonNode node = get(source, path);
        List<JsonNode> items = new ArrayList<>();
        if (node.isArray()) {
            node.forEach(items::add);
        } else if (node.isObject()) {
            items.add(node);
        }
        return items;
    }

    /** A JSON container as it is, or the JSON document held by a text value; unreadable text is absent. */
    public static JsonNode parse(JsonNode value) {
        if (value == null) {
            return MissingNode.getInstance();
        }
        if (value.isContainerNode()) {
            return value;
        }
        String text = text(value);
        if (text == null || text.isBlank()) {
            return MissingNode.getInstance();
        }
        try {
            JsonNode parsed = MAPPER.readTree(text);
            return parsed == null ? MissingNode.getInstance() : parsed;
        } catch (JsonProcessingException failure) {
            return MissingNode.getInstance();
        }
    }

    private static boolean isIndex(String segment) {
        return !segment.isEmpty() && segment.chars().allMatch(Character::isDigit);
    }
}'''

VALUES = r'''/** Values read by the generated flows: request body, operation parameters, received headers, stored step results and typed literals. */
public final class Values {
    private Values() {
    }

    public static JsonNode request(FlowContext ctx, String path) {
        return JsonPaths.get(ctx.request(), path);
    }

    public static JsonNode param(FlowContext ctx, String name) {
        return JsonPaths.get(ctx.params(), name);
    }

    public static JsonNode header(FlowContext ctx, String name) {
        String value = ctx.header(name);
        return value == null ? MissingNode.getInstance() : TextNode.valueOf(value);
    }

    public static JsonNode var(FlowContext ctx, String name, String path) {
        return JsonPaths.get(ctx.var(name), path);
    }

    public static JsonNode text(String value) {
        return TextNode.valueOf(value);
    }

    public static JsonNode integer(String value) {
        return LongNode.valueOf(Long.parseLong(value));
    }

    public static JsonNode bool(boolean value) {
        return BooleanNode.valueOf(value);
    }

    public static JsonNode nothing() {
        return NullNode.getInstance();
    }

    /** The valueField of the first element of source.list whose keyField equals the key (absent when none matches). */
    public static JsonNode lookup(JsonNode source, String list, String keyField, JsonNode key, String valueField) {
        String wanted = JsonPaths.text(key);
        if (wanted == null) {
            return MissingNode.getInstance();
        }
        for (JsonNode item : JsonPaths.list(source, list)) {
            if (wanted.equals(JsonPaths.text(JsonPaths.get(item, keyField)))) {
                return JsonPaths.get(item, valueField);
            }
        }
        return MissingNode.getInstance();
    }

    public static JsonNode json(JsonNode value) {
        return JsonPaths.parse(value);
    }

    /** Whether a scalar equals one of the literals: numbers compare by value, everything else by text. */
    public static boolean matches(JsonNode value, String... accepted) {
        String text = JsonPaths.text(value);
        if (text == null || value.isContainerNode()) {
            return false;
        }
        for (String candidate : accepted) {
            if (text.equals(candidate) || value.isNumber() && sameNumber(value, candidate)) {
                return true;
            }
        }
        return false;
    }

    private static boolean sameNumber(JsonNode value, String candidate) {
        try {
            return value.decimalValue().compareTo(new BigDecimal(candidate)) == 0;
        } catch (NumberFormatException failure) {
            return false;
        }
    }
}'''

CHECKS = r'''/** Declared request validations of the flows: each failure raises the catalogued functional error naming the offending field. */
public final class Checks {
    private Checks() {
    }

    public static void required(String error, String field, JsonNode value) {
        if (JsonPaths.isEmpty(value)) {
            throw ErrorCatalog.build(error, null, null, field);
        }
    }

    /** A present value must be one of the declared literals; absence is checked only by required steps. */
    public static void allowed(String error, String field, JsonNode value, String... accepted) {
        if (!JsonPaths.isEmpty(value) && !Values.matches(value, accepted)) {
            throw ErrorCatalog.build(error, null, null, field);
        }
    }

    public static void requiredWhen(String error, String field, JsonNode value, boolean condition) {
        if (condition && JsonPaths.isEmpty(value)) {
            throw ErrorCatalog.build(error, null, null, field);
        }
    }

    /** The request body must be a JSON object. */
    public static void object(String error, JsonNode body) {
        if (body == null || !body.isObject()) {
            throw ErrorCatalog.build(error, null, null, null);
        }
    }
}'''

TEMPLATE_RULES = r'''/** Literal vocabulary of a validation template: separator, ignored key prefix, marks and the label reported for a value that is not a list. */
public record TemplateRules(String separator, String ignorePrefix, String mandatory, String conditional, String notApplicable, String arrayTypeLabel) {
}'''

TEMPLATE_VALIDATOR = r'''/**
 * Validation of a JSON document against a template of rules (mark, separator, type) loaded at run time. Objects are walked recursively, a list
 * template holds one element template applied to every element; only the declared marks, types and messages are applied and an unknown mark,
 * type or rule shape is a configuration fault (IllegalStateException), never a silent pass.
 */
public final class TemplateValidator {
    private final TemplateRules rules;
    private final Map<String, String> types;
    private final String mandatoryMessage;
    private final String typeMessage;

    public TemplateValidator(TemplateRules rules, Map<String, String> types, String mandatoryMessage, String typeMessage) {
        this.rules = rules;
        this.types = types;
        this.mandatoryMessage = mandatoryMessage;
        this.typeMessage = typeMessage;
    }

    public List<String> validate(JsonNode template, JsonNode document) {
        List<String> errors = new ArrayList<>();
        walk(template, document, "", errors);
        return errors;
    }

    private void walk(JsonNode template, JsonNode document, String prefix, List<String> errors) {
        Iterator<Map.Entry<String, JsonNode>> fields = template.fields();
        while (fields.hasNext()) {
            Map.Entry<String, JsonNode> field = fields.next();
            String name = field.getKey();
            if (name.startsWith(rules.ignorePrefix())) {
                continue;
            }
            String path = prefix.isEmpty() ? name : prefix + "." + name;
            JsonNode value = document == null ? MissingNode.getInstance() : document.path(name);
            JsonNode rule = field.getValue();
            if (rule.isObject()) {
                walk(rule, value, path, errors);
            } else if (rule.isArray()) {
                walkList(rule, value, path, errors);
            } else if (rule.isTextual()) {
                check(rule.asText(), value, path, errors);
            } else {
                throw new IllegalStateException("unsupported template rule at " + path);
            }
        }
    }

    private void walkList(JsonNode rule, JsonNode value, String path, List<String> errors) {
        if (rule.size() != 1 || !rule.get(0).isObject()) {
            throw new IllegalStateException("unsupported list template at " + path);
        }
        if (JsonPaths.isEmpty(value)) {
            return;
        }
        if (!value.isArray()) {
            errors.add(message(typeMessage, path, rules.arrayTypeLabel()));
            return;
        }
        for (int index = 0; index < value.size(); index++) {
            walk(rule.get(0), value.get(index), path + "[" + index + "]", errors);
        }
    }

    private void check(String rule, JsonNode value, String path, List<String> errors) {
        String[] parts = rule.split(Pattern.quote(rules.separator()), -1);
        String mark = parts[0].trim();
        if (mark.equals(rules.notApplicable())) {
            return;
        }
        if (!mark.equals(rules.mandatory()) && !mark.equals(rules.conditional())) {
            throw new IllegalStateException("unknown template mark at " + path);
        }
        if (JsonPaths.isEmpty(value)) {
            if (mark.equals(rules.mandatory())) {
                errors.add(message(mandatoryMessage, path, null));
            }
            return;
        }
        String type = parts.length > 1 ? parts[1].trim() : "";
        String kind = types.get(type);
        if (kind == null) {
            throw new IllegalStateException("unknown template type at " + path);
        }
        if (!accepts(kind, value)) {
            errors.add(message(typeMessage, path, type));
        }
    }

    private static boolean accepts(String kind, JsonNode value) {
        return switch (kind) {
            case "string" -> value.isTextual();
            case "number" -> value.isNumber();
            case "integer" -> value.isIntegralNumber() || value.isNumber() && value.decimalValue().stripTrailingZeros().scale() <= 0;
            case "date" -> value.isTextual() && isDate(value.asText());
            case "boolean" -> value.isBoolean();
            default -> throw new IllegalStateException("unknown template kind " + kind);
        };
    }

    private static boolean isDate(String text) {
        try {
            LocalDate.parse(text, DateTimeFormatter.ISO_LOCAL_DATE);
            return true;
        } catch (DateTimeParseException failure) {
            return false;
        }
    }

    private static String message(String pattern, String path, String type) {
        return pattern.replace("{path}", path).replace("{type}", type == null ? "" : type);
    }
}'''

STEPS = r'''/** Data steps of the flows: defaults, value mappings, document construction from templates and template validation. */
public final class Steps {
    private Steps() {
    }

    /** Writes the value only when the target is absent, null or blank. */
    public static void setDefault(ObjectNode root, String path, JsonNode value) {
        if (JsonPaths.isEmpty(JsonPaths.get(root, path))) {
            JsonPaths.set(root, path, value);
        }
    }

    /** Declared equivalence (source, target, source, target...); an unmapped source raises the declared error. */
    public static JsonNode map(String error, JsonNode source, String... pairs) {
        String text = JsonPaths.text(source);
        for (int index = 0; index + 1 < pairs.length; index += 2) {
            if (pairs[index].equals(text)) {
                return TextNode.valueOf(pairs[index + 1]);
            }
        }
        throw ErrorCatalog.build(error, null, null, null);
    }

    /** A private copy of a JSON object template; a missing or unreadable template raises the declared error. */
    public static ObjectNode document(String error, JsonNode template) {
        JsonNode parsed = JsonPaths.parse(template);
        if (!parsed.isObject()) {
            throw ErrorCatalog.build(error, null, null, null);
        }
        return parsed.deepCopy();
    }

    /** Validates the target against the template and raises the declared error with the complete list of findings. */
    public static void validateTemplate(TemplateValidator validator, JsonNode template, JsonNode target, String error, String missingError, String join) {
        JsonNode parsed = JsonPaths.parse(template);
        if (!parsed.isObject()) {
            throw ErrorCatalog.build(missingError, null, null, null);
        }
        List<String> errors = validator.validate(parsed, target);
        if (!errors.isEmpty()) {
            throw ErrorCatalog.build(error, null, String.join(join, errors), null, errors);
        }
    }
}'''

FLOW_CONTEXT = r'''/** State of one execution: request body, operation parameters, received headers, transaction prefix and the values stored by the steps. */
public final class FlowContext {
    private final ObjectNode request;
    private final ObjectNode params;
    private final Map<String, String> headers;
    private final RequestHeaders requestHeaders;
    private final String menTran;
    private final Map<String, JsonNode> vars = new HashMap<>();

    public FlowContext(JsonNode request, ObjectNode params, Map<String, String> headers, RequestHeaders requestHeaders, String menTran) {
        this.request = request != null && request.isObject() ? (ObjectNode) request : JsonPaths.mapper().createObjectNode();
        this.params = params == null ? JsonPaths.mapper().createObjectNode() : params;
        this.headers = headers == null ? new LinkedHashMap<>() : headers;
        this.requestHeaders = requestHeaders;
        this.menTran = menTran;
    }

    public ObjectNode request() {
        return request;
    }

    public ObjectNode params() {
        return params;
    }

    public String header(String name) {
        return headers.get(name);
    }

    public RequestHeaders requestHeaders() {
        return requestHeaders;
    }

    public String menTran() {
        return menTran;
    }

    public JsonNode var(String name) {
        JsonNode value = vars.get(name);
        return value == null ? MissingNode.getInstance() : value;
    }

    public ObjectNode objectVar(String name) {
        JsonNode value = var(name);
        if (!value.isObject()) {
            throw new IllegalStateException("variable " + name + " is not a JSON object");
        }
        return (ObjectNode) value;
    }

    public void put(String name, JsonNode value) {
        vars.put(name, value == null ? NullNode.getInstance() : value);
    }

    /** Copies the received headers into an outgoing dependency request. */
    public void forwardTo(HttpHeaders target) {
        headers.forEach(target::set);
    }
}'''

ACTIVITIES = r'''/** Activity markers of the archetype ActivityLogger around each flow step; logging never changes statuses or results. */
public final class Activities {
    private Activities() {
    }

    public static void run(Logger log, String menTran, String activity, Runnable action) {
        call(log, menTran, activity, () -> {
            action.run();
            return Boolean.TRUE;
        });
    }

    public static <T> T call(Logger log, String menTran, String activity, Supplier<T> action) {
        ActivityLogger.inicioActividad(log, menTran, activity);
        try {
            T result = action.get();
            ActivityLogger.finActividad(log, menTran, activity);
            return result;
        } catch (ServiceOperationException failure) {
            log.error("{} ERROR [{}] code={} subType={} detail={}", menTran, activity, failure.getStatus().value(), failure.getSubType(), failure.getMessage());
            throw failure;
        } catch (RuntimeException failure) {
            log.error("{} ERROR [{}] unexpected exception={}", menTran, activity, failure.getMessage());
            throw failure;
        }
    }
}'''

BRANCH = r'''/** Outcome of a dependency answer: continue with the next step, fail with a catalogued error or answer with a declared response. */
public record Branch(Action action, String code) {
    /** Kinds of outcome. */
    public enum Action {
        CONTINUE, FAIL, RESPOND
    }

    public static Branch next() {
        return new Branch(Action.CONTINUE, null);
    }

    public static Branch fail(String error) {
        return new Branch(Action.FAIL, error);
    }

    public static Branch respond(String response) {
        return new Branch(Action.RESPOND, response);
    }

    public boolean responds() {
        return action == Action.RESPOND;
    }
}'''

REMOTE_CALL = r'''/** Declarative description of one dependency call: request parts, status branches, technical errors and an optional answer cache. */
public final class RemoteCall {
    private final String dependency;
    private final HttpMethod method;
    private final String path;
    private final Map<String, Object> query = new LinkedHashMap<>();
    private final Map<String, Object> pathVariables = new LinkedHashMap<>();
    private final Map<Integer, Branch> branches = new HashMap<>();
    private final Map<TechnicalFailure.Kind, String> technical = new EnumMap<>(TechnicalFailure.Kind.class);
    private JsonNode body;
    private boolean forwardHeaders;
    private Branch otherwise;
    private long cacheMinutes;
    private boolean staleOnFailure;
    private String store;

    private RemoteCall(String dependency, HttpMethod method, String path) {
        this.dependency = dependency;
        this.method = method;
        this.path = path;
    }

    public static RemoteCall of(String dependency, HttpMethod method, String path) {
        return new RemoteCall(dependency, method, path);
    }

    /** Query parameter; an absent value is not sent. */
    public RemoteCall query(String name, JsonNode value) {
        String text = JsonPaths.text(value);
        if (text != null) {
            query.put(name, text);
        }
        return this;
    }

    public RemoteCall pathVariable(String name, JsonNode value) {
        pathVariables.put(name, JsonPaths.text(value));
        return this;
    }

    public RemoteCall body(JsonNode value) {
        this.body = value == null || value.isMissingNode() ? NullNode.getInstance() : value;
        return this;
    }

    public RemoteCall forwardHeaders() {
        this.forwardHeaders = true;
        return this;
    }

    public RemoteCall on(String status, Branch branch) {
        branches.put(Integer.valueOf(status), branch);
        return this;
    }

    public RemoteCall otherwise(Branch branch) {
        this.otherwise = branch;
        return this;
    }

    public RemoteCall technical(String timeout, String unavailable, String internal) {
        technical.put(TechnicalFailure.Kind.TIMEOUT, timeout);
        technical.put(TechnicalFailure.Kind.UNAVAILABLE, unavailable);
        technical.put(TechnicalFailure.Kind.INTERNAL, internal);
        return this;
    }

    public RemoteCall cache(String minutes, boolean stale) {
        this.cacheMinutes = Long.parseLong(minutes);
        this.staleOnFailure = stale;
        return this;
    }

    public RemoteCall store(String name) {
        this.store = name;
        return this;
    }

    public String dependency() {
        return dependency;
    }

    public HttpMethod method() {
        return method;
    }

    public String path() {
        return path;
    }

    public Map<String, Object> query() {
        return query;
    }

    public Map<String, Object> pathVariables() {
        return pathVariables;
    }

    public JsonNode body() {
        return body;
    }

    public boolean forwardsHeaders() {
        return forwardHeaders;
    }

    public boolean cached() {
        return cacheMinutes > 0;
    }

    public long cacheMinutes() {
        return cacheMinutes;
    }

    public boolean staleOnFailure() {
        return staleOnFailure;
    }

    public String store() {
        return store;
    }

    public Branch branchFor(int status) {
        Branch branch = branches.get(status);
        if (branch != null) {
            return branch;
        }
        if (otherwise == null) {
            throw new IllegalStateException("no branch for status " + status + " of " + dependency);
        }
        return otherwise;
    }

    public String technicalError(TechnicalFailure.Kind kind) {
        return technical.get(kind);
    }

    public String cacheKey() {
        return dependency + " " + method.name() + " " + path + " " + pathVariables + " " + query;
    }
}'''

RESPONSE_CACHE = r'''/** Process-local answers of cacheable dependency calls; the last answer is kept for the technical-failure fallback. */
@Component
public class ResponseCache {
    private final Map<String, Entry> entries = new ConcurrentHashMap<>();

    /** The answer stored less than ttl ago, else null. */
    public JsonNode fresh(String key, Duration ttl, Instant now) {
        Entry entry = entries.get(key);
        return entry != null && entry.storedAt().plus(ttl).isAfter(now) ? entry.body() : null;
    }

    public JsonNode last(String key) {
        Entry entry = entries.get(key);
        return entry == null ? null : entry.body();
    }

    public void store(String key, JsonNode body, Instant now) {
        entries.put(key, new Entry(body, now));
    }

    private record Entry(JsonNode body, Instant storedAt) {
    }
}'''

REMOTE_EXECUTOR = r'''/**
 * Executes the dependency calls of the flows: fresh cached answers are reused, a technical failure (timeout, unavailability, HTTP status of 500 or
 * more) falls back to the last cached answer only when the call declares it, otherwise it raises the declared technical error; answered statuses
 * follow the declared branches.
 */
@Component
@Slf4j
public class RemoteExecutor {
    private final RemoteGateways gateways;
    private final ResponseCache cache;
    private final Clock clock;

    public RemoteExecutor(RemoteGateways gateways, ResponseCache cache, Clock clock) {
        this.gateways = gateways;
        this.cache = cache;
        this.clock = clock;
    }

    public Branch execute(FlowContext ctx, RemoteCall call) {
        RemoteGateway gateway = gateways.get(call.dependency());
        Instant now = Instant.now(clock);
        if (call.cached()) {
            JsonNode fresh = cache.fresh(call.cacheKey(), Duration.ofMinutes(call.cacheMinutes()), now);
            if (fresh != null) {
                ctx.put(call.store(), fresh);
                return Branch.next();
            }
        }
        RemoteResponse response;
        try {
            response = answer(gateway, call, ctx);
        } catch (TechnicalFailure failure) {
            return fallback(ctx, call, gateway.service(), failure);
        }
        ctx.put(call.store(), response.body());
        Branch branch = call.branchFor(response.status());
        if (branch.action() == Branch.Action.FAIL) {
            throw ErrorCatalog.build(branch.code(), gateway.service(), response.message(), null);
        }
        if (branch.action() == Branch.Action.CONTINUE && call.cached()) {
            cache.store(call.cacheKey(), response.body(), now);
        }
        return branch;
    }

    private static RemoteResponse answer(RemoteGateway gateway, RemoteCall call, FlowContext ctx) {
        RemoteResponse response = gateway.send(call, ctx);
        if (response.serverError()) {
            throw new TechnicalFailure(TechnicalFailure.Kind.INTERNAL, "HTTP " + response.status() + " " + response.message(), TechnicalFailure.class.getSimpleName());
        }
        return response;
    }

    private Branch fallback(FlowContext ctx, RemoteCall call, String service, TechnicalFailure failure) {
        JsonNode last = call.cached() && call.staleOnFailure() ? cache.last(call.cacheKey()) : null;
        if (last != null) {
            log.warn("{}{} could not be refreshed ({}: {}); the last cached answer is used", ctx.menTran(), service, failure.kind(), failure.getMessage());
            ctx.put(call.store(), last);
            return Branch.next();
        }
        throw ErrorCatalog.build(call.technicalError(failure.kind()), service, failure.getMessage(), null).withType(failure.causeType());
    }
}'''

TECHNICAL_FAILURE = r'''/** No usable answer from a dependency: timeout, unavailability or an internal/uncontrolled failure (including HTTP status of 500 or more). */
public class TechnicalFailure extends RuntimeException {
    /** Technical failure kinds; each one is mapped to one catalogued technical error by the call. */
    public enum Kind {
        TIMEOUT, UNAVAILABLE, INTERNAL
    }

    private final Kind kind;
    private final String causeType;

    public TechnicalFailure(Kind kind, String message, String causeType) {
        super(message);
        this.kind = kind;
        this.causeType = causeType;
    }

    public Kind kind() {
        return kind;
    }

    public String causeType() {
        return causeType;
    }
}'''

REMOTE_RESPONSE = r'''/** Answer of a dependency: HTTP status and JSON body (NullNode when the answer has no readable JSON body). */
public record RemoteResponse(int status, JsonNode body) {
    public static final int FIRST_SERVER_ERROR = 500;

    public boolean serverError() {
        return status >= FIRST_SERVER_ERROR;
    }

    /** The message field answered by the dependency (empty when absent), used as the detail of errors. */
    public String message() {
        String text = JsonPaths.text(JsonPaths.get(body, "message"));
        return text == null ? "" : text;
    }
}'''

REMOTE_GATEWAYS = r'''/** HTTP access of every declared dependency by its identifier. */
public record RemoteGateways(Map<String, RemoteGateway> byDependency) {
    public RemoteGateway get(String dependency) {
        RemoteGateway gateway = byDependency.get(dependency);
        if (gateway == null) {
            throw new IllegalStateException("undeclared dependency " + dependency);
        }
        return gateway;
    }
}'''

REMOTE_GATEWAY = r'''/** HTTP access to one dependency: answered statuses are returned; connection failures and timeouts are technical failures. */
@Slf4j
public class RemoteGateway {
    private final RestClient restClient;
    private final String service;

    public RemoteGateway(RestClient restClient, String service) {
        this.restClient = restClient;
        this.service = service;
    }

    public String service() {
        return service;
    }

    public RemoteResponse send(RemoteCall call, FlowContext ctx) {
        try {
            RestClient.RequestBodySpec request = restClient.method(call.method())
                    .uri(builder -> {
                        builder.path(call.path());
                        call.query().forEach(builder::queryParam);
                        return builder.build(call.pathVariables());
                    })
                    .headers(target -> {
                        if (call.forwardsHeaders()) {
                            ctx.forwardTo(target);
                        }
                    });
            if (call.body() != null) {
                request.contentType(MediaType.APPLICATION_JSON).body(call.body());
            }
            return request.exchange((sent, response) -> new RemoteResponse(response.getStatusCode().value(), read(response.getBody())));
        } catch (ResourceAccessException failure) {
            log.error("{}{} {} {} failed: {}", ctx.menTran(), service, call.method(), call.path(), failure.getMessage());
            TechnicalFailure.Kind kind = timedOut(failure) ? TechnicalFailure.Kind.TIMEOUT : TechnicalFailure.Kind.UNAVAILABLE;
            throw new TechnicalFailure(kind, failure.getMessage(), failure.getClass().getSimpleName());
        } catch (RestClientException failure) {
            log.error("{}{} {} {} failed: {}", ctx.menTran(), service, call.method(), call.path(), failure.getMessage());
            throw new TechnicalFailure(TechnicalFailure.Kind.INTERNAL, failure.getMessage(), failure.getClass().getSimpleName());
        }
    }

    private static JsonNode read(InputStream stream) {
        try {
            JsonNode node = JsonPaths.mapper().readTree(stream);
            return node == null || node.isMissingNode() ? NullNode.getInstance() : node;
        } catch (IOException failure) {
            return NullNode.getInstance();
        }
    }

    private static boolean timedOut(Throwable failure) {
        Throwable current = failure;
        while (current != null) {
            if (current instanceof SocketTimeoutException) {
                return true;
            }
            current = current.getCause();
        }
        return false;
    }
}'''

CLOCK_CONFIG = r'''/** Single time source of the service (cache ages); injectable for tests. */
@Configuration
public class ClockConfig {
    @Bean
    public Clock clock() {
        return Clock.systemDefaultZone();
    }
}'''

SERVICE_OPERATION_EXCEPTION = r'''/** Application failure carrying the HTTP status and the contract error identity (subType, type, detail and an optional list of findings). */
public class ServiceOperationException extends RuntimeException {
    private final HttpStatus status;
    private final String subType;
    private final String type;
    private final List<String> errors;

    public ServiceOperationException(HttpStatus status, String subType, String type, String detail, List<String> errors) {
        super(detail);
        this.status = status;
        this.subType = subType;
        this.type = type;
        this.errors = errors == null ? List.of() : List.copyOf(errors);
    }

    /** Same failure reported with the class name of the exception that caused it. */
    public ServiceOperationException withType(String causeType) {
        return new ServiceOperationException(status, subType, causeType, getMessage(), errors);
    }

    public HttpStatus getStatus() {
        return status;
    }

    public String getSubType() {
        return subType;
    }

    public String getType() {
        return type;
    }

    public List<String> getErrors() {
        return errors;
    }
}'''


# ---------------------------------------------------------------------------------------------- IR 1.2 runtime (only when used)
EXPRESSIONS = r'''/** Bounded value expressions of the orchestration IR 1.2: concatenation, integer sum, first non-empty value, arrays, clock times and numeric comparisons. */
public final class Expressions {
    private Expressions() {
    }

    /** Texts of the present operands joined; absent when every operand is absent. */
    public static JsonNode concat(JsonNode... values) {
        StringBuilder text = new StringBuilder();
        boolean present = false;
        for (JsonNode value : values) {
            String part = JsonPaths.text(value);
            if (part != null) {
                text.append(part);
                present = true;
            }
        }
        return present ? TextNode.valueOf(text.toString()) : MissingNode.getInstance();
    }

    /** Integer sum; absent when an operand is absent or not an integer. */
    public static JsonNode add(JsonNode... values) {
        long sum = 0;
        for (JsonNode value : values) {
            Long number = integer(value);
            if (number == null) {
                return MissingNode.getInstance();
            }
            sum += number;
        }
        return LongNode.valueOf(sum);
    }

    /** The first operand that is not absent, null or blank. */
    public static JsonNode coalesce(JsonNode... values) {
        for (JsonNode value : values) {
            if (!JsonPaths.isEmpty(value)) {
                return value;
            }
        }
        return MissingNode.getInstance();
    }

    /** A JSON array of the operands (absent operands become null). */
    public static JsonNode list(JsonNode... values) {
        ArrayNode array = JsonPaths.mapper().createArrayNode();
        for (JsonNode value : values) {
            array.add(value == null || value.isMissingNode() ? NullNode.getInstance() : value);
        }
        return array;
    }

    /** Current local date-time of the clock (ISO-8601, seconds precision). */
    public static JsonNode now(Clock clock) {
        return TextNode.valueOf(LocalDateTime.now(clock).truncatedTo(ChronoUnit.SECONDS).format(DateTimeFormatter.ISO_LOCAL_DATE_TIME));
    }

    /** Current local date-time plus the given minutes; absent when the minutes are not an integer. */
    public static JsonNode nowPlusMinutes(Clock clock, JsonNode minutes) {
        Long amount = integer(minutes);
        if (amount == null) {
            return MissingNode.getInstance();
        }
        return TextNode.valueOf(LocalDateTime.now(clock).truncatedTo(ChronoUnit.SECONDS).plusMinutes(amount).format(DateTimeFormatter.ISO_LOCAL_DATE_TIME));
    }

    public static boolean lessThan(JsonNode left, JsonNode right) {
        Integer order = compare(left, right);
        return order != null && order < 0;
    }

    public static boolean lessOrEqual(JsonNode left, JsonNode right) {
        Integer order = compare(left, right);
        return order != null && order <= 0;
    }

    public static boolean greaterThan(JsonNode left, JsonNode right) {
        Integer order = compare(left, right);
        return order != null && order > 0;
    }

    public static boolean greaterOrEqual(JsonNode left, JsonNode right) {
        Integer order = compare(left, right);
        return order != null && order >= 0;
    }

    /** Numeric order of two values (numbers or numeric texts); null when either is not a number. */
    private static Integer compare(JsonNode left, JsonNode right) {
        BigDecimal first = decimal(left);
        BigDecimal second = decimal(right);
        return first == null || second == null ? null : first.compareTo(second);
    }

    private static BigDecimal decimal(JsonNode value) {
        String text = JsonPaths.text(value);
        if (text == null || value.isContainerNode()) {
            return null;
        }
        try {
            return new BigDecimal(text.trim());
        } catch (NumberFormatException failure) {
            return null;
        }
    }

    private static Long integer(JsonNode value) {
        BigDecimal number = decimal(value);
        if (number == null) {
            return null;
        }
        try {
            return number.longValueExact();
        } catch (ArithmeticException failure) {
            return null;
        }
    }
}'''

SQL_INSERT = r'''/** Declarative INSERT of one row: literal table and column identifiers, bound typed values or a database keyword, and the declared technical errors. */
public final class SqlInsert {
    /** Binding types of the bound values. */
    public enum Type {
        TEXT, INTEGER, TIMESTAMP
    }

    private final String table;
    private final List<String> columns = new ArrayList<>();
    private final List<String> expressions = new ArrayList<>();
    private final List<Object> parameters = new ArrayList<>();
    private final Map<TechnicalFailure.Kind, String> technical = new EnumMap<>(TechnicalFailure.Kind.class);

    private SqlInsert(String table) {
        this.table = table;
    }

    public static SqlInsert into(String table) {
        return new SqlInsert(table);
    }

    /** A bound value converted to its declared type (absent values are bound as null). */
    public SqlInsert value(String column, JsonNode value, Type type) {
        columns.add(column);
        parameters.add(convert(value, type));
        expressions.add("?" + parameters.size());
        return this;
    }

    /** A database keyword evaluated by the database (only the keywords declared by the IR). */
    public SqlInsert keyword(String column, String keyword) {
        columns.add(column);
        expressions.add(keyword);
        return this;
    }

    public SqlInsert technical(String timeout, String unavailable, String internal) {
        technical.put(TechnicalFailure.Kind.TIMEOUT, timeout);
        technical.put(TechnicalFailure.Kind.UNAVAILABLE, unavailable);
        technical.put(TechnicalFailure.Kind.INTERNAL, internal);
        return this;
    }

    public String table() {
        return table;
    }

    public String sql() {
        return "INSERT INTO " + table + " (" + String.join(", ", columns) + ") VALUES (" + String.join(", ", expressions) + ")";
    }

    public List<Object> parameters() {
        return parameters;
    }

    public String technicalError(TechnicalFailure.Kind kind) {
        return technical.get(kind);
    }

    private static Object convert(JsonNode value, Type type) {
        String text = JsonPaths.text(value);
        if (text == null) {
            return null;
        }
        return switch (type) {
            case INTEGER -> new BigDecimal(text.trim()).longValueExact();
            case TIMESTAMP -> Timestamp.valueOf(LocalDateTime.parse(text.trim(), DateTimeFormatter.ISO_LOCAL_DATE_TIME));
            default -> text;
        };
    }
}'''

SQL_WRITER = r'''/**
 * Executes declared writes through the JPA EntityManager of the archetype baseline (native query, one transaction per statement).
 * Timeouts, unavailability and other database failures raise the technical errors declared by the step; no entity or repository is involved.
 */
@Component
@Slf4j
public class SqlWriter {
    private static final String SERVICE = "DATABASE";

    @PersistenceContext
    private EntityManager entityManager;

    @Transactional
    public JsonNode execute(String menTran, SqlInsert insert) {
        try {
            return LongNode.valueOf(write(insert.sql(), insert.parameters()));
        } catch (jakarta.persistence.QueryTimeoutException | org.springframework.dao.QueryTimeoutException failure) {
            throw failure(menTran, insert, TechnicalFailure.Kind.TIMEOUT, failure);
        } catch (PersistenceException | DataAccessException failure) {
            throw failure(menTran, insert, TechnicalFailure.Kind.UNAVAILABLE, failure);
        } catch (RuntimeException failure) {
            throw failure(menTran, insert, TechnicalFailure.Kind.INTERNAL, failure);
        }
    }

    private static ServiceOperationException failure(String menTran, SqlInsert insert, TechnicalFailure.Kind kind, RuntimeException failure) {
        log.error("{}INSERT INTO {} failed ({}): {}", menTran, insert.table(), kind, failure.getMessage());
        return ErrorCatalog.build(insert.technicalError(kind), SERVICE, failure.getMessage(), null).withType(failure.getClass().getSimpleName());
    }

    private int write(String statement, List<Object> parameters) {
        Query query = entityManager.createNativeQuery(statement);
        for (int index = 0; index < parameters.size(); index++) {
            query.setParameter(index + 1, parameters.get(index));
        }
        return query.executeUpdate();
    }
}'''


SQL_UPDATE = r'''/** Declarative UPDATE with mandatory equality predicates and explicitly bound values. */
public final class SqlUpdate {
    private final String table;
    private final List<String> assignments = new ArrayList<>();
    private final List<String> filters = new ArrayList<>();
    private final List<Object> parameters = new ArrayList<>();
    private final Map<TechnicalFailure.Kind, String> technical = new EnumMap<>(TechnicalFailure.Kind.class);
    private String emptyError;

    public SqlUpdate(String table) {
        this.table = table;
    }

    public SqlUpdate value(String column, JsonNode value, SqlInsert.Type type) {
        assignments.add(column + " = " + bind(value, type));
        return this;
    }

    public SqlUpdate keyword(String column, String keyword) {
        assignments.add(column + " = " + keyword);
        return this;
    }

    public SqlUpdate lookup(String column, String lookupTable, String resultColumn, String filterColumn,
            JsonNode value, SqlInsert.Type type, boolean upperCaseColumn) {
        String filter = upperCaseColumn ? "UPPER(" + filterColumn + ")" : filterColumn;
        assignments.add(column + " = (SELECT " + resultColumn + " FROM " + lookupTable
                + " WHERE " + filter + " = " + bind(value, type) + ")");
        return this;
    }

    public SqlUpdate where(String column, JsonNode value, SqlInsert.Type type) {
        filters.add(column + " = " + bind(value, type));
        return this;
    }

    public SqlUpdate technical(String timeout, String unavailable, String internal) {
        technical.put(TechnicalFailure.Kind.TIMEOUT, timeout);
        technical.put(TechnicalFailure.Kind.UNAVAILABLE, unavailable);
        technical.put(TechnicalFailure.Kind.INTERNAL, internal);
        return this;
    }

    public SqlUpdate onEmpty(String error) {
        emptyError = error;
        return this;
    }

    String sql() {
        if (assignments.isEmpty() || filters.isEmpty()) {
            throw new IllegalStateException("UPDATE needs assignments and predicates");
        }
        return "UPDATE " + table + " SET " + String.join(", ", assignments)
                + " WHERE " + String.join(" AND ", filters);
    }

    String table() {
        return table;
    }

    List<Object> parameters() {
        return parameters;
    }

    String technicalError(TechnicalFailure.Kind kind) {
        return technical.get(kind);
    }

    String emptyError() {
        return emptyError;
    }

    private String bind(JsonNode value, SqlInsert.Type type) {
        parameters.add(SqlInsert.convert(value, type));
        return "?" + parameters.size();
    }
}'''

SQL_UPDATE_EXECUTION = r'''
    @Transactional
    public JsonNode executeUpdate(String menTran, SqlUpdate update) {
        int affected;
        try {
            affected = write(update.sql(), update.parameters());
        } catch (jakarta.persistence.QueryTimeoutException | org.springframework.dao.QueryTimeoutException failure) {
            throw failure(menTran, update, TechnicalFailure.Kind.TIMEOUT, failure);
        } catch (PersistenceException | DataAccessException failure) {
            throw failure(menTran, update, TechnicalFailure.Kind.UNAVAILABLE, failure);
        } catch (RuntimeException failure) {
            throw failure(menTran, update, TechnicalFailure.Kind.INTERNAL, failure);
        }
        if (affected == 0 && update.emptyError() != null) {
            throw ErrorCatalog.build(update.emptyError(), null, null, null);
        }
        return LongNode.valueOf(affected);
    }

    private static ServiceOperationException failure(
            String menTran, SqlUpdate update, TechnicalFailure.Kind kind, RuntimeException failure) {
        log.error("{}UPDATE {} failed ({}): {}", menTran, update.table(), kind, failure.getMessage());
        return ErrorCatalog.build(update.technicalError(kind), SERVICE, failure.getMessage(), null).withType(failure.getClass().getSimpleName());
    }
'''

SQL_SELECT = r'''/** Declarative SELECT: literal tables, aliases, joins and columns, filters bound as parameters and rows converted to JSON objects. */
public final class SqlSelect {
    /** Binding and conversion types. */
    public enum Type {
        TEXT, INTEGER, DATE
    }

    private final String from;
    private final List<String> joins = new ArrayList<>();
    private final List<String> columns = new ArrayList<>();
    private final List<String> labels = new ArrayList<>();
    private final List<Type> types = new ArrayList<>();
    private final List<String> conditions = new ArrayList<>();
    private final List<Object> parameters = new ArrayList<>();
    private final Map<TechnicalFailure.Kind, String> technical = new EnumMap<>(TechnicalFailure.Kind.class);
    private String emptyError;
    private String invalidError;

    private SqlSelect(String from) {
        this.from = from;
    }

    public static SqlSelect from(String table, String alias) {
        return new SqlSelect(table + " " + alias);
    }

    /** A declared join (LEFT or INNER) over one equality of two qualified columns. */
    public SqlSelect join(String kind, String table, String alias, String left, String right) {
        joins.add(kind + " JOIN " + table + " " + alias + " ON " + left + " = " + right);
        return this;
    }

    public SqlSelect column(String column, String label, Type type) {
        columns.add(column);
        labels.add(label);
        types.add(type);
        return this;
    }

    /** Functional error raised when a bound value cannot be converted to its declared type (no declaration: the conversion fault is propagated). */
    public SqlSelect invalid(String error) {
        invalidError = error;
        return this;
    }

    /** Equality filter on a bound value; an optional filter is skipped when the value is absent or blank. */
    public SqlSelect where(String column, String label, JsonNode value, Type type, boolean optional) {
        if (optional && JsonPaths.isEmpty(value)) {
            return this;
        }
        parameters.add(convert(label, value, type, false));
        conditions.add(column + " = ?" + parameters.size());
        return this;
    }

    /** Inclusive range filter; a DATE range covers the whole first and last day. */
    public SqlSelect between(String column, String label, JsonNode lower, JsonNode upper, Type type, boolean optional) {
        if (optional && JsonPaths.isEmpty(lower) && JsonPaths.isEmpty(upper)) {
            return this;
        }
        parameters.add(convert(label, lower, type, false));
        int first = parameters.size();
        parameters.add(convert(label, upper, type, true));
        conditions.add(column + " BETWEEN ?" + first + " AND ?" + parameters.size());
        return this;
    }

    public SqlSelect technical(String timeout, String unavailable, String internal) {
        technical.put(TechnicalFailure.Kind.TIMEOUT, timeout);
        technical.put(TechnicalFailure.Kind.UNAVAILABLE, unavailable);
        technical.put(TechnicalFailure.Kind.INTERNAL, internal);
        return this;
    }

    /** Functional error raised when the statement returns no row. */
    public SqlSelect onEmpty(String error) {
        emptyError = error;
        return this;
    }

    public String sql() {
        StringBuilder text = new StringBuilder("SELECT ").append(String.join(", ", columns)).append(" FROM ").append(from);
        for (String join : joins) {
            text.append(' ').append(join);
        }
        if (!conditions.isEmpty()) {
            text.append(" WHERE ").append(String.join(" AND ", conditions));
        }
        return text.toString();
    }

    public List<Object> parameters() {
        return parameters;
    }

    public String technicalError(TechnicalFailure.Kind kind) {
        return technical.get(kind);
    }

    public String emptyError() {
        return emptyError;
    }

    /** Rows (arrays for several columns, plain values for one) as a JSON array of objects keyed by the declared labels. */
    public ArrayNode rows(List<?> result) {
        ArrayNode rows = JsonPaths.mapper().createArrayNode();
        for (Object raw : result) {
            Object[] cells = raw instanceof Object[] values ? values : new Object[] {raw};
            ObjectNode row = rows.addObject();
            for (int index = 0; index < labels.size(); index++) {
                row.set(labels.get(index), cell(cells[index], types.get(index)));
            }
        }
        return rows;
    }

    private static JsonNode cell(Object raw, Type type) {
        if (raw == null) {
            return NullNode.getInstance();
        }
        Object value = raw;
        if (value instanceof Clob clob) {
            try {
                value = clob.getSubString(1, (int) clob.length());
            } catch (SQLException failure) {
                throw new IllegalStateException(failure);
            }
        }
        if (type == Type.INTEGER) {
            return LongNode.valueOf(value instanceof Number number ? number.longValue() : new BigDecimal(value.toString().trim()).longValueExact());
        }
        return TextNode.valueOf(value.toString());
    }

    private Object convert(String label, JsonNode value, Type type, boolean endOfDay) {
        String text = JsonPaths.text(value);
        if (text == null) {
            return null;
        }
        try {
            return switch (type) {
                case INTEGER -> new BigDecimal(text.trim()).longValueExact();
                case DATE -> Timestamp.valueOf(endOfDay ? LocalDate.parse(text.trim()).atTime(LocalTime.MAX.withNano(0)) : LocalDate.parse(text.trim()).atStartOfDay());
                default -> text;
            };
        } catch (NumberFormatException | ArithmeticException | DateTimeException failure) {
            if (invalidError == null) {
                throw failure;
            }
            throw ErrorCatalog.build(invalidError, null, null, label);
        }
    }
}'''

SQL_READER = r'''/**
 * Executes the declared SELECT statements through the JPA EntityManager of the archetype baseline (native query, read-only transaction).
 * Timeouts, unavailability and other database failures raise the technical errors declared by the step; no entity or repository is involved.
 */
@Component
@Slf4j
public class SqlReader {
    private static final String SERVICE = "DATABASE";

    @PersistenceContext
    private EntityManager entityManager;

    @Transactional(readOnly = true)
    public JsonNode query(String menTran, SqlSelect select) {
        ArrayNode rows = read(menTran, select);
        if (rows.isEmpty() && select.emptyError() != null) {
            throw ErrorCatalog.build(select.emptyError(), null, null, null);
        }
        return rows;
    }

    private ArrayNode read(String menTran, SqlSelect select) {
        try {
            Query query = entityManager.createNativeQuery(select.sql());
            List<Object> parameters = select.parameters();
            for (int index = 0; index < parameters.size(); index++) {
                query.setParameter(index + 1, parameters.get(index));
            }
            return select.rows(query.getResultList());
        } catch (jakarta.persistence.QueryTimeoutException | org.springframework.dao.QueryTimeoutException failure) {
            throw failure(menTran, select, TechnicalFailure.Kind.TIMEOUT, failure);
        } catch (PersistenceException | DataAccessException failure) {
            throw failure(menTran, select, TechnicalFailure.Kind.UNAVAILABLE, failure);
        } catch (RuntimeException failure) {
            throw failure(menTran, select, TechnicalFailure.Kind.INTERNAL, failure);
        }
    }

    private static ServiceOperationException failure(String menTran, SqlSelect select, TechnicalFailure.Kind kind, RuntimeException failure) {
        log.error("{}SELECT failed ({}): {}", menTran, kind, failure.getMessage());
        return ErrorCatalog.build(select.technicalError(kind), SERVICE, failure.getMessage(), null).withType(failure.getClass().getSimpleName());
    }
}'''


def v12_runtime(name, text):
    """IR 1.2 variants of the remote-call runtime (explicit outbound headers, technical continuation, answered status); IR 1/1.1 keep the base text."""
    if name == 'RemoteCall':
        text = text.replace('''    private JsonNode body;
''', '''    private final Map<String, String> headers = new LinkedHashMap<>();
    private JsonNode body;
    private String failureStore;
    private String statusStore;
''').replace('''    public RemoteCall forwardHeaders() {''', '''    /** Outbound header of this call; an absent value is not sent. */
    public RemoteCall header(String name, JsonNode value) {
        String text = JsonPaths.text(value);
        if (text != null) {
            headers.put(name, text);
        }
        return this;
    }

    /** On a technical failure the flow continues and the failure (kind, message) is stored under this name. */
    public RemoteCall failureStore(String name) {
        this.failureStore = name;
        return this;
    }

    /** The answered HTTP status is stored under this name (null after a technical failure). */
    public RemoteCall statusStore(String name) {
        this.statusStore = name;
        return this;
    }

    public Map<String, String> headers() {
        return headers;
    }

    public String failureStore() {
        return failureStore;
    }

    public String statusStore() {
        return statusStore;
    }

    public RemoteCall forwardHeaders() {''')
    elif name == 'RemoteGateway':
        text = text.replace('''                        if (call.forwardsHeaders()) {
                            ctx.forwardTo(target);
                        }
''', '''                        if (call.forwardsHeaders()) {
                            ctx.forwardTo(target);
                        }
                        call.headers().forEach(target::set);
''')
    elif name == 'RemoteExecutor':
        text = text.replace('''        ctx.put(call.store(), response.body());
        Branch branch''', '''        ctx.put(call.store(), response.body());
        if (call.statusStore() != null) {
            ctx.put(call.statusStore(), LongNode.valueOf(response.status()));
        }
        if (call.failureStore() != null) {
            ctx.put(call.failureStore(), NullNode.getInstance());
        }
        Branch branch''').replace('''            ctx.put(call.store(), last);
            return Branch.next();
        }
''', '''            ctx.put(call.store(), last);
            return Branch.next();
        }
        if (call.failureStore() != null) {
            log.warn("{}{} technical failure ({}: {}); the flow continues as declared", ctx.menTran(), service, failure.kind(), failure.getMessage());
            ObjectNode detail = JsonPaths.mapper().createObjectNode();
            detail.put("kind", failure.kind().name());
            detail.put("message", failure.getMessage());
            ctx.put(call.store(), NullNode.getInstance());
            ctx.put(call.failureStore(), detail);
            if (call.statusStore() != null) {
                ctx.put(call.statusStore(), NullNode.getInstance());
            }
            return Branch.next();
        }
''')
    return text


# ------------------------------------------------------------------------------------------------------------ per plan
class Names:
    def __init__(self, plan):
        ir = plan['restOrchestration']
        self.prefix = upper_camel(plan['service']['name'])
        self.api = self.prefix + 'Api'
        self.controller = self.prefix + 'Controller'
        self.service = self.prefix + 'Service'
        self.service_impl = self.prefix + 'ServiceImpl'
        self.flows = {op['operationId']: upper_camel(op['operationId']) + 'Flow' for op in ir['operations']}
        self.internal = dict(INTERNAL)
        self.internal.update({self.api: 'controller', self.controller: 'controller.impl', self.service: 'service', self.service_impl: 'service.impl'})
        self.internal.update({cls: 'orchestration' for cls in self.flows.values()})


def http_status(code):
    import rest_orchestration_ir as irm
    return 'HttpStatus.' + irm.HTTP_STATUS[code]


def error_catalog(ir):
    codes = {e['technicalKind']: e['code'] for e in ir['errors'] if e['category'] == 'technical'}
    entries = ',\n'.join(f'            Map.entry({jstr(e["code"])}, new Entry({http_status(e["httpStatus"])}, {jstr(e["detail"])}))' for e in ir['errors'])
    return f'''/** Functional and technical errors declared by the service documentation: HTTP status, subType and detail template ({{field}}, {{detail}}, {{service}}). */
public final class ErrorCatalog {{
    public static final String MESSAGE = {jstr(ir['errorResponse']['message'])};
    public static final String TIMEOUT = {jstr(codes['timeout'])};
    public static final String UNAVAILABLE = {jstr(codes['unavailable'])};
    public static final String INTERNAL = {jstr(codes['internal'])};
    public static final String MISSING_HEADER = {jstr(ir['contractErrors']['missingHeader'])};
    public static final String MALFORMED_BODY = {jstr(ir['contractErrors']['malformedBody'])};
    private static final Map<String, Entry> ENTRIES = Map.ofEntries(
{entries});

    private ErrorCatalog() {{
    }}

    public static Set<String> codes() {{
        return ENTRIES.keySet();
    }}

    public static HttpStatus status(String code) {{
        return entry(code).status();
    }}

    public static ServiceOperationException build(String code, String service, String detail, String field) {{
        return build(code, service, detail, field, List.of());
    }}

    public static ServiceOperationException build(String code, String service, String detail, String field, List<String> errors) {{
        Entry entry = entry(code);
        String text = entry.detail().replace("{{service}}", orEmpty(service)).replace("{{detail}}", orEmpty(detail)).replace("{{field}}", orEmpty(field));
        return new ServiceOperationException(entry.status(), code, ServiceOperationException.class.getSimpleName(), text.trim(), errors);
    }}

    private static Entry entry(String code) {{
        Entry entry = ENTRIES.get(code);
        if (entry == null) {{
            throw new IllegalStateException("undeclared error code " + code);
        }}
        return entry;
    }}

    private static String orEmpty(String value) {{
        return value == null ? "" : value;
    }}

    private record Entry(HttpStatus status, String detail) {{
    }}
}}'''


def error_response(ir):
    field = ir['errorResponse'].get('errorListField')
    extra = f'\n\n    @JsonInclude(JsonInclude.Include.NON_EMPTY)\n    private List<String> {field};' if field else ''
    paths = ir['errorResponse'].get('bodyPaths')
    if paths:
        getters = {'status': 'status', 'code': 'code == null ? null : String.valueOf(code)', 'subType': 'subType', 'type': 'type', 'message': 'message',
                   'detail': 'detail'}
        sets = [f'        JsonPaths.set(body, {jstr(p)}, value({getters[k]}));' for k, p in paths.items()]
        if field:
            sets.append(f'        if ({field} != null && !{field}.isEmpty()) {{\n            body.set({jstr(field)}, JsonPaths.mapper().valueToTree({field}));\n        }}')
        extra += '\n\n' + '\n'.join([
            '    /** Contract body: the declared fields written at the documented response paths (IR 1.2 errorResponse.bodyPaths). */',
            '    @JsonValue', '    public JsonNode toJson() {', '        ObjectNode body = JsonPaths.mapper().createObjectNode();', *sets, '        return body;', '    }', '',
            '    private static JsonNode value(String text) {', '        return text == null ? NullNode.getInstance() : TextNode.valueOf(text);', '    }'])
    return f'''/** Error body of the contract (status, code, subType, type, message, detail{", " + field if field else ""}). */
@Data
public class ErrorResponse {{
    private String status;
    private Integer code;
    private String subType;
    private String type;
    private String message;
    private String detail;{extra}
}}'''


def handler(ir):
    field = ir['errorResponse'].get('errorListField')
    setter = f'\n        error.set{field[0].upper() + field[1:]}(failure.getErrors());' if field else ''
    return f'''/** Contract error answers: catalogued failures keep their status; missing headers, unreadable bodies and unexpected faults use the declared codes. */
@RestControllerAdvice
@Slf4j
public class GlobalExceptionHandler extends ResponseEntityExceptionHandler {{
    @ExceptionHandler(ServiceOperationException.class)
    public ResponseEntity<ErrorResponse> operationFailure(ServiceOperationException failure) {{
        return ResponseEntity.status(failure.getStatus()).contentType(MediaType.APPLICATION_JSON).body(error(failure));
    }}

    @ExceptionHandler(RuntimeException.class)
    public ResponseEntity<ErrorResponse> unexpectedFailure(RuntimeException failure) {{
        log.error("Unexpected failure: {{}}", failure.getMessage(), failure);
        return operationFailure(ErrorCatalog.build(ErrorCatalog.INTERNAL, null, failure.getMessage(), null).withType(failure.getClass().getSimpleName()));
    }}

    @Override
    protected ResponseEntity<Object> handleServletRequestBindingException(ServletRequestBindingException failure, HttpHeaders headers, HttpStatusCode status, WebRequest request) {{
        String field = failure instanceof MissingRequestHeaderException missing ? missing.getHeaderName() : null;
        return answer(ErrorCatalog.build(ErrorCatalog.MISSING_HEADER, null, null, field).withType(failure.getClass().getSimpleName()));
    }}

    @Override
    protected ResponseEntity<Object> handleHttpMessageNotReadable(HttpMessageNotReadableException failure, HttpHeaders headers, HttpStatusCode status, WebRequest request) {{
        log.error("Unreadable request body: {{}}", failure.getMessage());
        return answer(ErrorCatalog.build(ErrorCatalog.MALFORMED_BODY, null, null, null).withType(failure.getClass().getSimpleName()));
    }}

    @Override
    protected ResponseEntity<Object> handleExceptionInternal(Exception failure, @Nullable Object body, HttpHeaders headers, HttpStatusCode status, WebRequest request) {{
        log.error("Request failure: {{}}", failure.getMessage());
        return answer(ErrorCatalog.build(ErrorCatalog.INTERNAL, null, failure.getMessage(), null).withType(failure.getClass().getSimpleName()));
    }}

    private ResponseEntity<Object> answer(ServiceOperationException failure) {{
        return ResponseEntity.status(failure.getStatus()).contentType(MediaType.APPLICATION_JSON).<Object>body(error(failure));
    }}

    static ErrorResponse error(ServiceOperationException failure) {{
        ErrorResponse error = new ErrorResponse();
        error.setStatus(failure.getStatus().name());
        error.setCode(failure.getStatus().value());
        error.setSubType(failure.getSubType());
        error.setType(failure.getType());
        error.setMessage(ErrorCatalog.MESSAGE);
        error.setDetail(failure.getMessage());{setter}
        return error;
    }}
}}'''


def request_headers(ir):
    roles = [r for r in ('transactionId', 'userId', 'applicationName') if r in ir['requestHeaders']]
    components = ',\n'.join(f'        String {r}' for r in roles)
    return f'''/**
 * Technical request headers carried to the service layer (D-013). Components are the roles with a declared source header; they are technical identifiers, never business fields.
 */
public record RequestHeaders(
{components}
) {{

}}'''


def client_config(ir):
    params, puts = [], []
    for dep in ir['dependencies']:
        kebab = re.sub(r'(?<=[a-z0-9])(?=[A-Z])', '-', dep['id']).lower()
        prefix = f'orchestration.dependencies.{kebab}'
        dep_id = dep['id']
        params += [f'            @Value("${{{prefix}.base-url}}") String {dep_id}BaseUrl',
                   f'            @Value("${{{prefix}.connect-timeout-seconds}}") int {dep_id}ConnectTimeoutSeconds',
                   f'            @Value("${{{prefix}.read-timeout-seconds}}") int {dep_id}ReadTimeoutSeconds']
        puts.append(f'        gateways.put({jstr(dep_id)}, gateway({jstr(dep["service"])}, {dep_id}BaseUrl, {dep_id}ConnectTimeoutSeconds, {dep_id}ReadTimeoutSeconds));')
    signature = '    public RemoteGateways remoteGateways(\n' + ',\n'.join(params) + ') {' if params else '    public RemoteGateways remoteGateways() {'
    return '\n'.join(['/** HTTP clients of the dependencies: base URLs (mandatory) and timeouts are external configuration, never documentation values. */',
                      '@Configuration', 'public class ClientConfig {', '    @Bean', signature,
                      '        Map<String, RemoteGateway> gateways = new LinkedHashMap<>();', *puts, '        return new RemoteGateways(gateways);', '    }', '',
                      '    private static RemoteGateway gateway(String service, String baseUrl, int connectTimeoutSeconds, int readTimeoutSeconds) {',
                      '        if (connectTimeoutSeconds <= 0 || readTimeoutSeconds <= 0) {',
                      '            throw new IllegalArgumentException("Connect and read timeouts must be positive for " + service);',
                      '        }',
                      '        SimpleClientHttpRequestFactory factory = new SimpleClientHttpRequestFactory();',
                      '        factory.setConnectTimeout((int) TimeUnit.SECONDS.toMillis(connectTimeoutSeconds));', '        factory.setReadTimeout((int) TimeUnit.SECONDS.toMillis(readTimeoutSeconds));',
                      '        return new RemoteGateway(RestClient.builder().baseUrl(baseUrl).requestFactory(factory).build(), service);', '    }', '}'])


def placeholder(prop):
    """Spring placeholder of an IR 1.1 external property: the property path first, then the declared environment variable (no default when required)."""
    return '${' + prop['property'] + ':${' + prop['env'] + ('}' if prop['required'] else ':}') + '}'


def external_properties(ir):
    props = ir.get('externalProperties') or []
    params = [f'            @Value({jstr(placeholder(p))}) String property{index}' for index, p in enumerate(props, 1)]
    puts = [f'        values.put({jstr(p["name"])}, property{index});' for index, p in enumerate(props, 1)]
    return '\n'.join([
        '/**',
        ' * Externalized runtime configuration declared by the orchestration IR (1.1): each value is supplied at deployment through its Spring property or',
        ' * environment variable; required values without configuration stop the startup, values are never taken from documentation or invented.',
        ' */',
        '@Component', 'public class ExternalProperties {', '    private final Map<String, String> values = new HashMap<>();', '',
        '    public ExternalProperties(', ',\n'.join(params) + ') {', *puts, '    }', '',
        '    /** The configured text; absent (MissingNode) when an optional value is not configured or blank. */',
        '    public JsonNode get(String name) {', '        if (!values.containsKey(name)) {',
        '            throw new IllegalArgumentException("undeclared external property " + name);', '        }',
        '        String value = values.get(name);', '        return value == null || value.isBlank() ? MissingNode.getInstance() : TextNode.valueOf(value);', '    }', '}'])


def external_configuration_doc(plan):
    """EXTERNAL-CONFIGURATION.md: every value the deployment must provide (no values, only names, placeholders and evidence)."""
    ir = plan['restOrchestration']
    lines = [f'# External configuration of {plan["service"]["name"]}', '',
             'Generated from the REST-orchestration IR. Supply runtime values via environment variables in development and the ConfigMap',
             'pipeline inputs in deployment. The generator preserves existing development values and never invents credentials or endpoints.', '',
             '## Externalized properties (IR 1.1 `externalProperties`)', '',
             '| Name | Spring property | Environment variable | Required | Evidence |', '|---|---|---|---|---|']
    for prop in ir.get('externalProperties') or []:
        evidence = '; '.join(e.replace('|', '\\|') for e in prop['evidence'])
        lines.append(f'| `{prop["name"]}` | `{prop["property"]}` | `{prop["env"]}` | {"yes" if prop["required"] else "no"} | {evidence} |')
    lines += ['', 'Placeholder form used by the code: `${<property>:${<ENV>}}` for required values, `${<property>:${<ENV>:}}` for optional ones.', '',
              '## Dependency endpoints', '', 'Both timeouts are positive seconds and fixed static archetype values (D-030): connect 1 s and read 3 s, written literally in application.properties and the ConfigMap.',
              '', '| Dependency | Base URL property (required) | Connect timeout | Read timeout |', '|---|---|---|---|']
    for dep in ir['dependencies']:
        kebab = re.sub(r'(?<=[a-z0-9])(?=[A-Z])', '-', dep['id']).lower()
        prefix = f'orchestration.dependencies.{kebab}'
        lines.append(f'| {dep["service"]} | `{prefix}.base-url` | `{prefix}.connect-timeout-seconds` | `{prefix}.read-timeout-seconds` |')
    if uses_sql(ir) or uses_select(ir):
        steps = [s for op in ir['operations'] for s in walk_steps(op['steps'])]
        written, read = (sorted(tables) for tables in persistence_tables(steps))
        lines += ['', '## Database (IR 1.2 persistence steps)', '']
        if written:
            lines.append(f'Tables written: {", ".join("`" + t + "`" for t in written)}.')
        if read:
            lines.append(f'Tables read: {", ".join("`" + t + "`" for t in read)}.')
        lines += ['Connection through the archetype JPA datasource: provide',
                  '`spring.datasource.url`, `spring.datasource.username` and `spring.datasource.password` in the environment configuration.']
    if ir.get('limitations'):
        lines += ['', '## Documented limitations (not implemented; see the service specification)', '']
        lines += [f'- `{item["id"]}`: {item["statement"]}' for item in ir['limitations']]
    return '\n'.join(lines) + '\n'


MAPPING = {'GET': 'GetMapping', 'POST': 'PostMapping', 'PUT': 'PutMapping', 'PATCH': 'PatchMapping', 'DELETE': 'DeleteMapping'}


def operation_args(ir, op, annotated):
    args = []
    if op['requestBody']:
        args.append(('@RequestBody(required = false) ' if annotated else '') + 'JsonNode body')
    params = op.get('parameters') or {}
    for name in params.get('path') or []:
        args.append((f'@PathVariable(name = {jstr(name)}) ' if annotated else '') + f'String {name}')
    for q in params.get('query') or []:
        args.append((f'@RequestParam(name = {jstr(q["name"])}, required = false) ' if annotated else '') + f'String {q["name"]}')
    for header in ir['headers']:
        args.append((f'@RequestHeader(name = {jstr(header["name"])}, required = {"true" if header["required"] else "false"}) ' if annotated else '')
                    + f'String {header_var(header["name"])}')
    return args


def api(ir, names):
    out = ['/** HTTP contract of the service: the operations of the Sparx HTTP contract with a JSON body handled by the declarative flows. */', f'public interface {names.api} {{']
    for index, op in enumerate(ir['operations']):
        if index:
            out.append('')
        produces = 'produces = {"application/json"}'
        out += [f'    @{MAPPING[op["method"]]}(path = {jstr(op["path"])}, {produces})', f'    @Operation(summary = {jstr(op["operationId"])})']
        args = operation_args(ir, op, True)
        if args:
            out += [f'    ResponseEntity<JsonNode> {op["operationId"]}(', ',\n'.join('            ' + a for a in args) + ');']
        else:
            out.append(f'    ResponseEntity<JsonNode> {op["operationId"]}();')
    out.append('}')
    return '\n'.join(out)


def controller(ir, names):
    roles = [r for r in ('transactionId', 'userId', 'applicationName') if r in ir['requestHeaders']]
    out = ['/** Contract entry point: builds the execution context (request headers, transaction prefix, parameters) and delegates to the service. */',
           '@RestController', '@RequiredArgsConstructor', '@Slf4j', f'public class {names.controller} implements {names.api} {{',
           '    private static final String NO_TRANSACTION_PREFIX = "[SIN-TRANSACTION] ";', '', f'    private final {names.service} service;']
    for op in ir['operations']:
        args = [a.replace('final ', '') for a in operation_args(ir, op, False)]
        record_args = ', '.join(header_var(ir['requestHeaders'][r]) for r in roles)
        out += ['', '    @Override']
        if args:
            out += [f'    public ResponseEntity<JsonNode> {op["operationId"]}(', ',\n'.join('            ' + a for a in args) + ') {']
        else:
            out.append(f'    public ResponseEntity<JsonNode> {op["operationId"]}() {{')
        out += [f'        RequestHeaders requestHeaders = new RequestHeaders({record_args});', '        String menTran = prefix(requestHeaders);',
                f'        log.info("{{}}{op["operationId"]} - request received", menTran);']
        if op['requestBody']:
            out.append('        Checks.object(ErrorCatalog.MALFORMED_BODY, body);')
        out.append('        Map<String, String> headers = new LinkedHashMap<>();')
        out += [f'        put(headers, {jstr(h["name"])}, {header_var(h["name"])});' for h in ir['headers']]
        out.append('        ObjectNode params = JsonPaths.mapper().createObjectNode();')
        params = op.get('parameters') or {}
        for name in list(params.get('path') or []) + [q['name'] for q in params.get('query') or []]:
            out.append(f'        params.put({jstr(name)}, {name});')
        body = 'body' if op['requestBody'] else 'null'
        out.append(f'        return service.{op["operationId"]}(new FlowContext({body}, params, headers, requestHeaders, menTran));')
        out.append('    }')
    if 'transactionId' in roles:
        out += ['', '    private static String prefix(RequestHeaders requestHeaders) {', '        String tx = requestHeaders.transactionId();',
                '        return tx != null ? "[" + tx + "] " : NO_TRANSACTION_PREFIX;', '    }']
    else:
        out += ['', '    private static String prefix(RequestHeaders requestHeaders) {', '        return NO_TRANSACTION_PREFIX;', '    }']
    out += ['', '    private static void put(Map<String, String> headers, String name, String value) {', '        if (value != null) {',
            '            headers.put(name, value);', '        }', '    }', '}']
    return '\n'.join(out)


def service_interface(ir, names):
    rows = [f'    ResponseEntity<JsonNode> {op["operationId"]}(FlowContext ctx);' for op in ir['operations']]
    return f'/** Operations of the service, each executed by its declarative flow. */\npublic interface {names.service} {{\n' + '\n\n'.join(rows) + '\n}'


def service_impl(ir, names):
    out = ['/** Logs the received request (ActivityLogger.logContenido, D-013) and runs the flow of the operation; logging never changes results. */',
           '@Service', '@RequiredArgsConstructor', '@Slf4j', f'public class {names.service_impl} implements {names.service} {{']
    out += [f'    private final {cls} {cls[0].lower() + cls[1:]};' for cls in names.flows.values()]
    for op in ir['operations']:
        cls = names.flows[op['operationId']]
        out += ['', '    @Override', f'    public ResponseEntity<JsonNode> {op["operationId"]}(FlowContext ctx) {{',
                f'        ActivityLogger.logContenido(log, ctx.menTran() + "{op["operationId"]} request: {{}}", ctx.request(), JsonNode.class);',
                f'        return {cls[0].lower() + cls[1:]}.execute(ctx);', '    }']
    out.append('}')
    return '\n'.join(out)


# ------------------------------------------------------------------------------------------------------------------ flows
def value(ref):
    if isinstance(ref, dict):
        if 'lookup' in ref:
            lk = ref['lookup']
            return f'Values.lookup({value(lk["from"])}, {jstr(lk["list"])}, {jstr(lk["keyField"])}, {value(lk["key"])}, {jstr(lk["valueField"])})'
        if 'nowPlusMinutes' in ref:
            return f'Expressions.nowPlusMinutes(clock, {value(ref["nowPlusMinutes"])})'
        for name in ('concat', 'add', 'coalesce', 'list'):
            if name in ref:
                return f'Expressions.{name}({", ".join(value(item) for item in ref[name])})'
        return f'Values.json({value(ref["json"])})'
    if ref == 'null':
        return 'Values.nothing()'
    if ref == 'now':
        return 'Expressions.now(clock)'
    if ref.startswith('bool:'):
        return f'Values.bool({ref[5:]})'
    if ref.startswith('literal:'):
        return f'Values.text({jstr(ref[8:])})'
    if ref.startswith('int:'):
        return f'Values.integer({jstr(ref[4:])})'
    if ref == 'request':
        return 'ctx.request()'
    root, _, rest = ref.partition('.')
    if root == 'request':
        return f'Values.request(ctx, {jstr(rest)})'
    if root == 'params':
        return f'Values.param(ctx, {jstr(rest)})'
    if root == 'header':
        return f'Values.header(ctx, {jstr(rest)})'
    if root == 'property':
        return f'properties.get({jstr(rest)})'
    name, _, path = rest.partition('.')
    return f'Values.var(ctx, {jstr(name)}, {jstr(path)})' if path else f'ctx.var({jstr(name)})'


def field_label(ref):
    root, _, rest = ref.partition('.')
    return rest if root in ('request', 'params') else ref


def target(ref):
    root, _, rest = ref.partition('.')
    if root == 'request':
        return 'ctx.request()', rest
    name, _, path = rest.partition('.')
    return f'ctx.objectVar({jstr(name)})', path


COMPARE = {'less-than': 'lessThan', 'less-or-equal': 'lessOrEqual', 'greater-than': 'greaterThan', 'greater-or-equal': 'greaterOrEqual'}


def condition(cond):
    expr = value(cond['value'])
    op = cond['operator']
    if op in COMPARE:
        return f'Expressions.{COMPARE[op]}({expr}, {value(cond["against"])})'
    if op in ('empty', 'not-empty'):
        return ('!' if op == 'not-empty' else '') + f'JsonPaths.isEmpty({expr})'
    call = f'Values.matches({expr}, {", ".join(jstr(v) for v in cond["values"])})'
    return ('!' if op in ('not-equals', 'not-in') else '') + call


class FlowWriter:
    def __init__(self, ir, op, names):
        self.ir, self.op, self.names = ir, op, names
        self.constants = {}
        self.statics = []
        self.responses = set()
        self.dispatch = False
        self.remote = False
        self.sql = False
        self.reader = False
        self.join = (ir['errorResponse'].get('errorJoin'))

    def activity(self, step):
        name = f'ACT_{constant(self.op["operationId"])}_{constant(step["id"])}'
        self.constants[name] = step['activity']
        return f'ConstanApi.{name}'

    def steps(self, steps, depth):
        pad = '    ' * depth
        out = []
        for step in steps:
            out += [pad + line if line else '' for line in self.step(step, depth)]
        return out

    def step(self, step, depth):
        kind = step['kind']
        if kind == 'decision':
            lines = [f'if ({condition(step["condition"])}) {{']
            lines += [line[4 * depth:] if line else '' for line in self.steps(step['then'], depth + 1)]
            if 'else' in step:
                lines.append('} else {')
                lines += [line[4 * depth:] if line else '' for line in self.steps(step['else'], depth + 1)]
            lines.append('}')
            return lines
        act = self.activity(step)
        head = f'Activities.run(log, menTran, {act}, () -> '
        if kind == 'require-fields':
            body = [f'    Checks.required({jstr(step["error"])}, {jstr(field_label(f))}, {value(f)});' for f in step['fields']]
            return [head + '{'] + body + ['});']
        if kind == 'allowed-values':
            literals = ', '.join(jstr(v) for v in step['values'])
            return [head + f'Checks.allowed({jstr(step["error"])}, {jstr(field_label(step["field"]))}, {value(step["field"])}, {literals}));']
        if kind == 'require-when':
            cond = f'Values.matches({value(step["when"]["field"])}, {jstr(step["when"]["equals"])})'
            return [head + f'Checks.requiredWhen({jstr(step["error"])}, {jstr(field_label(step["field"]))}, {value(step["field"])}, {cond}));']
        if kind == 'set-default':
            root, path = target(step['target'])
            return [head + f'Steps.setDefault({root}, {jstr(path)}, {value(step["value"])}));']
        if kind == 'map-value':
            pairs = ', '.join(f'{jstr(k)}, {jstr(v)}' for k, v in step['mapping'].items())
            return [head + f'ctx.put({jstr(step["store"])}, Steps.map({jstr(step["unmappedError"])}, {value(step["source"])}, {pairs})));']
        if kind == 'assign':
            return [head + f'ctx.put({jstr(step["store"])}, {value(step["value"])}));']
        if kind == 'build-document':
            body = [f'    ObjectNode document = Steps.document({jstr(step["templateMissingError"])}, {value(step["template"])});']
            body += [f'    JsonPaths.set(document, {jstr(f["target"])}, {value(f["value"])});' for f in step['fills']]
            body.append(f'    ctx.put({jstr(step["store"])}, document);')
            return [head + '{'] + body + ['});']
        if kind == 'template-validate':
            const = f'TEMPLATE_{constant(step["id"])}'
            rules = step['rules']
            types = ', '.join(f'Map.entry({jstr(k)}, {jstr(v)})' for k, v in rules['types'].items())
            args = ', '.join(jstr(rules[k]) for k in ('separator', 'ignorePrefix', 'mandatory', 'conditional', 'notApplicable', 'arrayTypeLabel'))
            self.statics.append(f'    private static final TemplateValidator {const} = new TemplateValidator(new TemplateRules({args}),\n'
                                f'            Map.ofEntries({types}),\n'
                                f'            {jstr(step["messages"]["mandatory"])}, {jstr(step["messages"]["type"])});')
            return [head + f'Steps.validateTemplate({const}, {value(step["template"])}, {value(step["target"])}, {jstr(step["error"])}, '
                    f'{jstr(step["templateMissingError"])}, {jstr(self.join)}));']
        if kind == 'remote-call':
            return self.remote_call(step, act)
        if kind in ('sql-insert', 'sql-update'):
            self.sql = True
            update = kind == 'sql-update'
            factory = 'new SqlUpdate' if update else 'SqlInsert.into'
            chain = [f'{factory}({jstr(step["table"])})']
            for column in step['columns']:
                if 'sql' in column:
                    chain.append(f'.keyword({jstr(column["column"])}, {jstr(column["sql"])})')
                elif 'lookup' in column:
                    lookup = column['lookup']
                    predicate = lookup['where']
                    identifiers = ', '.join(jstr(name) for name in (column['column'], lookup['table'], lookup['column'], predicate['column']))
                    upper = 'true' if predicate.get('upperCaseColumn') else 'false'
                    chain.append(f'.lookup({identifiers}, {value(predicate["value"])}, SqlInsert.Type.{predicate["type"].upper()}, {upper})')
                else:
                    chain.append(f'.value({jstr(column["column"])}, {value(column["value"])}, SqlInsert.Type.{column.get("type", "text").upper()})')
            for predicate in step.get('where', []):
                chain.append(f'.where({jstr(predicate["column"])}, {value(predicate["value"])}, SqlInsert.Type.{predicate["type"].upper()})')
            if step.get('onEmpty'):
                chain.append(f'.onEmpty({jstr(step["onEmpty"])})')
            tech = step['technical']
            chain.append(f'.technical({jstr(tech["timeout"])}, {jstr(tech["unavailable"])}, {jstr(tech["internal"])})')
            execute = 'executeUpdate' if update else 'execute'
            call = f'sql.{execute}(menTran, ' + chain[0]
            if step.get('store'):
                lines = [head + f'ctx.put({jstr(step["store"])}, {call}'] + ['        ' + c for c in chain[1:]]
                lines[-1] += ')));'
            else:
                lines = [head + call] + ['        ' + c for c in chain[1:]]
                lines[-1] += '));'
            return lines
        if kind == 'sql-select':
            self.reader = True
            frm = step['from']
            chain = [f'SqlSelect.from({jstr(frm["table"])}, {jstr(frm["alias"])})']
            for join in step.get('joins') or []:
                chain.append(f'.join({jstr(join["type"].upper())}, {jstr(join["table"])}, {jstr(join["alias"])}, {jstr(join["on"]["left"])}, {jstr(join["on"]["right"])})')
            for column in step['columns']:
                chain.append(f'.column({jstr(column["column"])}, {jstr(column["as"])}, SqlSelect.Type.{column["type"].upper()})')
            for item in step.get('where') or []:
                optional = 'true' if item.get('optional') else 'false'
                kind_type = f'SqlSelect.Type.{item["type"].upper()}'
                label = field_label(item['value']) if isinstance(item['value'], str) else item['column']
                if item['operator'] == 'between':
                    chain.append(f'.between({jstr(item["column"])}, {jstr(label)}, {value(item["value"])}, {value(item["upper"])}, {kind_type}, {optional})')
                else:
                    chain.append(f'.where({jstr(item["column"])}, {jstr(label)}, {value(item["value"])}, {kind_type}, {optional})')
            tech = step['technical']
            chain.append(f'.technical({jstr(tech["timeout"])}, {jstr(tech["unavailable"])}, {jstr(tech["internal"])})')
            if step.get('onEmpty'):
                chain.append(f'.onEmpty({jstr(step["onEmpty"])})')
            if step.get('invalidError'):
                chain.insert(1, f'.invalid({jstr(step["invalidError"])})')
            lines = [head + f'ctx.put({jstr(step["store"])}, reader.query(menTran, ' + chain[0]] + ['        ' + c for c in chain[1:]]
            lines[-1] += ')));'
            return lines
        if kind == 'fail':
            return [f'throw Activities.call(log, menTran, {act}, () -> ErrorCatalog.build({jstr(step["error"])}, null, null, null));']
        if kind == 'respond':
            self.responses.add(step['response'])
            return [f'return Activities.call(log, menTran, {act}, () -> {self.response_method(step["response"])}(ctx));']
        raise ValueError(f'unsupported step kind {kind!r}')

    def remote_call(self, step, act):
        self.remote = True
        chain = [f'RemoteCall.of({jstr(step["dependency"])}, HttpMethod.{step["method"]}, {jstr(step["path"])})']
        for name, ref in (step.get('pathVariables') or {}).items():
            chain.append(f'.pathVariable({jstr(name)}, {value(ref)})')
        for name, ref in (step.get('query') or {}).items():
            chain.append(f'.query({jstr(name)}, {value(ref)})')
        if step.get('body') is not None:
            chain.append(f'.body({value(step["body"])})')
        if step['forwardHeaders']:
            chain.append('.forwardHeaders()')
        for item in step.get('headers') or []:
            chain.append(f'.header({jstr(item["name"])}, {value(item["value"])})')
        if step.get('failureStore'):
            chain.append(f'.failureStore({jstr(step["failureStore"])})')
        if step.get('statusStore'):
            chain.append(f'.statusStore({jstr(step["statusStore"])})')
        responds = False

        def branch(item):
            nonlocal responds
            if item['then'] == 'continue':
                return 'Branch.next()'
            if item['then'] == 'fail':
                return f'Branch.fail({jstr(item["error"])})'
            responds = True
            self.responses.add(item['response'])
            return f'Branch.respond({jstr(item["response"])})'
        for item in step['outcomes']:
            for status in item['statuses']:
                chain.append(f'.on({jstr(str(status))}, {branch(item)})')
        chain.append(f'.otherwise({branch(step["otherwise"])})')
        tech = step['technical']
        chain.append(f'.technical({jstr(tech["timeout"])}, {jstr(tech["unavailable"])}, {jstr(tech["internal"])})')
        if step.get('cache'):
            chain.append(f'.cache({jstr(str(step["cache"]["ttlMinutes"]))}, {"true" if step["cache"]["staleOnTechnicalFailure"] else "false"})')
        chain.append(f'.store({jstr(step["store"])})')
        variable = 'branch' + upper_camel(step['id'])
        lead = (f'Branch {variable} = ' if responds else '') + f'Activities.call(log, menTran, {act}, () -> remote.execute(ctx, ' + chain[0]
        lines = [lead] + ['        ' + c for c in chain[1:]]
        lines[-1] += '));'
        if responds:
            self.dispatch = True
            lines += [f'if ({variable}.responds()) {{', f'    return respond(ctx, {variable}.code());', '}']
        return lines

    def response_method(self, ident):
        return 'response' + upper_camel(ident)

    def render(self):
        op = self.op
        body = self.steps(op['steps'], 2)
        if op.get('defaultResponse'):
            self.responses.add(op['defaultResponse'])
            body.append(f'        return {self.response_method(op["defaultResponse"])}(ctx);')
        cls = self.names.flows[op['operationId']]
        responses = {r['id']: r for r in self.ir['responses']}
        uses_properties = any('properties.get(' in line for line in body) or any(
            'properties.get(' in value(f['value']) for ident in self.responses for f in responses[ident]['fields'])
        uses_clock = any('(clock' in line for line in body) or any(
            '(clock' in value(f['value']) for ident in self.responses for f in responses[ident]['fields'])
        self.fields = (['remote'] if self.remote else []) + (['properties'] if uses_properties else []) + (['sql'] if self.sql else []) + (['reader'] if self.reader else []) + (['clock'] if uses_clock else [])
        out = [f'/** Flow of {op["method"]} {op["path"]} (operation {op["operationId"]}), generated step by step from the declarative orchestration IR. */',
               '@Component', '@RequiredArgsConstructor', '@Slf4j', f'public class {cls} {{']
        if self.statics:
            out += self.statics + ['']
        if self.remote:
            out += ['    private final RemoteExecutor remote;', '']
        if uses_properties:
            out += ['    private final ExternalProperties properties;', '']
        if self.sql:
            out += ['    private final SqlWriter sql;', '']
        if self.reader:
            out += ['    private final SqlReader reader;', '']
        if uses_clock:
            out += ['    private final Clock clock;', '']
        out += ['    public ResponseEntity<JsonNode> execute(FlowContext ctx) {', '        final String menTran = ctx.menTran();'] + body + ['    }']
        if self.dispatch:
            cases = [f'            case {jstr(r)} -> {self.response_method(r)}(ctx);' for r in sorted(self.responses)]
            out += ['', '    private ResponseEntity<JsonNode> respond(FlowContext ctx, String response) {', '        return switch (response) {', *cases,
                    '            default -> throw new IllegalStateException("undeclared response " + response);', '        };', '    }']
        for ident in sorted(self.responses):
            response = responses[ident]
            out += ['', f'    private ResponseEntity<JsonNode> {self.response_method(ident)}(FlowContext ctx) {{',
                    '        ObjectNode body = JsonPaths.mapper().createObjectNode();']
            out += [f'        JsonPaths.set(body, {jstr(f["name"])}, {value(f["value"])});' for f in response['fields']]
            out += [f'        return ResponseEntity.status({http_status(response["httpStatus"])}).body(body);', '    }']
        out.append('}')
        return '\n'.join(out)


def build_main(plan):
    """({relative path: Java source}, {activity constant: value}) from a plan whose restOrchestration IR was validated by the planner."""
    ir = plan['restOrchestration']
    pkg = plan['service']['package']
    base = f'src/main/java/{pkg.replace(".", "/")}/'
    names = Names(plan)
    files, constants = {}, {}

    def put(suffix, name, body):
        files[f'{base}{suffix.replace(".", "/")}/{name}.java'] = finalize(pkg, suffix, body, names.internal)
    v12 = ir['irVersion'] == '1.2'
    for name, body in (('JsonPaths', JSON_PATHS), ('Values', VALUES), ('Checks', CHECKS), ('TemplateRules', TEMPLATE_RULES), ('TemplateValidator', TEMPLATE_VALIDATOR),
                       ('Steps', STEPS), ('FlowContext', FLOW_CONTEXT), ('Activities', ACTIVITIES), ('Branch', BRANCH), ('RemoteCall', REMOTE_CALL),
                       ('ResponseCache', RESPONSE_CACHE), ('RemoteExecutor', REMOTE_EXECUTOR)):
        put('orchestration', name, v12_runtime(name, body) if v12 else body)
    for name, body in (('RemoteGateway', REMOTE_GATEWAY), ('RemoteGateways', REMOTE_GATEWAYS), ('RemoteResponse', REMOTE_RESPONSE), ('TechnicalFailure', TECHNICAL_FAILURE)):
        put('client', name, v12_runtime(name, body) if v12 else body)
    if v12:
        put('orchestration', 'Expressions', EXPRESSIONS)
        if uses_sql(ir):
            update = uses_update(ir)
            insert = SQL_INSERT.replace('private static Object convert(', 'static Object convert(') if update else SQL_INSERT
            writer = SQL_WRITER[:-1] + SQL_UPDATE_EXECUTION + '}' if update else SQL_WRITER
            put('persistence', 'SqlInsert', insert)
            put('persistence', 'SqlWriter', writer)
            if update:
                put('persistence', 'SqlUpdate', SQL_UPDATE)
        if uses_select(ir):
            put('persistence', 'SqlSelect', SQL_SELECT)
            put('persistence', 'SqlReader', SQL_READER)
    put('configuration', 'ClockConfig', CLOCK_CONFIG)
    put('configuration', 'ClientConfig', client_config(ir))
    if ir.get('externalProperties'):
        put('configuration', 'ExternalProperties', external_properties(ir))
        files[EXTERNAL_DOC] = external_configuration_doc(plan)
    put('exception', 'ServiceOperationException', SERVICE_OPERATION_EXCEPTION)
    put('exception', 'ErrorCatalog', error_catalog(ir))
    put('exception', 'GlobalExceptionHandler', handler(ir))
    put('dto.request', 'RequestHeaders', request_headers(ir))
    put('dto.response', 'ErrorResponse', error_response(ir))
    put('controller', names.api, api(ir, names))
    put('controller.impl', names.controller, controller(ir, names))
    put('service', names.service, service_interface(ir, names))
    put('service.impl', names.service_impl, service_impl(ir, names))
    for op in ir['operations']:
        writer = FlowWriter(ir, op, names)
        put('orchestration', names.flows[op['operationId']], writer.render())
        constants.update(writer.constants)
    return files, constants


def activity_constants(constants):
    return '\n'.join(f'    public static final String {name} = {jstr(value)};' for name, value in constants.items())


def walk_steps(steps):
    for step in steps or []:
        yield step
        yield from walk_steps(step.get('then'))
        yield from walk_steps(step.get('else'))


def uses_sql(ir):
    return any(step['kind'] in ('sql-insert', 'sql-update') for op in ir['operations'] for step in walk_steps(op['steps']))


def uses_update(ir):
    return any(step['kind'] == 'sql-update' for op in ir['operations'] for step in walk_steps(op['steps']))


def persistence_tables(steps):
    written = {s['table'] for s in steps if s['kind'] in ('sql-insert', 'sql-update')}
    read = {t['table'] for s in steps if s['kind'] == 'sql-select' for t in [s['from'], *s.get('joins', [])]}
    read.update(c['lookup']['table'] for s in steps if s['kind'] == 'sql-update' for c in s['columns'] if 'lookup' in c)
    return written, read


def uses_select(ir):
    return any(step['kind'] == 'sql-select' for op in ir['operations'] for step in walk_steps(op['steps']))
