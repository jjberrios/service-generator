"""Pure rendering of concrete `ports-flow` adapters (JDBC, REST, mail) and their technical helpers.

Every SQL statement, column, path, payload field and placeholder comes from the explicit normalized IR (`batch.adapters`,
all `assumed: true`); nothing is inferred here. Environment values are external properties (`PropertiesExterno`).
"""
import re

import batch_ports_flow as pf
from batch_shell_contract import PAYMENT_PROFILE, uses_lock

NUMERIC = {'Integer': 'entero', 'Long': 'largo', 'Boolean': 'logico'}


def adapter_for(batch, port_id):
    for adapter in batch.get('adapters') or []:
        if adapter['port'] == port_id:
            return adapter
    return None


def _by_name(adapter):
    return {m['name']: m for m in adapter['methods']}


def _ref(text):
    return pf._operand(text)


def conexion_bd_source(plan, batch=None):
    package = plan['templateParameters']['BASE_PACKAGE']
    if uses_lock(batch):
        # PSH-D-011: a row lock only lives inside a transaction, so every db adapter of the run shares one connection
        # (auto-commit off) that the service commits or rolls back and closes at the end of run().
        return '\n'.join([
            f'package {package}.util;', '',
            'import java.sql.Connection;', 'import java.sql.DriverManager;', 'import java.sql.SQLException;', '',
            'import org.springframework.beans.factory.annotation.Autowired;', 'import org.springframework.stereotype.Component;', '',
            '@Component', 'public class ConexionBd {', '',
            '  private final ThreadLocal<Connection> transaccion = new ThreadLocal<Connection>();', '',
            '  @Autowired', '  private PropertiesExterno externalProperties;', '',
            '  public Connection abrir() throws SQLException {',
            '    Connection actual = transaccion.get();',
            '    if (actual == null) {',
            '      actual = DriverManager.getConnection(externalProperties.bdUrl, externalProperties.bdUser, externalProperties.bdPassword);',
            '      actual.setAutoCommit(false);', '      transaccion.set(actual);', '    }', '    return actual;', '  }', '',
            '  public void confirmar() {', '    Connection actual = transaccion.get();', '    if (actual != null) {', '      try {',
            '        actual.commit();', '      } catch (SQLException e) {',
            '        throw new IllegalStateException("No se pudo confirmar la transaccion", e);', '      }', '    }', '  }', '',
            '  public void revertir() {', '    Connection actual = transaccion.get();', '    if (actual != null) {', '      try {',
            '        actual.rollback();', '      } catch (SQLException e) {', '        // la transaccion se cierra igualmente en cerrar()', '      }', '    }', '  }', '',
            '  public void cerrar() {', '    Connection actual = transaccion.get();', '    transaccion.remove();', '    if (actual != null) {',
            '      try {', '        actual.close();', '      } catch (SQLException e) {', '        // sin accion: el cierre es de mejor esfuerzo', '      }',
            '    }', '  }', '}', ''])
    return '\n'.join([
        f'package {package}.util;', '',
        'import java.sql.Connection;', 'import java.sql.DriverManager;', 'import java.sql.SQLException;', '',
        'import org.springframework.beans.factory.annotation.Autowired;', 'import org.springframework.stereotype.Component;', '',
        '@Component', 'public class ConexionBd {', '',
        '  @Autowired', '  private PropertiesExterno externalProperties;', '',
        '  public Connection abrir() throws SQLException {',
        '    return DriverManager.getConnection(externalProperties.bdUrl, externalProperties.bdUser, externalProperties.bdPassword);',
        '  }', '}', ''])


def json_embebido_source(plan):
    """PSH-D-015: reads typed values from a JSON document embedded in a string (Jackson, already in the archetype POM).
    Errors name only the JSON path, never the document content (it may hold mail bodies or other sensitive text)."""
    package = plan['templateParameters']['BASE_PACKAGE']
    return '\n'.join([
        f'package {package}.util;', '',
        'import com.fasterxml.jackson.databind.JsonNode;', 'import com.fasterxml.jackson.databind.ObjectMapper;',
        'import java.io.IOException;', 'import java.util.ArrayList;', 'import java.util.List;', '',
        'public final class JsonEmbebido {', '',
        '  private static final ObjectMapper MAPPER = new ObjectMapper();', '',
        '  private JsonEmbebido() {', '  }', '',
        '  public static JsonNode leer(String texto) {',
        '    if (texto == null || texto.trim().isEmpty()) {', '      throw new IllegalArgumentException("JSON embebido ausente");', '    }',
        '    try {', '      JsonNode raiz = MAPPER.readTree(texto);',
        '      if (raiz == null || !raiz.isObject()) {', '        throw new IllegalArgumentException("JSON embebido no es un objeto");', '      }',
        '      return raiz;', '    } catch (IOException e) {', '      throw new IllegalArgumentException("JSON embebido invalido");', '    }', '  }', '',
        '  private static JsonNode nodo(JsonNode raiz, String ruta, boolean obligatorio) {',
        '    JsonNode valor = raiz.at("/" + ruta.replace(\'.\', \'/\'));',
        '    if (valor.isMissingNode() || valor.isNull()) {',
        '      if (obligatorio) {', '        throw new IllegalArgumentException("Campo JSON obligatorio ausente: " + ruta);', '      }',
        '      return null;', '    }', '    return valor;', '  }', '',
        '  public static String cadena(JsonNode raiz, String ruta, boolean obligatorio) {',
        '    JsonNode valor = nodo(raiz, ruta, obligatorio);', '    if (valor == null) {', '      return null;', '    }',
        '    if (!valor.isTextual()) {', '      throw new IllegalArgumentException("Campo JSON no es texto: " + ruta);', '    }',
        '    return valor.asText();', '  }', '',
        '  public static Integer entero(JsonNode raiz, String ruta, boolean obligatorio) {',
        '    JsonNode valor = nodo(raiz, ruta, obligatorio);', '    if (valor == null) {', '      return null;', '    }',
        '    if (!valor.isInt()) {', '      throw new IllegalArgumentException("Campo JSON no es entero: " + ruta);', '    }',
        '    return Integer.valueOf(valor.intValue());', '  }', '',
        '  public static Boolean logico(JsonNode raiz, String ruta, boolean obligatorio) {',
        '    JsonNode valor = nodo(raiz, ruta, obligatorio);', '    if (valor == null) {', '      return null;', '    }',
        '    if (!valor.isBoolean()) {', '      throw new IllegalArgumentException("Campo JSON no es booleano: " + ruta);', '    }',
        '    return Boolean.valueOf(valor.booleanValue());', '  }', '',
        '  public static List<Integer> listaEnteros(JsonNode raiz, String ruta, boolean obligatorio) {',
        '    JsonNode valor = nodo(raiz, ruta, obligatorio);', '    if (valor == null) {', '      return null;', '    }',
        '    if (!valor.isArray()) {', '      throw new IllegalArgumentException("Campo JSON no es lista: " + ruta);', '    }',
        '    List<Integer> lista = new ArrayList<Integer>();',
        '    for (JsonNode elemento : valor) {', '      if (!elemento.isInt()) {',
        '        throw new IllegalArgumentException("Elemento JSON no es entero: " + ruta);', '      }',
        '      lista.add(Integer.valueOf(elemento.intValue()));', '    }', '    return lista;', '  }', '}', ''])


def json_embebido_test_source(plan):
    package = plan['templateParameters']['BASE_PACKAGE']
    doc = '{\\"maxAttempts\\":3,\\"nombre\\":\\"valor\\",\\"activo\\":true,\\"retrasos\\":[5,10],\\"mail\\":{\\"subject\\":\\"s\\"}}'
    lines = [f'package {package}.util;', '', 'import static org.junit.Assert.assertEquals;', 'import static org.junit.Assert.assertNull;',
             'import static org.junit.Assert.assertTrue;', '', 'import com.fasterxml.jackson.databind.JsonNode;', 'import org.junit.Test;', '',
             'public class JsonEmbebidoTest {', '', f'  private static final String DOC = "{doc}";', '']

    def test(name, body, expected=None):
        head = f'  @Test(expected = {expected}.class)' if expected else '  @Test'
        return [head, f'  public void {name}() {{'] + [f'    {b}' for b in body] + ['  }', '']
    lines += test('leeValoresTipados', [
        'JsonNode raiz = JsonEmbebido.leer(DOC);', 'assertEquals(Integer.valueOf(3), JsonEmbebido.entero(raiz, "maxAttempts", true));',
        'assertEquals("valor", JsonEmbebido.cadena(raiz, "nombre", true));', 'assertEquals(Boolean.TRUE, JsonEmbebido.logico(raiz, "activo", true));',
        'assertEquals(java.util.Arrays.asList(5, 10), JsonEmbebido.listaEnteros(raiz, "retrasos", true));',
        'assertEquals("s", JsonEmbebido.cadena(raiz, "mail.subject", true));'])
    lines += test('opcionalAusenteDevuelveNull', [
        'JsonNode raiz = JsonEmbebido.leer(DOC);', 'assertNull(JsonEmbebido.cadena(raiz, "otro", false));',
        'assertNull(JsonEmbebido.entero(raiz, "mail.otro", false));'])
    lines += test('obligatorioAusenteFalla', ['JsonEmbebido.cadena(JsonEmbebido.leer(DOC), "otro", true);'], 'IllegalArgumentException')
    lines += test('tipoIncorrectoFalla', ['JsonEmbebido.entero(JsonEmbebido.leer(DOC), "nombre", true);'], 'IllegalArgumentException')
    lines += test('listaConElementoNoEnteroFalla', ['JsonEmbebido.listaEnteros(JsonEmbebido.leer("{\\"l\\":[1,\\"x\\"]}"), "l", true);'],
                  'IllegalArgumentException')
    lines += test('jsonInvalidoFalla', ['JsonEmbebido.leer("no es json");'], 'IllegalArgumentException')
    lines += test('textoAusenteFalla', ['JsonEmbebido.leer(null);'], 'IllegalArgumentException')
    lines += test('noObjetoFalla', ['JsonEmbebido.leer("[1,2]");'], 'IllegalArgumentException')
    lines += test('elMensajeDeErrorNoExponeElContenido', [
        'try {', '  JsonEmbebido.leer("{secreto");', '  org.junit.Assert.fail();', '} catch (IllegalArgumentException e) {',
        '  assertTrue(!e.getMessage().contains("secreto"));', '}'])
    return '\n'.join(lines + ['}', ''])


def uses_headers(batch):
    return any(m.get('headers') for a in (batch or {}).get('adapters', ()) for m in a['methods'])


def payment_rest_cliente_source(plan):
    """Facade over the archetype REST client (PSH-D-013): no second HTTP stack. It keeps the contract the adapters rely on
    (`ejecutar` -> body text, null on 404/empty; `ejecutarEstado` -> HTTP status) on top of `exchange(...)`, which only returns
    a body for HTTP 200 and raises HttpResponseException(status) otherwise."""
    values = plan['templateParameters']
    package, client = values['BASE_PACKAGE'], values['REST_CLIENT_CLASS']
    return '\n'.join([
        f'package {package}.util;', '',
        'import com.fasterxml.jackson.databind.JsonNode;', 'import com.fasterxml.jackson.databind.ObjectMapper;',
        'import java.util.LinkedHashMap;', 'import java.util.Map;', 'import org.apache.http.client.HttpResponseException;',
        'import org.springframework.beans.factory.annotation.Autowired;', 'import org.springframework.stereotype.Component;',
        f'import {package}.client.{client};', '',
        '@Component', 'public class RestClienteHttp {', '',
        '  private static final ObjectMapper MAPPER = new ObjectMapper();', '',
        '  @Autowired', f'  private {client} cliente;', '',
        '  @Autowired', '  private PropertiesExterno externalProperties;', '',
        '  public int ejecutarEstado(String metodo, String url, String cuerpoJson, String tiempoMs) throws Exception {',
        '    return ejecutarEstado(metodo, url, cuerpoJson, tiempoMs, null);', '  }', '',
        '  public String ejecutar(String metodo, String url, String cuerpoJson, String tiempoMs) throws Exception {',
        '    return ejecutar(metodo, url, cuerpoJson, tiempoMs, null);', '  }', '',
        '  public int ejecutarEstado(String metodo, String url, String cuerpoJson, String tiempoMs, Map<String, String> cabeceras) throws Exception {',
        '    try {', '      intercambiar(metodo, url, cuerpoJson, tiempoMs, cabeceras);', '      return 200;',
        '    } catch (HttpResponseException e) {', '      return e.getStatusCode();', '    }', '  }', '',
        '  public String ejecutar(String metodo, String url, String cuerpoJson, String tiempoMs, Map<String, String> cabeceras) throws Exception {',
        '    try {', '      JsonNode respuesta = intercambiar(metodo, url, cuerpoJson, tiempoMs, cabeceras);',
        '      return respuesta == null || respuesta.isNull() ? null : respuesta.toString();',
        '    } catch (HttpResponseException e) {',
        '      if (e.getStatusCode() == 404 || (e.getStatusCode() >= 200 && e.getStatusCode() < 300)) {', '        return null;', '      }',
        '      throw new IllegalStateException("Respuesta HTTP " + e.getStatusCode() + " en " + metodo + " " + url);', '    }', '  }', '',
        '  private JsonNode intercambiar(String metodo, String url, String cuerpoJson, String tiempoMs, Map<String, String> cabeceras) throws Exception {',
        '    JsonNode cuerpo = cuerpoJson != null ? MAPPER.readTree(cuerpoJson) : ("GET".equals(metodo) ? null : MAPPER.createObjectNode());',
        '    return cliente.exchange(metodo, url, new LinkedHashMap<String, String>(),',
        '        cabeceras == null ? new LinkedHashMap<String, String>() : cabeceras, cuerpo,',
        '        Integer.parseInt(externalProperties.restConnectTimeoutMs.trim()), Integer.parseInt(tiempoMs.trim()));', '  }', '}', ''])


def rest_cliente_source(plan, batch=None):
    if (plan.get('plan') or {}).get('profile') == PAYMENT_PROFILE:
        return payment_rest_cliente_source(plan)
    package = plan['templateParameters']['BASE_PACKAGE']
    text = '\n'.join([
        f'package {package}.util;', '',
        'import org.apache.http.client.config.RequestConfig;', 'import org.apache.http.client.methods.CloseableHttpResponse;',
        'import org.apache.http.client.methods.HttpGet;', 'import org.apache.http.client.methods.HttpPatch;',
        'import org.apache.http.client.methods.HttpPost;', 'import org.apache.http.client.methods.HttpRequestBase;',
        'import org.apache.http.client.methods.HttpEntityEnclosingRequestBase;',
        'import org.apache.http.entity.ContentType;', 'import org.apache.http.entity.StringEntity;',
        'import org.apache.http.impl.client.CloseableHttpClient;', 'import org.apache.http.impl.client.HttpClients;',
        'import org.apache.http.util.EntityUtils;',
        'import org.springframework.beans.factory.annotation.Autowired;', 'import org.springframework.stereotype.Component;', '',
        '@Component', 'public class RestClienteHttp {', '',
        '  @Autowired', '  private PropertiesExterno externalProperties;', '',
        '  private HttpRequestBase crear(String metodo, String url, String cuerpoJson, String tiempoMs) throws Exception {',
        '    int tiempo = tiempoMs == null || tiempoMs.trim().isEmpty()',
        '        ? 0 : Integer.parseInt(tiempoMs.trim());',
        '    RequestConfig configuracion = RequestConfig.custom().setConnectTimeout(tiempo).setSocketTimeout(tiempo).build();',
        '    HttpRequestBase peticion;',
        '    if ("POST".equals(metodo)) {', '      peticion = new HttpPost(url);',
        '    } else if ("PATCH".equals(metodo)) {', '      peticion = new HttpPatch(url);',
        '    } else {', '      peticion = new HttpGet(url);', '    }',
        '    peticion.setConfig(configuracion);',
        '    if (cuerpoJson != null && peticion instanceof HttpEntityEnclosingRequestBase) {',
        '      ((HttpEntityEnclosingRequestBase) peticion).setEntity(new StringEntity(cuerpoJson, ContentType.APPLICATION_JSON));',
        '    }',
        '    return peticion;', '  }', '',
        '  public int ejecutarEstado(String metodo, String url, String cuerpoJson, String tiempoMs) throws Exception {',
        '    HttpRequestBase peticion = crear(metodo, url, cuerpoJson, tiempoMs);',
        '    try (CloseableHttpClient cliente = HttpClients.createDefault(); CloseableHttpResponse respuesta = cliente.execute(peticion)) {',
        '      return respuesta.getStatusLine().getStatusCode();', '    }', '  }', '',
        '  public String ejecutar(String metodo, String url, String cuerpoJson, String tiempoMs) throws Exception {',
        '    HttpRequestBase peticion = crear(metodo, url, cuerpoJson, tiempoMs);',
        '    try (CloseableHttpClient cliente = HttpClients.createDefault(); CloseableHttpResponse respuesta = cliente.execute(peticion)) {',
        '      int estado = respuesta.getStatusLine().getStatusCode();',
        '      if (estado == 404) {', '        return null;', '      }',
        '      String cuerpo = respuesta.getEntity() == null ? null : EntityUtils.toString(respuesta.getEntity(), "UTF-8");',
        '      if (estado >= 400) {',
        '        throw new IllegalStateException("Respuesta HTTP " + estado + " en " + metodo + " " + url);', '      }',
        '      return cuerpo == null || cuerpo.trim().isEmpty() ? null : cuerpo;', '    }', '  }', '}', ''])
    return _with_headers(text) if uses_headers(batch) else text


def _with_headers(text):
    """Optional per-request headers (explicit in the IR): the 4-argument variants stay and delegate."""
    text = text.replace('(String metodo, String url, String cuerpoJson, String tiempoMs) throws Exception {\n    HttpRequestBase peticion = crear(metodo, url, cuerpoJson, tiempoMs);',
                        '(String metodo, String url, String cuerpoJson, String tiempoMs, java.util.Map<String, String> cabeceras) throws Exception {\n    HttpRequestBase peticion = crear(metodo, url, cuerpoJson, tiempoMs, cabeceras);')
    text = text.replace('private HttpRequestBase crear(String metodo, String url, String cuerpoJson, String tiempoMs) throws Exception {',
                        'private HttpRequestBase crear(String metodo, String url, String cuerpoJson, String tiempoMs, java.util.Map<String, String> cabeceras) throws Exception {')
    text = text.replace('    peticion.setConfig(configuracion);\n',
                        '    peticion.setConfig(configuracion);\n    if (cabeceras != null) {\n      for (java.util.Map.Entry<String, String> cabecera : cabeceras.entrySet()) {\n        peticion.setHeader(cabecera.getKey(), cabecera.getValue());\n      }\n    }\n')
    delegates = ('  public int ejecutarEstado(String metodo, String url, String cuerpoJson, String tiempoMs) throws Exception {\n'
                 '    return ejecutarEstado(metodo, url, cuerpoJson, tiempoMs, null);\n  }\n\n'
                 '  public String ejecutar(String metodo, String url, String cuerpoJson, String tiempoMs) throws Exception {\n'
                 '    return ejecutar(metodo, url, cuerpoJson, tiempoMs, null);\n  }\n\n')
    return text.replace('  public int ejecutarEstado(', delegates + '  public int ejecutarEstado(', 1)


def _dto_fields(batch):
    return {d['name']: {f['name']: f['type'] for f in d['fields']} for d in batch['dtos']}


def _elem(returns):
    return returns[5:-1] if returns.startswith('List<') else returns


def _db_method(batch, port, pm, am, needed):
    ret = pm['returns']
    sig = pf._sig(pm)
    const = 'SQL_' + ''.join(c if c.isalnum() else '_' for c in pm['name']).upper()
    binds = ''.join(f'\n      sentencia.setObject({i}, {_ref(b)});' for i, b in enumerate(am['bind'], 1))
    fields = _dto_fields(batch)
    head = [f'  private static final String {const} = {pf.literal(am["sql"])};', '',
            '  @Override', f'  public {sig} {{',
            (f'    try (PreparedStatement sentencia = conexionBd.abrir().prepareStatement({const})) {{' if uses_lock(batch) else
             f'    try (Connection conexion = conexionBd.abrir(); PreparedStatement sentencia = conexion.prepareStatement({const})) {{')]
    if binds:
        head.append(binds.lstrip('\n'))
    result = am['result']
    body = []
    if result == 'none':
        body.append('      sentencia.executeUpdate();')
    else:
        body.append('      try (ResultSet filas = sentencia.executeQuery()) {')
        if result == 'scalar':
            needed.add(ret)
            body += ['        if (!filas.next()) {', '          return null;', '        }',
                     f'        return {_read(ret, "1")};']
        else:
            dto = _elem(ret)
            item = ['          ' + f'{dto} elemento = new {dto}();']
            for c in am['columns']:
                ftype = fields[dto][c['field']]
                needed.add(ftype)
                item.append(f'          elemento.set{pf.upper(c["field"])}({_read(ftype, pf.literal(c["column"]))});')
            if result == 'single':
                body += ['        if (!filas.next()) {', '          return null;', '        }']
                body += [l[2:] for l in item] + ['        return elemento;']
            else:
                body.append(f'        java.util.List<{dto}> lista = new java.util.ArrayList<>();')
                body.append('        while (filas.next()) {')
                body += item + ['          lista.add(elemento);', '        }', '        return lista;']
        body.append('      }')
    tail = ['    } catch (SQLException e) {',
            f'      throw new IllegalStateException({pf.literal("Error de base de datos en " + port["id"] + "." + pm["name"])}, e);',
            '    }', '  }']
    return head + body + tail


def _read(ftype, column):
    if ftype == 'String':
        return f'filas.getString({column})'
    return f'{NUMERIC[ftype]}(filas.getObject({column}))'


def _helper(ftype):
    if ftype == 'Integer':
        return ['  private static Integer entero(Object valor) {',
                '    return valor == null ? null : Integer.valueOf(((Number) valor).intValue());', '  }']
    if ftype == 'Long':
        return ['  private static Long largo(Object valor) {',
                '    return valor == null ? null : Long.valueOf(((Number) valor).longValue());', '  }']
    return ['  private static Boolean logico(Object valor) {',
            '    return valor == null ? null : Boolean.valueOf(valor instanceof Boolean ? (Boolean) valor : ((Number) valor).intValue() != 0);',
            '  }']


def db_adapter_source(plan, batch, port, adapter):
    package = plan['templateParameters']['BASE_PACKAGE']
    named = _by_name(adapter)
    dtos = {d['name'] for d in batch['dtos']}
    needed = set()
    methods = []
    for pm in port['methods']:
        methods += [''] + _db_method(batch, port, pm, named[pm['name']], needed)
    query = any(named[m['name']]['result'] != 'none' for m in port['methods'])
    lines = [f'package {package}.port;', '', 'import java.sql.PreparedStatement;'] if uses_lock(batch) else [
        f'package {package}.port;', '', 'import java.sql.Connection;', 'import java.sql.PreparedStatement;']
    if query:
        lines.append('import java.sql.ResultSet;')
    lines += ['import java.sql.SQLException;', '', 'import org.springframework.beans.factory.annotation.Autowired;',
              'import org.springframework.stereotype.Repository;', f'import {package}.util.ConexionBd;']
    lines += [f'import {package}.dto.{n};' for n in pf._port_types(port, dtos)]
    lines += ['', '@Repository', f'public class {port["id"]}Impl implements {port["id"]} {{', '',
              '  @Autowired', '  private ConexionBd conexionBd;']
    lines += methods
    for t in ('Integer', 'Long', 'Boolean'):
        if t in needed:
            lines += [''] + _helper(t)
    return '\n'.join(lines + ['}', ''])


def _uses_now(am):
    return (any('now' in q for q in am['query']) or any('now' in b for b in am['body'])
            or any('now' in h for h in am.get('headers', [])))


def _now_expr(spec):
    return f'ahora({pf.literal(spec["format"])}, {int(spec.get("plusDays", 0))})'


def _path_expr(am):
    parts = [p for p in re.split(r'(\{[A-Za-z]+\})', am['path']) if p]
    bound = {pp['token']: pp['from'] for pp in am.get('pathParams', [])}
    return ' + '.join(_ref(bound[p]) if p in bound else pf.literal(p) for p in parts)


def _rest_method(port, pm, am, dtos, timeout=None):
    sig = pf._sig(pm)
    timeout = timeout or f'externalProperties.rest{port["id"]}TimeoutMs'
    url = f'externalProperties.rest{port["id"]}Url + {_path_expr(am)}'
    if am['query']:
        for n, q in enumerate(am['query']):
            sep = '?' if n == 0 else '&'
            if 'from' in q:
                url += f' + {pf.literal(sep + q["name"] + "=")} + {_ref(q["from"])}'
            elif 'now' in q:
                url += f' + {pf.literal(sep + q["name"] + "=")} + java.net.URLEncoder.encode({_now_expr(q["now"])}, "UTF-8")'
            else:
                url += f' + {pf.literal(sep + q["name"] + "=" + q["value"])}'
    lines = ['  @Override', f'  public {sig} {{', '    try {']
    headers = am.get('headers', [])
    extra = ''
    if headers:
        lines.append('      java.util.Map<String, String> cabeceras = new java.util.LinkedHashMap<>();')
        for h in headers:
            value = (pf.literal(h['value']) if 'value' in h else _now_expr(h['now']) if 'now' in h
                     else 'externalProperties.restUserKey')
            lines.append(f'      cabeceras.put({pf.literal(h["name"])}, {value});')
        extra = ', cabeceras'
    if am['body']:
        lines.append('      java.util.Map<String, Object> cuerpo = new java.util.LinkedHashMap<>();')
        for n, b in enumerate(am['body']):
            if 'list' in b:
                elem = pm_param_type(pm, b['list'])
                lines += [f'      java.util.List<java.util.Map<String, Object>> lista{n} = new java.util.ArrayList<>();',
                          f'      for ({elem} elemento{n} : {b["list"]}) {{',
                          '        java.util.Map<String, Object> fila = new java.util.LinkedHashMap<>();']
                lines += [f'        fila.put({pf.literal(sub["json"])}, elemento{n}.get{pf.upper(sub["from"].partition(".")[2])}());' for sub in b['items']]
                lines += [f'        lista{n}.add(fila);', '      }', f'      cuerpo.put({pf.literal(b["json"])}, lista{n});']
            elif 'differs' in b:
                d = b['differs']
                lines.append(f'      cuerpo.put({pf.literal(b["json"])}, java.util.Objects.equals({_ref(d["left"])}, {_ref(d["right"])}) '
                             f'? {pf.literal(d["whenSame"])} : {pf.literal(d["whenDifferent"])});')
            elif 'now' in b:
                lines.append(f'      cuerpo.put({pf.literal(b["json"])}, {_now_expr(b["now"])});')
            else:
                lines.append(f'      cuerpo.put({pf.literal(b["json"])}, {pf.literal(b["value"]) if "value" in b else _ref(b["from"])});')
        lines.append('      String cuerpoJson = MAPPER.writeValueAsString(cuerpo);')
        call = f'restCliente.ejecutar({pf.literal(am["httpMethod"])}, {url}, cuerpoJson, {timeout}{extra})'
    else:
        call = f'restCliente.ejecutar({pf.literal(am["httpMethod"])}, {url}, null, {timeout}{extra})'
    ret = pm['returns']
    if ret == 'Boolean':
        ok = ' || '.join(f'estado == {s}' for s in am.get('okStatus', []))
        test = 'estado >= 200 && estado < 300' + (f' || {ok}' if ok else '')
        call = call.replace('restCliente.ejecutar(', 'restCliente.ejecutarEstado(')
        lines.append(f'      int estado = {call};')
        lines += [f'      return Boolean.valueOf({test});', '    } catch (Exception e) {', '      return Boolean.FALSE;', '    }', '  }']
        return lines
    if ret == 'void':
        lines.append(f'      {call};')
    else:
        lines.append(f'      String respuesta = {call};')
        lines += ['      if (respuesta == null) {', '        return null;', '      }']
        source = 'respuesta'
        if am.get('responsePath'):
            pointer = '/' + am['responsePath'].replace('.', '/')
            lines += [f'      JsonNode nodo = MAPPER.readTree(respuesta).at({pf.literal(pointer)});',
                      '      if (nodo.isMissingNode() || nodo.isNull()) {', '        return null;', '      }']
            if ret.startswith('List<'):
                lines.append(f'      return MAPPER.convertValue(nodo, new TypeReference<java.util.List<{_elem(ret)}>>() {{}});')
            else:
                lines.append(f'      return MAPPER.treeToValue(nodo, {ret}.class);')
        elif ret.startswith('List<'):
            lines.append(f'      return MAPPER.readValue({source}, new TypeReference<java.util.List<{_elem(ret)}>>() {{}});')
        else:
            lines.append(f'      return MAPPER.readValue({source}, {ret}.class);')
    lines += ['    } catch (Exception e) {',
              f'      throw new IllegalStateException({pf.literal("Error REST en " + port["id"] + "." + pm["name"])}, e);',
              '    }', '  }']
    return lines


def pm_param_type(pm, name):
    return next(pf.jtype(p['type'][5:-1] if p['type'].startswith('List<') else p['type']) for p in pm['params'] if p['name'] == name)


def rest_adapter_source(plan, batch, port, adapter):
    package = plan['templateParameters']['BASE_PACKAGE']
    named = _by_name(adapter)
    dtos = {d['name'] for d in batch['dtos']}
    reads = any(m['returns'] != 'void' for m in port['methods'])
    lines = [f'package {package}.port;', '']
    if reads:
        lines.append('import com.fasterxml.jackson.core.type.TypeReference;')
    if any(am.get('responsePath') for am in adapter['methods']):
        lines.append('import com.fasterxml.jackson.databind.JsonNode;')
    lines += ['import com.fasterxml.jackson.databind.DeserializationFeature;', 'import com.fasterxml.jackson.databind.ObjectMapper;',
              'import org.springframework.beans.factory.annotation.Autowired;', 'import org.springframework.stereotype.Component;',
              f'import {package}.util.PropertiesExterno;', f'import {package}.util.RestClienteHttp;']
    lines += [f'import {package}.dto.{n};' for n in pf._port_types(port, dtos)]
    lines += ['', '@Component', f'public class {port["id"]}Impl implements {port["id"]} {{', '',
              '  private static final ObjectMapper MAPPER = new ObjectMapper()',
              '      .configure(DeserializationFeature.FAIL_ON_UNKNOWN_PROPERTIES, false);', '',
              '  @Autowired', '  private RestClienteHttp restCliente;', '', '  @Autowired', '  private PropertiesExterno externalProperties;']
    timeout = 'externalProperties.restReadTimeoutMs' if (plan.get('plan') or {}).get('profile') == PAYMENT_PROFILE else None
    for pm in port['methods']:
        lines += [''] + _rest_method(port, pm, named[pm['name']], dtos, timeout)
    if any(_uses_now(am) for am in adapter['methods']):
        lines += ['', '  private static String ahora(String formato, int dias) {', '    java.util.Calendar fecha = java.util.Calendar.getInstance();',
                  '    fecha.add(java.util.Calendar.DAY_OF_MONTH, dias);',
                  '    return new java.text.SimpleDateFormat(formato).format(fecha.getTime());', '  }']
    return '\n'.join(lines + ['}', ''])


def mail_adapter_source(plan, batch, port, adapter):
    package = plan['templateParameters']['BASE_PACKAGE']
    named = _by_name(adapter)
    dtos = {d['name'] for d in batch['dtos']}
    lines = [f'package {package}.port;', '',
             'import java.util.Properties;', '', 'import javax.mail.Authenticator;', 'import javax.mail.Message;',
             'import javax.mail.MessagingException;', 'import javax.mail.PasswordAuthentication;', 'import javax.mail.Session;',
             'import javax.mail.Transport;', 'import javax.mail.internet.InternetAddress;', 'import javax.mail.internet.MimeMessage;', '',
             'import org.springframework.beans.factory.annotation.Autowired;', 'import org.springframework.stereotype.Component;',
             f'import {package}.util.PropertiesExterno;']
    lines += [f'import {package}.dto.{n};' for n in pf._port_types(port, dtos)]
    lines += ['', '@Component', f'public class {port["id"]}Impl implements {port["id"]} {{', '',
              '  @Autowired', '  private PropertiesExterno externalProperties;']
    for pm in port['methods']:
        am = named[pm['name']]
        cfg = pm['params'][0]['name']
        lines += ['', '  @Override', f'  public {pf._sig(pm)} {{',
                  f'    String asunto = {cfg}.getSubject();', f'    String cuerpo = {cfg}.getBody();']
        for ph in am['placeholders']:
            token, value = pf.literal(ph['token']), _ref(ph['from'])
            lines += [f'    asunto = reemplazar(asunto, {token}, {value});', f'    cuerpo = reemplazar(cuerpo, {token}, {value});']
        lines += ['    try {', '      MimeMessage mensaje = new MimeMessage(sesion());',
                  '      mensaje.setFrom(new InternetAddress(externalProperties.mailFrom));',
                  f'      destinatarios(mensaje, Message.RecipientType.TO, {cfg}.getTo());',
                  f'      destinatarios(mensaje, Message.RecipientType.CC, {cfg}.getCc());',
                  f'      destinatarios(mensaje, Message.RecipientType.BCC, {cfg}.getBcc());',
                  '      mensaje.setSubject(asunto);',
                  f'      String formato = {cfg}.getBodyFormat() != null && {cfg}.getBodyFormat().toLowerCase().contains("html") ? "html" : "plain";',
                  '      mensaje.setText(cuerpo, "UTF-8", formato);', '      Transport.send(mensaje);',
                  '    } catch (MessagingException e) {',
                  f'      throw new IllegalStateException({pf.literal("Error de correo en " + port["id"] + "." + pm["name"])}, e);',
                  '    }', '  }']
    lines += ['', '  private Session sesion() {', '    Properties propiedades = new Properties();',
              '    propiedades.put("mail.smtp.host", externalProperties.mailSmtpHost);',
              '    propiedades.put("mail.smtp.port", externalProperties.mailSmtpPort);',
              '    String usuario = externalProperties.mailSmtpUser;',
              '    if (usuario == null || usuario.isEmpty()) {', '      return Session.getInstance(propiedades);', '    }',
              '    propiedades.put("mail.smtp.auth", "true");',
              '    return Session.getInstance(propiedades, new Authenticator() {', '      @Override',
              '      protected PasswordAuthentication getPasswordAuthentication() {',
              '        return new PasswordAuthentication(usuario, externalProperties.mailSmtpPassword);', '      }', '    });', '  }', '',
              '  private static void destinatarios(MimeMessage mensaje, Message.RecipientType tipo, String lista) throws MessagingException {',
              '    if (lista != null && !lista.trim().isEmpty()) {',
              '      mensaje.setRecipients(tipo, InternetAddress.parse(lista.replace(\';\', \',\')));', '    }', '  }', '',
              '  private static String reemplazar(String texto, String marca, Object valor) {',
              '    return texto == null ? null : texto.replace(marca, valor == null ? "" : String.valueOf(valor));', '  }']
    return '\n'.join(lines + ['}', ''])


def adapter_source(plan, batch, port):
    adapter = adapter_for(batch, port['id'])
    if adapter is None:
        return None
    render = {'db': db_adapter_source, 'rest': rest_adapter_source, 'mail': mail_adapter_source}[port['kind']]
    return render(plan, batch, port, adapter)


def _sample(ftype):
    if ftype.startswith('List<'):
        return f'new java.util.ArrayList<{ftype[5:-1]}>()'
    return {'String': '"x"', 'Integer': 'Integer.valueOf(1)', 'Long': 'Long.valueOf(1L)', 'Boolean': 'Boolean.TRUE',
            'Double': 'Double.valueOf(1)'}.get(ftype, f'new {ftype}()')


def _args(pm):
    return ', '.join(_sample(p['type']) for p in pm['params'])


def _json_value(ftype):
    return {'String': '"valor"', 'Integer': '3', 'Long': '3', 'Boolean': 'true'}[ftype]


def adapter_test_source(plan, batch, port):
    adapter = adapter_for(batch, port['id'])
    if adapter is None or port['kind'] == 'mail':
        return None
    package = plan['templateParameters']['BASE_PACKAGE']
    named = _by_name(adapter)
    dtos = {d['name'] for d in batch['dtos']}
    fields = _dto_fields(batch)
    name = f'{port["id"]}ImplTest'
    db = port['kind'] == 'db'
    lines = [f'package {package}.port;', '']
    if db:
        lines += ['import static org.junit.Assert.assertEquals;', 'import static org.junit.Assert.assertNotNull;',
                  'import static org.junit.Assert.assertNull;', 'import static org.mockito.ArgumentMatchers.anyString;',
                  'import static org.mockito.Mockito.verify;', 'import static org.mockito.Mockito.when;', '',
                  'import java.sql.Connection;', 'import java.sql.PreparedStatement;', 'import java.sql.ResultSet;',
                  'import java.sql.SQLException;', '']
    else:
        lines += ['import static org.junit.Assert.assertEquals;', 'import static org.junit.Assert.assertNotNull;',
                  'import static org.junit.Assert.assertNull;', 'import static org.mockito.ArgumentMatchers.any;',
                  'import static org.mockito.ArgumentMatchers.anyString;', 'import static org.mockito.ArgumentMatchers.contains;',
                  'import static org.mockito.ArgumentMatchers.eq;', 'import static org.mockito.Mockito.verify;',
                  'import static org.mockito.Mockito.when;', '']
    payment = (plan.get('plan') or {}).get('profile') == PAYMENT_PROFILE
    lines += ['import org.junit.Before;', 'import org.junit.Test;']
    if payment:
        # Archetype test convention (PSH-P-009): programmatic mocks, no runner, reflection injection.
        lines += ['import static org.mockito.Mockito.mock;']
    else:
        lines += ['import org.junit.runner.RunWith;', 'import org.mockito.InjectMocks;', 'import org.mockito.Mock;']
        if not db:
            lines.append('import org.mockito.Spy;')
        lines += ['import org.mockito.junit.MockitoJUnitRunner;']
    lines += [f'import {package}.dto.{n};' for n in pf._port_types(port, dtos)]
    lines.append(f'import {package}.util.' + ('ConexionBd;' if db else 'PropertiesExterno;'))
    if not db:
        lines.append(f'import {package}.util.RestClienteHttp;')
    lines += ['', f'public class {name} {{', ''] if payment else ['', '@RunWith(MockitoJUnitRunner.Silent.class)', f'public class {name} {{', '']
    inject = ['  private static void inject(Object target, String name, Object value) throws Exception {',
              '    java.lang.reflect.Field field = target.getClass().getDeclaredField(name);',
              '    field.setAccessible(true);', '    field.set(target, value);', '  }', '']
    if db and payment:
        lines += ['  private ConexionBd conexionBd = mock(ConexionBd.class);', '  private Connection conexion = mock(Connection.class);',
                  '  private PreparedStatement sentencia = mock(PreparedStatement.class);', '  private ResultSet filas = mock(ResultSet.class);',
                  f'  private {port["id"]}Impl adaptador;', '', *inject, '  @Before',
                  '  public void setUp() throws Exception {', f'    adaptador = new {port["id"]}Impl();',
                  '    inject(adaptador, "conexionBd", conexionBd);', '    when(conexionBd.abrir()).thenReturn(conexion);',
                  '    when(conexion.prepareStatement(anyString())).thenReturn(sentencia);',
                  '    when(sentencia.executeQuery()).thenReturn(filas);', '  }']
    elif payment:
        lines += ['  private RestClienteHttp restCliente = mock(RestClienteHttp.class);',
                  '  private PropertiesExterno externalProperties = new PropertiesExterno();', f'  private {port["id"]}Impl adaptador;', '',
                  *inject, '  @Before', '  public void setUp() throws Exception {', f'    adaptador = new {port["id"]}Impl();',
                  '    inject(adaptador, "restCliente", restCliente);', '    inject(adaptador, "externalProperties", externalProperties);',
                  f'    externalProperties.rest{port["id"]}Url = "http://localhost";', '  }']
    elif db:
        lines += ['  @Mock', '  private ConexionBd conexionBd;', '', '  @Mock', '  private Connection conexion;', '',
                  '  @Mock', '  private PreparedStatement sentencia;', '', '  @Mock', '  private ResultSet filas;', '',
                  '  @InjectMocks', f'  private {port["id"]}Impl adaptador;', '', '  @Before',
                  '  public void setUp() throws Exception {', '    when(conexionBd.abrir()).thenReturn(conexion);',
                  '    when(conexion.prepareStatement(anyString())).thenReturn(sentencia);',
                  '    when(sentencia.executeQuery()).thenReturn(filas);', '  }']
    else:
        lines += ['  @Mock', '  private RestClienteHttp restCliente;', '', '  @Spy', '  private PropertiesExterno externalProperties = new PropertiesExterno();', '',
                  '  @InjectMocks', f'  private {port["id"]}Impl adaptador;', '', '  @Before', '  public void setUp() {',
                  f'    externalProperties.rest{port["id"]}Url = "http://localhost";', '  }']
    for pm in port['methods']:
        am, mn, ret = named[pm['name']], pm['name'], pm['returns']
        call = f'adaptador.{mn}({_args(pm)})'
        if db:
            res = am['result']
            if res == 'none':
                lines += ['', '  @Test', f'  public void {mn}_ejecutaLaSentencia() throws Exception {{', f'    {call};',
                          '    verify(sentencia).executeUpdate();', '  }']
            elif res == 'scalar':
                get = ('filas.getString(1)' if ret == 'String' else 'filas.getObject(1)')
                value = '"valor"' if ret == 'String' else {'Integer': 'Integer.valueOf(3)', 'Long': 'Long.valueOf(3L)', 'Boolean': 'Boolean.TRUE'}[ret]
                lines += ['', '  @Test', f'  public void {mn}_devuelveElValorEscalar() throws Exception {{',
                          '    when(filas.next()).thenReturn(true);', f'    when({get}).thenReturn({value});',
                          f'    assertEquals({value}, {call});', '  }',
                          '', '  @Test', f'  public void {mn}_sinFilasDevuelveNull() throws Exception {{',
                          '    when(filas.next()).thenReturn(false);', f'    assertNull({call});', '  }']
            else:
                dto = _elem(ret)
                stubs = []
                for c in am['columns']:
                    ft = fields[dto][c['field']]
                    if ft == 'String':
                        stubs.append(f'    when(filas.getString({pf.literal(c["column"])})).thenReturn("valor");')
                    else:
                        v = {'Integer': 'Integer.valueOf(3)', 'Long': 'Long.valueOf(3L)', 'Boolean': 'Boolean.TRUE'}[ft]
                        stubs.append(f'    when(filas.getObject({pf.literal(c["column"])})).thenReturn({v});')
                first = am['columns'][0] if am['columns'] else None
                check = []
                if first:
                    ft = fields[dto][first['field']]
                    exp = '"valor"' if ft == 'String' else {'Integer': 'Integer.valueOf(3)', 'Long': 'Long.valueOf(3L)', 'Boolean': 'Boolean.TRUE'}[ft]
                    getter = f'get{pf.upper(first["field"])}()'
                if res == 'single':
                    lines += ['', '  @Test', f'  public void {mn}_mapeaLaFila() throws Exception {{', '    when(filas.next()).thenReturn(true);'] + stubs
                    lines += [f'    {dto} resultado = {call};', '    assertNotNull(resultado);']
                    if first:
                        lines.append(f'    assertEquals({exp}, resultado.{getter});')
                    lines += ['  }', '', '  @Test', f'  public void {mn}_sinFilasDevuelveNull() throws Exception {{',
                              '    when(filas.next()).thenReturn(false);', f'    assertNull({call});', '  }']
                else:
                    lines += ['', '  @Test', f'  public void {mn}_mapeaTodasLasFilas() throws Exception {{',
                              '    when(filas.next()).thenReturn(true, false);'] + stubs
                    lines += [f'    java.util.List<{dto}> resultado = {call};', '    assertEquals(1, resultado.size());']
                    if first:
                        lines.append(f'    assertEquals({exp}, resultado.get(0).{getter});')
                    lines.append('  }')
            lines += ['', '  @Test(expected = IllegalStateException.class)',
                      f'  public void {mn}_traduceLosErroresSql() throws Exception {{',
                      '    when(conexionBd.abrir()).thenThrow(new SQLException("fallo"));', f'    {call};', '  }']
        else:
            verb = pf.literal(am['httpMethod'])
            prefix = am['path'].split('{')[0]
            hdr = ', org.mockito.ArgumentMatchers.<java.util.Map<String, String>>any()' if am.get('headers') else ''
            body = 'anyString()' if am['body'] else 'any()'
            if ret == 'Boolean':
                ok = am.get('okStatus', [])
                est = f'eq({verb}), contains({pf.literal(prefix)}), {body}, org.mockito.ArgumentMatchers.<String>any(){hdr}'
                lines += ['', '  @Test', f'  public void {mn}_exitoConEstado2xx() throws Exception {{',
                          f'    when(restCliente.ejecutarEstado({est})).thenReturn(200);', f'    assertEquals(Boolean.TRUE, {call});', '  }',
                          '', '  @Test', f'  public void {mn}_falloConEstado500() throws Exception {{',
                          f'    when(restCliente.ejecutarEstado({est})).thenReturn(500);', f'    assertEquals(Boolean.FALSE, {call});', '  }']
                for s in ok:
                    lines += ['', '  @Test', f'  public void {mn}_aceptaElEstado{s}() throws Exception {{',
                              f'    when(restCliente.ejecutarEstado({est})).thenReturn({s});', f'    assertEquals(Boolean.TRUE, {call});', '  }']
                lines += ['', '  @Test', f'  public void {mn}_unErrorDeComunicacionEsFallo() throws Exception {{',
                          f'    when(restCliente.ejecutarEstado({est})).thenThrow(new Exception("fallo"));',
                          f'    assertEquals(Boolean.FALSE, {call});', '  }']
                continue
            if ret == 'void':
                lines += ['', '  @Test', f'  public void {mn}_invocaElServicio() throws Exception {{', f'    {call};',
                          f'    verify(restCliente).ejecutar(eq({verb}), contains({pf.literal(prefix)}), {body}, org.mockito.ArgumentMatchers.<String>any(){hdr});', '  }']
            else:
                dto = _elem(ret)
                payload = '[{}]' if ret.startswith('List<') else '{}'
                for part in reversed((am.get('responsePath') or '').split('.')):
                    if part:
                        payload = '{"' + part + '":' + payload + '}'
                payload = pf.literal(payload)
                lines += ['', '  @Test', f'  public void {mn}_interpretaLaRespuesta() throws Exception {{',
                          f'    when(restCliente.ejecutar(eq({verb}), contains({pf.literal(prefix)}), {body}, org.mockito.ArgumentMatchers.<String>any(){hdr})).thenReturn({payload});',
                          f'    assertNotNull({call});']
                if ret.startswith('List<'):
                    lines.append(f'    assertEquals(1, {call}.size());')
                lines += ['  }', '', '  @Test', f'  public void {mn}_respuestaVaciaDevuelveNull() throws Exception {{',
                          f'    when(restCliente.ejecutar(eq({verb}), contains({pf.literal(prefix)}), {body}, org.mockito.ArgumentMatchers.<String>any(){hdr})).thenReturn(null);',
                          f'    assertNull({call});', '  }']
            lines += ['', '  @Test(expected = IllegalStateException.class)',
                      f'  public void {mn}_traduceLosErrores() throws Exception {{',
                      f'    when(restCliente.ejecutar(eq({verb}), contains({pf.literal(prefix)}), {body}, org.mockito.ArgumentMatchers.<String>any(){hdr})).thenThrow(new Exception("fallo"));',
                      f'    {call};', '  }']
    return '\n'.join(lines + ['}', ''])
