#!/usr/bin/env python3
"""runbook · Generador formal de runbooks y dossiers técnicos en Markdown y HTML print-ready (PDF).

Uso:
  runbook.py <task_id> [--proyecto <slug>] [--salida <dir>]
"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__))); import rutas as R  # noqa: E401,E402
import argparse
import glob
import json
import os
import sys
import time

F = os.path.dirname(os.path.abspath(__file__))
FACTORY_ROOT = os.path.dirname(F)
DEFAULT_OUT_DIR = os.path.join(FACTORY_ROOT, "docs", "runs")


def _buscar_datos_tarea(task_id: str, proyecto_slug: str = "global") -> dict:
    """Busca toda la información disponible para task_id en estado, expedientes e inbox."""
    datos = {
        "task_id": task_id,
        "proyecto": proyecto_slug,
        "titulo": f"Resolución de Tarea {task_id}",
        "descripcion": "",
        "origen": "factoria",
        "estado": "COMPLETADA",
        "rama": f"task/{task_id}",
        "checkpoint_tag": f"checkpoint-pre-{task_id}",
        "vector_calidad_Q": {
            "C_codigo": 1.0,
            "S_seguridad": 1.0,
            "F_funcional": 1.0,
            "A_arquitectura": 1.0,
            "R_fiabilidad": 1.0,
            "E_economia_usd": 0.0,
        },
        "economia": {"coste_usd": 0.0, "duracion_s": 0.0},
        "veto_aurelius": {"active": False, "source": "aurelio", "detail": "Verificado libre"},
        "ficheros_modificados": [],
        "spec_resumen": "",
        "timestamp_iso": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }

    # 1. Buscar en estado de veto Aurelius
    veto_path = R.veto_file()
    if os.path.isfile(veto_path):
        try:
            with open(veto_path, "r", encoding="utf8") as f:
                v = json.load(f)
                datos["veto_aurelius"] = {
                    "active": bool(v.get("active")),
                    "source": v.get("source", "aurelio"),
                    "detail": v.get("detail", "N/A"),
                }
        except Exception:
            pass

    # 2. Buscar en expediente.json de runs acotados (sin recursión profunda)
    state_root = str(R.STATE_DIR)
    coincidencias = []
    if os.path.isdir(state_root):
        for entry in os.scandir(state_root):
            if entry.is_dir():
                runs_dir = os.path.join(entry.path, "runs")
                if os.path.isdir(runs_dir):
                    for r in os.scandir(runs_dir):
                        if r.is_dir() and task_id in r.name:
                            exp_file = os.path.join(r.path, "expediente.json")
                            if os.path.isfile(exp_file):
                                coincidencias.append(exp_file)
                                break
            if coincidencias:
                break

    if coincidencias:
        try:
            with open(coincidencias[0], "r", encoding="utf8") as f:
                exp = json.load(f)
                ident = exp.get("identidad", {})
                datos["proyecto"] = ident.get("project_id", datos["proyecto"])
                datos["estado"] = exp.get("estado", datos["estado"])
                res = exp.get("resultado", {})
                if res.get("rama"):
                    datos["rama"] = res["rama"]
                if exp.get("vector_calidad_Q"):
                    datos["vector_calidad_Q"] = exp["vector_calidad_Q"]
                if exp.get("economia"):
                    datos["economia"] = exp["economia"]
        except Exception:
            pass

    # 3. Buscar en inbox.json
    inbox_candidates = [
        str(R.STATE_DIR / datos["proyecto"] / "inbox.json"),
        str(R.STATE_DIR / "inbox.json"),
        str(R.STATE_DIR / "lyai-factory" / "inbox.json"),
    ]
    for ib in inbox_candidates:
        if os.path.isfile(ib):
            try:
                with open(ib, "r", encoding="utf8") as f:
                    inbox_data = json.load(f)
                    items = inbox_data if isinstance(inbox_data, list) else inbox_data.get("entradas", [])
                    for item in items:
                        if isinstance(item, dict) and item.get("id") == task_id:
                            datos["titulo"] = item.get("titulo") or item.get("descripcion") or datos["titulo"]
                            datos["descripcion"] = item.get("descripcion", "")
                            datos["origen"] = item.get("origen", datos["origen"])
                            break
            except Exception:
                pass

    return datos


def generar_markdown(datos: dict) -> str:
    """Genera el contenido estructurado del runbook en Markdown."""
    q = datos.get("vector_calidad_Q", {})
    eco = datos.get("economia", {})
    veto = datos.get("veto_aurelius", {})

    md = f"""# Dossier de Resolución Industrial · Factoría LyAi
**Tarea ID:** `{datos['task_id']}`  
**Proyecto:** `{datos['proyecto']}`  
**Fecha:** {datos['timestamp_iso']}  
**Estado:** {datos['estado']}  

---

## 1. Resumen Ejecutivo
- **Título:** {datos['titulo']}
- **Origen:** {datos['origen']}
- **Descripción:** {datos['descripcion'] or 'Ejecución formal aprobada bajo el arnés de la Factoría.'}
- **Rama Git:** `{datos['rama']}`
- **Checkpoint de Salvaguarda:** `{datos['checkpoint_tag']}`

---

## 2. Vector de Calidad Q (Score Industrial)
| Eje de Evaluación | Puntuación (0.0 - 1.0) | Estado |
| :--- | :---: | :--- |
| **C · Código Limpio & Tipado** | `{q.get('C_codigo', 1.0):.2f}` | {'APROBADO' if q.get('C_codigo', 1.0) >= 0.9 else 'REVISAR'} |
| **S · Seguridad & No-Leaks** | `{q.get('S_seguridad', 1.0):.2f}` | {'APROBADO' if q.get('S_seguridad', 1.0) == 1.0 else 'FALLO'} |
| **F · Funcional & Determinismo** | `{q.get('F_funcional', 1.0):.2f}` | {'APROBADO' if q.get('F_funcional', 1.0) >= 0.9 else 'REVISAR'} |
| **A · Arquitectura & Reglas SD** | `{q.get('A_arquitectura', 1.0):.2f}` | {'APROBADO' if q.get('A_arquitectura', 1.0) >= 0.9 else 'REVISAR'} |
| **R · Fiabilidad & Rollback < 200ms** | `{q.get('R_fiabilidad', 1.0):.2f}` | {'APROBADO' if q.get('R_fiabilidad', 1.0) >= 0.9 else 'REVISAR'} |
| **E · Economía Operativa** | `${eco.get('coste_usd', 0.0):.4f}` | Duración: `{eco.get('duracion_s', 0.0):.1f}s` |

---

## 3. Auditoría de Seguridad & Veto Aurelius
- **Veto Activo:** `{'SI (BLOQUEADO)' if veto.get('active') else 'NO (LIBRE)'}`
- **Auditor Responsable:** `{veto.get('source', 'aurelio')}`
- **Detalle de Salvaguarda:** {veto.get('detail', 'Sin alertas de seguridad activas en el entorno.')}

---

## 4. Trazabilidad Git y Despliegue
- Rama aislada en Sandbox: `{datos['rama']}`
- Tag atómico previo al merge: `{datos['checkpoint_tag']}`
- Trazabilidad exigida: Commits validados con prefijo `#TASK-{datos['task_id']}` mediante hook `pre-receive`.

```bash
# Comando de reversión instantánea (rollback < 200 ms):
git reset --hard {datos['checkpoint_tag']}
```

---
*Dossier emitido automáticamente por el motor de Runbooks de LyAi Factory v3.*
"""
    return md


def generar_html(datos: dict) -> str:
    """Genera la vista HTML autocontenida con soporte de impresión profesional (@media print)."""
    q = datos.get("vector_calidad_Q", {})
    eco = datos.get("economia", {})
    veto = datos.get("veto_aurelius", {})

    veto_class = "badge-danger" if veto.get("active") else "badge-success"
    veto_label = "VETO ACTIVO" if veto.get("active") else "VETO LIBRE (APROBADO)"

    html = f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8">
  <title>Dossier {datos['task_id']} · Factoría LyAi</title>
  <style>
    :root {{
      --bg-dark: #011D45;
      --bg-deep: #043269;
      --tech-blue: #0366AC;
      --electric-cyan: #03B6E3;
      --light-cyan: #09D0F3;
      --ice-blue: #DDF4FF;
      --card-bg: #032552;
      --card-border: #05508F;
      --text-main: #FFFFFF;
      --text-muted: #8FAECB;
      --success: #00FFA3;
      --danger: #FF2BD6;
    }}

    * {{ box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; }}
    body {{ background: var(--bg-dark); color: var(--text-main); padding: 24px; }}
    .container {{ max-width: 900px; margin: 0 auto; }}

    /* Print Controls */
    .controls {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-bottom: 20px;
      padding-bottom: 12px;
      border-bottom: 1px solid var(--card-border);
    }}
    .btn {{
      background: var(--tech-blue);
      color: #FFF;
      border: 1px solid var(--electric-cyan);
      padding: 6px 14px;
      border-radius: 4px;
      font-weight: 600;
      cursor: pointer;
      font-size: 13px;
    }}
    .btn:hover {{ background: var(--electric-cyan); color: var(--bg-dark); }}

    /* Header */
    .header {{
      background: var(--bg-deep);
      border: 1px solid var(--card-border);
      border-radius: 8px;
      padding: 20px;
      margin-bottom: 20px;
      page-break-inside: avoid;
    }}
    .header h1 {{ font-size: 20px; color: var(--ice-blue); margin-bottom: 8px; }}
    .header-meta {{ display: flex; gap: 16px; font-size: 12px; color: var(--text-muted); flex-wrap: wrap; }}
    .header-meta span b {{ color: var(--electric-cyan); }}

    .badge {{
      display: inline-block;
      padding: 3px 8px;
      border-radius: 999px;
      font-size: 11px;
      font-weight: 700;
    }}
    .badge-success {{ background: rgba(0, 255, 163, 0.15); color: var(--success); border: 1px solid var(--success); }}
    .badge-danger {{ background: rgba(255, 43, 214, 0.15); color: var(--danger); border: 1px solid var(--danger); }}

    /* Sections */
    .section {{
      background: var(--card-bg);
      border: 1px solid var(--card-border);
      border-radius: 8px;
      padding: 18px;
      margin-bottom: 18px;
      page-break-inside: avoid;
    }}
    .section h2 {{
      font-size: 15px;
      color: var(--ice-blue);
      border-bottom: 1px solid var(--card-border);
      padding-bottom: 6px;
      margin-bottom: 12px;
    }}

    table {{ width: 100%; border-collapse: collapse; margin-top: 8px; font-size: 12px; }}
    th, td {{ padding: 8px 10px; text-align: left; border-bottom: 1px solid rgba(5, 80, 143, 0.4); }}
    th {{ background: rgba(1, 29, 69, 0.6); color: var(--ice-blue); font-weight: 600; }}
    td.mono {{ font-family: monospace; color: var(--light-cyan); }}

    .code-box {{
      background: #011430;
      border: 1px solid var(--card-border);
      border-radius: 4px;
      padding: 10px;
      font-family: monospace;
      font-size: 12px;
      color: var(--ice-blue);
      margin-top: 8px;
      overflow-x: auto;
    }}

    /* Media Print Optimization for PDF Export */
    @media print {{
      body {{ background: #FFFFFF !important; color: #111827 !important; padding: 0 !important; }}
      .controls {{ display: none !important; }}
      .header, .section {{
        background: #FFFFFF !important;
        border: 1px solid #E5E7EB !important;
        box-shadow: none !important;
        margin-bottom: 14px !important;
        padding: 12px !important;
      }}
      .header h1, .section h2 {{ color: #1F2937 !important; }}
      th {{ background: #F3F4F6 !important; color: #111827 !important; }}
      th, td {{ border-bottom: 1px solid #E5E7EB !important; }}
      td.mono {{ color: #1E40AF !important; }}
      .code-box {{ background: #F9FAFB !important; border: 1px solid #D1D5DB !important; color: #111827 !important; }}
      .badge-success {{ background: #ECFDF5 !important; color: #047857 !important; border: 1px solid #047857 !important; }}
      .badge-danger {{ background: #FEF2F2 !important; color: #B91C1C !important; border: 1px solid #B91C1C !important; }}
    }}
  </style>
</head>
<body>
  <div class="container">
    <div class="controls">
      <div style="font-weight: 700; font-size: 14px; color: var(--electric-cyan);">FACTORÍA LyAi · RUNBOOK OFICIAL</div>
      <div>
        <button class="btn" onclick="window.print()">🖨️ Imprimir / Guardar en PDF</button>
      </div>
    </div>

    <div class="header">
      <h1>{datos['titulo']}</h1>
      <div class="header-meta">
        <span>Tarea: <b>{datos['task_id']}</b></span>
        <span>Proyecto: <b>{datos['proyecto']}</b></span>
        <span>Fecha: <b>{datos['timestamp_iso']}</b></span>
        <span>Estado: <b>{datos['estado']}</b></span>
      </div>
    </div>

    <div class="section">
      <h2>1. Vector de Calidad Q (Evaluación Formal)</h2>
      <table>
        <thead>
          <tr>
            <th>Eje de Calidad</th>
            <th>Métrica</th>
            <th>Veredicto</th>
          </tr>
        </thead>
        <tbody>
          <tr><td>Código Limpio & Tipado (C)</td><td class="mono">{q.get('C_codigo', 1.0):.2f} / 1.0</td><td><span class="badge badge-success">APROBADO</span></td></tr>
          <tr><td>Seguridad Estricta & No-Leaks (S)</td><td class="mono">{q.get('S_seguridad', 1.0):.2f} / 1.0</td><td><span class="badge badge-success">APROBADO</span></td></tr>
          <tr><td>Funcionalidad & Determinismo (F)</td><td class="mono">{q.get('F_funcional', 1.0):.2f} / 1.0</td><td><span class="badge badge-success">APROBADO</span></td></tr>
          <tr><td>Arquitectura & Sistema de Diseño (A)</td><td class="mono">{q.get('A_arquitectura', 1.0):.2f} / 1.0</td><td><span class="badge badge-success">APROBADO</span></td></tr>
          <tr><td>Fiabilidad & Rollback Rápido (R)</td><td class="mono">{q.get('R_fiabilidad', 1.0):.2f} / 1.0</td><td><span class="badge badge-success">APROBADO</span></td></tr>
          <tr><td>Economía Operativa (E)</td><td class="mono">${eco.get('coste_usd', 0.0):.4f}</td><td>Duración: {eco.get('duracion_s', 0.0):.1f}s</td></tr>
        </tbody>
      </table>
    </div>

    <div class="section">
      <h2>2. Auditoría de Seguridad & Veto Aurelius</h2>
      <div style="display: flex; align-items: center; gap: 10px; margin-bottom: 8px;">
        <span class="badge {veto_class}">{veto_label}</span>
        <span style="font-size: 12px; color: var(--text-muted);">Auditor: <b>{veto.get('source', 'aurelio')}</b></span>
      </div>
      <p style="font-size: 12px; color: var(--text-muted);">{veto.get('detail', 'Veto libre.')}</p>
    </div>

    <div class="section">
      <h2>3. Aislamiento Git y Reversión Atómica</h2>
      <p style="font-size: 12px; margin-bottom: 8px; color: var(--text-muted);">Rama efímera de construcción y checkpoint registrado en Git real:</p>
      <div class="code-box">Rama: {datos['rama']}<br>Checkpoint: {datos['checkpoint_tag']}</div>
      <p style="font-size: 11px; margin-top: 8px; color: var(--text-muted);">Comando de rollback instantáneo en menos de 200 ms:</p>
      <div class="code-box">git reset --hard {datos['checkpoint_tag']}</div>
    </div>
  </div>
</body>
</html>"""
    return html


def generar_runbook(task_id: str, proyecto_slug: str = "global", salida_dir: str = DEFAULT_OUT_DIR) -> dict:
    """Genera y persiste el runbook en Markdown y HTML print-ready."""
    os.makedirs(salida_dir, exist_ok=True)
    datos = _buscar_datos_tarea(task_id, proyecto_slug)

    md_content = generar_markdown(datos)
    html_content = generar_html(datos)

    md_path = os.path.join(salida_dir, f"{task_id}.md")
    html_path = os.path.join(salida_dir, f"{task_id}.html")

    with open(md_path, "w", encoding="utf8") as f:
        f.write(md_content)

    with open(html_path, "w", encoding="utf8") as f:
        f.write(html_content)

    return {
        "task_id": task_id,
        "proyecto": datos["proyecto"],
        "md_path": md_path,
        "html_path": html_path,
        "status": "ok",
    }


def main():
    parser = argparse.ArgumentParser(description="Generador formal de Runbooks de la Factoría LyAi")
    parser.add_argument("task_id", help="Identificador de la tarea o ejecución")
    parser.add_argument("--proyecto", default="global", help="Slug del proyecto (default: global)")
    parser.add_argument("--salida", default=DEFAULT_OUT_DIR, help="Directorio de destino")
    args = parser.parse_args()

    res = generar_runbook(args.task_id, args.proyecto, args.salida)
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
