#!/usr/bin/env python3
"""medir_ui · Sonda Playwright del Revisor de UI contra docs/sistema-diseno/ (sin coste de modelos).

Mide sobre una aplicacion web real (--dir o --url) y/o una captura real (--captura) las reglas cuantitativas
de docs/sistema-diseno/reglas-medibles.json (SD-TOK-*, SD-COMP-*, SD-NAV-*, SD-EXT-*) y devuelve un veredicto
conforme a docs/contratos/veredicto.md (validado por nucleo/validar-veredicto.py).
"""
import argparse
import contextlib
import functools
import http.server
import importlib.util
import json
import os
import socket
import sys
import threading

F = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, F)
import proyecto  # noqa: E402

_s = importlib.util.spec_from_file_location("vv", os.path.join(F, "validar-veredicto.py"))
vv = importlib.util.module_from_spec(_s)
_s.loader.exec_module(vv)


JS_SONDA_DOM = """
() => {
  function parseRgb(str) {
    if (!str) return null;
    const m = str.match(/rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)(?:,\\s*([\\d.]+))?\\)/);
    if (!m) return null;
    return { r: +m[1], g: +m[2], b: +m[3], a: m[4] !== undefined ? +m[4] : 1 };
  }
  function lum(c) {
    const a = [c.r, c.g, c.b].map(v => {
      v /= 255;
      return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
    });
    return 0.2126 * a[0] + 0.7152 * a[1] + 0.0722 * a[2];
  }
  function contrast(c1, c2) {
    const l1 = lum(c1), l2 = lum(c2);
    return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
  }
  function effectiveBg(el) {
    let cur = el;
    while (cur && cur !== document.documentElement) {
      const bg = parseRgb(getComputedStyle(cur).backgroundColor);
      if (bg && bg.a >= 0.5) return bg;
      cur = cur.parentElement;
    }
    const bodyBg = parseRgb(getComputedStyle(document.body).backgroundColor);
    if (bodyBg && bodyBg.a >= 0.5) return bodyBg;
    return { r: 255, g: 255, b: 255, a: 1 };
  }
  function isVisible(el) {
    const st = getComputedStyle(el);
    if (st.display === 'none' || st.visibility === 'hidden' || parseFloat(st.opacity || '1') === 0) return false;
    const r = el.getBoundingClientRect();
    return r.width > 2 && r.height > 2 && r.bottom > 0 && r.right > 0 && r.top < window.innerHeight * 2;
  }

  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const scrollW = document.documentElement.scrollWidth;
  const overflowX = Math.max(0, scrollW - vw);

  // SD-TOK-01: Superficie principal
  const bodyBgStr = getComputedStyle(document.body).backgroundColor;
  const bodyBg = parseRgb(bodyBgStr) || { r: 255, g: 255, b: 255, a: 1 };
  const isPureBlack = bodyBg.a > 0.8 && bodyBg.r === 0 && bodyBg.g === 0 && bodyBg.b === 0;

  // SD-TOK-03 / SD-TOK-04 / SD-EXT-02: Textos visibles, contraste, fontSize y opacidad
  const textCandidates = Array.from(document.querySelectorAll('h1,h2,h3,h4,p,span,a,button,label,li,div'));
  const fontSizes = [];
  const opacities = [];
  const contrasts = [];
  let lowContrastSample = null;
  let smallFontSample = null;

  for (const el of textCandidates) {
    if (!isVisible(el)) continue;
    const directText = Array.from(el.childNodes)
      .filter(n => n.nodeType === Node.TEXT_NODE)
      .map(n => n.textContent.trim())
      .join(' ')
      .trim();
    if (!directText) continue;
    const st = getComputedStyle(el);
    const fs = parseFloat(st.fontSize || '16');
    const fw = parseInt(st.fontWeight || '400', 10) || 400;
    const op = parseFloat(st.opacity || '1');
    fontSizes.push(fs);
    opacities.push(op);
    if (fs < 11 && !smallFontSample) {
      smallFontSample = { text: directText.slice(0, 40), fontSize: Math.round(fs * 10) / 10 };
    }
    const fg = parseRgb(st.color);
    const bg = effectiveBg(el);
    if (fg && bg) {
      const ratio = contrast(fg, bg);
      const isLarge = fs >= 24 || (fs >= 18 && fw >= 600);
      const minReq = isLarge ? 3.0 : 4.5;
      contrasts.push({ ratio, ok: ratio >= minReq, minReq });
      if (ratio < minReq && !lowContrastSample) {
        lowContrastSample = {
          text: directText.slice(0, 40),
          ratio: Math.round(ratio * 100) / 100,
          minReq,
          fg: st.color,
          bg: `rgb(${bg.r},${bg.g},${bg.b})`
        };
      }
    }
  }

  fontSizes.sort((a, b) => a - b);
  const minFontPx = fontSizes.length ? Math.round(fontSizes[0] * 10) / 10 : 16;
  const medianFontPx = fontSizes.length ? Math.round(fontSizes[Math.floor(fontSizes.length / 2)] * 10) / 10 : 16;
  const minOpacity = opacities.length ? Math.round(Math.min(...opacities) * 100) / 100 : 1.0;
  const avgOpacity = opacities.length ? Math.round((opacities.reduce((a, b) => a + b, 0) / opacities.length) * 100) / 100 : 1.0;
  const contrastOkCount = contrasts.filter(x => x.ok).length;
  const contrastOkPct = contrasts.length ? Math.round((contrastOkCount / contrasts.length) * 1000) / 10 : 100.0;
  const minContrastRatio = contrasts.length ? Math.round(Math.min(...contrasts.map(x => x.ratio)) * 100) / 100 : 21.0;

  // SD-COMP-01: Imagenes cargadas
  const imgs = Array.from(document.images).filter(isVisible);
  const brokenImgs = imgs.filter(i => !i.complete || i.naturalWidth === 0).map(i => i.getAttribute('src') || 'img');

  // SD-COMP-04 / SD-EXT-01 / SD-EXT-03 / SD-NAV-02: Controles interactivos, area tactil >= 48px y zona de pulgar
  const controls = Array.from(document.querySelectorAll('button, a[href], [role="button"], input[type="button"], input[type="submit"]')).filter(isVisible);
  const heights = [];
  const widths = [];
  let maxCtaHeight = 0;
  let maxCtaWidth = 0;
  let maxBottomRatio = 0;
  let unlabeledCount = 0;
  let smallControlSample = null;

  for (const c of controls) {
    const r = c.getBoundingClientRect();
    const h = Math.round(r.height * 10) / 10;
    const w = Math.round(r.width * 10) / 10;
    heights.push(h);
    widths.push(w);
    if (h >= maxCtaHeight) {
      maxCtaHeight = h;
      maxCtaWidth = Math.max(maxCtaWidth, w);
    }
    const bottomRatio = Math.min(1.0, Math.max(0, r.bottom) / vh);
    if (bottomRatio > maxBottomRatio) maxBottomRatio = Math.round(bottomRatio * 100) / 100;
    const label = (c.innerText || c.getAttribute('aria-label') || c.getAttribute('title') || c.querySelector('img')?.getAttribute('alt') || '').trim();
    if (!label && !c.querySelector('svg')) unlabeledCount++;
    if ((h < 48 || w < 48) && !smallControlSample) {
      smallControlSample = { label: (label || c.tagName).slice(0, 40), width: w, height: h };
    }
  }

  const accessiblePct = controls.length
    ? Math.round(((controls.length - unlabeledCount) / controls.length) * 1000) / 10
    : 100.0;
  const countGe48 = controls.filter(c => {
    const r = c.getBoundingClientRect();
    return r.height >= 48 && r.width >= 48;
  }).length;

  return {
    viewport: { width: vw, height: vh },
    overflow_x_px: overflowX,
    body_bg: bodyBgStr,
    is_pure_black_bg: isPureBlack,
    text_elements_count: contrasts.length,
    contrast_ok_pct: contrastOkPct,
    min_contrast_ratio: minContrastRatio,
    low_contrast_sample: lowContrastSample,
    min_font_px: minFontPx,
    median_font_px: medianFontPx,
    small_font_sample: smallFontSample,
    min_opacity: minOpacity,
    avg_opacity: avgOpacity,
    images_total: imgs.length,
    images_broken: brokenImgs,
    controls_total: controls.length,
    controls_ge_48_count: countGe48,
    max_cta_height_px: maxCtaHeight,
    max_cta_width_px: maxCtaWidth,
    small_control_sample: smallControlSample,
    accessible_controls_pct: accessiblePct,
    max_thumb_zone_ratio: maxBottomRatio
  };
}
"""

JS_SONDA_IMAGEN = """
async (dataUrl) => {
  const img = new Image();
  img.src = dataUrl;
  await new Promise((res, rej) => { img.onload = res; img.onerror = rej; });
  const canvas = document.createElement('canvas');
  const w = img.naturalWidth, h = img.naturalHeight;
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d');
  ctx.drawImage(img, 0, 0);
  const data = ctx.getImageData(0, 0, w, h).data;
  let darkPx = 0, lightPx = 0, midPx = 0, tealAccentPx = 0;
  let lumSum = 0, lumMin = 1, lumMax = 0;
  const step = Math.max(4, Math.floor((w * h) / 25000)) * 4;
  let samples = 0;
  for (let i = 0; i < data.length; i += step) {
    const r = data[i], g = data[i + 1], b = data[i + 2];
    const l = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255;
    lumSum += l;
    if (l < lumMin) lumMin = l;
    if (l > lumMax) lumMax = l;
    if (l < 0.20) darkPx++;
    else if (l > 0.80) lightPx++;
    else midPx++;
    if (g > 130 && b > 140 && r < 90) tealAccentPx++;
    samples++;
  }
  const contrastSpan = (lumMax + 0.05) / (lumMin + 0.05);
  return {
    natural_width: w,
    natural_height: h,
    samples,
    dark_surface_pct: Math.round((darkPx / samples) * 1000) / 10,
    light_surface_pct: Math.round((lightPx / samples) * 1000) / 10,
    mid_surface_pct: Math.round((midPx / samples) * 1000) / 10,
    teal_accent_pct: Math.round((tealAccentPx / samples) * 1000) / 10,
    contrast_span_wcag: Math.round(contrastSpan * 100) / 100
  };
}
"""


@contextlib.contextmanager
def _servir_directorio(directorio):
    class _SilentHandler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

    handler = functools.partial(_SilentHandler, directory=directorio)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        httpd.shutdown()
        httpd.server_close()


def medir_con_playwright(url=None, directorio=None, ruta_html="/index.html", captura_entrada=None, captura_salida=None):
    """Ejecuta las sondas Playwright de docs/sistema-diseno/reglas-medibles.json y devuelve el veredicto de UI."""
    from playwright.sync_api import sync_playwright
    import base64

    reglas_path = os.path.join(proyecto.docs_dir(), "sistema-diseno", "reglas-medibles.json")
    spec_reglas = json.load(open(reglas_path, encoding="utf8"))
    vp_movil = spec_reglas["viewports"]["movil"]

    dom_metrics = None
    img_metrics = None
    target_ref = url or directorio or captura_entrada or "ui"

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport=vp_movil, device_scale_factor=2)
            if directorio or url:
                with (_servir_directorio(directorio) if directorio else contextlib.nullcontext(url)) as base_url:
                    full_url = f"{base_url.rstrip('/')}/{ruta_html.lstrip('/')}" if directorio else url
                    page.goto(full_url, wait_until="load", timeout=20000)
                    page.wait_for_timeout(600)
                    if captura_salida:
                        os.makedirs(os.path.dirname(os.path.abspath(captura_salida)), exist_ok=True)
                        page.screenshot(path=captura_salida, full_page=False)
                    dom_metrics = page.evaluate(JS_SONDA_DOM)
                    png_bytes = open(captura_salida, "rb").read() if captura_salida and os.path.isfile(captura_salida) else page.screenshot(full_page=False)
                    b64 = "data:image/png;base64," + base64.b64encode(png_bytes).decode("ascii")
                    img_metrics = page.evaluate(JS_SONDA_IMAGEN, b64)
            elif captura_entrada:
                png_bytes = open(captura_entrada, "rb").read()
                b64 = "data:image/png;base64," + base64.b64encode(png_bytes).decode("ascii")
                page.set_content("<html><body style='margin:0'><img id='cap' /></body></html>")
                img_metrics = page.evaluate(JS_SONDA_IMAGEN, b64)
        finally:
            browser.close()

    hallazgos = []
    evidencia = []

    if img_metrics:
        evidencia.append({
            "prueba": (
                f"Playwright Chromium sonda de imagen sobre captura real ({target_ref}) · "
                "docs/sistema-diseno/tokens.md (SD-TOK-01, SD-TOK-02, SD-EXT-02)"
            ),
            "resultado": (
                f"Dimensiones={img_metrics['natural_width']}x{img_metrics['natural_height']}px · "
                f"superficie_oscura={img_metrics['dark_surface_pct']}% · "
                f"superficie_clara={img_metrics['light_surface_pct']}% · "
                f"acento_turquesa={img_metrics['teal_accent_pct']}% · "
                f"rango_contraste_WCAG={img_metrics['contrast_span_wcag']}:1"
            ),
        })
        if img_metrics["contrast_span_wcag"] < 4.5:
            hallazgos.append({
                "bloquea": True,
                "categoria": "ux",
                "fichero": str(target_ref),
                "detalle": f"Rango de contraste global en la captura ({img_metrics['contrast_span_wcag']}:1) inferior al umbral solar de 4.5:1.",
                "prueba": f"Playwright canvas luminance span = {img_metrics['contrast_span_wcag']}:1 (< 4.5:1)",
                "regla_brain": "docs/sistema-diseno/navegacion-y-exterior.md · SD-EXT-02",
            })

    if dom_metrics:
        # Evidencias medidas por regla del sistema de diseno
        evidencia.extend([
            {
                "prueba": f"Playwright sonda SD-TOK-01 y SD-TOK-08 en viewport movil {dom_metrics['viewport']['width']}x{dom_metrics['viewport']['height']}",
                "resultado": f"backgroundColor={dom_metrics['body_bg']} (negro_puro={dom_metrics['is_pure_black_bg']}) · overflow_x={dom_metrics['overflow_x_px']}px (umbral <= 1px)",
            },
            {
                "prueba": "Playwright sonda SD-TOK-03 y SD-EXT-02 (contraste WCAG 2.1 y opacidad solar en textos visibles)",
                "resultado": (
                    f"textos_medidos={dom_metrics['text_elements_count']} · "
                    f"cumplimiento_WCAG={dom_metrics['contrast_ok_pct']}% (min_ratio={dom_metrics['min_contrast_ratio']}:1) · "
                    f"opacidad_media={dom_metrics['avg_opacity']} (min={dom_metrics['min_opacity']})"
                ),
            },
            {
                "prueba": "Playwright sonda SD-TOK-04 y SD-COMP-01 (escalado tipografico e integridad de imagenes en tarjetas)",
                "resultado": (
                    f"fontSize_mediana={dom_metrics['median_font_px']}px · fontSize_min={dom_metrics['min_font_px']}px · "
                    f"imagenes_visibles={dom_metrics['images_total']} · rotas={len(dom_metrics['images_broken'])}"
                ),
            },
            {
                "prueba": "Playwright sonda SD-COMP-04, SD-EXT-01, SD-EXT-03 y SD-NAV-02 (area tactil para guantes >= 48px, zona de pulgar y etiquetas)",
                "resultado": (
                    f"controles_visibles={dom_metrics['controls_total']} · "
                    f"controles_ge_48px={dom_metrics['controls_ge_48_count']} · "
                    f"max_CTA={dom_metrics['max_cta_width_px']}x{dom_metrics['max_cta_height_px']}px · "
                    f"zona_pulgar_ratio={dom_metrics['max_thumb_zone_ratio']} · "
                    f"etiquetados_accesibles={dom_metrics['accessible_controls_pct']}%"
                ),
            },
        ])

        # Comprobacion de umbrales normativos de docs/sistema-diseno/reglas-medibles.json
        if dom_metrics["is_pure_black_bg"]:
            hallazgos.append({
                "bloquea": False,
                "categoria": "estilo",
                "fichero": str(target_ref),
                "detalle": "La superficie principal usa negro puro rgb(0, 0, 0) en lugar de azul noche alpino (#081521..#1A253D).",
                "prueba": f"getComputedStyle(document.body).backgroundColor == '{dom_metrics['body_bg']}'",
                "regla_brain": "docs/sistema-diseno/tokens.md · SD-TOK-01",
            })

        if dom_metrics["overflow_x_px"] > 1:
            hallazgos.append({
                "bloquea": True,
                "categoria": "ux",
                "fichero": str(target_ref),
                "detalle": f"Desbordamiento horizontal en movil: scrollWidth supera innerWidth en {dom_metrics['overflow_x_px']} px.",
                "prueba": f"Playwright scrollWidth - innerWidth = {dom_metrics['overflow_x_px']}px (> 1px)",
                "regla_brain": "docs/sistema-diseno/tokens.md · SD-TOK-08",
            })

        if dom_metrics["text_elements_count"] > 0 and dom_metrics["contrast_ok_pct"] < 90.0:
            sample = dom_metrics.get("low_contrast_sample") or {}
            hallazgos.append({
                "bloquea": True,
                "categoria": "ux",
                "fichero": str(target_ref),
                "detalle": (
                    f"Contraste insuficiente bajo sol directo: solo el {dom_metrics['contrast_ok_pct']}% de los textos visibles "
                    f"supera WCAG AA (umbral >= 90%). Ejemplo: '{sample.get('text', '')}' con ratio {sample.get('ratio')}:1 "
                    f"({sample.get('fg')} sobre {sample.get('bg')})."
                ),
                "prueba": f"Playwright WCAG 2.1 contrast_ok_pct={dom_metrics['contrast_ok_pct']}% (< 90%), min_ratio={dom_metrics['min_contrast_ratio']}:1",
                "regla_brain": "docs/sistema-diseno/navegacion-y-exterior.md · SD-EXT-02 (y docs/sistema-diseno/tokens.md · SD-TOK-03)",
            })

        if dom_metrics["min_font_px"] < 11.0 or dom_metrics["median_font_px"] < 14.0:
            sf = dom_metrics.get("small_font_sample") or {}
            hallazgos.append({
                "bloquea": True,
                "categoria": "ux",
                "fichero": str(target_ref),
                "detalle": (
                    f"Tipografia por debajo del minimo legible en exterior: min={dom_metrics['min_font_px']}px (umbral >= 11px), "
                    f"mediana={dom_metrics['median_font_px']}px (umbral >= 14px). Muestra: '{sf.get('text', '')}' ({sf.get('fontSize')}px)."
                ),
                "prueba": f"Playwright getComputedStyle(el).fontSize: min={dom_metrics['min_font_px']}px, mediana={dom_metrics['median_font_px']}px",
                "regla_brain": "docs/sistema-diseno/tokens.md · SD-TOK-04 (y docs/sistema-diseno/navegacion-y-exterior.md · SD-EXT-04)",
            })

        if dom_metrics["images_broken"]:
            hallazgos.append({
                "bloquea": True,
                "categoria": "correccion",
                "fichero": str(target_ref),
                "detalle": f"Imagenes rotas o sin cargar en tarjetas: {dom_metrics['images_broken'][:3]}",
                "prueba": f"Playwright img.naturalWidth == 0 en {len(dom_metrics['images_broken'])} imagen(es)",
                "regla_brain": "docs/sistema-diseno/componentes.md · SD-COMP-01",
            })

        if dom_metrics["controls_total"] > 0 and (dom_metrics["max_cta_height_px"] < 48.0 or dom_metrics["max_cta_width_px"] < 48.0):
            sc = dom_metrics.get("small_control_sample") or {}
            hallazgos.append({
                "bloquea": True,
                "categoria": "ux",
                "fichero": str(target_ref),
                "detalle": (
                    f"Ningun boton o CTA primario alcanza el area tactil minima para guantes (>= 48x48 px): "
                    f"altura maxima medida = {dom_metrics['max_cta_height_px']}px (muestra: '{sc.get('label', '')}' "
                    f"{sc.get('width')}x{sc.get('height')}px)."
                ),
                "prueba": f"Playwright getBoundingClientRect() max_cta={dom_metrics['max_cta_width_px']}x{dom_metrics['max_cta_height_px']}px (< 48x48px)",
                "regla_brain": "docs/sistema-diseno/componentes.md · SD-COMP-04 (y docs/sistema-diseno/navegacion-y-exterior.md · SD-EXT-01)",
            })
        elif dom_metrics["controls_total"] > 0 and dom_metrics["controls_ge_48_count"] < dom_metrics["controls_total"]:
            sc = dom_metrics.get("small_control_sample") or {}
            hallazgos.append({
                "bloquea": False,
                "categoria": "ux",
                "fichero": str(target_ref),
                "detalle": (
                    f"Existen controles secundarios con caja tactil menor de 48x48 px "
                    f"({dom_metrics['controls_ge_48_count']}/{dom_metrics['controls_total']} cumplen >= 48x48 px; "
                    f"muestra: '{sc.get('label', '')}' {sc.get('width')}x{sc.get('height')}px)."
                ),
                "prueba": f"Playwright getBoundingClientRect() en {dom_metrics['controls_total']} controles interactivos",
                "regla_brain": "docs/sistema-diseno/navegacion-y-exterior.md · SD-EXT-01",
            })

        if dom_metrics["controls_total"] > 0 and dom_metrics["max_thumb_zone_ratio"] < 0.33:
            hallazgos.append({
                "bloquea": True,
                "categoria": "ux",
                "fichero": str(target_ref),
                "detalle": (
                    f"Los controles interactivos quedan fuera de la zona de pulgar inferior para uso con una sola mano "
                    f"(max rect.bottom / innerHeight = {dom_metrics['max_thumb_zone_ratio']} < 0.33)."
                ),
                "prueba": f"Playwright max_thumb_zone_ratio={dom_metrics['max_thumb_zone_ratio']} (< 0.33)",
                "regla_brain": "docs/sistema-diseno/navegacion-y-exterior.md · SD-EXT-03",
            })

    bloqueantes = [h for h in hallazgos if h.get("bloquea")]
    status = "rechazado" if bloqueantes else "aprobado"
    veredicto = {
        "rol": "ui",
        "status": status,
        "hallazgos": hallazgos,
        "evidencia": evidencia,
        "sin_comprobar": [
            "Comportamiento nativo en dispositivo fisico Android (medido en Chromium headless Playwright a 390x844 @2x)"
        ],
        "fuera_de_alcance": [],
        "incidencias": [],
        "medidas_playwright": {
            "dom": dom_metrics,
            "imagen": img_metrics,
            "captura_salida": captura_salida,
        },
    }
    errores_contrato = vv.fallos(veredicto)
    if errores_contrato:
        raise RuntimeError(f"veredicto generado incumple contrato: {errores_contrato}")
    return veredicto


def main(argv=None):
    ap = argparse.ArgumentParser(description="Mide una UI real o captura con Playwright contra docs/sistema-diseno/")
    ap.add_argument("--url", default=None, help="URL en vivo a medir")
    ap.add_argument("--dir", default=None, help="Directorio estatico de la app para servir y medir")
    ap.add_argument("--ruta", default="/index.html", help="Ruta HTML dentro de --dir")
    ap.add_argument("--captura", default=None, help="Ruta a una captura PNG existente para analizar")
    ap.add_argument("--captura-salida", default=None, help="Ruta donde guardar la captura PNG tomada por Playwright")
    ap.add_argument("--salida", default=None, help="Fichero donde guardar el veredicto JSON")
    a = ap.parse_args(argv)

    if not (a.url or a.dir or a.captura):
        ap.error("Indica al menos uno de: --url, --dir o --captura")

    v = medir_con_playwright(
        url=a.url,
        directorio=a.dir,
        ruta_html=a.ruta,
        captura_entrada=a.captura,
        captura_salida=a.captura_salida,
    )
    txt = json.dumps(v, ensure_ascii=False, indent=2)
    if a.salida:
        os.makedirs(os.path.dirname(os.path.abspath(a.salida)), exist_ok=True)
        with open(a.salida, "w", encoding="utf8") as f:
            f.write(txt + "\n")
    print(txt)
    return 0 if v["status"] in ("aprobado", "rechazado") else 1


if __name__ == "__main__":
    sys.exit(main())
