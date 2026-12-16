"""Entity-mode persistence of the REST-orchestration backend (D-027 of claro-spring-ms/1.0.1).

Active only when the IR declares `persistence` (IR 1.2): every table written or selected `from` by a SQL step is a JPA entity with a Spring Data repository
whose statements are static `@Query(nativeQuery = true)` texts (unqualified table names; the schema comes from `spring.datasource.hikari.schema`) with the
bound values carried by one record per statement (`:#{#a.p1}`), never by string concatenation or an EntityManager. Runtime classes: SqlStatement
(technical/empty/invalid errors and row conversion), SqlValues (typed conversions of JSON values) and SqlExecutor (transaction and technical error mapping).
Pure text generation; ASCII, LF.
"""
import re

ENTITY_EXTERNAL = {
    'Entity': 'jakarta.persistence.Entity', 'Table': 'jakarta.persistence.Table', 'Id': 'jakarta.persistence.Id', 'Column': 'jakarta.persistence.Column',
    'Getter': 'lombok.Getter', 'Setter': 'lombok.Setter', 'JpaRepository': 'org.springframework.data.jpa.repository.JpaRepository',
    'Query': 'org.springframework.data.jpa.repository.Query', 'Modifying': 'org.springframework.data.jpa.repository.Modifying',
    'Param': 'org.springframework.data.repository.query.Param', 'Tuple': 'jakarta.persistence.Tuple', 'Timestamp': 'java.sql.Timestamp', 'List': 'java.util.List',
}
JAVA_TYPE = {'text': 'String', 'integer': 'Long', 'timestamp': 'Timestamp', 'date': 'Timestamp'}
SENTINEL = {'text': '""', 'integer': '0L', 'timestamp': 'SqlValues.NO_DATE', 'date': 'SqlValues.NO_DATE'}


def enabled(ir):
    return bool(ir.get('persistence'))


def upper_camel(name):
    return ''.join(p[:1].upper() + p[1:] for p in re.split(r'[^A-Za-z0-9]+', name) if p)


def jstr(text):
    return '"' + str(text).replace('\\', '\\\\').replace('"', '\\"') + '"'


def entity_class(entity):
    return entity['name'] + 'Entity'


def repository_class(entity):
    return entity['name'] + 'JpaRepository'


def entities_by_table(ir):
    return {e['table'].upper(): e for e in ir['persistence']['entities']}


def internal_names(ir):
    """{class name: package suffix} of the generated entities and repositories."""
    names = {}
    for entity in ir['persistence']['entities']:
        names[entity_class(entity)] = 'model'
        names[repository_class(entity)] = 'repository'
    return names


# --------------------------------------------------------------------------------------------------------- statements
def _convert(kind, label, ref):
    if kind == 'text':
        return f'SqlValues.text({ref})'
    return {'integer': 'integer', 'timestamp': 'timestamp', 'date': 'dateStart'}[kind] and f'SqlValues.{ {"integer": "integer", "timestamp": "timestamp", "date": "dateStart"}[kind] }({jstr(label)}, {ref})'


def _convert_end(label, ref):
    return f'SqlValues.dateEnd({jstr(label)}, {ref})'


class _Builder:
    def __init__(self, value):
        self.value = value
        self.components = []     # (name, java type)
        self.expressions = []    # Java expression per component, same order

    def bind(self, kind, label, ref, expression=None, optional=False):
        name = f'p{len(self.components) + 1}'
        converted = expression or _convert(kind, label, self.value(ref))
        if optional:
            converted = f'SqlValues.or({converted}, {SENTINEL[kind]})'
        self.components.append((name, JAVA_TYPE[kind]))
        self.expressions.append(converted)
        return f':#{{#a.{name}}}'

    def flag(self, refs):
        name = f'p{len(self.components) + 1}'
        self.components.append((name, 'Long'))
        self.expressions.append('SqlValues.flag(' + ', '.join(self.value(r) for r in refs) + ')')
        return f':#{{#a.{name}}}'


def describe(op, step, value, field_label):
    """Everything both the repository and the flow need for one SQL step (deterministic, derived only from the step)."""
    kind = step['kind']
    builder = _Builder(value)
    verb = {'sql-insert': 'insert', 'sql-update': 'update', 'sql-select': 'select'}[kind]
    method = verb + upper_camel(op['operationId']) + upper_camel(step['id'])
    if kind == 'sql-insert':
        names, expressions = [], []
        for column in step['columns']:
            names.append(column['column'])
            if 'sql' in column:
                expressions.append(column['sql'])
            else:
                expressions.append(builder.bind(column.get('type', 'text'), column['column'], column['value']))
        sql = [f'INSERT INTO {step["table"]} ({", ".join(names)})', f'VALUES ({", ".join(expressions)})']
        table = step['table']
    elif kind == 'sql-update':
        assignments = []
        for column in step['columns']:
            if 'sql' in column:
                assignments.append(f'{column["column"]} = {column["sql"]}')
            elif 'lookup' in column:
                lookup = column['lookup']
                predicate = lookup['where']
                bound = builder.bind(predicate['type'], predicate['column'], predicate['value'])
                target = f'UPPER({predicate["column"]})' if predicate.get('upperCaseColumn') else predicate['column']
                assignments.append(f'{column["column"]} = (SELECT {lookup["column"]} FROM {lookup["table"]} WHERE {target} = {bound})')
            else:
                assignments.append(f'{column["column"]} = {builder.bind(column.get("type", "text"), column["column"], column["value"])}')
        filters = [f'{p["column"]} = {builder.bind(p["type"], p["column"], p["value"])}' for p in step['where']]
        sql = [f'UPDATE {step["table"]}', 'SET ' + ', '.join(assignments), 'WHERE ' + ' AND '.join(filters)]
        table = step['table']
    else:
        source = step['from']
        sql = ['SELECT ' + ', '.join(f'{c["column"]} AS C{i}' for i, c in enumerate(step['columns'], 1)), f'FROM {source["table"]} {source["alias"]}']
        for join in step.get('joins') or []:
            sql.append(f'{join["type"].upper()} JOIN {join["table"]} {join["alias"]} ON {join["on"]["left"]} = {join["on"]["right"]}')
        conditions = []
        for item in step.get('where') or []:
            label = field_label(item['value']) if isinstance(item['value'], str) else item['column']
            optional = bool(item.get('optional'))
            if item['operator'] == 'between':
                flag = builder.flag([item['value'], item['upper']]) if optional else None
                low = builder.bind(item['type'], label, item['value'], optional=optional)
                high = builder.bind(item['type'], label, item['upper'], expression=_convert_end(label, value(item['upper'])) if item['type'] == 'date' else None,
                                    optional=optional) if True else None
                text = f'{item["column"]} BETWEEN {low} AND {high}'
            else:
                flag = builder.flag([item['value']]) if optional else None
                text = f'{item["column"]} = {builder.bind(item["type"], label, item["value"], optional=optional)}'
            conditions.append(f'({flag} = 0 OR {text})' if optional else text)
        if conditions:
            sql.append('WHERE ' + '\n  AND '.join(conditions))
        table = source['table']
    return {'kind': kind, 'method': method, 'record': upper_camel(method) + 'Args', 'table': table, 'sql': sql, 'components': builder.components,
            'expressions': builder.expressions}


def steps_by_table(ir, value, field_label):
    """{TABLE: [description, ...]} in operation/step order, and {(operationId, stepId): description}."""
    by_table, by_step = {}, {}

    def walk(op, steps):
        for step in steps or []:
            if step['kind'] in ('sql-insert', 'sql-update', 'sql-select'):
                item = describe(op, step, value, field_label)
                by_table.setdefault(item['table'].upper(), []).append(item)
                by_step[(op['operationId'], step['id'])] = item
            walk(op, step.get('then'))
            walk(op, step.get('else'))
    for operation in ir['operations']:
        walk(operation, operation['steps'])
    return by_table, by_step


# --------------------------------------------------------------------------------------------------------- files
def entity_source(entity):
    return '\n'.join([f'/** Mapping of the table {entity["table"]} (identifier column {entity["idColumn"]}); statements live in {repository_class(entity)}. */',
                      '@Entity', f'@Table(name = {jstr(entity["table"])})', '@Getter', '@Setter', f'public class {entity_class(entity)} {{',
                      '    @Id', f'    @Column(name = {jstr(entity["idColumn"])})', '    private Long id;', '}'])


def repository_source(entity, items):
    out = [f'/** Static native statements over {entity["table"]}: unqualified tables (schema from spring.datasource.hikari.schema), bound values only. */',
           f'public interface {repository_class(entity)} extends JpaRepository<{entity_class(entity)}, Long> {{']
    for item in items:
        components = ', '.join(f'{t} {n}' for n, t in item['components'])
        out += ['', f'    /** Values bound by {item["method"]}. */', f'    record {item["record"]}({components}) {{', '    }', '']
        text = '\n'.join('            ' + line.replace('\n', '\n            ') for line in item['sql'])
        modifying = [] if item['kind'] == 'sql-select' else ['    @Modifying']
        result = 'List<Tuple>' if item['kind'] == 'sql-select' else 'int'
        out += modifying + ['    @Query(value = """', text, '            """, nativeQuery = true)', f'    {result} {item["method"]}(@Param("a") {item["record"]} a);']
    out.append('}')
    return '\n'.join(out)


def flow_call(step, item, repo_field, repo, jstr_):
    """Java text of the SqlExecutor call of one step (without the activity wrapper)."""
    tech = step['technical']
    chain = [f'SqlStatement.of({jstr_(item["method"])})', f'.technical({jstr_(tech["timeout"])}, {jstr_(tech["unavailable"])}, {jstr_(tech["internal"])})']
    if step.get('onEmpty'):
        chain.append(f'.onEmpty({jstr_(step["onEmpty"])})')
    if step.get('invalidError'):
        chain.append(f'.invalid({jstr_(step["invalidError"])})')
    for column in step.get('columns') or []:
        if step['kind'] == 'sql-select':
            chain.append(f'.column({jstr_(column["as"])}, SqlStatement.Type.{column["type"].upper()})')
    arguments = ', '.join(item['expressions'])
    call = f'{repo_field}.{item["method"]}(new {repo}.{item["record"]}({arguments}))'
    verb = 'query' if step['kind'] == 'sql-select' else 'write'
    return verb, chain, call


# --------------------------------------------------------------------------------------------------------- runtime
SQL_STATEMENT = r'''/** Metadata of one declared SQL statement: technical, empty-result and invalid-value errors plus the conversion of selected rows to JSON objects. */
public final class SqlStatement {
    /** Conversion types of selected columns. */
    public enum Type {
        TEXT, INTEGER
    }

    private final String description;
    private final Map<TechnicalFailure.Kind, String> technical = new EnumMap<>(TechnicalFailure.Kind.class);
    private final List<String> labels = new ArrayList<>();
    private final List<Type> types = new ArrayList<>();
    private String emptyError;
    private String invalidError;

    private SqlStatement(String description) {
        this.description = description;
    }

    public static SqlStatement of(String description) {
        return new SqlStatement(description);
    }

    public SqlStatement technical(String timeout, String unavailable, String internal) {
        technical.put(TechnicalFailure.Kind.TIMEOUT, timeout);
        technical.put(TechnicalFailure.Kind.UNAVAILABLE, unavailable);
        technical.put(TechnicalFailure.Kind.INTERNAL, internal);
        return this;
    }

    /** Functional error raised when the statement affects or returns no row. */
    public SqlStatement onEmpty(String error) {
        emptyError = error;
        return this;
    }

    /** Functional error raised when a bound value cannot be converted to its declared type. */
    public SqlStatement invalid(String error) {
        invalidError = error;
        return this;
    }

    public SqlStatement column(String label, Type type) {
        labels.add(label);
        types.add(type);
        return this;
    }

    public String description() {
        return description;
    }

    public String technicalError(TechnicalFailure.Kind kind) {
        return technical.get(kind);
    }

    public String emptyError() {
        return emptyError;
    }

    public String invalidError() {
        return invalidError;
    }

    /** Rows as a JSON array of objects keyed by the declared labels. */
    public ArrayNode rows(List<Tuple> result) {
        ArrayNode rows = JsonPaths.mapper().createArrayNode();
        for (Tuple tuple : result) {
            Object[] cells = tuple.toArray();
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
}'''

SQL_VALUES = r'''/** Typed conversions of JSON values to bound statement values; an absent value is null and an unconvertible one raises InvalidValue. */
public final class SqlValues {
    private static final int NO_DATE_YEAR = 1900;
    public static final Timestamp NO_DATE = Timestamp.valueOf(LocalDateTime.of(NO_DATE_YEAR, Month.JANUARY, 1, 0, 0));

    private SqlValues() {
    }

    /** The value could not be converted to the declared type of the bound column. */
    public static final class InvalidValue extends RuntimeException {
        private final transient String label;

        public InvalidValue(String label, RuntimeException cause) {
            super(label, cause);
            this.label = label;
        }

        public String label() {
            return label;
        }
    }

    public static String text(JsonNode value) {
        return JsonPaths.text(value);
    }

    public static Long integer(String label, JsonNode value) {
        String text = JsonPaths.text(value);
        if (text == null) {
            return null;
        }
        try {
            return new BigDecimal(text.trim()).longValueExact();
        } catch (NumberFormatException | ArithmeticException failure) {
            throw new InvalidValue(label, failure);
        }
    }

    public static Timestamp timestamp(String label, JsonNode value) {
        String text = JsonPaths.text(value);
        if (text == null) {
            return null;
        }
        try {
            return Timestamp.valueOf(LocalDateTime.parse(text.trim(), DateTimeFormatter.ISO_LOCAL_DATE_TIME));
        } catch (DateTimeException failure) {
            throw new InvalidValue(label, failure);
        }
    }

    /** First instant of the given day. */
    public static Timestamp dateStart(String label, JsonNode value) {
        return day(label, value, false);
    }

    /** Last second of the given day. */
    public static Timestamp dateEnd(String label, JsonNode value) {
        return day(label, value, true);
    }

    /** 1 when any of the values is present, else 0 (an optional filter is skipped by its flag). */
    public static Long flag(JsonNode... values) {
        for (JsonNode value : values) {
            if (!JsonPaths.isEmpty(value)) {
                return 1L;
            }
        }
        return 0L;
    }

    /** The value, or the fallback bound when the optional filter is skipped. */
    public static <T> T or(T value, T fallback) {
        return value == null ? fallback : value;
    }

    private static Timestamp day(String label, JsonNode value, boolean end) {
        String text = JsonPaths.text(value);
        if (text == null) {
            return null;
        }
        try {
            LocalDate day = LocalDate.parse(text.trim());
            return Timestamp.valueOf(end ? day.atTime(LocalTime.MAX.withNano(0)) : day.atStartOfDay());
        } catch (DateTimeException failure) {
            throw new InvalidValue(label, failure);
        }
    }
}'''

SQL_EXECUTOR = r'''/**
 * Runs the declared statements of the Spring Data repositories in one transaction each and maps timeouts, unavailability and other database
 * failures to the technical errors declared by the step. Repository calls are evaluated inside the guarded block.
 */
@Component
@Slf4j
public class SqlExecutor {
    private static final String SERVICE = "DATABASE";

    @Transactional
    public JsonNode write(String menTran, SqlStatement statement, IntSupplier call) {
        int affected = run(menTran, statement, call::getAsInt);
        if (affected == 0 && statement.emptyError() != null) {
            throw ErrorCatalog.build(statement.emptyError(), null, null, null);
        }
        return LongNode.valueOf(affected);
    }

    @Transactional(readOnly = true)
    public JsonNode query(String menTran, SqlStatement statement, Supplier<List<Tuple>> call) {
        ArrayNode rows = run(menTran, statement, () -> statement.rows(call.get()));
        if (rows.isEmpty() && statement.emptyError() != null) {
            throw ErrorCatalog.build(statement.emptyError(), null, null, null);
        }
        return rows;
    }

    private <T> T run(String menTran, SqlStatement statement, Supplier<T> call) {
        try {
            return call.get();
        } catch (ServiceOperationException failure) {
            throw failure;
        } catch (SqlValues.InvalidValue failure) {
            if (statement.invalidError() != null) {
                throw ErrorCatalog.build(statement.invalidError(), null, null, failure.label());
            }
            throw failure(menTran, statement, TechnicalFailure.Kind.INTERNAL, failure);
        } catch (jakarta.persistence.QueryTimeoutException | org.springframework.dao.QueryTimeoutException failure) {
            throw failure(menTran, statement, TechnicalFailure.Kind.TIMEOUT, failure);
        } catch (PersistenceException | DataAccessException failure) {
            throw failure(menTran, statement, TechnicalFailure.Kind.UNAVAILABLE, failure);
        } catch (RuntimeException failure) {
            throw failure(menTran, statement, TechnicalFailure.Kind.INTERNAL, failure);
        }
    }

    private static ServiceOperationException failure(String menTran, SqlStatement statement, TechnicalFailure.Kind kind, RuntimeException failure) {
        log.error("{}{} failed ({}): {}", menTran, statement.description(), kind, failure.getMessage());
        return ErrorCatalog.build(statement.technicalError(kind), SERVICE, failure.getMessage(), null).withType(failure.getClass().getSimpleName());
    }
}'''
