"""JUnit 5 / Mockito tests of the generic REST-orchestration backend (no Spring context, no network, no database).

Runtime tests are fixed (they only use codes taken from the plan's error catalogue); catalogue, controller-contract, service-implementation and
flow-scenario tests are derived from the plan (scenarios: rest_orchestration_ir_scenarios, IR only).
`build_tests(plan)` returns ({path: source}, coverage rows [(rule, 'TestClass#method')], uncovered rows [(rule, None, reason)]).
"""
import json

import rest_orchestration_ir_java as gj

FIXED = {}

FIXED['JsonPathsTest'] = r'''class JsonPathsTest {
    @Test
    void navigatesObjectsAndArraysAndReportsAbsence() {
        JsonNode root = JsonPaths.parse(TextNode.valueOf("{\"a\": {\"b\": [\"x\", \"y\"]}, \"blank\": \" \"}"));
        assertEquals("y", JsonPaths.text(JsonPaths.get(root, "a.b.1")));
        assertTrue(JsonPaths.get(root, "a.c").isMissingNode());
        assertTrue(JsonPaths.isEmpty(JsonPaths.get(root, "blank")));
        assertNull(JsonPaths.text(JsonPaths.get(root, "missing")));
    }

    @Test
    void setCreatesIntermediateObjectsAndWritesNullForAbsentValues() {
        ObjectNode root = JsonPaths.mapper().createObjectNode();
        JsonPaths.set(root, "a.b", TextNode.valueOf("v"));
        JsonPaths.set(root, "a.c", MissingNode.getInstance());
        assertEquals("v", root.path("a").path("b").asText());
        assertTrue(root.path("a").path("c").isNull());
    }

    @Test
    void parseReadsJsonTextAndRejectsUnreadableText() {
        assertTrue(JsonPaths.parse(TextNode.valueOf("{\"k\": 1}")).isObject());
        assertTrue(JsonPaths.parse(TextNode.valueOf("not json")).isMissingNode());
        assertTrue(JsonPaths.parse(null).isMissingNode());
        assertEquals(2, JsonPaths.list(JsonPaths.parse(TextNode.valueOf("{\"l\": [1, 2]}")), "l").size());
    }
}'''

FIXED['ValuesTest'] = r'''class ValuesTest {
    private static JsonNode json(String text) {
        return JsonPaths.parse(TextNode.valueOf(text));
    }

    @Test
    void lookupReturnsTheValueOfTheMatchingElement() {
        JsonNode source = json("{\"data\": [{\"k\": \"a\", \"v\": \"1\"}, {\"k\": \"b\", \"v\": \"2\"}]}");
        assertEquals("2", Values.lookup(source, "data", "k", TextNode.valueOf("b"), "v").asText());
        assertTrue(Values.lookup(source, "data", "k", TextNode.valueOf("z"), "v").isMissingNode());
        assertTrue(Values.lookup(source, "data", "k", MissingNode.getInstance(), "v").isMissingNode());
    }

    @Test
    void matchesComparesNumbersByValueAndTextsByEquality() {
        assertTrue(Values.matches(json("{\"n\": 1.0}").path("n"), "1"));
        assertTrue(Values.matches(TextNode.valueOf("01"), "03", "01"));
        assertFalse(Values.matches(TextNode.valueOf("1"), "01"));
        assertFalse(Values.matches(MissingNode.getInstance(), "1"));
        assertFalse(Values.matches(json("{\"o\": {}}").path("o"), "{}"));
    }

    @Test
    void literalsKeepTheirJsonType() {
        assertTrue(Values.integer("7").isIntegralNumber());
        assertTrue(Values.bool(true).asBoolean());
        assertTrue(Values.nothing().isNull());
        assertEquals("t", Values.text("t").asText());
    }
}'''

FIXED['TemplateValidatorTest'] = r'''class TemplateValidatorTest {
    private final TemplateValidator validator = new TemplateValidator(new TemplateRules("|", "$", "M", "C", "N/A", "ARRAY"),
            Map.of("VARCHAR", "string", "DOUBLE", "number", "INTEGER", "integer", "DATE", "date", "BOOL", "boolean"), "{path} missing", "{path} not {type}");

    private static JsonNode json(String text) {
        return JsonPaths.parse(TextNode.valueOf(text));
    }

    @Test
    void mandatoryConditionalNotApplicableAndIgnoredKeys() {
        JsonNode template = json("{\"S\": {\"a\": \"M|VARCHAR\", \"b\": \"C|INTEGER\", \"c\": \"N/A\", \"d\": \"C|DATE\", \"$note\": \"x\"}}");
        List<String> errors = validator.validate(template, json("{\"S\": {\"b\": \"x\", \"c\": 5}}"));
        assertEquals(List.of("S.a missing", "S.b not INTEGER"), errors);
    }

    @Test
    void typesAreCheckedOnlyWhenPresent() {
        JsonNode template = json("{\"d\": \"M|DATE\", \"n\": \"M|DOUBLE\", \"i\": \"M|INTEGER\", \"f\": \"C|BOOL\"}");
        assertEquals(List.of(), validator.validate(template, json("{\"d\": \"2026-01-31\", \"n\": 1.5, \"i\": 2.0, \"f\": true}")));
        assertEquals(List.of("d not DATE", "n not DOUBLE", "i not INTEGER", "f not BOOL"),
                validator.validate(template, json("{\"d\": \"2026-13-01\", \"n\": \"x\", \"i\": 1.5, \"f\": \"yes\"}")));
    }

    @Test
    void listsAreValidatedElementWise() {
        JsonNode template = json("{\"L\": [{\"x\": \"M|VARCHAR\"}]}");
        assertEquals(List.of("L[1].x missing"), validator.validate(template, json("{\"L\": [{\"x\": \"a\"}, {}]}")));
        assertEquals(List.of("L not ARRAY"), validator.validate(template, json("{\"L\": \"x\"}")));
        assertEquals(List.of(), validator.validate(template, json("{}")));
    }

    @Test
    void unknownMarksTypesOrShapesAreConfigurationFaults() {
        assertThrows(IllegalStateException.class, () -> validator.validate(json("{\"a\": \"X|VARCHAR\"}"), json("{\"a\": \"v\"}")));
        assertThrows(IllegalStateException.class, () -> validator.validate(json("{\"a\": \"M|UNKNOWN\"}"), json("{\"a\": \"v\"}")));
        assertThrows(IllegalStateException.class, () -> validator.validate(json("{\"a\": 1}"), json("{}")));
        assertThrows(IllegalStateException.class, () -> validator.validate(json("{\"a\": [1, 2]}"), json("{}")));
    }
}'''

FIXED['ResponseCacheTest'] = r'''class ResponseCacheTest {
    private static final Instant NOW = Instant.parse("2026-01-01T00:00:00Z");

    @Test
    void freshOnlyWithinTheTimeToLiveAndLastAlways() {
        ResponseCache cache = new ResponseCache();
        cache.store("k", TextNode.valueOf("v"), NOW);
        assertEquals("v", cache.fresh("k", Duration.ofMinutes(60), NOW.plusSeconds(60)).asText());
        assertNull(cache.fresh("k", Duration.ofMinutes(1), NOW.plusSeconds(120)));
        assertEquals("v", cache.last("k").asText());
        assertNull(cache.last("other"));
    }
}'''

FIXED['RemoteExecutorTest'] = r'''class RemoteExecutorTest {
    private static final Instant NOW = Instant.parse("2026-01-01T00:00:00Z");
    private final RemoteGateway gateway = mock(RemoteGateway.class);
    private final ResponseCache cache = new ResponseCache();
    private final FlowContext ctx = new FlowContext(null, null, null, null, "[T] ");

    private RemoteExecutor executor(Instant at) {
        when(gateway.service()).thenReturn("dependency");
        return new RemoteExecutor(new RemoteGateways(Map.of("dep", gateway)), cache, Clock.fixed(at, ZoneOffset.UTC));
    }

    private static RemoteCall call() {
        return RemoteCall.of("dep", HttpMethod.GET, "/x").query("q", TextNode.valueOf("v")).forwardHeaders()
                .on("404", Branch.next()).on("200", Branch.fail("__F__")).otherwise(Branch.respond("other"))
                .technical(ErrorCatalog.TIMEOUT, ErrorCatalog.UNAVAILABLE, ErrorCatalog.INTERNAL).store("answer");
    }

    private static JsonNode json(String text) {
        return JsonPaths.parse(TextNode.valueOf(text));
    }

    @Test
    void continueStoresTheAnswer() {
        RemoteExecutor executor = executor(NOW);
        when(gateway.send(any(), any())).thenReturn(new RemoteResponse(404, json("{\"a\": 1}")));
        assertEquals(Branch.Action.CONTINUE, executor.execute(ctx, call()).action());
        assertEquals(1, ctx.var("answer").path("a").asInt());
    }

    @Test
    void failRaisesTheCataloguedErrorWithTheDependencyMessage() {
        RemoteExecutor executor = executor(NOW);
        when(gateway.send(any(), any())).thenReturn(new RemoteResponse(200, json("{\"message\": \"exists\"}")));
        ServiceOperationException failure = assertThrows(ServiceOperationException.class, () -> executor.execute(ctx, call()));
        assertEquals("__F__", failure.getSubType());
    }

    @Test
    void otherStatusesFollowTheOtherwiseBranch() {
        RemoteExecutor executor = executor(NOW);
        when(gateway.send(any(), any())).thenReturn(new RemoteResponse(409, json("{}")));
        Branch branch = executor.execute(ctx, call());
        assertTrue(branch.responds());
        assertEquals("other", branch.code());
    }

    @Test
    void serverErrorsAndTransportFailuresAreTechnicalErrors() {
        RemoteExecutor executor = executor(NOW);
        when(gateway.send(any(), any())).thenReturn(new RemoteResponse(503, json("{}")));
        assertEquals(ErrorCatalog.INTERNAL, assertThrows(ServiceOperationException.class, () -> executor.execute(ctx, call())).getSubType());
        when(gateway.send(any(), any())).thenThrow(new TechnicalFailure(TechnicalFailure.Kind.TIMEOUT, "slow", "SocketTimeoutException"));
        ServiceOperationException timeout = assertThrows(ServiceOperationException.class, () -> executor.execute(ctx, call()));
        assertEquals(ErrorCatalog.TIMEOUT, timeout.getSubType());
        assertEquals("SocketTimeoutException", timeout.getType());
    }

    @Test
    void unavailableDependencyIsTechnicalUnavailable() {
        RemoteExecutor executor = executor(NOW);
        when(gateway.send(any(), any())).thenThrow(new TechnicalFailure(TechnicalFailure.Kind.UNAVAILABLE, "refused", "ResourceAccessException"));
        assertEquals(ErrorCatalog.UNAVAILABLE, assertThrows(ServiceOperationException.class, () -> executor.execute(ctx, call())).getSubType());
    }

    @Test
    void cachedAnswersAreReusedWithinTheTimeToLive() {
        RemoteExecutor executor = executor(NOW);
        when(gateway.send(any(), any())).thenReturn(new RemoteResponse(404, json("{\"a\": 1}")));
        executor.execute(ctx, call().cache("60", true));
        executor.execute(ctx, call().cache("60", true));
        verify(gateway, times(1)).send(any(), any());
    }

    @Test
    void lastCachedAnswerIsUsedWhenTheRefreshFailsTechnically() {
        when(gateway.send(any(), any())).thenReturn(new RemoteResponse(404, json("{\"a\": 1}")));
        executor(NOW).execute(ctx, call().cache("60", true));
        RemoteExecutor later = executor(NOW.plus(Duration.ofHours(2)));
        when(gateway.send(any(), any())).thenThrow(new TechnicalFailure(TechnicalFailure.Kind.UNAVAILABLE, "down", "ResourceAccessException"));
        FlowContext next = new FlowContext(null, null, null, null, "[T] ");
        assertEquals(Branch.Action.CONTINUE, later.execute(next, call().cache("60", true)).action());
        assertEquals(1, next.var("answer").path("a").asInt());
    }

    @Test
    void withoutCachedAnswerTheTechnicalErrorIsRaised() {
        RemoteExecutor executor = executor(NOW);
        when(gateway.send(any(), any())).thenThrow(new TechnicalFailure(TechnicalFailure.Kind.UNAVAILABLE, "down", "ResourceAccessException"));
        assertEquals(ErrorCatalog.UNAVAILABLE, assertThrows(ServiceOperationException.class, () -> executor.execute(ctx, call().cache("60", true))).getSubType());
    }
}'''

FIXED['StepsTest'] = r'''class StepsTest {
    private static JsonNode json(String text) {
        return JsonPaths.parse(TextNode.valueOf(text));
    }

    @Test
    void defaultsAreWrittenOnlyWhenTheTargetIsEmpty() {
        ObjectNode root = (ObjectNode) json("{\"a\": {\"filled\": \"keep\", \"blank\": \"\"}}");
        Steps.setDefault(root, "a.filled", TextNode.valueOf("new"));
        Steps.setDefault(root, "a.blank", TextNode.valueOf("new"));
        Steps.setDefault(root, "a.absent", TextNode.valueOf("new"));
        assertEquals("keep", root.path("a").path("filled").asText());
        assertEquals("new", root.path("a").path("blank").asText());
        assertEquals("new", root.path("a").path("absent").asText());
    }

    @Test
    void mapUsesTheDeclaredEquivalenceOrRaisesTheError() {
        assertEquals("1", Steps.map("__F__", TextNode.valueOf("01"), "01", "1", "03", "3").asText());
        assertEquals("__F__", assertThrows(ServiceOperationException.class, () -> Steps.map("__F__", TextNode.valueOf("99"), "01", "1")).getSubType());
    }

    @Test
    void documentsAreCopiesOfObjectTemplates() {
        JsonNode template = TextNode.valueOf("{\"h\": {\"x\": null}}");
        ObjectNode document = Steps.document("__F__", template);
        JsonPaths.set(document, "h.x", TextNode.valueOf("v"));
        assertEquals("v", document.path("h").path("x").asText());
        assertTrue(Steps.document("__F__", template).path("h").path("x").isNull());
        assertThrows(ServiceOperationException.class, () -> Steps.document("__F__", TextNode.valueOf("[]")));
    }

    @Test
    void templateValidationReportsAllFindings() {
        TemplateValidator validator = new TemplateValidator(new TemplateRules("|", "$", "M", "C", "N/A", "ARRAY"), Map.of("VARCHAR", "string"), "{path} missing", "{path} not {type}");
        JsonNode template = TextNode.valueOf("{\"a\": \"M|VARCHAR\", \"b\": \"M|VARCHAR\"}");
        ServiceOperationException failure = assertThrows(ServiceOperationException.class,
                () -> Steps.validateTemplate(validator, template, json("{}"), "__F__", "__F__", "; "));
        assertEquals(List.of("a missing", "b missing"), failure.getErrors());
        Steps.validateTemplate(validator, template, json("{\"a\": \"x\", \"b\": \"y\"}"), "__F__", "__F__", "; ");
        assertThrows(ServiceOperationException.class, () -> Steps.validateTemplate(validator, MissingNode.getInstance(), json("{}"), "__F__", "__F__", "; "));
    }
}'''

FIXED['ChecksTest'] = r'''class ChecksTest {
    @Test
    void requiredAllowedAndConditionalChecksRaiseTheDeclaredError() {
        assertEquals("__F__", assertThrows(ServiceOperationException.class, () -> Checks.required("__F__", "f", MissingNode.getInstance())).getSubType());
        Checks.required("__F__", "f", TextNode.valueOf("v"));
        assertThrows(ServiceOperationException.class, () -> Checks.allowed("__F__", "f", TextNode.valueOf("3"), "1", "2"));
        Checks.allowed("__F__", "f", MissingNode.getInstance(), "1");
        Checks.allowed("__F__", "f", TextNode.valueOf("2"), "1", "2");
        assertThrows(ServiceOperationException.class, () -> Checks.requiredWhen("__F__", "f", MissingNode.getInstance(), true));
        Checks.requiredWhen("__F__", "f", MissingNode.getInstance(), false);
        assertThrows(ServiceOperationException.class, () -> Checks.object("__F__", TextNode.valueOf("x")));
        Checks.object("__F__", JsonPaths.mapper().createObjectNode());
    }
}'''

FIXED_V12 = {}

FIXED_V12['ExpressionsTest'] = r'''class ExpressionsTest {
    private static final Clock CLOCK = Clock.fixed(Instant.parse("2026-01-01T00:00:00Z"), ZoneOffset.UTC);

    @Test
    void textsIntegersAndFirstPresentValues() {
        assertEquals("Bearer t", Expressions.concat(TextNode.valueOf("Bearer "), TextNode.valueOf("t")).asText());
        assertTrue(Expressions.concat(MissingNode.getInstance(), MissingNode.getInstance()).isMissingNode());
        assertEquals(3L, Expressions.add(TextNode.valueOf("2"), Values.integer("1")).asLong());
        assertTrue(Expressions.add(TextNode.valueOf("x"), Values.integer("1")).isMissingNode());
        assertEquals("b", Expressions.coalesce(TextNode.valueOf(" "), TextNode.valueOf("b")).asText());
        assertEquals(2, Expressions.list(TextNode.valueOf("a"), MissingNode.getInstance()).size());
    }

    @Test
    void clockTimesAndNumericComparisons() {
        assertEquals("2026-01-01T00:00:00", Expressions.now(CLOCK).asText());
        assertEquals("2026-01-01T00:05:00", Expressions.nowPlusMinutes(CLOCK, TextNode.valueOf("5")).asText());
        assertTrue(Expressions.nowPlusMinutes(CLOCK, TextNode.valueOf("x")).isMissingNode());
        assertTrue(Expressions.greaterThan(Values.integer("4"), TextNode.valueOf("3")));
        assertTrue(Expressions.greaterOrEqual(Values.integer("3"), TextNode.valueOf("3")));
        assertTrue(Expressions.lessThan(Values.integer("2"), TextNode.valueOf("3")));
        assertTrue(Expressions.lessOrEqual(Values.integer("3"), TextNode.valueOf("3")));
        assertFalse(Expressions.greaterThan(MissingNode.getInstance(), TextNode.valueOf("3")));
    }
}'''

FIXED_V12['RemoteContinuationTest'] = r'''class RemoteContinuationTest {
    private final RemoteGateway gateway = mock(RemoteGateway.class);
    private final FlowContext ctx = new FlowContext(null, null, null, null, "[T] ");

    private RemoteExecutor executor() {
        when(gateway.service()).thenReturn("dependency");
        return new RemoteExecutor(new RemoteGateways(Map.of("dep", gateway)), new ResponseCache(), Clock.systemUTC());
    }

    private static RemoteCall call() {
        return RemoteCall.of("dep", HttpMethod.POST, "/x").header("x-request-id", TextNode.valueOf("r")).header("x-absent", MissingNode.getInstance())
                .on("200", Branch.next()).otherwise(Branch.next()).technical(ErrorCatalog.TIMEOUT, ErrorCatalog.UNAVAILABLE, ErrorCatalog.INTERNAL)
                .store("answer").failureStore("failure").statusStore("status");
    }

    @Test
    void answeredCallsStoreTheStatusAndNoFailure() {
        when(gateway.send(any(), any())).thenReturn(new RemoteResponse(200, JsonPaths.mapper().createObjectNode()));
        assertEquals(Branch.Action.CONTINUE, executor().execute(ctx, call()).action());
        assertEquals(200, ctx.var("status").asInt());
        assertTrue(ctx.var("failure").isNull());
        assertEquals(Map.of("x-request-id", "r"), call().headers());
    }

    @Test
    void technicalFailuresContinueWithTheStoredFailure() {
        when(gateway.send(any(), any())).thenThrow(new TechnicalFailure(TechnicalFailure.Kind.TIMEOUT, "slow", "SocketTimeoutException"));
        assertEquals(Branch.Action.CONTINUE, executor().execute(ctx, call()).action());
        assertEquals("TIMEOUT", ctx.var("failure").path("kind").asText());
        assertTrue(ctx.var("status").isNull());
    }
}'''

FIXED_V12['SqlSelectTest'] = r'''class SqlSelectTest {
    @Test
    void statementJoinsFiltersAndConvertsRows() {
        SqlSelect select = SqlSelect.from("T", "E").join("LEFT", "U", "F", "E.ID", "F.TID")
                .column("E.ID", "id", SqlSelect.Type.INTEGER).column("F.NAME", "name", SqlSelect.Type.TEXT)
                .where("E.KEY", "key", TextNode.valueOf("7"), SqlSelect.Type.INTEGER, false)
                .between("E.DAY", "day", TextNode.valueOf("2026-01-01"), TextNode.valueOf("2026-01-02"), SqlSelect.Type.DATE, false)
                .where("E.KIND", "kind", MissingNode.getInstance(), SqlSelect.Type.INTEGER, true)
                .technical(ErrorCatalog.TIMEOUT, ErrorCatalog.UNAVAILABLE, ErrorCatalog.INTERNAL);
        assertEquals("SELECT E.ID, F.NAME FROM T E LEFT JOIN U F ON E.ID = F.TID WHERE E.KEY = ?1 AND E.DAY BETWEEN ?2 AND ?3", select.sql());
        assertEquals(7L, select.parameters().get(0));
        assertEquals(Timestamp.valueOf("2026-01-01 00:00:00"), select.parameters().get(1));
        assertEquals(Timestamp.valueOf("2026-01-02 23:59:59"), select.parameters().get(2));
        assertEquals(ErrorCatalog.TIMEOUT, select.technicalError(TechnicalFailure.Kind.TIMEOUT));
        JsonNode rows = select.rows(List.of(new Object[] {5, null}, new Object[] {"6", "x"}));
        assertEquals(2, rows.size());
        assertEquals(5L, rows.get(0).get("id").asLong());
        assertTrue(rows.get(0).get("name").isNull());
        assertEquals("x", rows.get(1).get("name").asText());
    }

    @Test
    void unconvertibleValuesRaiseTheDeclaredFunctionalError() {
        SqlSelect select = SqlSelect.from("T", "E").invalid(ErrorCatalog.MISSING_HEADER);
        ServiceOperationException failure = assertThrows(ServiceOperationException.class,
                () -> select.where("E.KEY", "key", TextNode.valueOf("x"), SqlSelect.Type.INTEGER, false));
        assertEquals(ErrorCatalog.MISSING_HEADER, failure.getSubType());
    }
}'''

FIXED_V12['SqlInsertTest'] = r'''class SqlInsertTest {
    @Test
    void statementBindsTypedValuesAndKeepsDeclaredKeywords() {
        SqlInsert insert = SqlInsert.into("T").value("A", TextNode.valueOf("7"), SqlInsert.Type.INTEGER).keyword("B", "SYSDATE")
                .value("C", TextNode.valueOf("2026-01-01T00:01:00"), SqlInsert.Type.TIMESTAMP).value("D", MissingNode.getInstance(), SqlInsert.Type.TEXT)
                .technical(ErrorCatalog.TIMEOUT, ErrorCatalog.UNAVAILABLE, ErrorCatalog.INTERNAL);
        assertEquals("INSERT INTO T (A, B, C, D) VALUES (?1, SYSDATE, ?2, ?3)", insert.sql());
        assertEquals(7L, insert.parameters().get(0));
        assertEquals(Timestamp.valueOf("2026-01-01 00:01:00"), insert.parameters().get(1));
        assertNull(insert.parameters().get(2));
        assertEquals(ErrorCatalog.TIMEOUT, insert.technicalError(TechnicalFailure.Kind.TIMEOUT));
    }
}'''


def error_catalog_test(ir, cov):
    rows = []
    for error in ir['errors']:
        method = 'code' + gj.upper_camel(error['code'].lower())
        rows.append(f'''    @Test
    void {method}() {{
        ServiceOperationException failure = ErrorCatalog.build({gj.jstr(error["code"])}, "svc", "info", "field");
        assertEquals({gj.http_status(error["httpStatus"])}, failure.getStatus());
        assertEquals({gj.jstr(error["code"])}, failure.getSubType());
        assertFalse(failure.getMessage().contains("{{"));
    }}''')
        cov.append((f'error:{error["code"]}', f'ErrorCatalogTest#{method}'))
    rows.append('''    @Test
    void undeclaredCodesAreRejected() {
        assertThrows(IllegalStateException.class, () -> ErrorCatalog.build("UNDECLARED", null, null, null));
        assertEquals(ErrorCatalog.codes().size(), __COUNT__);
    }'''.replace('__COUNT__', str(len(ir['errors']))))
    return 'class ErrorCatalogTest {\n' + '\n\n'.join(rows) + '\n}'


def handler_test(ir, cov):
    field = ir['errorResponse'].get('errorListField')
    getter = f'\n        assertEquals(List.of("a", "b"), error.get{field[0].upper() + field[1:]}());' if field else ''
    cov.append(('contract:error-response-shape', 'GlobalExceptionHandlerTest#catalogFailuresKeepTheirStatusAndIdentity'))
    cov.append(('contract:unexpected-fault', 'GlobalExceptionHandlerTest#unexpectedFaultsAreInternalErrors'))
    return f'''class GlobalExceptionHandlerTest {{
    private final GlobalExceptionHandler handler = new GlobalExceptionHandler();

    @Test
    void catalogFailuresKeepTheirStatusAndIdentity() {{
        ServiceOperationException failure = ErrorCatalog.build(ErrorCatalog.MISSING_HEADER, null, null, "x", List.of("a", "b"));
        ResponseEntity<ErrorResponse> answer = handler.operationFailure(failure);
        ErrorResponse error = answer.getBody();
        assertEquals(ErrorCatalog.status(ErrorCatalog.MISSING_HEADER).value(), answer.getStatusCode().value());
        assertEquals(ErrorCatalog.MISSING_HEADER, error.getSubType());
        assertEquals(ErrorCatalog.MESSAGE, error.getMessage());
        assertEquals(failure.getStatus().name(), error.getStatus());{getter}
    }}

    @Test
    void unexpectedFaultsAreInternalErrors() {{
        ResponseEntity<ErrorResponse> answer = handler.unexpectedFailure(new IllegalArgumentException("boom"));
        assertEquals(ErrorCatalog.INTERNAL, answer.getBody().getSubType());
        assertEquals("IllegalArgumentException", answer.getBody().getType());
    }}
}}'''


def sample_headers(ir):
    return ''.join(f'.header({gj.jstr(h["name"])}, "v")' for h in ir['headers'])


def request_builder(op):
    path = op['path']
    for name in (op.get('parameters') or {}).get('path') or []:
        path = path.replace('{' + name + '}', 'p')
    return f'{op["method"].lower()}({gj.jstr(path)})'


def controller_test(ir, names, cov):
    rows = []
    required = [h for h in ir['headers'] if h['required']]
    sub_type = '$.' + (ir['errorResponse'].get('bodyPaths') or {}).get('subType', 'subType')
    for op in ir['operations']:
        oid = op['operationId']
        cap = gj.upper_camel(oid)
        body = '.contentType(MediaType.APPLICATION_JSON).content("{}")' if op['requestBody'] else ''
        rows.append(f'''    @Test
    void {oid}DelegatesWithTheReceivedContext() throws Exception {{
        when(service.{oid}(any())).thenReturn(ResponseEntity.ok(JsonPaths.mapper().createObjectNode().put("ok", true)));
        mvc.perform({request_builder(op)}{sample_headers(ir)}{body}).andExpect(status().isOk()).andExpect(jsonPath("$.ok").value(true));
        verify(service, times(1)).{oid}(any());
    }}''')
        cov.append((f'{oid}:contract:delegation', f'{names.controller}Test#{oid}DelegatesWithTheReceivedContext'))
        if op['requestBody']:
            rows.append(f'''    @Test
    void {oid}RejectsMalformedBodies() throws Exception {{
        mvc.perform({request_builder(op)}{sample_headers(ir)}.contentType(MediaType.APPLICATION_JSON).content("[1"))
                .andExpect(status().is(ErrorCatalog.status(ErrorCatalog.MALFORMED_BODY).value()))
                .andExpect(jsonPath("{sub_type}").value(ErrorCatalog.MALFORMED_BODY));
        mvc.perform({request_builder(op)}{sample_headers(ir)}.contentType(MediaType.APPLICATION_JSON).content("\\"text\\""))
                .andExpect(jsonPath("{sub_type}").value(ErrorCatalog.MALFORMED_BODY));
        verify(service, never()).{oid}(any());
    }}''')
            cov.append((f'{oid}:contract:malformed-body', f'{names.controller}Test#{oid}RejectsMalformedBodies'))
        if required:
            missing = required[0]['name']
            headers = ''.join(f'.header({gj.jstr(h["name"])}, "v")' for h in ir['headers'] if h['name'] != missing)
            rows.append(f'''    @Test
    void {oid}RejectsAMissingRequiredHeader() throws Exception {{
        mvc.perform({request_builder(op)}{headers}{body})
                .andExpect(status().is(ErrorCatalog.status(ErrorCatalog.MISSING_HEADER).value()))
                .andExpect(jsonPath("{sub_type}").value(ErrorCatalog.MISSING_HEADER));
        verify(service, never()).{oid}(any());
    }}''')
            cov.append((f'{oid}:contract:missing-header', f'{names.controller}Test#{oid}RejectsAMissingRequiredHeader'))
    joined = '\n\n'.join(rows)
    return f'''class {names.controller}Test {{
    private final {names.service} service = mock({names.service}.class);
    private final MockMvc mvc = MockMvcBuilders.standaloneSetup(new {names.controller}(service)).setControllerAdvice(new GlobalExceptionHandler()).build();

{joined}
}}'''


def flow_test(ir, op, names, cov, gaps):
    """One test per IR-derived scenario (rest_orchestration_ir_scenarios): the real RemoteExecutor over one mocked RemoteGateway per dependency,
    asserting the declared response (status and scalar fields) or the catalogued error the IR semantics produce. Steps no scenario reaches are
    reported as uncovered rules with the reason; nothing is fabricated."""
    import rest_orchestration_ir_scenarios as sc
    oid = op['operationId']
    cls = names.flows[oid]
    kept, uncovered = sc.scenarios(ir, op)
    open_ids = {step_id for step_id, _ in uncovered}
    for step_id, reason in uncovered:
        gaps.append((f'{oid}:step:{step_id}', None, reason))
    if not kept:
        return None
    constants, texts = [], {}

    def constant(prefix, value):
        raw = json.dumps(value, ensure_ascii=True, separators=(',', ':'))
        if raw not in texts:
            texts[raw] = f'DOCUMENT_{len(texts) + 1}'
            constants.append(text_constant(texts[raw], raw))
        return texts[raw]
    writer = gj.FlowWriter(ir, op, names)
    rendered = writer.render()
    remote = 'private final RemoteExecutor remote;' in rendered
    uses_properties = 'private final ExternalProperties properties;' in rendered
    uses_sql = 'private final SqlWriter sql;' in rendered
    uses_reader = 'private final SqlReader reader;' in rendered
    uses_clock = 'private final Clock clock;' in rendered
    dependencies = [d['id'] for d in ir['dependencies'] if any(s['kind'] == 'remote-call' and s['dependency'] == d['id'] for s in sc.walk(op['steps']))]
    rows = []
    for index, scenario in enumerate(kept, 1):
        method = f'scenario{index:02d}{scenario["label"]}'
        body = []
        groups = {}
        for call in scenario['calls']:
            groups.setdefault((call['dependency'], call['method'], call['path']), []).append(call)
        for (dependency, verb, path), calls in groups.items():
            answers = ', '.join(f'new RemoteResponse({c["status"]}, json({constant("ANSWER", c["body"])}))' for c in calls)
            body.append(f'        stub({dependency}Gateway, HttpMethod.{verb}, {gj.jstr(path)}, {answers});')
        body.append(f'        FlowContext ctx = context({constant("REQUEST", scenario["request"])}, {constant("PARAMS", scenario["params"])});')
        end = scenario['end']
        if end['kind'] == 'response':
            body.append('        ResponseEntity<JsonNode> response = flow.execute(ctx);')
            body.append(f'        assertEquals({end["status"]}, response.getStatusCode().value());')
            for field in next(r for r in ir['responses'] if r['id'] == end['response'])['fields']:
                value = sc.get(end['body'], field['name'])
                if sc.is_container(value):
                    continue
                expected = sc.text(value)
                probe = f'JsonPaths.text(JsonPaths.get(response.getBody(), {gj.jstr(field["name"])}))'
                body.append(f'        assertNull({probe});' if expected is None else f'        assertEquals({gj.jstr(expected)}, {probe});')
        else:
            body.append('        ServiceOperationException failure = assertThrows(ServiceOperationException.class, () -> flow.execute(ctx));')
            body.append(f'        assertEquals({gj.jstr(end["code"])}, failure.getSubType());')
        rows.append(f'    @Test\n    void {method}() {{\n' + '\n'.join(body) + '\n    }')
        for step_id in scenario['reached']:
            cov.append((f'{oid}:step:{step_id}', f'{cls}Test#{method}'))
        for step_id, _ in scenario['branches']:
            if step_id not in open_ids:
                cov.append((f'{oid}:step:{step_id}', f'{cls}Test#{method}'))
    fields = [f'    private final RemoteGateway {d}Gateway = mock(RemoteGateway.class);' for d in dependencies]
    args = []
    if remote:
        args.append('new RemoteExecutor(gateways(), new ResponseCache(), Clock.systemUTC())')
    if uses_properties:
        count = len(ir.get('externalProperties') or [])
        fields.append('    private final ExternalProperties properties = new ExternalProperties(' + ', '.join(f'"value{i}"' for i in range(1, count + 1)) + ');')
        args.append('properties')
    if uses_sql:
        fields.append('    private final SqlWriter sql = sqlWriter();')
        args.append('sql')
    if uses_reader:
        fields.append('    private final SqlReader reader = sqlReader();')
        args.append('reader')
    if uses_clock:
        fields.append('    private final Clock clock = Clock.fixed(Instant.parse("2026-01-01T00:00:00Z"), ZoneOffset.UTC);')
        args.append('clock')
    fields.append(f'    private final {cls} flow = new {cls}({", ".join(args)});')
    helpers = ['    private static JsonNode json(String text) {', '        return JsonPaths.parse(TextNode.valueOf(text));', '    }', '',
               '    private static FlowContext context(String request, String params) {', '        Map<String, String> headers = new LinkedHashMap<>();']
    helpers += [f'        headers.put({gj.jstr(h["name"])}, "v");' for h in ir['headers']]
    helpers += ['        return new FlowContext(json(request), (ObjectNode) json(params), headers, null, "[T] ");', '    }']
    if uses_sql:
        helpers += ['', '    private static SqlWriter sqlWriter() {', '        SqlWriter writer = mock(SqlWriter.class);']
        if 'sql.execute(' in rendered:
            helpers.append('        when(writer.execute(any(), any())).thenReturn(Values.integer("1"));')
        if 'sql.executeUpdate(' in rendered:
            helpers.append('        when(writer.executeUpdate(any(), any())).thenReturn(Values.integer("1"));')
        helpers += ['        return writer;', '    }']
    if uses_reader:
        helpers += ['', '    private static SqlReader sqlReader() {', '        SqlReader reader = mock(SqlReader.class);',
                    '        when(reader.query(any(), any())).thenReturn(JsonPaths.mapper().createArrayNode().add(JsonPaths.mapper().createObjectNode()));',
                    '        return reader;', '    }']
    if remote:
        helpers += ['', '    private static void stub(RemoteGateway gateway, HttpMethod method, String path, RemoteResponse first, RemoteResponse... next) {',
                    '        when(gateway.send(argThat(call -> call != null && method.equals(call.method()) && path.equals(call.path())), any())).thenReturn(first, next);',
                    '    }', '', '    private RemoteGateways gateways() {', '        Map<String, RemoteGateway> byDependency = new HashMap<>();']
        helpers += [f'        byDependency.put({gj.jstr(d)}, {d}Gateway);' for d in dependencies]
        helpers += ['        return new RemoteGateways(byDependency);', '    }']
    parts = ['\n'.join(constants)] if constants else []
    parts += ['\n'.join(fields), '\n'.join(helpers), '\n\n'.join(rows)]
    return f'class {cls}Test {{\n' + '\n\n'.join(parts) + '\n}'


def text_constant(name, raw, limit=140):
    """A JSON text as a string constant split in chunks (each escaped chunk <= limit; '+' at the start of continuation lines, OperatorWrap NL)."""
    chunks, current = [], ''
    for char in raw:
        if len(gj.jstr(current + char)) > limit:
            chunks.append(current)
            current = ''
        current += char
    chunks.append(current)
    lines = [f'    private static final String {name} = {gj.jstr(chunks[0])}'] + [f'            + {gj.jstr(c)}' for c in chunks[1:]]
    return '\n'.join(lines) + ';'


def service_impl_test(ir, names, cov):
    """Delegation of every operation to its flow through the service implementation (covers its D-013 body logging)."""
    fields = [f'    private final {cls} {cls[0].lower() + cls[1:]} = mock({cls}.class);' for cls in names.flows.values()]
    args = ', '.join(cls[0].lower() + cls[1:] for cls in names.flows.values())
    rows = []
    for op in ir['operations']:
        oid = op['operationId']
        flow = names.flows[oid][0].lower() + names.flows[oid][1:]
        method = f'{oid}LogsTheRequestAndDelegatesToItsFlow'
        rows.append(f'''    @Test
    void {method}() {{
        FlowContext ctx = new FlowContext(JsonPaths.mapper().createObjectNode().put("k", "v"), null, null, null, "[T] ");
        ResponseEntity<JsonNode> expected = ResponseEntity.ok(JsonPaths.mapper().createObjectNode());
        when({flow}.execute(ctx)).thenReturn(expected);
        assertSame(expected, service.{oid}(ctx));
        verify({flow}, times(1)).execute(ctx);
    }}''')
        cov.append((f'{oid}:service:delegation-and-body-logging', f'{names.service_impl}Test#{method}'))
    return (f'class {names.service_impl}Test {{\n' + '\n'.join(fields) + f'\n    private final {names.service_impl} service = new {names.service_impl}({args});\n\n'
            + '\n\n'.join(rows) + '\n}')


RUNTIME_RULES = {'runtime:json-navigation': 'JsonPathsTest#navigatesObjectsAndArraysAndReportsAbsence', 'runtime:value-lookup': 'ValuesTest#lookupReturnsTheValueOfTheMatchingElement',
                 'runtime:value-matching': 'ValuesTest#matchesComparesNumbersByValueAndTextsByEquality',
                 'runtime:template-marks': 'TemplateValidatorTest#mandatoryConditionalNotApplicableAndIgnoredKeys', 'runtime:template-types': 'TemplateValidatorTest#typesAreCheckedOnlyWhenPresent',
                 'runtime:template-lists': 'TemplateValidatorTest#listsAreValidatedElementWise', 'runtime:cache-ttl': 'RemoteExecutorTest#cachedAnswersAreReusedWithinTheTimeToLive',
                 'runtime:cache-stale-fallback': 'RemoteExecutorTest#lastCachedAnswerIsUsedWhenTheRefreshFailsTechnically',
                 'runtime:remote-branches': 'RemoteExecutorTest#otherStatusesFollowTheOtherwiseBranch', 'runtime:remote-technical-errors': 'RemoteExecutorTest#serverErrorsAndTransportFailuresAreTechnicalErrors',
                 'runtime:defaults-mappings-documents': 'StepsTest#defaultsAreWrittenOnlyWhenTheTargetIsEmpty', 'runtime:request-checks': 'ChecksTest#requiredAllowedAndConditionalChecksRaiseTheDeclaredError'}


def build_tests(plan):
    ir = plan['restOrchestration']
    pkg = plan['service']['package']
    names = gj.Names(plan)
    base = f'src/test/java/{pkg.replace(".", "/")}/'
    functional = next(e['code'] for e in ir['errors'] if e['category'] == 'functional')
    files, cov, gaps = {}, [], []

    def put(suffix, name, body):
        body = body.replace('__F__', functional)
        files[f'{base}{suffix.replace(".", "/")}/{name}.java'] = gj.finalize(pkg, suffix, body, names.internal, gj.TEST_STATICS, gj.TEST_EXTRA, hoist=True)
    for name in ('JsonPathsTest', 'ValuesTest', 'TemplateValidatorTest', 'ResponseCacheTest', 'RemoteExecutorTest', 'StepsTest', 'ChecksTest'):
        put('orchestration', name, FIXED[name])
    cov += list(RUNTIME_RULES.items())
    if ir['irVersion'] == '1.2':
        put('orchestration', 'ExpressionsTest', FIXED_V12['ExpressionsTest'])
        put('orchestration', 'RemoteContinuationTest', FIXED_V12['RemoteContinuationTest'])
        cov += [('runtime:expressions', 'ExpressionsTest#textsIntegersAndFirstPresentValues'), ('runtime:clock-and-comparisons', 'ExpressionsTest#clockTimesAndNumericComparisons'),
                ('runtime:remote-headers-and-status', 'RemoteContinuationTest#answeredCallsStoreTheStatusAndNoFailure'),
                ('runtime:remote-technical-continuation', 'RemoteContinuationTest#technicalFailuresContinueWithTheStoredFailure')]
        if gj.uses_sql(ir):
            put('persistence', 'SqlInsertTest', FIXED_V12['SqlInsertTest'])
            cov.append(('runtime:sql-insert-statement', 'SqlInsertTest#statementBindsTypedValuesAndKeepsDeclaredKeywords'))
        if gj.uses_update(ir):
            put('persistence', 'SqlUpdateTest', r'''class SqlUpdateTest {
    @Test
    void bindsLookupAndKeyAndKeepsDeclaredKeyword() {
        SqlUpdate update = new SqlUpdate("REQUESTS")
                .lookup("STATUS", "CATALOG", "ID", "DESCRIPTION", TextNode.valueOf("OPEN"), SqlInsert.Type.TEXT, true)
                .keyword("UPDATED", "SYSDATE")
                .where("ID", TextNode.valueOf("7"), SqlInsert.Type.INTEGER);
        assertEquals("UPDATE REQUESTS SET STATUS = (SELECT ID FROM CATALOG WHERE UPPER(DESCRIPTION) = ?1), "
                + "UPDATED = SYSDATE WHERE ID = ?2", update.sql());
        assertEquals(List.of("OPEN", 7L), update.parameters());
    }

    @Test
    void refusesUpdateWithoutWhere() {
        SqlUpdate update = new SqlUpdate("REQUESTS").keyword("UPDATED", "SYSDATE");
        assertThrows(IllegalStateException.class, update::sql);
    }
}''')
            cov += [('runtime:sql-update-statement', 'SqlUpdateTest#bindsLookupAndKeyAndKeepsDeclaredKeyword'),
                    ('runtime:sql-update-required-predicate', 'SqlUpdateTest#refusesUpdateWithoutWhere')]
        if gj.uses_select(ir):
            put('persistence', 'SqlSelectTest', FIXED_V12['SqlSelectTest'])
            cov.append(('runtime:sql-select-statement', 'SqlSelectTest#statementJoinsFiltersAndConvertsRows'))
    put('exception', 'ErrorCatalogTest', error_catalog_test(ir, cov))
    put('exception', 'GlobalExceptionHandlerTest', handler_test(ir, cov))
    put('controller.impl', names.controller + 'Test', controller_test(ir, names, cov))
    put('service.impl', names.service_impl + 'Test', service_impl_test(ir, names, cov))
    for op in ir['operations']:
        text = flow_test(ir, op, names, cov, gaps)
        if text:
            put('orchestration', names.flows[op['operationId']] + 'Test', text)
    if ir.get('externalProperties'):
        put('configuration', 'ExternalPropertiesTest', external_properties_test(ir))
        cov.append(('runtime:external-properties', 'ExternalPropertiesTest#configuredValuesAreReturnedAndOthersAreAbsentOrRejected'))
    return files, cov, gaps


def external_properties_test(ir):
    props = ir['externalProperties']
    args = ', '.join(['"configured"'] + ['" "'] * (len(props) - 1))
    blank = (f'\n        assertTrue(properties.get({gj.jstr(props[1]["name"])}).isMissingNode());' if len(props) > 1 else '')
    return f'''class ExternalPropertiesTest {{
    @Test
    void configuredValuesAreReturnedAndOthersAreAbsentOrRejected() {{
        ExternalProperties properties = new ExternalProperties({args});
        assertEquals("configured", properties.get({gj.jstr(props[0]["name"])}).asText());{blank}
        assertThrows(IllegalArgumentException.class, () -> properties.get("not-declared"));
    }}
}}'''


def traceability(plan, cov, gaps):
    """tests-traceability.yml (schemaVersion 2, same shape as the other backends)."""
    entries = {}
    for rule, test in cov:
        entries.setdefault(rule, set()).add(test)
    rules = [{'rule': r, 'source': 'runtime' if r.startswith('runtime:') else 'contract' if ':contract:' in r or r.startswith(('contract:', 'error:')) else 'sparx',
              'status': 'covered', 'tests': sorted(t)} for r, t in sorted(entries.items())]
    rules += [{'rule': r, 'source': 'sparx', 'status': 'uncovered', 'reason': reason} for r, _, reason in sorted(gaps) if r not in entries]
    return {'schemaVersion': 2, 'service': plan['service']['name'], 'covered': sum(1 for r in rules if r['status'] == 'covered'),
            'uncovered': sum(1 for r in rules if r['status'] == 'uncovered'), 'rules': rules}
