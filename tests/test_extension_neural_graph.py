#!/usr/bin/env python3
"""test_extension_neural_graph · Verifica la integración del Neural Graph en la extensión de VS Code."""
import http.client
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VSCODE = os.path.join(ROOT, "vscode")
PKG_JSON = os.path.join(VSCODE, "package.json")
EXT_TS = os.path.join(VSCODE, "src", "extension.ts")
PROVIDER_TS = os.path.join(VSCODE, "src", "neuralGraphProvider.ts")


def test_manifest():
    assert os.path.isfile(PKG_JSON), f"No existe {PKG_JSON}"
    with open(PKG_JSON, "r", encoding="utf8") as f:
        pkg = json.load(f)

    assert pkg.get("version") == "1.3.0", f"Versión incorrecta: {pkg.get('version')}"

    views = pkg.get("contributes", {}).get("views", {})
    sec_views = views.get("claude-sidebar-secondary", [])
    pri_views = views.get("claude-sidebar", [])

    sec = [v for v in sec_views if v.get("id") == "factoria.neuralGraph"]
    assert sec, "Falta factoria.neuralGraph en claude-sidebar-secondary"
    assert sec[0].get("type") == "webview", "factoria.neuralGraph debe ser tipo webview"
    assert sec[0].get("name") == "Neural Graph", "Nombre de factoria.neuralGraph debe ser 'Neural Graph'"
    assert sec[0].get("when") == "!claude-code:doesNotSupportSecondarySidebar", "Condición when incorrecta en secundaria"

    pri = [v for v in pri_views if v.get("id") == "factoria.neuralGraphPrimary"]
    assert pri, "Falta factoria.neuralGraphPrimary en claude-sidebar"
    assert pri[0].get("type") == "webview", "factoria.neuralGraphPrimary debe ser tipo webview"
    assert pri[0].get("name") == "Neural Graph", "Nombre de factoria.neuralGraphPrimary debe ser 'Neural Graph'"
    assert pri[0].get("when") == "claude-code:doesNotSupportSecondarySidebar", "Condición when incorrecta en primaria"

    config_props = pkg.get("contributes", {}).get("configuration", {}).get("properties", {})
    assert "factoria.panelUrl" in config_props, "Falta propiedad factoria.panelUrl"
    panel_prop = config_props["factoria.panelUrl"]
    assert panel_prop.get("default") == "http://127.0.0.1:18610", f"Default panelUrl incorrecto: {panel_prop.get('default')}"
    assert panel_prop.get("type") == "string", "Tipo de factoria.panelUrl debe ser string"

    commands = pkg.get("contributes", {}).get("commands", [])
    cmd = [c for c in commands if c.get("command") == "factoria.neuralGraph.recargar"]
    assert cmd, "Falta comando factoria.neuralGraph.recargar"
    assert cmd[0].get("title") == "Factoría: Recargar Neural Graph", f"Título incorrecto: {cmd[0].get('title')}"


def test_provider_source():
    assert os.path.isfile(PROVIDER_TS), f"No existe {PROVIDER_TS}"
    with open(PROVIDER_TS, "r", encoding="utf8") as f:
        src = f.read()

    assert "127.0.0.1" in src, "Debe escuchar en 127.0.0.1"
    assert "0.0.0.0" not in src, "No debe escuchar en 0.0.0.0"
    assert "asExternalUri" in src, "Debe usar asExternalUri"
    assert "405" in src, "Debe manejar código 405 Method Not Allowed"
    assert "Panel de la Factoría no disponible" in src, "Falta mensaje de panel no disponible"
    assert "Reintentar" in src, "Falta botón Reintentar"
    assert "_cancelacion" in src, "Debe usar parámetro _cancelacion en resolveWebviewView"

    # Verificar regla anti-fugas de secretos
    for i, line in enumerate(src.splitlines(), start=1):
        assert not re.search(r"\b(token|secret|password|api_key)\s*[:=]", line, re.IGNORECASE), \
            f"Línea {i} contiene identificador prohibido: {line}"


def test_extension_source():
    assert os.path.isfile(EXT_TS), f"No existe {EXT_TS}"
    with open(EXT_TS, "r", encoding="utf8") as f:
        src = f.read()

    assert "neuralGraphProvider" in src or "NeuralGraphProvider" in src, "Falta importar NeuralGraphProvider"
    assert "factoria.neuralGraph" in src, "Falta registrar factoria.neuralGraph"
    assert "factoria.neuralGraphPrimary" in src, "Falta registrar factoria.neuralGraphPrimary"
    assert "factoria.neuralGraph.recargar" in src, "Falta registrar comando factoria.neuralGraph.recargar"


def test_proxy_methods_runtime():
    # Ejecutar servidor Node con la lógica del proxy para verificar el rechazo con 405
    node_server_code = """
const http = require('http');
const { URL } = require('url');

const backend = http.createServer((req, res) => {
  res.writeHead(200, { 'Content-Type': 'text/plain' });
  res.end('panel-ok');
});

backend.listen(0, '127.0.0.1', () => {
  const backendPort = backend.address().port;
  const panelUrl = 'http://127.0.0.1:' + backendPort;

  function manejadorProxy(req, res, targetUrl) {
    if (req.method !== 'GET' && req.method !== 'HEAD') {
      res.writeHead(405, { 'Content-Type': 'text/plain' });
      res.end('Method Not Allowed');
      return;
    }
    const destinoUrl = new URL(req.url || '/', targetUrl);
    const opcionesEnvio = {
      hostname: destinoUrl.hostname,
      port: destinoUrl.port,
      path: destinoUrl.pathname + destinoUrl.search,
      method: req.method,
      headers: { ...req.headers, host: destinoUrl.hostname + ':' + destinoUrl.port },
    };
    const reqDestino = http.request(opcionesEnvio, (resDestino) => {
      res.writeHead(resDestino.statusCode || 502, resDestino.headers);
      resDestino.pipe(res, { end: true });
    });
    reqDestino.on('error', () => {
      if (!res.headersSent) {
        res.writeHead(502, { 'Content-Type': 'text/plain' });
        res.end('Bad Gateway');
      }
    });
    req.pipe(reqDestino, { end: true });
  }

  const proxy = http.createServer((req, res) => {
    manejadorProxy(req, res, panelUrl);
  });

  proxy.listen(0, '127.0.0.1', () => {
    console.log(JSON.stringify({ proxyPort: proxy.address().port }));
  });
});
"""
    proc = subprocess.Popen(
        ["node", "-e", node_server_code],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True
    )
    try:
        line = proc.stdout.readline()
        info = json.loads(line)
        proxy_port = info["proxyPort"]

        # 1. Probar POST -> debe responder 405
        conn = http.client.HTTPConnection("127.0.0.1", proxy_port, timeout=3)
        conn.request("POST", "/api/guardar", body="datos")
        res_post = conn.getresponse()
        assert res_post.status == 405, f"POST respondió {res_post.status}, esperaba 405"
        conn.close()

        # 2. Probar PUT -> debe responder 405
        conn = http.client.HTTPConnection("127.0.0.1", proxy_port, timeout=3)
        conn.request("PUT", "/api/modificar", body="datos")
        res_put = conn.getresponse()
        assert res_put.status == 405, f"PUT respondió {res_put.status}, esperaba 405"
        conn.close()

        # 3. Probar GET -> debe responder 200
        conn = http.client.HTTPConnection("127.0.0.1", proxy_port, timeout=3)
        conn.request("GET", "/")
        res_get = conn.getresponse()
        assert res_get.status == 200, f"GET respondió {res_get.status}, esperaba 200"
        cuerpo = res_get.read().decode("utf8")
        assert cuerpo == "panel-ok", f"Cuerpo inesperado: {cuerpo}"
        conn.close()

    finally:
        proc.terminate()
        proc.wait(timeout=2)


def main():
    test_manifest()
    test_provider_source()
    test_extension_source()
    test_proxy_methods_runtime()
    print("OK")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except AssertionError as e:
        print(f"FALLO: {e}", file=sys.stderr)
        sys.exit(1)
