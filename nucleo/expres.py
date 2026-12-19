#!/usr/bin/env python3
"""Carril expres: spec de parche de dependencia con plantilla, sin modelos ni coste. Uso: expres.py <fingerprint> [--dry-run].
Solo para subidas sin cambio de version mayor. Lo demas (mayor, varias versiones sin parche) vuelve al Spec writer."""
import json, os, re, subprocess, sys, time

F = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, F)
import analizar as A  # noqa: E402
import proyecto as P  # noqa: E402

CFG = P.cargar()
REPO = CFG.get("repo") or CFG.get("github", "")
RAIZ = CFG["repo_dir"]
VIGILADOS = set(CFG.get("paquetes_vigilados", ["image-size", "uuid", "postcss"]))


def actual(manifiesto, nombre, eco):
    ruta = os.path.join(RAIZ, manifiesto)
    try:
        if eco == "pip":
            m = re.search(rf"^{re.escape(nombre)}==([^\s;#]+)", open(ruta).read(), re.M | re.I)
            return m.group(1) if m else None
        vs = [d.get("version") for k, d in json.load(open(ruta)).get("packages", {}).items() if k.endswith("node_modules/" + nombre)]
        return sorted(vs, key=clave)[0] if vs else None
    except (OSError, ValueError):
        return None


def mayor(v):
    return int(re.match(r"\d+", v).group(0)) if re.match(r"\d+", v) else -1


def clave(v):
    return [int(x) for x in re.findall(r"\d+", v)[:4]]


def elegible(alertas):
    """Devuelve (paquete, ecosistema, version parche, manifiestos) o el motivo por el que no vale el carril expres."""
    if not alertas:
        return None, "sin alertas abiertas"
    parches = []
    for a in alertas:
        p = ((a.get("security_vulnerability") or {}).get("first_patched_version") or {}).get("identifier")
        if not p:
            return None, "hay alertas sin version parcheada"
        parches.append(p)
    dep = alertas[0]["dependency"]["package"]
    version = sorted(parches, key=clave)[-1]
    if len({mayor(p) for p in parches}) > 1:
        return None, "los parches cruzan versiones mayores"
    if dep["name"] in VIGILADOS:
        return None, "DEPENDENCIAS.md manda revisarlo a mano"
    for m in {a["dependency"]["manifest_path"] for a in alertas}:
        act = actual(m, dep["name"], dep["ecosystem"])
        if act is None:
            return None, f"no leo la version actual en {m}"
        if mayor(act) != mayor(version):
            return None, f"exige saltar de version mayor ({act} a {version})"
    return {"paquete": dep["name"], "eco": dep["ecosystem"], "version": version, "manifiestos": sorted({a["dependency"]["manifest_path"] for a in alertas})}, ""


def spec(it, d):
    n, v, ms = d["paquete"], d["version"], d["manifiestos"]
    if d["eco"] == "pip":
        crit = [f"- CUANDO se edita `{m}` EL SISTEMA DEBE fijar `{n}` en `{v}`. Comprobación: `grep -qix '{n}=={v}' {m}`" for m in ms]
    else:
        crit = [f"- CUANDO se actualiza `{m}` EL SISTEMA DEBE dejar `{n}` en `{v}` o superior. Comprobación: `python3 .factory/nucleo/comprobar-lock.py {m} {n} {v} && test $? -eq 0`" for m in ms]
    crit.append("- CUANDO termina el Builder EL SISTEMA DEBE tocar solo los manifiestos de esta spec. Comprobación: `test -z \"$(git diff HEAD~1 --name-only | grep -Ev '(package-lock\\.json|requirements.*\\.txt)$')\"`")
    return f"""---
id: {it['fingerprint']}
origen: vulnerabilidad
carril: FTD
riesgo: codigo
humano: no
humano_motivo: parches de dependencias rutinarias autorizados por Ignacio sin aprobacion manual
estado: borrador
creado: {time.strftime('%Y-%m-%d')}
---
# Subir {n} a {v}

## Qué
Parche de Dependabot generado por el carril expres: {it['title']}, gravedad {it['severity']}. Antes de tocar `package.json`, revisar las notas de dependencias; nunca `npm audit fix --force`.

## Alcance
- Entra: subir solo `{n}` en los manifiestos de abajo.
- Fuera de alcance: otros paquetes, despliegue, reconstruir contenedores.
- Si no se puede sin cambiar otro paquete directo o una version mayor, el Builder devuelve `blocked`.

## Criterios de aceptación
{chr(10).join(crit)}

## Ficheros
{chr(10).join(f'- `{m}`' for m in ms)}

## Brain citado
- `.factory/docs/constitucion.md`

## Sin comprobar
- Comportamiento en ejecucion: se valida al desplegar, con orden de Ignacio.

## Checklist
- [ ] Builder: subir `{n}` a `{v}` · prueba: `grep -q '{n}' {ms[0]}`

## Evidencia
pendiente

## Siguiente paso
Builder.
"""


def main():
    fp = sys.argv[1]
    it = next((x for x in json.load(open(A.INBOX))["body"]["items"] if str(x["fingerprint"]).startswith(fp)), None)
    if not it or it.get("source") != "dependabot":
        print(json.dumps({"estado": "NO_EXPRES", "motivo": "no es una entrada de Dependabot"}))
        return 3
    nombre = it["title"].split(" (")[0]
    r = subprocess.run(["gh", "api", "--paginate", f"repos/{REPO}/dependabot/alerts?state=open&per_page=100"], capture_output=True, text=True)
    try:
        data = json.loads(r.stdout.replace("][", ","))
        if isinstance(data, dict):
            print(json.dumps({"estado": "ERROR_GH", "motivo": data.get("message", "error de respuesta gh api")}))
            return 3
        al = [a for a in data if isinstance(a, dict) and (a.get("dependency") or {}).get("package", {}).get("name") == nombre]
    except Exception as e:
        print(json.dumps({"estado": "ERROR_PARSEO", "motivo": str(e)}))
        return 3
    d, motivo = elegible(al)
    if not d:
        print(json.dumps({"estado": "NO_EXPRES", "paquete": nombre, "motivo": motivo}, ensure_ascii=False))
        return 3
    if "--dry-run" in sys.argv:
        print(json.dumps({"estado": "ELEGIBLE", **d}, ensure_ascii=False))
        return 0
    os.makedirs(A.SPECS, exist_ok=True)
    ruta = f"{A.SPECS}/{time.strftime('%Y-%m-%d')}-{re.sub(r'[^a-z0-9]+', '-', nombre.lower()).strip('-')}-expres.md"
    open(ruta, "w").write(spec(it, d))
    v = subprocess.run([sys.executable, os.path.join(F, "validar-spec.py"), ruta], capture_output=True, text=True)
    print(json.dumps({"estado": "SPEC_LISTA" if not v.returncode else "SPEC_FALLIDA", "spec": ruta, "validador": (v.stdout + v.stderr)[-300:]}, ensure_ascii=False))
    return v.returncode


if __name__ == "__main__":
    sys.exit(main())
