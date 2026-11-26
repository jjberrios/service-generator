"""Java 8 rendering of the closed REST/SOAP/SFTP/text-file flow dialect (payment profile). Pure functions.

Everything is derived from the validated IR (`batch_shell_flow`); the REST transport, SOAP proxy and SFTP session manager
are the archetype template classes (never reimplemented here).
"""
import json

import batch_shell_flow as flow

JSON_PKG = 'com.fasterxml.jackson.databind'
NL = 'System.lineSeparator()'


def literal(value):
    return json.dumps(value, ensure_ascii=True)


def char_literal(ch):
    if ch in ("'", '\\'):
        return "'\\" + ch + "'"
    return "'" + ch + "'" if ch.isascii() and ch.isprintable() else "'\\u%04x'" % ord(ch)


# ---- static helpers emitted only when the rendered body calls them -------------------------------------
HELPERS = [
    ('detalleFallo', ['  private static String detalleFallo(Exception ex) {',
                      '    if (ex instanceof HttpResponseException) {',
                      '      return "HTTP " + ((HttpResponseException) ex).getStatusCode();', '    }',
                      '    return ex.getClass().getSimpleName();', '  }']),
    ('texto', ['  static String texto(Object... partes) {', '    StringBuilder out = new StringBuilder();',
               '    for (Object parte : partes) {', '      out.append(valorTexto(parte) == null ? "" : valorTexto(parte));', '    }',
               '    return out.toString();', '  }']),
    ('valorTexto', ['  static String valorTexto(Object valor) {', '    if (valor == null) {', '      return null;', '    }',
                    '    return valor instanceof java.math.BigDecimal ? ((java.math.BigDecimal) valor).toPlainString() : valor.toString();', '  }']),
    ('rellenarIzquierda', ['  static String rellenarIzquierda(Object valor, int ancho, char relleno) {',
                           '    if (valorTexto(valor) == null) {', '      return "";', '    }',
                           '    StringBuilder out = new StringBuilder(valorTexto(valor));',
                           '    while (out.length() < ancho) {', '      out.insert(0, relleno);', '    }', '    return out.toString();', '  }']),
    ('presente', ['  static boolean presente(Object valor) {',
                  '    return valor != null && !(valor instanceof String && ((String) valor).trim().isEmpty());', '  }']),
    ('registro', ['  static String registro(String separador, Object... campos) {', '    StringBuilder out = new StringBuilder();',
                  '    for (int i = 0; i < campos.length; i++) {', '      if (i > 0) {', '        out.append(separador);', '      }',
                  '      out.append(texto(campos[i]));', '    }', '    return out.toString();', '  }']),
    ('positivo', ['  private static int positivo(String valor) {', '    int numero = Integer.parseInt(valor.trim());',
                  '    if (numero <= 0) {', '      throw new IllegalArgumentException("Valor numerico debe ser positivo");', '    }',
                  '    return numero;', '  }']),
    ('nodo', ['  static JsonNode nodo(JsonNode raiz, String ruta) {', '    JsonNode actual = raiz;',
              '    for (String parte : ruta.split("\\\\.")) {',
              '      if (actual == null || actual.isNull() || actual.isMissingNode()) {', '        return null;', '      }',
              '      int corchete = parte.indexOf(\'[\');',
              '      actual = actual.path(corchete < 0 ? parte : parte.substring(0, corchete));',
              '      while (corchete >= 0) {', '        int cierre = parte.indexOf(\']\', corchete);',
              '        actual = actual.path(Integer.parseInt(parte.substring(corchete + 1, cierre)));',
              '        corchete = parte.indexOf(\'[\', cierre);', '      }', '    }',
              '    return actual == null || actual.isNull() || actual.isMissingNode() ? null : actual;', '  }']),
    ('comoTexto', ['  private static String comoTexto(JsonNode nodo) {', '    return nodo == null ? null : nodo.asText();', '  }']),
    ('comoEntero', ['  private static Integer comoEntero(JsonNode nodo) {', '    if (nodo == null) {', '      return null;', '    }',
                    '    return nodo.isNumber() ? Integer.valueOf(nodo.asInt()) : Integer.valueOf(nodo.asText().trim());', '  }']),
    ('comoDecimal', ['  private static java.math.BigDecimal comoDecimal(JsonNode nodo) {', '    return nodo == null ? null : new java.math.BigDecimal(nodo.asText().trim());', '  }']),
    ('comoBooleano', ['  private static Boolean comoBooleano(JsonNode nodo) {', '    return nodo == null ? null : Boolean.valueOf(nodo.asBoolean());', '  }']),
    ('comoLista', ['  private static JsonNode comoLista(JsonNode nodo) {', '    if (nodo == null || !nodo.isArray()) {',
                   '      throw new IllegalStateException("Se esperaba una lista en la respuesta");', '    }', '    return nodo;', '  }']),
    ('jsonTexto', ['  private static String jsonTexto(JsonNode raiz, String ruta) {', '    return comoTexto(nodo(raiz, ruta));', '  }']),
    ('jsonEntero', ['  private static Integer jsonEntero(JsonNode raiz, String ruta) {', '    return comoEntero(nodo(raiz, ruta));', '  }']),
    ('jsonDecimal', ['  private static java.math.BigDecimal jsonDecimal(JsonNode raiz, String ruta) {', '    return comoDecimal(nodo(raiz, ruta));', '  }']),
    ('jsonBooleano', ['  private static Boolean jsonBooleano(JsonNode raiz, String ruta) {', '    return comoBooleano(nodo(raiz, ruta));', '  }']),
    ('elementos', ['  private static Iterable<JsonNode> elementos(JsonNode lista) {', '    if (lista == null || !lista.isArray()) {',
                   '      return java.util.Collections.<JsonNode>emptyList();', '    }', '    return lista;', '  }']),
    ('valorJson', ['  private static JsonNode valorJson(Object valor) {', '    if (valor == null) {',
                   f'      return {JSON_PKG}.node.NullNode.getInstance();', '    }', '    if (valor instanceof Integer) {',
                   f'      return {JSON_PKG}.node.IntNode.valueOf(((Integer) valor).intValue());', '    }',
                   '    if (valor instanceof java.math.BigDecimal) {',
                   f'      return {JSON_PKG}.node.DecimalNode.valueOf((java.math.BigDecimal) valor);', '    }',
                   '    if (valor instanceof Boolean) {', f'      return {JSON_PKG}.node.BooleanNode.valueOf(((Boolean) valor).booleanValue());', '    }',
                   f'    return {JSON_PKG}.node.TextNode.valueOf(valor.toString());', '  }']),
    ('adjuntar', ['  private static void adjuntar(' + JSON_PKG + '.node.ArrayNode lista, boolean disponible, java.io.File archivo, String envoltorio,',
                  '      String campoNombre, String campoContenido) throws java.io.IOException {', '    if (!disponible) {', '      return;', '    }',
                  f'    {JSON_PKG}.node.ObjectNode item = {JSON_PKG}.node.JsonNodeFactory.instance.objectNode();',
                  f'    {JSON_PKG}.node.ObjectNode destino = envoltorio == null ? item : item.putObject(envoltorio);',
                  '    destino.put(campoNombre, archivo.getName());',
                  '    destino.put(campoContenido, java.util.Base64.getEncoder().encodeToString(java.nio.file.Files.readAllBytes(archivo.toPath())));',
                  '    lista.add(item);', '  }']),
    ('leerValor', ['  private static String leerValor(String ruta) throws java.io.IOException {',
                   '    String contenido = new String(java.nio.file.Files.readAllBytes(new java.io.File(ruta).toPath()), java.nio.charset.StandardCharsets.UTF_8);',
                   '    String valor = contenido.split("\\\\r?\\\\n", -1)[0].trim();', '    if (valor.isEmpty()) {',
                   '      throw new java.io.IOException("Archivo sin valor");', '    }', '    return valor;', '  }']),
    ('cerrarSilencio', ['  private static void cerrarSilencio(java.io.Writer escritor) {', '    if (escritor != null) {', '      try {',
                        '        escritor.close();', '      } catch (java.io.IOException ignorado) {', '        // el archivo queda sin marcar como disponible',
                        '      }', '    }', '  }']),
    ('ahora', ['  private String ahora(String formato) {',
               '    return new java.text.SimpleDateFormat(formato).format(new java.util.Date(clock.millis()));', '  }']),
    ('fechaCorte', ['  String fechaCorte(String dia, String formato) {', '    java.time.LocalDate hoy = java.time.LocalDate.now(clock);',
                    '    java.time.LocalDate fecha = hoy;', '    try {', '      int numero = Integer.parseInt(dia.trim());',
                    '      if (java.time.YearMonth.from(hoy).isValidDay(numero)) {', '        fecha = hoy.withDayOfMonth(numero);', '      }',
                    '    } catch (RuntimeException invalido) {', '      fecha = hoy;', '    }',
                    '    return fecha.format(java.time.format.DateTimeFormatter.ofPattern(formato));', '  }']),
    ('reformatear', ['  static String reformatear(String fechaIso, String formato) {',
                     '    return java.time.LocalDate.parse(fechaIso).format(java.time.format.DateTimeFormatter.ofPattern(formato));', '  }']),
    ('periodo', ['  static String periodo(String fechaIso, Integer... diasMesAnterior) {', '    java.time.LocalDate fecha = java.time.LocalDate.parse(fechaIso);',
                 '    if (java.util.Arrays.asList(diasMesAnterior).contains(Integer.valueOf(fecha.getDayOfMonth()))) {',
                 '      fecha = fecha.minusMonths(1);', '    }', '    return fecha.format(java.time.format.DateTimeFormatter.ofPattern("yyyyMM"));', '  }']),
    ('dia', ['  static String dia(String fechaIso) {',
             '    return String.format("%02d", Integer.valueOf(java.time.LocalDate.parse(fechaIso).getDayOfMonth()));', '  }']),
]


class Renderer:
    def __init__(self, plan, batch):
        self.plan, self.batch = plan, batch
        values = plan['templateParameters']
        self.package, self.interface = values['BASE_PACKAGE'], values['SERVICE_INTERFACE']
        self.rest_class = values['REST_CLIENT_CLASS']
        self.fields = {p['key']: p['field'] for p in batch['properties']}
        self.out = batch['outcomes']
        self.vars = {v['name']: v for v in batch.get('variables', [])}
        self.steps = list(flow.all_steps(batch))
        self.conns = {c['id']: c for c in batch['connections']}
        self.files = [s['id'] for s in self.steps if s['kind'] in ('open-file', 'result-file')]
        self.final = False
        self.lines = []
        self.item = None
        self.json_items = {}

    # ---- values -----------------------------------------------------------------------------------
    def prop(self, key):
        return 'externalProperties.' + self.fields[key]

    def jx(self, v):
        form, arg = next(iter(v.items()))
        if form == 'literal':
            if isinstance(arg, bool):
                return f'Boolean.valueOf({str(arg).lower()})'
            return f'Integer.valueOf({arg})' if isinstance(arg, int) else literal(arg)
        if form == 'property':
            return self.prop(arg)
        if form == 'variable':
            return 'v_' + arg
        if form == 'field':
            of = 'v_' + arg['of'] if arg['of'] in self.vars else 'it_' + arg['of']
            reader = {'string': 'jsonTexto', 'integer': 'jsonEntero', 'decimal': 'jsonDecimal', 'boolean': 'jsonBooleano'}[arg['as']]
            return f'{reader}({of}, {literal(arg["path"])})'
        if form == 'concat':
            return 'texto(' + ', '.join(self.jx(p) for p in arg) + ')'
        if form == 'leftpad':
            return f'rellenarIzquierda({self.jx(arg["value"])}, {arg["width"]}, {char_literal(arg["pad"])})'
        if form == 'now':
            return f'ahora({literal(arg)})'
        raise ValueError('batch: unsupported value form ' + form)

    def pv(self, v):
        return self.jx(v) if isinstance(v, dict) else self.prop(v)

    def vtype(self, v):
        form, arg = next(iter(v.items()))
        return {'literal': lambda: 'boolean' if isinstance(arg, bool) else 'integer' if isinstance(arg, int) else 'string',
                'property': lambda: 'string', 'variable': lambda: self.vars[arg]['type'], 'field': lambda: arg['as'],
                'concat': lambda: 'string', 'leftpad': lambda: 'string', 'now': lambda: 'string'}[form]()

    def cond(self, c):
        left = self.jx(c['left'])
        if c['op'] == 'present':
            return f'presente({left})'
        kind, right = self.vtype(c['left']), c['right']
        if kind == 'string':
            expr = f'{literal(right)}.equals({left})'
        elif kind == 'integer':
            expr = f'Integer.valueOf({right}).equals({left})'
        else:
            expr = f'Boolean.valueOf({str(right).lower()}).equals({left})'
        return expr if c['op'] == 'equals' else '!' + expr

    # ---- emission -----------------------------------------------------------------------------------
    def emit(self, level, text):
        self.lines.append('  ' * level + text)

    def sftp_fail(self):
        return ('new SFTPException(' + f'externalProperties.{self.out["sftpFailure"]}Codigo, '
                f'externalProperties.{self.out["sftpFailure"]}Mensaje, "")')

    def wrap(self, step, level, body):
        policy = 'continue' if self.final else step.get('onFailure', 'fail-outcome')
        if policy == 'fail-outcome':
            body(level)
            return
        self.emit(level, 'try {')
        body(level + 1)
        self.emit(level, '} catch (Exception ex) {')
        self.emit(level + 1, f'logger.error(msjTrx + "Paso {step["id"]} fallido ({policy}): " + detalleFallo(ex));')
        if policy == 'next-item':
            self.emit(level + 1, 'continue;')
        self.emit(level, '}')

    def need_conn(self, level, name):
        self.emit(level, f'if (batchConn_{name} == null) {{')
        self.emit(level + 1, f'throw {self.sftp_fail()};')
        self.emit(level, '}')

    def section(self, steps, level):
        for step in steps:
            self.emit(level, '// Sparx step: ' + step['id'])
            self.emit(level, f'stage = {literal(step["id"])};')
            getattr(self, 's_' + step['kind'].replace('-', '_'))(step, level)

    # ---- step kinds ---------------------------------------------------------------------------------
    def s_connect(self, step, level):
        name = step['connection']
        tx = 'v_' + self.conns[name]['idTransaccion'] if 'idTransaccion' in self.conns[name] else 'msjTrx'
        self.wrap(step, level, lambda l: self.emit(l, f'batchConn_{name} = crearConexion{name}(msjTrx, {tx});'))

    def s_disconnect(self, step, level):
        name = step['connection']

        def body(l):
            self.emit(l, f'if (batchConn_{name} != null) {{')
            self.emit(l + 1, f'batchConn_{name}.disconnect();')
            self.emit(l + 1, f'batchConn_{name} = null;')
            self.emit(l, '}')
        self.wrap(step, level, body)

    def s_list_mtime(self, step, level):
        method = 'listarArchivos' if step['kind'] == 'list-mtime' else 'listarArchivosPorNombreFecha'
        name, var = step['connection'], 'batchList_' + step['id']
        self.need_conn(level, name)
        args = ', '.join(self.prop(step[k]) for k in ('remoteDirectory', 'date', 'dateFormat'))
        self.emit(level, f'{var} = batchConn_{name}.{method}({args});')
        condition = f'{var} == null' + (f' || {var}.isEmpty()' if step['emptyPolicy'] == 'abort' else '')
        self.emit(level, f'if ({condition}) {{')
        self.emit(level + 1, f'throw {self.sftp_fail()};')
        self.emit(level, '}')

    s_list_name = s_list_mtime

    def s_for_each(self, step, level):
        if 'item' in step:
            self.emit(level, f'for (JsonNode it_{step["item"]} : elementos(v_{step["list"]})) {{')
            saved, self.item = self.item, None
        else:
            element = 'batchItem_' + step['id']
            self.emit(level, f'for (String {element} : batchList_{step["list"]}) {{')
            saved, self.item = self.item, element
        self.section(step['steps'], level + 1)
        self.item = saved
        self.emit(level, '}')

    def s_download(self, step, level):
        name = step['connection']
        filename = self.item if step['filename'] == '$item' else self.prop(step['filename'])
        self.need_conn(level, name)
        if step['kind'] == 'download':
            args = ', '.join((self.prop(step['remoteDirectory']), filename, self.prop(step['localDirectory'])))
            self.emit(level, f'if (!Constantes.SUCCESS.equals(batchConn_{name}.obtenerArchivo({args}))) {{')
        else:
            args = ', '.join((self.prop(step['localDirectory']) + ' + ' + filename, self.prop(step['remoteDirectory']), filename))
            self.emit(level, f'if (!batchConn_{name}.enviarArchivo({args})) {{')
        self.emit(level + 1, f'throw {self.sftp_fail()};')
        self.emit(level, '}')

    s_upload = s_download

    def s_assign(self, step, level):
        self.wrap(step, level, lambda l: self.emit(l, f'v_{step["target"]} = {self.jx(step["value"])};'))

    def s_if(self, step, level):
        def body(l):
            self.emit(l, f'if ({self.cond(step["condition"])}) {{')
            self.section(step['then'], l + 1)
            if 'else' in step:
                self.emit(l, '} else {')
                self.section(step['else'], l + 1)
            self.emit(l, '}')
        self.wrap(step, level, body)

    def s_compute_date(self, step, level):
        self.wrap(step, level, lambda l: self.compute_date(step, l))

    def compute_date(self, step, level):
        op, target = step['op'], 'v_' + step['target']
        if op == 'now':
            self.emit(level, f'{target} = ahora({literal(step["format"])});')
        elif op == 'cutoff':
            self.emit(level, f'{target} = fechaCorte(v_{step["dayVariable"]}, {literal(step["format"])});')
        elif op == 'reformat':
            self.emit(level, f'{target} = reformatear(v_{step["source"]}, {literal(step["format"])});')
        else:
            days = ', '.join(str(d) for d in step['previousMonthDays'])
            self.emit(level, f'{target} = periodo(v_{step["source"]}, {days});')
            if 'dayTarget' in step:
                self.emit(level, f'v_{step["dayTarget"]} = dia(v_{step["source"]});')

    def s_soap_decrypt(self, step, level):
        def body(l):
            self.emit(l, 'DesencriptarResponse credenciales_' + step['id'] + ' = desencriptarCredenciales('
                      + f'{self.jx(step["idTransaccion"])}, {self.prop(step["encryptedUser"])}, {self.prop(step["encryptedPassword"])});')
            if 'userApp' in step['outputs']:
                self.emit(l, f'v_{step["outputs"]["userApp"]} = credenciales_{step["id"]}.getUsuarioAplicacion();')
            if 'userKey' in step['outputs']:
                self.emit(l, f'v_{step["outputs"]["userKey"]} = credenciales_{step["id"]}.getClave();')
        self.wrap(step, level, body)

    def build_node(self, node, level, name):
        """Emit statements building a JsonNode into the local `name`; returns nothing."""
        form, arg = next(iter(node.items()))
        base = f'{JSON_PKG}.node.JsonNodeFactory.instance'
        if form == 'object':
            self.emit(level, f'{JSON_PKG}.node.ObjectNode {name} = {base}.objectNode();')
            for index, entry in enumerate(arg):
                child = f'{name}_{index}'
                if next(iter(entry['value'])) in ('object', 'array', 'attachments'):
                    self.build_node(entry['value'], level, child)
                    self.emit(level, f'{name}.set({literal(entry["name"])}, {child});')
                else:
                    self.emit(level, f'{name}.set({literal(entry["name"])}, valorJson({self.jx(entry["value"])}));')
        elif form == 'array':
            self.emit(level, f'{JSON_PKG}.node.ArrayNode {name} = {base}.arrayNode();')
            for index, item in enumerate(arg):
                child = f'{name}_{index}'
                if next(iter(item)) in ('object', 'array', 'attachments'):
                    self.build_node(item, level, child)
                    self.emit(level, f'{name}.add({child});')
                else:
                    self.emit(level, f'{name}.add(valorJson({self.jx(item)}));')
        else:
            self.emit(level, f'{JSON_PKG}.node.ArrayNode {name} = {base}.arrayNode();')
            wrapper = literal(arg['wrapper']) if 'wrapper' in arg else 'null'
            for fid in arg['files']:
                self.emit(level, f'adjuntar({name}, a_{fid}, f_{fid}, {wrapper}, {literal(arg["nameField"])}, {literal(arg["contentField"])});')

    def s_rest_call(self, step, level):
        sid = step['id']

        def body(l):
            self.emit(l, f'java.util.Map<String, String> query_{sid} = new java.util.LinkedHashMap<String, String>();')
            for q in step.get('query', ()):
                self.emit(l, f'query_{sid}.put({literal(q["name"])}, valorTexto({self.jx(q["value"])}));')
            self.emit(l, f'java.util.Map<String, String> headers_{sid} = new java.util.LinkedHashMap<String, String>();')
            for h in step.get('headers', ()):
                self.emit(l, f'headers_{sid}.put({literal(h["name"])}, valorTexto({self.jx(h["value"])}));')
            body_node = 'null'
            if 'body' in step:
                node = step['body']
                if next(iter(node)) in ('object', 'array', 'attachments'):
                    self.build_node(node, l, f'body_{sid}')
                    body_node = f'body_{sid}'
                else:
                    body_node = f'valorJson({self.jx(node)})'
            call = (f'restClient.exchange({literal(step["method"])}, {self.pv(step["url"])}, query_{sid}, headers_{sid}, {body_node}, '
                    'positivo(externalProperties.restConnectTimeoutMs), positivo(externalProperties.restReadTimeoutMs))')
            statuses = step['success']['status']
            others = [s for s in statuses if s != 200]
            if others:
                self.emit(l, f'JsonNode response_{sid} = null;')
                self.emit(l, 'try {')
                self.emit(l + 1, f'response_{sid} = {call};')
                self.emit(l, f'}} catch (HttpResponseException hre_{sid}) {{')
                self.emit(l + 1, 'if (' + ' && '.join(f'hre_{sid}.getStatusCode() != {s}' for s in others) + ') {')
                self.emit(l + 2, f'throw hre_{sid};')
                self.emit(l + 1, '}')
                self.emit(l, '}')
            else:
                self.emit(l, f'JsonNode response_{sid} = {call};')
            size = step['success'].get('arraySizeGreaterThan')
            if size:
                self.emit(l, f'JsonNode array_{sid} = nodo(response_{sid}, {literal(size["path"])});')
                self.emit(l, f'if (array_{sid} == null || !array_{sid}.isArray() || array_{sid}.size() <= {size["value"]}) {{')
                self.emit(l + 1, f'throw new IllegalStateException("Condicion de exito no cumplida en {sid}");')
                self.emit(l, '}')
            for e in step.get('extract', ()):
                node = f'nodo(response_{sid}, {literal(e["path"])})'
                conv = {'list': f'comoLista({node})', 'json': node, 'string': f'comoTexto({node})', 'integer': f'comoEntero({node})',
                        'decimal': f'comoDecimal({node})', 'boolean': f'comoBooleano({node})'}[e['as']]
                self.emit(l, f'v_{e["target"]} = {conv};')
        self.wrap(step, level, body)

    def s_read_value_file(self, step, level):
        name = step['connection']
        fb = step['fallback']
        fallback = 'null' if 'none' in fb else literal(fb['literal']) if 'literal' in fb else self.prop(fb['property'])
        local = f'{self.prop(step["localDirectory"])} + {self.prop(step["filename"])}'
        self.emit(level, 'try {')
        self.need_conn(level + 1, name)
        args = ', '.join((self.pv(step['remoteDirectory']), self.prop(step['filename']), self.prop(step['localDirectory'])))
        self.emit(level + 1, f'if (!Constantes.SUCCESS.equals(batchConn_{name}.obtenerArchivo({args}))) {{')
        self.emit(level + 2, f'throw new IllegalStateException("Descarga fallida en {step["id"]}");')
        self.emit(level + 1, '}')
        self.emit(level + 1, f'v_{step["target"]} = leerValor({local});')
        self.emit(level, '} catch (Exception ex) {')
        self.emit(level + 1, f'v_{step["target"]} = {fallback};')
        self.emit(level + 1, f'logger.error(msjTrx + "Lectura de archivo fallida en {step["id"]} (" + detalleFallo(ex) + "), se usa el valor alternativo declarado");')
        self.emit(level, '}')

    def directory(self, step):
        d = step['directory']
        return self.jx(d) if isinstance(d, dict) else self.prop(d)

    def open_target(self, level, sid, step):
        self.emit(level, f'f_{sid} = new java.io.File({self.directory(step)}, {self.jx(step["filename"])});')
        self.emit(level, f'if (f_{sid}.getParentFile() != null) {{')
        self.emit(level + 1, f'f_{sid}.getParentFile().mkdirs();')
        self.emit(level, '}')

    def s_open_file(self, step, level):
        sid = step['id']

        def body(l):
            self.emit(l, f'a_{sid} = false;')
            self.open_target(l, sid, step)
            self.emit(l, f'w_{sid} = new java.io.BufferedWriter(new java.io.OutputStreamWriter(new java.io.FileOutputStream(f_{sid}), '
                         'java.nio.charset.StandardCharsets.UTF_8));')
        self.wrap(step, level, body)

    def record(self, step, sep_of):
        fields = ', '.join(self.jx(f) for f in step['fields'])
        return f'registro({self.pv(self.sep(sep_of))}, new Object[] {{{fields}}})'

    def sep(self, sid):
        return next(s['separator'] for s in self.steps if s['id'] == sid)

    def s_write_record(self, step, level):
        fid = step['file']

        def body(l):
            self.emit(l, f'if (w_{fid} == null) {{')
            self.emit(l + 1, f'throw new IllegalStateException("Archivo {fid} no abierto");')
            self.emit(l, '}')
            self.emit(l, f'w_{fid}.write({self.record(step, fid)});')
            self.emit(l, f'w_{fid}.write({NL});')
            for action in step.get('after', ()):
                form, arg = next(iter(action.items()))
                if form == 'increment':
                    self.emit(l, f'v_{arg} = Integer.valueOf(v_{arg}.intValue() + 1);')
                else:
                    info = self.vars[arg['variable']]
                    value = self.jx(arg['value'])
                    self.emit(l, f'if ({value} == null) {{')
                    self.emit(l + 1, 'throw new IllegalStateException("Acumulador sin valor en ' + step['id'] + '");')
                    self.emit(l, '}')
                    if info['type'] == 'integer':
                        self.emit(l, f'v_{arg["variable"]} = Integer.valueOf(v_{arg["variable"]}.intValue() + {value}.intValue());')
                    else:
                        self.emit(l, f'v_{arg["variable"]} = v_{arg["variable"]}.add({value});')
        self.wrap(step, level, body)

    def s_close_file(self, step, level):
        fid = step['file']

        def body(l):
            self.emit(l, f'if (w_{fid} != null) {{')
            self.emit(l + 1, f'java.io.Writer cierre_{step["id"]} = w_{fid};')
            self.emit(l + 1, f'w_{fid} = null;')
            self.emit(l + 1, f'cierre_{step["id"]}.close();')
            self.emit(l + 1, f'a_{fid} = true;')
            self.emit(l, '}')
        self.wrap(step, level, body)

    def s_result_file(self, step, level):
        sid = step['id']

        def body(l):
            self.emit(l, f'a_{sid} = false;')
            self.open_target(l, sid, step)
            self.emit(l, f'try (java.io.Writer salida_{sid} = new java.io.BufferedWriter(new java.io.OutputStreamWriter('
                         f'new java.io.FileOutputStream(f_{sid}), java.nio.charset.StandardCharsets.UTF_8))) {{')
            self.emit(l + 1, f'salida_{sid}.write({self.record(step, sid)});')
            self.emit(l + 1, f'salida_{sid}.write({NL});')
            self.emit(l, '}')
            self.emit(l, f'a_{sid} = true;')
        self.wrap(step, level, body)

    def s_put_file(self, step, level):
        name = step['connection']

        def body(l):
            self.need_conn(l, name)
            local = f'new java.io.File({self.jx(step["localDirectory"])}, {self.jx(step["filename"])}).getPath()'
            self.emit(l, f'if (!batchConn_{name}.enviarArchivo({local}, {self.jx(step["remoteDirectory"])}, {self.jx(step["filename"])})) {{')
            self.emit(l + 1, f'throw {self.sftp_fail()};')
            self.emit(l, '}')
        self.wrap(step, level, body)

    # ---- class -------------------------------------------------------------------------------------
    def connection_methods(self):
        lines, decrypting = [], False
        for cid, c in self.conns.items():
            port = 'Integer.parseInt(' + self.prop(c['port']) + ')'
            if c['credentialMode'] == 'decrypted-soap':
                decrypting = True
                lines += [f'  protected SFTPConnectionManager crearConexion{cid}(String msjTrx, String idTx) throws Exception {{',
                          f'    DesencriptarResponse credenciales = desencriptarCredenciales(idTx, {self.prop(c["username"])}, {self.prop(c["password"])});',
                          '    try {',
                          f'      return new SFTPConnectionManager(msjTrx, credenciales.getUsuarioAplicacion(), {self.prop(c["host"])}, {port}, credenciales.getClave());',
                          '    } catch (Exception e) {', f'      throw {self.sftp_fail()};', '    }', '  }', '']
            else:
                args = ', '.join((self.prop(c['username']), self.prop(c['host']), port, self.prop(c['password'])))
                lines += [f'  protected SFTPConnectionManager crearConexion{cid}(String msjTrx, String idTx) throws SFTPException {{', '    try {',
                          f'      return new SFTPConnectionManager(msjTrx, {args});', '    } catch (Exception e) {',
                          f'      throw {self.sftp_fail()};', '    }', '  }', '']
        return lines, decrypting

    def render(self):
        b = self.batch
        impl = self.interface + 'Impl'
        uses_rest = any(s['kind'] == 'rest-call' for s in self.steps)
        uses_decrypt = any(s['kind'] == 'soap-decrypt' for s in self.steps)
        conn_lines, conn_decrypt = self.connection_methods()
        uses_decrypt = uses_decrypt or conn_decrypt
        # run() body: main section, failure handlers and the final section (finally)
        self.lines = []
        main_level = 3
        self.final = False
        self.section(b['steps'], main_level)
        main = self.lines
        self.lines = []
        self.final = True
        self.section(b.get('finalSteps', []), 3)
        final = self.lines
        self.final = False
        run = []
        run += [f'    String stage = "";']
        run += ['    try {', *main,
                f'      logger.info(msjTrx + externalProperties.{self.out["success"]}Codigo + " " + externalProperties.{self.out["success"]}Mensaje);']

        def assignments(var):
            out = []
            for item in b.get('failureAssignments', ()):
                value = f'"Proceso detenido: " + stage + " - " + detalleFallo({var})' if item['value'] == {'failureDetail': True} else self.jx(item['value'])
                out.append(f'      v_{item["target"]} = {value};')
            return out
        run += ['    } catch (SFTPException e) {',
                f'      logger.error(msjTrx + externalProperties.{self.out["sftpFailure"]}Codigo + " " + externalProperties.{self.out["sftpFailure"]}Mensaje, e);',
                *assignments('e'), '    } catch (Exception e) {',
                f'      logger.error(msjTrx + externalProperties.{self.out["generalFailure"]}Codigo + " " + externalProperties.{self.out["generalFailure"]}Mensaje, e);',
                *assignments('e'), '    } finally {']
        for fid in self.files:
            run += [f'      cerrarSilencio(w_{fid});', f'      w_{fid} = null;']
        for cid in self.conns:
            run += [f'      if (batchConn_{cid} != null) {{', f'        batchConn_{cid}.disconnect();', f'        batchConn_{cid} = null;', '      }']
        run += [*final]
        for cid in self.conns:
            run += [f'      if (batchConn_{cid} != null) {{', f'        batchConn_{cid}.disconnect();', '      }']
        for fid in self.files:
            run += [f'      cerrarSilencio(w_{fid});']
        run += ['      logger.info(MessageFormat.format(Constantes.TIPO_TOTAL_PROCESO, msjTrx, System.currentTimeMillis() - tiempoInicio));',
                '      logger.info(MessageFormat.format(Constantes.FIN_METODO, msjTrx, nomMetodoActual));', '    }', '  }', '']
        decl = []
        for cid in self.conns:
            decl.append(f'    SFTPConnectionManager batchConn_{cid} = null;')
        for s in self.steps:
            if s['kind'] in ('list-mtime', 'list-name'):
                decl.append(f'    java.util.List<String> batchList_{s["id"]} = null;')
        for v in b.get('variables', ()):
            jt, init = flow.JAVA_TYPE[v['type']], 'null'
            if 'initial' in v:
                x = v['initial']
                init = {'string': literal(x) if isinstance(x, str) else 'null', 'boolean': f'Boolean.valueOf({str(x).lower()})',
                        'integer': f'Integer.valueOf({x})', 'decimal': f'new java.math.BigDecimal({literal(str(x))})'}.get(v['type'], 'null')
            decl.append(f'    {jt} v_{v["name"]} = {init};')
        for fid in self.files:
            decl += [f'    java.io.File f_{fid} = null;', f'    java.io.Writer w_{fid} = null;', f'    boolean a_{fid} = false;']
        head = ['  @Override', '  public void run(String messageTransaction, String idTransaccion) {',
                '    String nomMetodoActual = Thread.currentThread().getStackTrace()[1].getMethodName();',
                '    String msjTrx = messageTransaction + "[" + nomMetodoActual + "] ";',
                '    long tiempoInicio = System.currentTimeMillis();',
                '    logger.info(MessageFormat.format(Constantes.INICIO_METODO, msjTrx, nomMetodoActual));', *decl]
        body_text = '\n'.join(head + run + conn_lines)
        helpers = self.helpers(body_text, conn_decrypt or uses_decrypt)
        imports = ['import java.text.MessageFormat;', 'import org.apache.http.client.HttpResponseException;', 'import org.apache.log4j.Logger;',
                   'import org.springframework.beans.factory.annotation.Autowired;', 'import org.springframework.stereotype.Service;',
                   f'import {JSON_PKG}.JsonNode;']
        if uses_rest:
            imports.append(f'import {self.package}.client.{self.rest_class};')
        if uses_decrypt:
            imports += ['import pe.com.claro.eai.ebs.operaciones.consultaclaves.DesencriptarRequest;',
                        'import pe.com.claro.eai.ebs.operaciones.consultaclaves.DesencriptarResponse;',
                        f'import {self.package}.proxy.EbsConsultaClavesWSService;']
        imports += [f'import {self.package}.exception.SFTPException;', f'import {self.package}.util.Constantes;',
                    f'import {self.package}.util.PropertiesExterno;', f'import {self.package}.util.SFTPConnectionManager;']
        fields = ['  @Autowired', '  private PropertiesExterno externalProperties;']
        if uses_rest:
            fields += ['  @Autowired', f'  private {self.rest_class} restClient;']
        if uses_decrypt:
            fields += ['  @Autowired', '  private EbsConsultaClavesWSService ebsConsultaClavesWSService;']
        fields += ['  private java.time.Clock clock = java.time.Clock.systemDefaultZone();', '',
                   '  public void setClock(java.time.Clock clock) {', '    if (clock == null) {',
                   '      throw new IllegalArgumentException("clock requerido");', '    }', '    this.clock = clock;', '  }', '']
        decrypt = []
        if uses_decrypt:
            decrypt = ['  protected DesencriptarResponse desencriptarCredenciales(String idTx, String usuarioCifrado, String claveCifrada) throws Exception {',
                       '    DesencriptarRequest request = new DesencriptarRequest();', '    request.setIdTransaccion(idTx);',
                       '    request.setCodigoAplicacion(externalProperties.propCodigoAplicacion);',
                       '    request.setUsuarioAplicacionEncriptado(usuarioCifrado);', '    request.setClaveEncriptado(claveCifrada);',
                       '    DesencriptarResponse response = ebsConsultaClavesWSService.desencriptar(idTx, request);',
                       '    if (response == null || !Constantes.WS_EXITO.equals(response.getCodigoResultado())) {',
                       '      throw new IllegalStateException("Descifrado de credenciales fallido: " + (response == null ? null : response.getCodigoResultado()));',
                       '    }', '    return response;', '  }', '']
        text = [f'package {self.package}.service;', '', *imports, '', '@Service', f'public class {impl} implements {self.interface} {{',
                f'  private static final Logger logger = Logger.getLogger({impl}.class);', *fields,
                *head, *run, *conn_lines, *decrypt, *helpers, '}', '']
        return '\n'.join(text)

    def helpers(self, text, decrypt):
        import re
        chosen = []
        changed = True
        while changed:
            changed = False
            blob = text + '\n' + '\n'.join('\n'.join(h[1]) for h in chosen)
            for name, lines in HELPERS:
                if (name, lines) in chosen:
                    continue
                declaration = re.compile(r'^  (private |protected )?(static )?[\w.<>\[\]]+ ' + name + r'\(')
                call = re.compile(r'(?<![\w.])' + name + r'\(')
                if any(call.search(line) and not declaration.match(line) for line in blob.split('\n')):
                    chosen.append((name, lines))
                    changed = True
        order = [h for h in HELPERS if h in chosen]
        out = []
        for _, lines in order:
            out += lines + ['']
        return out


def service_source(plan, batch):
    return Renderer(plan, batch).render()
