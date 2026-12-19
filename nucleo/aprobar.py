#!/usr/bin/env python3
"""Aprobacion de Ignacio por Telegram o VS Code: aprobar.py <id-de-spec> [--proyecto <slug>] [--auto].
Lanza el orquestador y le avisa del resultado. Solo construye en una rama aislada: nunca fusiona, hace push ni despliega.
--auto (t-af14768fa3): autoaprobado con controles, DESACTIVADO salvo vigencia fijada por Ignacio en docs/autoaprobado.json;
solo aprueba si pasan TODAS las puertas y la construccion sigue terminando en ESPERANDO_A_IGNACIO."""
import os as _o, sys as _s; _s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__))); import rutas as R  # noqa: E401,E402
import argparse
import importlib.util
import json
import os
import re
import subprocess
import sys

F = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, F)
import analizar as A  # noqa: E402
import proyecto as P  # noqa: E402

RIESGOS_AUTO = ("visual", "codigo")  # lista blanca: lo demas (datos, seguridad, critico-dominio, infra, ilegible) rechaza
CLIENTE_IDONEIDAD = None  # inyectable en pruebas; None = cliente por defecto de idoneidad.py


def avisar(t):
    subprocess.run([R.NOTIFY_CMD or "true", t, "--tag", "FACTORY-APROBAR"], capture_output=True, timeout=60,
                   env={**os.environ, "LYAI_NOTIFY_CHAT_ID": os.environ.get("TG_SUPERGROUP_CHAT_ID", "-1003957820393")})  # al tema Factoría del supergrupo (2026-11-13)


def _marcar_aprobada(state_dir, spec_id):
    if not state_dir or not spec_id:
        return
    R.dir_privado(state_dir)
    p = os.path.join(state_dir, "aprobadas.json")
    actual = []
    if os.path.isfile(p):
        try:
            actual = list(json.load(open(p, encoding="utf8")))
        except (OSError, ValueError):
            actual = []
    if spec_id not in actual:
        actual.append(spec_id)
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf8") as f:
            json.dump(actual, f, ensure_ascii=False, indent=1)
        os.replace(tmp, p)


MODOS = ("auto", "visual", "express", "factoria", "blindado")


def _validador():
    sp = importlib.util.spec_from_file_location("validar_spec_aprobar", os.path.join(F, "validar-spec.py"))
    m = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(m)
    return m


def puerta_riesgo(h):
    r = (h or {}).get("riesgo")
    if r in RIESGOS_AUTO:
        return True, ""
    return False, f"riesgo «{r or 'sin declarar'}» no entra en el autoaprobado (solo visual o codigo)"


def puerta_humano(h):
    if (h or {}).get("humano") == "no":
        return True, ""
    return False, "la spec exige humano (el autoaprobado requiere humano: no)"


def _ficheros_declarados(texto):
    m = re.search(r"^## Ficheros\s*\n(.*?)(?=^## |\Z)", texto or "", re.M | re.S)
    if not m:
        return []
    out = []
    for linea in m.group(1).splitlines():
        c = re.match(r"\s*- .*?`([^`\s]+)`", linea)
        if c:
            out.append(c.group(1))
    return out


def _entrada_original(state_dir, spec_id):
    """Texto de la tarea que motivo la spec (tareas.jsonl). Sin ella no hay con que contrastar: falla cerrado."""
    try:
        with open(os.path.join(state_dir, "tareas.jsonl"), encoding="utf8") as f:
            for linea in f:
                try:
                    x = json.loads(linea)
                except ValueError:
                    continue
                if isinstance(x, dict) and x.get("id") and (spec_id.startswith(x["id"]) or x["id"].startswith(spec_id)):
                    return f"{x.get('titulo', '')}\n{x.get('detalle', '')}".strip()
    except OSError:
        pass
    return ""


def autoaprobar(spec_id, fich, cfg, ficha=None):
    """(ok, motivos). Todas las puertas, en orden; falla cerrado. No marca nada: eso lo hace main si ok."""
    import orquestar as O  # noqa: E402  carga perezosa: el flujo manual no lo necesita
    import router as R  # noqa: E402
    import idoneidad as I  # noqa: E402
    st = cfg["state_dir"]
    es_sdd = fich.endswith("/spec.md")
    carpeta = os.path.dirname(fich) if es_sdd else None
    try:
        with open(fich, encoding="utf8") as f:
            texto = f.read()
    except OSError:
        return False, ["spec ilegible"]
    V = _validador()
    h = V.cabecera(texto)
    if h is None:
        return False, ["spec sin cabecera"]
    for puerta in (puerta_riesgo, puerta_humano):
        ok, m = puerta(h)
        if not ok:
            return False, [m]
    fallos = V.validar_sdd(carpeta) if es_sdd else V.validar_ftd(fich)
    if fallos:
        return False, ["validar-spec: " + "; ".join(fallos)[:300]]
    plan = ""
    if es_sdd:
        import coherencia_sdd  # noqa: E402
        try:
            v = coherencia_sdd.verificar_sdd(carpeta)
        except Exception as e:  # noqa: BLE001
            return False, [f"coherencia SDD sin veredicto: {e}"]
        if v.get("status") != "aprobado":
            return False, ["coherencia SDD no aprobada"]
        try:
            with open(os.path.join(carpeta, "plan.md"), encoding="utf8") as f:
                plan = f.read()
        except OSError:
            return False, ["plan.md ilegible"]
    modo, m = O.modo_autoaprobado(st)
    if modo != "auto":
        return False, [f"solo_humano: {m}"]
    ok, ms = R.autoaprobable(rutas=_ficheros_declarados(plan if es_sdd else texto), slug_o_ruta=ficha)
    if not ok:
        return False, ["router: " + "; ".join(ms)]
    veredicto = I.evaluar(_entrada_original(st, spec_id), texto + ("\n" + plan if plan else ""), cliente=CLIENTE_IDONEIDAD)
    if veredicto.get("apto") is not True:
        return False, [f"idoneidad: {veredicto.get('motivo')}"]
    return True, ["todas las puertas en verde", m]


def _modo_de_entrada(state_dir, spec_id):
    """Modo de la Doble Via guardado por analizar.py en estados.json para esa entrada; si no hay, auto."""
    try:
        with open(os.path.join(state_dir, "estados.json"), encoding="utf8") as f:
            m = ((json.load(f).get("entradas") or {}).get(spec_id) or {}).get("modo")
    except (OSError, ValueError, AttributeError):
        m = None
    return m if m in MODOS else "auto"


def _args_orquestar(ruta, extra, modo="auto"):
    args = [sys.executable, os.path.join(F, "orquestar.py"), ruta, "--aprobada-por", "Ignacio", *extra]
    if modo in MODOS and modo != "auto":
        args += ["--modo", modo]
    return args


def _resolver_spec_proyecto(id_spec, proyecto_arg=None):
    """Resuelve (cfg, [(spec_id, fichero), ...]). Sin --proyecto busca coincidencia única en todos los proyectos."""
    i = (id_spec or "").strip()
    if proyecto_arg:
        cfg = P.cargar(proyecto_arg)
        specs = A.specs_existentes(cfg["specs_dir"])
        r = [(k, f) for k, f in specs.items() if i and k.startswith(i)]
        return cfg, r

    cfg_def = P.cargar(None)
    specs_def = A.specs_existentes(cfg_def["specs_dir"])
    r_def = [(k, f) for k, f in specs_def.items() if i and k.startswith(i)]
    if r_def:
        return cfg_def, r_def

    if not i:
        return cfg_def, []

    vistos = {os.path.realpath(cfg_def["specs_dir"])} if cfg_def.get("specs_dir") else set()
    encontrados = []
    for p_cfg in P.listar_proyectos():
        sdir = p_cfg.get("specs_dir")
        if not sdir:
            continue
        rp = os.path.realpath(sdir)
        if rp in vistos:
            continue
        vistos.add(rp)
        for k, f in A.specs_existentes(sdir).items():
            if k.startswith(i):
                encontrados.append((p_cfg, k, f))

    if len(encontrados) == 1:
        p_cfg, k, f = encontrados[0]
        return p_cfg, [(k, f)]
    return cfg_def, [(k, f) for _, k, f in encontrados]


def main(argv_o_id=None):
    if isinstance(argv_o_id, str):
        argv = [argv_o_id] if argv_o_id else []
    else:
        argv = argv_o_id
    ap = argparse.ArgumentParser()
    ap.add_argument("id_spec", nargs="?", default="")
    ap.add_argument("--proyecto", default=None)
    ap.add_argument("--modo", choices=MODOS, default="auto", help="Doble Via; auto = el de la entrada o el que resuelva orquestar.py")
    ap.add_argument("--auto", action="store_true", help="autoaprobado con controles (desactivado sin vigencia de Ignacio)")
    a = ap.parse_args(argv)
    i = a.id_spec.strip()
    cfg, r = _resolver_spec_proyecto(i, a.proyecto)
    if len(r) != 1:
        avisar(f"🏭 /aprobar {i}: {'hay varias specs con ese id' if r else 'no encuentro esa spec'}.")
        return 2
    spec_id, fich = r[0]
    if a.auto:
        import orquestar as O  # noqa: E402
        try:
            ok, motivos = autoaprobar(spec_id, fich, cfg, ficha=a.proyecto or cfg.get("slug"))
        except Exception as e:  # noqa: BLE001 — una puerta rota es un rechazo, nunca un aprobado
            ok, motivos = False, [f"puerta rota: {e}"]
        O.registrar_autoaprobado(cfg["state_dir"], spec_id, "autoaprobada" if ok else "rechazada", motivos)
        if not ok:
            avisar(f"🏭 Autoaprobado rechazado {spec_id}: {'; '.join(motivos)[:300]}\nQueda para Ignacio.")
            return 3
    _marcar_aprobada(cfg["state_dir"], spec_id)
    A.guardar_estados(a.proyecto or cfg["slug"])
    ruta = os.path.dirname(fich) if fich.endswith("/spec.md") else fich
    extra = []
    if os.path.isdir(ruta):  # SDD, dos puertas: primero la spec; repetir /aprobar aprueba el plan
        marca = os.path.join(ruta, ".spec-aprobada")
        if not os.path.exists(marca):
            open(marca, "w").close()
            avisar(f"🏭 Spec aprobada: {os.path.basename(ruta)}.\nLee el plan y repite /aprobar {i} para aprobarlo y construir.")
            return 0
        extra = ["--plan-aprobado"]
    env = dict(os.environ)
    if cfg.get("slug") and cfg["slug"] != "default":
        env["FACTORY_PROJECT"] = cfg["slug"]
    modo = a.modo if a.modo != "auto" else _modo_de_entrada(cfg["state_dir"], spec_id)
    p = subprocess.run(
        _args_orquestar(ruta, extra, modo),
        capture_output=True, text=True, cwd=cfg["repo_dir"], env=env,
    )
    try:
        v = json.loads(p.stdout.strip().splitlines()[-1])
        avisar(f"🏭 {os.path.basename(ruta)}: {v.get('estado')}\nConsumo: {v.get('coste_usd', 'sin medir')} $ equiv. API (no se factura)\n{str(v.get('motivo') or v.get('rama') or '')[:300]}")
    except (ValueError, IndexError):
        avisar(f"🏭 {os.path.basename(ruta)}: no arrancó.\n{(p.stdout + p.stderr)[-300:]}")
    return p.returncode


if __name__ == "__main__":
    sys.exit(main())
