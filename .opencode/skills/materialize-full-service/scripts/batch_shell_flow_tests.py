"""JUnit4 + programmatic Mockito tests for the REST/SOAP/SFTP/file flow dialect (payment profile convention, no runner).

Tests are derived from the IR so that every generated assertion is sound by construction: only unconditional top-level
steps are verified; conditional/loop behavior is exercised by the sample responses but never asserted blindly.
"""
import json

import batch_shell_flow as flow
from batch_shell_flow_java import literal

JSON = 'com.fasterxml.jackson.databind'


def _scan(node, found):
    """Collect every {'field': {of,path,as}} value form below node."""
    if isinstance(node, dict):
        spec = node.get('field')
        if isinstance(spec, dict) and 'of' in spec:
            found.append(spec)
        for child in node.values():
            _scan(child, found)
    elif isinstance(node, list):
        for child in node:
            _scan(child, found)
    return found


def _set_path(doc, path, value):
    tokens = []
    for part in path.split('.'):
        name, _, rest = part.partition('[')
        tokens.append(name)
        while rest:
            tokens.append(int(rest.split(']')[0]))
            rest = rest.partition('[')[2]
    cur = doc
    for i, token in enumerate(tokens):
        last = i == len(tokens) - 1
        nxt = None if last else tokens[i + 1]
        if isinstance(token, int):
            while len(cur) <= token:
                cur.append(None)
            if last:
                cur[token] = value
            else:
                if cur[token] is None:
                    cur[token] = [] if isinstance(nxt, int) else {}
                cur = cur[token]
        else:
            if last:
                cur[token] = value
            else:
                cur = cur.setdefault(token, [] if isinstance(nxt, int) else {})


def _merge(a, b):
    if isinstance(a, dict) and isinstance(b, dict):
        for k, v in b.items():
            a[k] = _merge(a[k], v) if k in a else v
        return a
    if isinstance(a, list) and isinstance(b, list):
        for i, v in enumerate(b):
            if i < len(a):
                a[i] = _merge(a[i], v) if a[i] is not None else v
            else:
                a.append(v)
        return a
    return a


SAMPLE = {'string': 'v', 'integer': 1, 'decimal': 1.5, 'boolean': True}


class TestRenderer:
    def __init__(self, plan, batch):
        self.plan, self.batch = plan, batch
        values = plan['templateParameters']
        self.package, self.impl = values['BASE_PACKAGE'], values['SERVICE_INTERFACE'] + 'Impl'
        self.rest_class = values['REST_CLIENT_CLASS']
        self.fields = {p['key']: p['field'] for p in batch['properties']}
        self.out = batch['outcomes']
        self.steps = list(flow.all_steps(batch))
        self.vars = {v['name']: v for v in batch.get('variables', [])}

    # ---- property roles --------------------------------------------------------------------------
    def props_in(self, node, found):
        if isinstance(node, dict):
            if 'property' in node and isinstance(node['property'], str):
                found.append(node['property'])
            for child in node.values():
                self.props_in(child, found)
        elif isinstance(node, list):
            for child in node:
                self.props_in(child, found)
        elif isinstance(node, str) and node in self.fields:
            found.append(node)
        return found

    def roles(self):
        roles = {}

        def mark(keys, role, rank):
            for key in keys:
                if key in self.fields and roles.get(key, ('', 9))[1] > rank:
                    roles[key] = (role, rank)
        for s in self.steps:
            k = s['kind']
            if k in ('open-file', 'result-file'):
                mark(self.props_in(s['separator'], []), 'sep', 0)
                mark(self.props_in(s['directory'], []), 'dir', 2)
            elif k == 'rest-call':
                mark(self.props_in(s['url'], []), 'url', 1)
            elif k in ('put-file', 'read-value-file', 'download', 'upload'):
                mark(self.props_in(s.get('localDirectory'), []), 'dir', 2)
                mark(self.props_in(s.get('remoteDirectory'), []), 'remote', 3)
        return {k: v[0] for k, v in roles.items()}

    def prop_value(self, key, role):
        return {'sep': '"|"', 'url': literal('http://localhost/' + key), 'dir': 'tmp.getPath() + java.io.File.separator',
                'remote': '"/remote/"'}.get(role, '"test"')

    # ---- sample responses -----------------------------------------------------------------------
    def items_for(self, var):
        item_a, item_b = {}, {}
        for s in self.steps:
            if s['kind'] != 'for-each' or s.get('list') != var or 'item' not in s:
                continue
            name = s['item']
            for spec in _scan(s['steps'], []):
                if spec['of'] == name:
                    _set_path(item_a, spec['path'], SAMPLE[spec['as']])
                    _set_path(item_b, spec['path'], SAMPLE[spec['as']])
            for inner in flow.walk(s['steps']):
                cond = inner.get('condition') if inner['kind'] == 'if' else None
                left = cond and cond['left'].get('field')
                if left and left['of'] == name and cond['op'] != 'present':
                    right = cond['right']
                    other = right + 'x' if isinstance(right, str) else right + 1 if not isinstance(right, bool) else not right
                    _set_path(item_a, left['path'], right)
                    _set_path(item_b, left['path'], other)
        return [item_a, item_b]

    def response(self, step):
        doc = {}
        for e in step.get('extract', ()):
            if e['as'] == 'list':
                value = self.items_for(e['target'])
            elif e['as'] == 'json':
                value = {}
            else:
                value = SAMPLE[e['as']]
            _set_path(doc, e['path'], value)
        size = step['success'].get('arraySizeGreaterThan')
        if size:
            holder = {}
            _set_path(holder, size['path'], [{} for _ in range(size['value'] + 1)])
            doc = _merge(doc, holder)
        return doc

    def stubs(self):
        merged = {}
        for s in self.steps:
            if s['kind'] != 'rest-call':
                continue
            key = (s['method'], self.url_key(s['url']))
            entry = merged.setdefault(key, {'doc': {}, 'statuses': set()})
            entry['doc'] = _merge(entry['doc'], self.response(s))
            entry['statuses'] |= set(s['success']['status'])
        return merged

    # ---- Java ---------------------------------------------------------------------------------------
    @staticmethod
    def url_key(url):
        return url if isinstance(url, str) else '*'

    def url_expr(self, key):
        return 'anyString()' if key == '*' else f'eq(externalProperties.{self.fields[key]})'

    def exchange_matchers(self, method, key, headers='ArgumentMatchers.<String, String>anyMap()'):
        return (f'eq({literal(method)}), {self.url_expr(key)}, ArgumentMatchers.<String, String>anyMap(), {headers}, '
                f'ArgumentMatchers.<{"JsonNode"}>any(), anyInt(), anyInt()')

    def top(self, section):
        return [s for s in section if s['kind'] in ('rest-call', 'result-file', 'soap-decrypt', 'read-value-file')]

    def render(self):
        b, impl, package = self.batch, self.impl, self.package
        roles = self.roles()
        decrypt = [s for s in self.steps if s['kind'] == 'soap-decrypt']
        uses_rest = any(s['kind'] == 'rest-call' for s in self.steps)
        reads = [s for s in self.steps if s['kind'] == 'read-value-file']
        L = []
        add = L.append
        add(f'package {package}.service;')
        add('')
        imports = ['org.apache.http.client.HttpResponseException', 'org.apache.log4j.Appender', 'org.apache.log4j.Logger',
                   'org.apache.log4j.spi.LoggingEvent', 'org.junit.After', 'org.junit.Assert', 'org.junit.Before', 'org.junit.Test',
                   'org.mockito.ArgumentCaptor', 'org.mockito.ArgumentMatchers', 'org.mockito.stubbing.Answer',
                   'org.mockito.invocation.InvocationOnMock', f'{JSON}.JsonNode', f'{JSON}.ObjectMapper',
                   f'{package}.exception.SFTPException', f'{package}.util.Constantes', f'{package}.util.PropertiesExterno',
                   f'{package}.util.SFTPConnectionManager']
        if uses_rest:
            imports.append(f'{package}.client.{self.rest_class}')
        if decrypt:
            imports += ['pe.com.claro.eai.ebs.operaciones.consultaclaves.DesencriptarRequest',
                        'pe.com.claro.eai.ebs.operaciones.consultaclaves.DesencriptarResponse', f'{package}.proxy.EbsConsultaClavesWSService']
        for name in imports:
            add(f'import {name};')
        for name in ('anyInt', 'anyString', 'atLeastOnce', 'doReturn', 'doThrow', 'eq', 'mock', 'spy', 'verify', 'when', 'any'):
            add(f'import static org.mockito.Mockito.{name};')
        add('')
        add(f'public class {impl}Test {{')
        add('  private PropertiesExterno externalProperties = new PropertiesExterno();')
        add(f'  private {impl} service;')
        add('  private Appender appender = mock(Appender.class);')
        add('  private final ObjectMapper mapper = new ObjectMapper();')
        add('  private java.io.File tmp;')
        if uses_rest:
            add(f'  private {self.rest_class} restClient = mock({self.rest_class}.class);')
        if decrypt:
            add('  private EbsConsultaClavesWSService proxy = mock(EbsConsultaClavesWSService.class);')
        for c in b['connections']:
            add(f'  private SFTPConnectionManager conn_{c["id"]} = mock(SFTPConnectionManager.class);')
        add('')
        add('  private static void inject(Object target, String name, Object value) throws Exception {')
        add('    java.lang.reflect.Field field = target.getClass().getDeclaredField(name);')
        add('    field.setAccessible(true);')
        add('    field.set(target, value);')
        add('  }')
        add('')
        add('  private static int contarArchivos(java.io.File carpeta) {')
        add('    int total = 0;')
        add('    java.io.File[] hijos = carpeta.listFiles();')
        add('    for (int i = 0; hijos != null && i < hijos.length; i++) {')
        add('      total += hijos[i].isDirectory() ? contarArchivos(hijos[i]) : 1;')
        add('    }')
        add('    return total;')
        add('  }')
        add('')
        add('  private static void borrar(java.io.File carpeta) {')
        add('    java.io.File[] hijos = carpeta.listFiles();')
        add('    for (int i = 0; hijos != null && i < hijos.length; i++) {')
        add('      borrar(hijos[i]);')
        add('    }')
        add('    carpeta.delete();')
        add('  }')
        add('')
        add('  private static Answer<String> descargaConContenido(final String contenido) {')
        add('    return new Answer<String>() {')
        add('      @Override')
        add('      public String answer(InvocationOnMock invocacion) throws Throwable {')
        add('        String ruta = invocacion.<String>getArgument(2) + invocacion.<String>getArgument(1);')
        add('        new java.io.File(invocacion.<String>getArgument(2)).mkdirs();')
        add('        java.nio.file.Files.write(java.nio.file.Paths.get(ruta), contenido.getBytes(java.nio.charset.StandardCharsets.UTF_8));')
        add('        return Constantes.SUCCESS;')
        add('      }')
        add('    };')
        add('  }')
        add('')
        add('  @Before')
        add('  public void setUp() throws Exception {')
        add('    tmp = java.nio.file.Files.createTempDirectory("batch-test").toFile();')
        for group in ('idf0', 'idf1', 'idt1', 'idt2', 'idt3'):
            add(f'    externalProperties.{group}Codigo = "{group}_code";')
            add(f'    externalProperties.{group}Mensaje = "{group}_message";')
        add('    externalProperties.restConnectTimeoutMs = "1000";')
        add('    externalProperties.restReadTimeoutMs = "1000";')
        add('    externalProperties.propCodigoAplicacion = "APP";')
        for p in b['properties']:
            add(f'    externalProperties.{p["field"]} = {self.prop_value(p["key"], roles.get(p["key"]))};')
        add(f'    {impl} target = new {impl}();')
        add('    inject(target, "externalProperties", externalProperties);')
        if uses_rest:
            add('    inject(target, "restClient", restClient);')
        if decrypt:
            add('    inject(target, "ebsConsultaClavesWSService", proxy);')
        add('    service = spy(target);')
        add('    service.setClock(java.time.Clock.fixed(java.time.Instant.parse("2026-11-15T10:00:00Z"), java.time.ZoneOffset.UTC));')
        add(f'    Logger.getLogger({impl}.class).addAppender(appender);')
        for c in b['connections']:
            n = 'conn_' + c['id']
            add(f'    doReturn({n}).when(service).crearConexion{c["id"]}(anyString(), any());')
            add(f'    when({n}.listarArchivos(anyString(), anyString(), anyString())).thenReturn(java.util.Arrays.asList("file"));')
            add(f'    when({n}.listarArchivosPorNombreFecha(anyString(), anyString(), anyString())).thenReturn(java.util.Arrays.asList("file"));')
            if reads:
                add(f'    when({n}.obtenerArchivo(anyString(), anyString(), anyString())).thenAnswer(descargaConContenido("05"));')
            else:
                add(f'    when({n}.obtenerArchivo(anyString(), anyString(), anyString())).thenReturn(Constantes.SUCCESS);')
            add(f'    when({n}.enviarArchivo(anyString(), anyString(), anyString())).thenReturn(true);')
        if decrypt:
            add('    DesencriptarResponse respuesta = mock(DesencriptarResponse.class);')
            add('    when(respuesta.getCodigoResultado()).thenReturn(Constantes.WS_EXITO);')
            add('    when(respuesta.getUsuarioAplicacion()).thenReturn("u");')
            add('    when(respuesta.getClave()).thenReturn("k");')
            add('    when(proxy.desencriptar(anyString(), any(DesencriptarRequest.class))).thenReturn(respuesta);')
        for (method, key), entry in sorted(self.stubs().items(), key=lambda kv: (kv[0][1] != '*', kv[0])):
            m = self.exchange_matchers(method, key)
            if 200 in entry['statuses']:
                add(f'    doReturn(mapper.readTree({literal(json.dumps(entry["doc"]))})).when(restClient).exchange({m});')
            else:
                add(f'    doThrow(new HttpResponseException({sorted(entry["statuses"])[0]}, "Respuesta esperada")).when(restClient).exchange({m});')
        add('  }')
        add('')
        add('  @After')
        add('  public void tearDown() {')
        add(f'    Logger.getLogger({impl}.class).removeAppender(appender);')
        add('    borrar(tmp);')
        add('  }')
        add('')
        add('  private boolean logContains(String texto) {')
        add('    ArgumentCaptor<LoggingEvent> logs = ArgumentCaptor.forClass(LoggingEvent.class);')
        add('    verify(appender, atLeastOnce()).doAppend(logs.capture());')
        add('    for (LoggingEvent event : logs.getAllValues()) {')
        add('      if (event.getRenderedMessage().contains(texto)) {')
        add('        return true;')
        add('      }')
        add('    }')
        add('    return false;')
        add('  }')
        add('')
        add('  private void assertOutcome(String code) {')
        add('    Assert.assertTrue(code, logContains(code));')
        add('  }')
        add('')
        final_results = [s for s in b.get('finalSteps', []) if s['kind'] == 'result-file']
        # 1. successful flow
        add('  @Test')
        add('  @SuppressWarnings("unchecked")')
        add('  public void run_cuandoFlujoExitoso_debeEjecutarLosPasosDeclarados() throws Exception {')
        add('    service.run("[idTx=test]", "test");')
        add(f'    assertOutcome(externalProperties.{self.out["success"]}Codigo);')
        for s in self.top(b['steps']) + self.top(b.get('finalSteps', [])):
            if s['kind'] == 'rest-call':
                headers = 'ArgumentMatchers.<String, String>anyMap()'
                check = None
                for h in s.get('headers', ()):
                    v = h['value'].get('variable')
                    if v in self.vars and self.vars[v].get('secret'):
                        for d in decrypt:
                            for out_key, name in d['outputs'].items():
                                if name == v:
                                    check = (h['name'], 'u' if out_key == 'userApp' else 'k')
                if check:
                    add('    ArgumentCaptor<java.util.Map> headers_' + s['id'] + ' = ArgumentCaptor.forClass(java.util.Map.class);')
                    headers = f'headers_{s["id"]}.capture()'
                add(f'    verify(restClient, atLeastOnce()).exchange({self.exchange_matchers(s["method"], self.url_key(s["url"]), headers)});')
                if check:
                    add(f'    Assert.assertEquals("{check[1]}", headers_{s["id"]}.getValue().get({literal(check[0])}));')
            elif s['kind'] == 'soap-decrypt':
                add('    verify(proxy, atLeastOnce()).desencriptar(anyString(), any(DesencriptarRequest.class));')
        if final_results:
            add('    Assert.assertTrue(contarArchivos(tmp) > 0);')
        add('  }')
        add('')
        # 2. failure of unconditional top-level steps with fail-outcome
        for s in self.top(b['steps']):
            policy = s.get('onFailure')
            if s['kind'] == 'rest-call':
                add('  @Test')
                add(f'  public void run_falla_{s["id"]}_{"noPropagaYContinua" if policy != "fail-outcome" else "terminaConFalloGeneral"}() throws Exception {{')
                add(f'    doThrow(new HttpResponseException(500, "error")).when(restClient).exchange({self.exchange_matchers(s["method"], self.url_key(s["url"]))});')
                add('    service.run("[idTx=test]", "test");')
                if policy == 'fail-outcome':
                    add(f'    assertOutcome(externalProperties.{self.out["generalFailure"]}Codigo);')
                    if final_results:
                        add('    Assert.assertTrue(contarArchivos(tmp) > 0);')
                else:
                    add(f'    Assert.assertTrue(logContains("Paso {s["id"]} fallido"));')
                add('  }')
                add('')
            elif s['kind'] == 'soap-decrypt' and s['onFailure'] == 'fail-outcome':
                add('  @Test')
                add(f'  public void run_falla_{s["id"]}_terminaConFalloGeneral() throws Exception {{')
                add('    doThrow(new IllegalStateException("fallo")).when(proxy).desencriptar(anyString(), any(DesencriptarRequest.class));')
                add('    service.run("[idTx=test]", "test");')
                add(f'    assertOutcome(externalProperties.{self.out["generalFailure"]}Codigo);')
                add('  }')
                add('')
            elif s['kind'] == 'read-value-file':
                add('  @Test')
                add(f'  public void run_falla_{s["id"]}_usaValorAlternativo() throws Exception {{')
                for c in b['connections']:
                    if c['id'] == s['connection']:
                        add(f'    doReturn("ERROR: test").when(conn_{c["id"]}).obtenerArchivo(anyString(), anyString(), anyString());')
                add('    service.run("[idTx=test]", "test");')
                add(f'    Assert.assertTrue(logContains("Lectura de archivo fallida en {s["id"]}"));')
                add('  }')
                add('')
        # 3. deterministic helpers
        for s in self.steps:
            if s['kind'] != 'compute-date':
                continue
            if s['op'] == 'cutoff':
                fmt = s['format']
                today, third = ('2026-11-15', '2026-11-03') if fmt == 'yyyy-MM-dd' else ('20261115', '20261103')
                add('  @Test')
                add(f'  public void helper_{s["id"]}_fechaCorteUsaMesActualYDiaDelArchivo() {{')
                add(f'    Assert.assertEquals("{third}", service.fechaCorte("03", "{fmt}"));')
                add(f'    Assert.assertEquals("{third}", service.fechaCorte("3", "{fmt}"));')
                add(f'    Assert.assertEquals("{today}", service.fechaCorte("99", "{fmt}"));')
                add(f'    Assert.assertEquals("{today}", service.fechaCorte(null, "{fmt}"));')
                add('  }')
                add('')
            elif s['op'] == 'period':
                days = s['previousMonthDays']
                args = ', '.join(str(d) for d in days)
                inside = min(days)
                outside = next(d for d in range(1, 29) if d not in days)
                add('  @Test')
                add(f'  public void helper_{s["id"]}_periodoRetrocedeUnMesSoloEnLosDiasDeclarados() {{')
                add(f'    Assert.assertEquals("202512", {impl}.periodo("2026-01-{inside:02d}", {args}));')
                add(f'    Assert.assertEquals("202610", {impl}.periodo("2026-11-{inside:02d}", {args}));')
                add(f'    Assert.assertEquals("202611", {impl}.periodo("2026-11-{outside:02d}", {args}));')
                if 'dayTarget' in s:
                    add(f'    Assert.assertEquals("03", {impl}.dia("2026-11-03"));')
                add('  }')
                add('')
        text = '\n'.join(L)
        helpers = []
        if any('leftpad' in repr(s) for s in self.steps):
            helpers += ['  @Test', '  public void helper_rellenarIzquierda_completaConElPrefijoDeclarado() {',
                        f'    Assert.assertEquals("00007", {impl}.rellenarIzquierda(Integer.valueOf(7), 5, \'0\'));',
                        f'    Assert.assertEquals("", {impl}.rellenarIzquierda(null, 5, \'0\'));', '  }', '']
        if any(s['kind'] in ('write-record', 'result-file') for s in self.steps):
            helpers += ['  @Test', '  public void helper_registro_unePorSeparadorYNulosSonVacios() {',
                        f'    Assert.assertEquals("a||1.50|", {impl}.registro("|", "a", null, new java.math.BigDecimal("1.50"), ""));', '  }', '']
        return text + '\n' + '\n'.join(helpers) + '}\n'


def test_source(plan, batch):
    return TestRenderer(plan, batch).render()
