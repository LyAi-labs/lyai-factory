#!/usr/bin/env python3
"""Local Inference Gateway para LyAi Factory.
Proporciona inferencia local rápida en CPU a través de Ollama (http://localhost:11434).
Ahorra cuotas de Anthropic y Google para operaciones mecánicas de alta frecuencia:
- intake/clasificación de entradas
- extracción de entidades y rutas de archivos
- diagnóstico preliminar de fallos de tests
Fallback transparente determinista o a cloud si el servicio local no responde."""

import json
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request

OLLAMA_HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")

# Modelos validados en el benchmark de CPU (Ryzen 9 7950X3D)
MODELO_INTAKE = os.environ.get("FACTORY_LOCAL_INTAKE_MODEL", "qwen2.5:1.5b")
MODELO_CODER = os.environ.get("FACTORY_LOCAL_CODER_MODEL", "qwen2.5-coder:7b")
MODELO_AGENTE = os.environ.get("FACTORY_LOCAL_AGENT_MODEL", "qwen2.5-coder:7b")
NUM_THREAD = int(os.environ.get("FACTORY_LOCAL_NUM_THREAD", "8"))


def esta_disponible(timeout=1.5):
    """Comprueba si el demonio de Ollama responde en el puerto local."""
    try:
        req = urllib.request.Request(f"{OLLAMA_HOST}/api/tags", method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False


def inferir_json(prompt, modelo=MODELO_INTAKE, timeout=20):
    """Ejecuta inferencia local exigiendo salida JSON estructurada."""
    payload = {
        "model": modelo,
        "prompt": prompt,
        "stream": False,
        "format": "json",
        "options": {
            "temperature": 0.0,
            "num_predict": 256,
            "num_thread": NUM_THREAD
        }
    }
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        f"{OLLAMA_HOST}/api/generate",
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                return None
            body = json.loads(resp.read().decode("utf-8"))
            raw_response = body.get("response", "").strip()
            # Parsear el JSON devuelto
            return json.loads(raw_response)
    except Exception:
        return None


def clasificar_intake(titulo, origen="desconocido", detalle=""):
    """Clasifica una entrada de inbox usando el modelo local ligero.
    Devuelve dict con destino, riesgo, zona y complejidad, o None si falla."""
    prompt = f"""Eres el clasificador de Intake de LyAi AI Factory.
Clasifica la siguiente entrada y responde ÚNICAMENTE con un JSON con estas claves exactas:
- "destino": "expres" | "spec" | "investigar" | "decision"
- "riesgo": "visual" | "codigo" | "datos" | "seguridad"
- "zona": "frontend" | "backend" | "seguridad" | "sin determinar"
- "complejidad": "baja" | "media" | "alta"

Entrada:
Título: {titulo}
Origen: {origen}
Detalle: {detalle}
"""
    res = inferir_json(prompt, modelo=MODELO_INTAKE, timeout=10)
    if isinstance(res, dict) and "destino" in res and "riesgo" in res:
        return res
    return None


def diagnosticar_fallo_test(salida_test):
    """Extrae causa y archivo/módulo causante de un fallo de test con el modelo ligero local."""
    prompt = f"""Analiza esta salida de test de software. Extrae si pasó o falló y el módulo exacto causante.
Devuelve ÚNICAMENTE un JSON con:
- "status": "ok" | "fallo"
- "modulo_fallido": "nombre_archivo_o_test" (o null si ok)
- "resumen_error": "breve descripción del error"

Salida del test:
{salida_test[:2000]}
"""
    # Usar qwen2.5:1.5b por velocidad y consistencia garantizada en CPU
    res = inferir_json(prompt, modelo=MODELO_INTAKE, timeout=15)
    if isinstance(res, dict) and "status" in res:
        return res
    return None


def _extraer_tool_calls(msg):
    """Extrae tool_calls nativos o bloques XML <tool_call> / JSON de respaldo desde message.content."""
    nativos = msg.get("tool_calls") or []
    out = []
    for tc in nativos:
        if not isinstance(tc, dict):
            continue
        fn = tc.get("function") or tc
        name = fn.get("name")
        args = fn.get("arguments") or {}
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except ValueError:
                args = {}
        if name:
            out.append({"name": str(name), "arguments": args if isinstance(args, dict) else {}})
    if out:
        return out

    content = (msg.get("content") or "").strip()
    if not content:
        return []

    for m in re.finditer(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", content, re.S):
        try:
            obj = json.loads(m.group(1))
            if isinstance(obj, dict) and obj.get("name"):
                args = obj.get("arguments") or {}
                out.append({"name": str(obj["name"]), "arguments": args if isinstance(args, dict) else {}})
        except ValueError:
            continue
    if out:
        return out

    for m in re.finditer(r"\{[^{}]*\"name\"\s*:\s*\"[^\"]+\"[^{}]*\"arguments\"\s*:\s*\{.*?\}\s*\}", content, re.S):
        try:
            obj = json.loads(m.group(0))
            if isinstance(obj, dict) and obj.get("name"):
                args = obj.get("arguments") or {}
                out.append({"name": str(obj["name"]), "arguments": args if isinstance(args, dict) else {}})
        except ValueError:
            continue
    return out


def _esquema_herramientas(permitir_escritura, permitir_bash=False):
    tools = [
        {"type": "function", "function": {
            "name": "read_file",
            "description": "Lee un fichero dentro del worktree.",
            "parameters": {"type": "object", "properties": {
                "path": {"type": "string"},
                "start_line": {"type": "integer"},
                "end_line": {"type": "integer"},
            }, "required": ["path"]},
        }},
        {"type": "function", "function": {
            "name": "search_files",
            "description": "Busca un patron regex en los ficheros del worktree.",
            "parameters": {"type": "object", "properties": {
                "pattern": {"type": "string"},
                "path": {"type": "string"},
            }, "required": ["pattern"]},
        }},
    ]
    if permitir_escritura:
        tools.extend([
            {"type": "function", "function": {
                "name": "write_file",
                "description": "Crea o sobreescribe un fichero dentro del worktree.",
                "parameters": {"type": "object", "properties": {
                    "path": {"type": "string"},
                    "content": {"type": "string"},
                }, "required": ["path", "content"]},
            }},
            {"type": "function", "function": {
                "name": "edit_file",
                "description": "Reemplaza un bloque exacto de texto en un fichero del worktree.",
                "parameters": {"type": "object", "properties": {
                    "path": {"type": "string"},
                    "old_string": {"type": "string"},
                    "new_string": {"type": "string"},
                }, "required": ["path", "old_string", "new_string"]},
            }},
        ])
    if permitir_bash:
        tools.append({"type": "function", "function": {
            "name": "bash",
            "description": "Ejecuta un comando de shell confinado dentro del worktree.",
            "parameters": {"type": "object", "properties": {
                "command": {"type": "string"},
            }, "required": ["command"]},
        }})
    return tools


def _envolver_bwrap_qwen(cmd, wt_real, extra_reals=()):
    """Confina la ejecucion de bash con bwrap: sistema en solo lectura, escritura solo en wt y .git comun."""
    c = ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp",
         "--unshare-pid", "--die-with-parent", "--bind", wt_real, wt_real]
    try:
        g = subprocess.run(
            ["git", "-C", wt_real, "rev-parse", "--path-format=absolute", "--git-common-dir"],
            capture_output=True, text=True, timeout=5,
        )
        gitdir = g.stdout.strip() if g.returncode == 0 else ""
        if gitdir and os.path.isdir(gitdir):
            c += ["--bind", gitdir, gitdir]
    except Exception:
        pass
    for r in extra_reals or ():
        if r and os.path.isdir(r):
            c += ["--bind", r, r]
    return c + ["--", "sh", "-c", cmd]


def ejecutar_agente_qwen(prompt, wt, solo_lectura=False, modelo=None, timeout=600, max_pasos=24, extra_rw=()):
    """Ejecutor agentico local sobre Ollama /api/chat con herramientas confinadas al worktree `wt`.
    Devuelve (rc, texto, trazas)."""
    wt_real = os.path.realpath(wt)
    extra_reals = [os.path.realpath(p) for p in (extra_rw or ()) if p]
    raices_lectura = [wt_real] + extra_reals
    raices_escritura = ([] if solo_lectura else [wt_real]) + extra_reals

    def _resolver(ruta, para_escritura=False):
        if not ruta or not isinstance(ruta, str):
            raise ValueError("ruta vacia o invalida")
        cand = ruta if os.path.isabs(ruta) else os.path.join(wt_real, ruta)
        real = os.path.realpath(cand)
        raices = raices_escritura if para_escritura else raices_lectura
        if not any(os.path.commonpath([r, real]) == r for r in raices):
            raise ValueError(f"ruta fuera del ambito permitido: {ruta}")
        return real

    def _correr_herramienta(nombre, args):
        if nombre == "read_file":
            real = _resolver(args.get("path"), para_escritura=False)
            with open(real, encoding="utf8", errors="replace") as f:
                lines = f.readlines()
            s = max(1, int(args.get("start_line") or 1)) - 1
            e = int(args.get("end_line") or len(lines))
            return "".join(lines[s:e])[:12000]
        if nombre == "search_files":
            pat = str(args.get("pattern") or "")
            if not pat:
                raise ValueError("pattern vacio")
            base = _resolver(args.get("path") or ".", para_escritura=False)
            rx = re.compile(pat)
            hits = []
            for root, dirs, files in os.walk(base):
                dirs[:] = [d for d in dirs if d not in (".git", "__pycache__", "node_modules")]
                for fn in files:
                    fp = os.path.join(root, fn)
                    try:
                        with open(fp, encoding="utf8", errors="ignore") as f:
                            for idx, line in enumerate(f, 1):
                                if rx.search(line):
                                    hits.append(f"{os.path.relpath(fp, wt_real)}:{idx}: {line.rstrip()[:200]}")
                                    if len(hits) >= 80:
                                        return "\n".join(hits)
                    except OSError:
                        continue
            return "\n".join(hits) or "(sin coincidencias)"
        if nombre == "bash":
            if solo_lectura:
                raise PermissionError("bash bloqueado en modo solo_lectura")
            if not shutil.which("bwrap"):
                raise PermissionError("sin bwrap: bash bloqueado")
            cmd = str(args.get("command") or "")
            if not cmd:
                raise ValueError("command vacio")
            bwrap_cmd = _envolver_bwrap_qwen(cmd, wt_real, extra_reals)
            r = subprocess.run(bwrap_cmd, shell=False, cwd=wt_real, capture_output=True, text=True, timeout=min(60, max(5, int(timeout))))
            out = (r.stdout or "") + (("\n[stderr]\n" + r.stderr) if r.stderr else "")
            return f"rc={r.returncode}\n{out[:8000]}"
        if nombre == "write_file":
            if solo_lectura and not extra_reals:
                raise PermissionError("write_file bloqueado en modo solo_lectura")
            real = _resolver(args.get("path"), para_escritura=True)
            os.makedirs(os.path.dirname(real) or wt_real, exist_ok=True)
            with open(real, "w", encoding="utf8") as f:
                f.write(str(args.get("content") or ""))
            return f"escrito {os.path.relpath(real, wt_real)}"
        if nombre == "edit_file":
            if solo_lectura and not extra_reals:
                raise PermissionError("edit_file bloqueado en modo solo_lectura")
            real = _resolver(args.get("path"), para_escritura=True)
            with open(real, encoding="utf8") as f:
                txt = f.read()
            old = str(args.get("old_string") or "")
            new = str(args.get("new_string") or "")
            if old not in txt:
                raise ValueError("old_string no encontrado en el fichero")
            with open(real, "w", encoding="utf8") as f:
                f.write(txt.replace(old, new, 1))
            return f"editado {os.path.relpath(real, wt_real)}"
        raise ValueError(f"herramienta desconocida: {nombre}")

    mod = modelo or os.environ.get("FACTORY_LOCAL_CODER_MODEL") or MODELO_AGENTE
    think = os.environ.get("FACTORY_LOCAL_THINK") == "1"
    try:
        num_ctx = int(os.environ.get("FACTORY_LOCAL_NUM_CTX", "16384"))
    except ValueError:
        num_ctx = 16384
    tools = _esquema_herramientas(bool(raices_escritura), permitir_bash=(not solo_lectura))
    messages = [{"role": "user", "content": prompt}]
    trazas = []
    t_fin = time.time() + max(1, int(timeout))

    for paso in range(1, max_pasos + 1):
        restante = t_fin - time.time()
        if restante <= 0:
            return 1, "Timeout en ejecutar_agente_qwen", trazas
        payload = {
            "model": mod,
            "messages": messages,
            "tools": tools,
            "stream": False,
            "think": think,
            "options": {"temperature": 0.1, "num_ctx": num_ctx, "num_thread": NUM_THREAD},
        }
        req = urllib.request.Request(
            f"{OLLAMA_HOST}/api/chat",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=restante) as resp:
                if resp.status != 200:
                    return 1, f"HTTP {resp.status} de Ollama", trazas
                body = json.loads(resp.read().decode("utf-8"))
        except Exception as e:
            return 1, f"Error Ollama: {e}", trazas

        msg = body.get("message") or {}
        messages.append(msg)
        calls = _extraer_tool_calls(msg)
        if not calls:
            return 0, (msg.get("content") or "").strip(), trazas

        for call in calls:
            nombre, args = call["name"], call["arguments"]
            try:
                res = _correr_herramienta(nombre, args)
                ok = True
            except Exception as e:
                res = f"Error: {e}"
                ok = False
            trazas.append({"paso": paso, "tool": nombre, "ok": ok, "args": args})
            messages.append({"role": "tool", "content": str(res)})

    return 1, "Maximo de pasos alcanzado en ejecutar_agente_qwen", trazas


if __name__ == "__main__":
    disponible = esta_disponible()
    print(f"Ollama disponible en {OLLAMA_HOST}: {disponible}")
    if disponible:
        print("\nProbando clasificación de Intake:")
        ejemplo = clasificar_intake("Dependabot: bump braces from 3.0.2 to 3.0.3", origen="dependabot")
        print(json.dumps(ejemplo, indent=2, ensure_ascii=False))
