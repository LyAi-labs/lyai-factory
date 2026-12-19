#!/usr/bin/env python3
"""evidencia_visual · Genera en dev-xplain la pagina de evidencia visual (Playwright + Sistema de Diseno) al llegar a Tu OK."""
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__))); import rutas as R  # noqa: E401,E402
import argparse
import html
import importlib.util
import json
import os
import shutil
import re
import sys
import tempfile
import time

F = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, F)
from entrada import scrub  # noqa: E402
import proyecto  # noqa: E402

_s = importlib.util.spec_from_file_location("medir_ui", os.path.join(F, "medir_ui.py"))
medir_ui = importlib.util.module_from_spec(_s)
_s.loader.exec_module(medir_ui)

DEV_XPLAIN_ROOT = os.environ.get("FACTORY_PUBLISH_DIR") or os.path.join(str(R.STATE_DIR), "evidencia")


class SinCaptura(RuntimeError):
    """No se pudo capturar la app real: la tarea se para; nunca se publica una plantilla como evidencia."""


def _puerto_libre():
    import socket
    with socket.socket() as so:
        so.bind(("127.0.0.1", 0))
        return so.getsockname()[1]


def _compilar(arbol, ev, out):
    """Compila la app de `arbol` en `out` con el comando de la ficha (evidencia.build, con {out})."""
    import subprocess
    r = subprocess.run(["sh", "-c", ev["build"].format(out=out)], cwd=arbol, capture_output=True, text=True, timeout=900)
    if r.returncode or not os.path.isfile(os.path.join(out, "index.html")):
        raise SinCaptura(f"no compila en {arbol}: {(r.stderr or r.stdout)[-400:]}")


def _servir(out, base):
    """Sirve `out` bajo `base` (p. ej. /app-v3/) en un puerto local; devuelve (proceso, url_base)."""
    import subprocess
    raiz = tempfile.mkdtemp(prefix="evid-srv-")
    destino = os.path.join(raiz, base.strip("/")) if base.strip("/") else raiz
    if destino != raiz:
        os.makedirs(os.path.dirname(destino), exist_ok=True)
        os.symlink(out, destino)
    else:
        raiz = out
    port = _puerto_libre()
    pr = subprocess.Popen([sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1"], cwd=raiz,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(0.8)
    return pr, f"http://127.0.0.1:{port}/" + base.strip("/") + ("/" if base.strip("/") else "")


def rutas_afectadas(ev, diff_txt):
    """Pantallas a capturar: las de evidencia.pantallas cuyo patron aparece en un fichero del diff; si ninguna, la ruta por defecto."""
    fs = re.findall(r"^\+\+\+ b/(.+)$", diff_txt or "", re.M)
    rs = [x["ruta"] for x in ev.get("pantallas") or [] if any(re.search(x["patron"], f) for f in fs)]
    return list(dict.fromkeys(rs)) or [ev.get("ruta_defecto", "")]


def _capturar(url, png, ev):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        try:
            c = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, locale=ev.get("locale", "es-ES"))
            pg = c.new_page()
            pg.goto(url, wait_until="networkidle", timeout=60000)
            pg.wait_for_timeout(int(ev.get("espera_ms", 2000)))
            for sel in ev.get("cerrar") or []:
                if pg.locator(sel).count():
                    pg.locator(sel).first.click()
                    pg.wait_for_timeout(600)
            pg.screenshot(path=png)
        finally:
            b.close()


def capturas_reales(cfg, diff_txt, wt, repo, base_sha, dest_dir):
    """Compila la rama base (antes) y el worktree de la tarea (despues) y captura cada pantalla afectada a 390x844.
    Lanza SinCaptura si la ficha no sabe compilar la app o algo falla."""
    import shutil
    import subprocess
    ev = cfg.get("evidencia") or {}
    if not ev.get("build"):
        raise SinCaptura("la ficha del proyecto no define evidencia.build: no se sabe compilar la app para capturarla")
    tmp = tempfile.mkdtemp(prefix="evid-")
    wt_antes = os.path.join(tmp, "antes-wt")
    procs, pares = [], []
    try:
        if subprocess.run(["git", "-C", repo, "worktree", "add", "-q", "--detach", wt_antes, base_sha], capture_output=True).returncode:
            raise SinCaptura(f"no se pudo crear el worktree de la base {base_sha}")
        proyecto.preparar_node_modules(repo, wt_antes, cfg)
        urls = {}
        for nombre, arbol in (("antes", wt_antes), ("despues", wt)):
            out = os.path.join(tmp, nombre)
            _compilar(arbol, ev, out)
            pr, u = _servir(out, ev.get("base", "/"))
            procs.append(pr)
            urls[nombre] = u
        for i, ruta in enumerate(rutas_afectadas(ev, diff_txt), 1):
            par = {"ruta": ruta}
            for nombre in ("antes", "despues"):
                png = f"{nombre}-{i}.png"
                _capturar(urls[nombre] + ruta, os.path.join(dest_dir, png), ev)
                par[nombre] = png
            par["url_despues"] = urls["despues"] + ruta
            par["url_antes"] = urls["antes"] + ruta
            pares.append(par)
        veredicto = medir_ui.medir_con_playwright(url=pares[0]["url_despues"])
        previo = medir_ui.medir_con_playwright(url=pares[0]["url_antes"])
        ya = {h.get("regla_brain") or h.get("detalle", "")[:40] for h in previo.get("hallazgos", [])}
        for h in veredicto.get("hallazgos", []):
            h["ya_estaba_antes"] = (h.get("regla_brain") or h.get("detalle", "")[:40]) in ya
        veredicto["nuevos"] = [h for h in veredicto.get("hallazgos", []) if not h["ya_estaba_antes"]]
        return pares, veredicto
    except SinCaptura:
        raise
    except Exception as e:  # noqa: BLE001
        raise SinCaptura(f"{type(e).__name__}: {e}"[:400])
    finally:
        for pr in procs:
            pr.terminate()
        subprocess.run(["git", "-C", repo, "worktree", "remove", "--force", wt_antes], capture_output=True)
        shutil.rmtree(tmp, ignore_errors=True)


def generar_para_run(run_dir, cfg=None, spec_txt="", diff_txt="", out_root=DEV_XPLAIN_ROOT, wt=None, repo=None, base_sha=None):
    """Compila antes y despues, captura la app REAL con Playwright y publica la evidencia en dev-xplain.
    Sin captura real lanza SinCaptura (la tarea se para): nunca una plantilla (caso 2026-12-10, botones Volumen/Votar)."""
    cfg = cfg or proyecto.cargar()
    slug = cfg.get("slug") or "default"
    tid = os.path.basename(os.path.abspath(run_dir))
    m_tit = re.search(r"^#\s+(.+)", spec_txt or "", re.M)
    titulo = scrub(m_tit.group(1).strip()[:120] if m_tit else f"Evidencia visual · {tid}")
    diff_limpio = scrub(diff_txt or "")

    slug_dir = f"{time.strftime('%Y-%m-%d')}-evidencia-{slug}-{tid[:20]}".lower()
    dest_dir = os.path.join(out_root, slug_dir)
    if not (wt and repo and base_sha):
        raise SinCaptura("faltan worktree, repo o commit base para compilar antes y despues")
    os.makedirs(dest_dir, exist_ok=True)
    try:
        pares, veredicto_ui = capturas_reales(cfg, diff_txt, wt, repo, base_sha, dest_dir)
    except SinCaptura:
        shutil.rmtree(dest_dir, ignore_errors=True)  # sin captura real no queda una pagina a medias
        raise
    figuras = "\n".join(
        f"<div style='display:flex;gap:18px;flex-wrap:wrap;margin-top:12px'><p style='width:100%;margin:0;color:#475569'>Pantalla: <code>{html.escape(x['ruta'] or '/')}</code></p>"
        f"<figure style='margin:0'><figcaption style='font-weight:700'>Antes</figcaption><img src='{x['antes']}' style='width:390px;max-width:100%;border:1px solid #cbd5e1;border-radius:8px'></figure>"
        f"<figure style='margin:0'><figcaption style='font-weight:700'>Despues</figcaption><img src='{x['despues']}' style='width:390px;max-width:100%;border:1px solid #cbd5e1;border-radius:8px'></figure></div>"
        for x in pares)

    hall = "".join(
        f"<li>{'Ya estaba antes' if h.get('ya_estaba_antes') else '<strong>NUEVO</strong>'}: {html.escape(h.get('detalle') or h.get('prueba') or '')}</li>"
        for h in veredicto_ui.get("hallazgos", [])) or "<li>Ninguno</li>"
    filas_ev = "\n".join(
        f"<tr><td style='padding:8px;border-bottom:1px solid #CBD5E1;'><code>{html.escape(e.get('prueba',''))}</code></td>"
        f"<td style='padding:8px;border-bottom:1px solid #CBD5E1;color:#065F46;'>{html.escape(e.get('resultado',''))}</td></tr>"
        for e in veredicto_ui.get("evidencia", [])
    )
    pagina = f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Evidencia Visual · {html.escape(titulo)}</title>
<style>
  body {{ font-family: system-ui, -apple-system, sans-serif; background:#F4F5F7; color:#0F172A; margin:0; padding:24px; }}
  .wrap {{ max-width:980px; margin:0 auto; }}
  .badge {{ display:inline-block; padding:4px 10px; border-radius:999px; background:#065F46; color:#A7F3D0; font-size:12px; font-weight:700; }}
  .panel {{ background:#FFFFFF; border:1px solid #CBD5E1; border-radius:12px; padding:18px; margin-top:16px; }}
  table {{ width:100%; border-collapse:collapse; font-size:13px; }}
  pre {{ background:#F8FAFC; border:1px solid #CBD5E1; border-radius:8px; padding:12px; overflow-x:auto; font-size:12px; color:#0F172A; }}
</style>
</head>
<body>
<div class="wrap">
  <span class="badge">TU OK · CAPTURAS REALES ({html.escape(veredicto_ui.get('status','').upper())})</span>
  <h1 style="margin:10px 0 4px 0;">{html.escape(titulo)}</h1>
  <p style="color:#475569;margin:0;">Proyecto: <strong>{html.escape(slug)}</strong> · Tarea: <code>{html.escape(tid)}</code></p>
  <div class="panel">
    <h2 style="margin-top:0;font-size:16px;">La app real, antes y despues (Playwright 390x844)</h2>
    {figuras}
  </div>
  <div class="panel">
    <h2 style="margin-top:0;font-size:16px;">Hallazgos de UI ({len(veredicto_ui.get('nuevos', []))} nuevos de esta tarea)</h2>
    <ul>{hall}</ul>
  </div>
  <div class="panel">
    <h2 style="margin-top:0;font-size:16px;">Medidas del Sistema de Diseño de LyAi (Playwright 390×844)</h2>
    <table>
      <thead><tr><th style="text-align:left;padding:8px;border-bottom:2px solid #94A3B8;">Regla / Prueba</th><th style="text-align:left;padding:8px;border-bottom:2px solid #94A3B8;">Resultado medido</th></tr></thead>
      <tbody>{filas_ev}</tbody>
    </table>
  </div>
  <div class="panel">
    <h2 style="margin-top:0;font-size:16px;">Diff verificado (sanitizado)</h2>
    <pre>{html.escape(diff_limpio[:8000])}</pre>
  </div>
</div>
</body>
</html>"""
    index_path = os.path.join(dest_dir, "index.html")
    with open(index_path, "w", encoding="utf8") as f:
        f.write(pagina)

    info = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "project": slug,
        "task_id": tid,
        "status_ui": veredicto_ui.get("status"),
        "hallazgos_ui": len(veredicto_ui.get("hallazgos", [])),
        "hallazgos_nuevos": len(veredicto_ui.get("nuevos", [])),
        "capturas": pares,
        "dev_xplain_path": index_path,
        "dev_xplain_url": (f"{R.PREVIEW_URL}/{slug_dir}/" if R.PREVIEW_URL else "file://" + os.path.join(DEV_XPLAIN_ROOT, slug_dir, "index.html")),
    }
    if os.path.isdir(run_dir):
        with open(os.path.join(run_dir, "evidencia_visual.json"), "w", encoding="utf8") as f:
            json.dump(info, f, ensure_ascii=False, indent=2)
    return info


def main(argv=None):
    ap = argparse.ArgumentParser(description="Genera evidencia visual en dev-xplain para una ejecucion de la Factoria.")
    ap.add_argument("run_dir")
    ap.add_argument("--proyecto", default=None)
    ap.add_argument("--spec", default=None)
    ap.add_argument("--out-root", default=DEV_XPLAIN_ROOT)
    ap.add_argument("--wt", required=True)
    ap.add_argument("--base", required=True)
    a = ap.parse_args(argv)
    cfg = proyecto.cargar(a.proyecto)
    spec_txt = open(a.spec, encoding="utf8").read() if a.spec and os.path.isfile(a.spec) else ""
    diff_path = os.path.join(a.run_dir, "r1.diff")
    diff_txt = open(diff_path, encoding="utf8").read() if os.path.isfile(diff_path) else ""
    info = generar_para_run(a.run_dir, cfg=cfg, spec_txt=spec_txt, diff_txt=diff_txt, out_root=a.out_root,
                            wt=a.wt, repo=cfg["repo_dir"], base_sha=a.base)
    print(json.dumps(info, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
