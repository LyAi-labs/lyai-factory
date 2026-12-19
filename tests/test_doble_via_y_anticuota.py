#!/usr/bin/env python3
"""Doble Via (4 modos) y cascada anti-cuota (t-b8efea9ec4). Deterministas: sin red, sin modelos, sin coste.
Los ejecutores (agy, API de Gemini, Ollama) se sustituyen por dobles; el estado de cuotas vive en un tempdir."""
import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "nucleo"))
import analizar  # noqa: E402
import aprobar  # noqa: E402
import orquestar  # noqa: E402
import procesar  # noqa: E402
import revisor_gemini as R  # noqa: E402
import router  # noqa: E402

OK_VEREDICTO = {"status": "aprobado", "hallazgos": [], "evidencia": [{"prueba": "lectura", "resultado": "ok"}],
                "sin_comprobar": [], "fuera_de_alcance": [], "incidencias": []}


class _ConCuotasTemporales(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.cuotas = os.path.join(self.td.name, "cuotas-estado.json")
        self._env = {k: os.environ.get(k) for k in ("FACTORY_CUOTAS_FILE", "FACTORY_AGY_MODEL")}
        os.environ["FACTORY_CUOTAS_FILE"] = self.cuotas
        os.environ.pop("FACTORY_AGY_MODEL", None)
        router.fijar_modo(None)
        router.builder_ligero(False)

    def tearDown(self):
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        router.fijar_modo(None)
        router.builder_ligero(False)
        self.td.cleanup()

    def cuarentena(self):
        with open(self.cuotas, encoding="utf8") as f:
            return json.load(f).get("modelos", {})


def _ficha(tmp, slug="demo-dv"):
    proy = os.path.join(tmp, slug)
    st = os.path.join(tmp, "state")
    sp = os.path.join(tmp, "specs")
    for d in (os.path.join(proy, ".factory"), os.path.join(st, "runs"), sp):
        os.makedirs(d, exist_ok=True)
    ficha = os.path.join(proy, ".factory", "proyecto.json")
    with open(ficha, "w", encoding="utf8") as f:
        json.dump({"slug": slug, "nombre": slug, "repo": f"LyAi-labs/{slug}", "repo_dir": proy, "rama_principal": "main",
                   "specs_dir": sp, "state_dir": st, "vivo_dir": None, "profundidad": "completa",
                   "topes_usd": {"dia_proyecto": 5, "dia_total": 15}, "fuentes_entrada": {"dependabot": True, "loki_containers": []},
                   "pruebas": {"comandos": []}, "despliegue": {"modo": "a mano"}, "riesgo": {"sensible": [], "siempre_4": []}}, f)
    items = [
        {"fingerprint": "ab1111111111", "source": "tarea", "severity": "medium", "title": "Ajustar texto del README", "modo": "express"},
        {"fingerprint": "ab2222222222", "source": "tarea", "severity": "medium", "title": "Cambiar color del boton de reservas"},
        {"fingerprint": "ab3333333333", "source": "tarea", "severity": "medium", "title": "Rotar token de la base de datos", "modo": "auto"},
    ]
    with open(os.path.join(st, "inbox.json"), "w", encoding="utf8") as f:
        json.dump({"generated_at": "2026-11-13T00:00:00Z", "proyecto": slug, "body": {"sources": {}, "items": items}}, f)
    return ficha, st


class TestModoSePropaga(unittest.TestCase):
    def test_guardar_estados_y_enriquecer_conservan_modo(self):
        with tempfile.TemporaryDirectory() as tmp:
            ficha, st = _ficha(tmp)
            analizar.guardar_estados(ficha)
            with open(os.path.join(st, "inbox.json"), encoding="utf8") as f:
                items = {i["fingerprint"]: i for i in json.load(f)["body"]["items"]}
            with open(os.path.join(st, "estados.json"), encoding="utf8") as f:
                estados = json.load(f)["entradas"]
            self.assertEqual(items["ab1111111111"]["modo"], "express")  # explicito
            self.assertEqual(items["ab2222222222"]["modo"], "visual")  # resuelto por titulo
            self.assertEqual(items["ab3333333333"]["modo"], "blindado")  # auto -> token/base de datos
            for fp in items:
                self.assertEqual(estados[fp]["modo"], items[fp]["modo"])
            cfg = analizar.proyecto.cargar(ficha)
            enr = analizar.enriquecer_items([{"fingerprint": "ab9999999999", "title": "x", "modo": "factoria"}], cfg=cfg)
            self.assertEqual(enr[0]["modo"], "factoria")

    def test_procesar_planifica_segun_modo(self):
        with tempfile.TemporaryDirectory() as tmp:
            ficha, _ = _ficha(tmp)
            plan = procesar.planificar(ficha)
            por = {x["fingerprint"]: x for x in plan["acciones"]}
            self.assertIs(plan["construye_sin_aprobar"], False)
            self.assertEqual(por["ab1111111111"]["modo"], "express")
            self.assertTrue(por["ab1111111111"].get("via_rapida"))
            self.assertTrue(por["ab2222222222"].get("evidencia_visual_obligatoria"))
            self.assertEqual(por["ab3333333333"].get("revisores_obligatorios"), 4)
            # express primero a igual gravedad: es el que se lleva el cupo de spec
            self.assertEqual(plan["acciones"][0]["fingerprint"], "ab1111111111")


class TestRouterModos(_ConCuotasTemporales):
    DIFF_FRONT = "diff --git a/frontend/src/components/Boton.tsx b/frontend/src/components/Boton.tsx\n+x\n"

    def test_blindado_exige_4_revisores(self):
        self.assertEqual(router.revisores(self.DIFF_FRONT, "visual"), ["ux", "ui", "codigo"])
        self.assertEqual(router.revisores(self.DIFF_FRONT, "visual", modo="blindado"), router.REVISORES)
        self.assertEqual(router.revisores(self.DIFF_FRONT, "visual", modo="express"), ["ux", "ui", "codigo"])  # express no recorta

    def test_modo_efectivo(self):
        self.assertEqual(router.modo_efectivo("express", "", ""), "express")
        self.assertEqual(router.modo_efectivo("auto", "---\nmodo: visual\nriesgo: visual\n---\n# t\n", ""), "visual")
        self.assertEqual(router.modo_efectivo("auto", "", "", modo_entrada="factoria"), "factoria")
        # un diff que toca secretos nunca baja de blindado aunque se pida express
        self.assertEqual(router.modo_efectivo("express", "", "diff --git a/backend/.env b/backend/.env\n+X=1\n"), "blindado")
        self.assertIn(router.modo_efectivo("auto", "", ""), router.MODOS_DOBLE_VIA)

    def test_express_usa_builder_ligero_salvo_riesgo_sensible(self):
        self.assertEqual(router.modelo_agy("builder"), router.MODELO_DEFECTO)
        router.fijar_modo("express")
        self.assertEqual(router.modelo_agy("builder"), router.MODELO_BUILDER_LIGERO)
        self.assertEqual(router.modelo_agy("codigo"), router.MODELO_DEFECTO)  # solo el Builder
        self.assertTrue(router.ligero_por_modo("express", "codigo"))
        self.assertFalse(router.ligero_por_modo("express", "datos"))
        self.assertTrue(router.ligero_por_modo("factoria", "codigo", diff="diff --git a/a.py b/a.py\n+1\n"))
        self.assertFalse(router.ligero_por_modo("blindado", "codigo", diff="diff --git a/a.py b/a.py\n+1\n"))


class TestCuarentena(_ConCuotasTemporales):
    def test_cuarentena_por_modelo_base_y_ttl(self):
        router.marcar_modelo_sin_cuota("gemini-4-hydrogen-medium", router.TTL_CUARENTENA_S)
        self.assertIn("gemini-4-hydrogen", self.cuarentena())
        self.assertTrue(router.modelo_gemini_en_cuarentena("gemini-4-hydrogen-low"))
        cands = router.candidatos_agy("codigo")
        self.assertNotIn("gemini-4-hydrogen", [router._base_modelo(c) for c in cands])
        self.assertEqual(cands[0], router.MODELOS_GEMINI_FALLBACK[1])
        self.assertEqual(router.modelo_agy("codigo"), cands[0])
        router.marcar_modelo_sin_cuota("gemini-4-neon-medium", -1)  # TTL vencido: vuelve a estar disponible
        self.assertFalse(router.modelo_gemini_en_cuarentena("gemini-4-neon-medium"))

    def test_todos_en_cuarentena_devuelve_vacio(self):
        for m in router.MODELOS_GEMINI_FALLBACK:
            router.marcar_modelo_sin_cuota(m)
        self.assertEqual(router.candidatos_agy("codigo"), [])
        self.assertEqual(router.modelo_agy("codigo"), router.MODELO_DEFECTO)  # sin candidato: el de siempre, no None


class TestCascadaOrquestar(_ConCuotasTemporales):
    def _falso_agy(self, cuota_para):
        llamados = []

        def f(rol, nombre, prompt, wt, salida, tope, modelo=None):
            llamados.append(modelo)
            if router._base_modelo(modelo) in cuota_para:
                with open(salida + ".stderr.log", "a") as e:
                    e.write("Error 429 RESOURCE_EXHAUSTED: quota exceeded\n")
                return 1
            with open(salida, "w") as s:
                s.write(json.dumps(OK_VEREDICTO))
            return 0
        return f, llamados

    def setUp(self):
        super().setUp()
        self.orig = orquestar._ejecutar_agy
        self.orig_gw = (orquestar.gateway_local.esta_disponible, orquestar.gateway_local.inferir_json)

    def tearDown(self):
        orquestar._ejecutar_agy = self.orig
        orquestar.gateway_local.esta_disponible, orquestar.gateway_local.inferir_json = self.orig_gw
        super().tearDown()

    def test_429_rota_y_pone_en_cuarentena(self):
        orquestar._ejecutar_agy, llamados = self._falso_agy({"gemini-4-hydrogen"})
        sal = os.path.join(self.td.name, "r1-codigo.json")
        rc = orquestar._cascada_agy("codigo", "factory-rev-codigo", "p", self.td.name, sal, 10)
        self.assertEqual(rc, 0)
        self.assertEqual(router._base_modelo(llamados[0]), "gemini-4-hydrogen")
        self.assertEqual(llamados[1], "gemini-4-neon-medium")
        self.assertIn("gemini-4-hydrogen", self.cuarentena())
        # la siguiente llamada ya no intenta el modelo en cuarentena
        llamados.clear()
        orquestar._cascada_agy("codigo", "factory-rev-codigo", "p", self.td.name, sal, 10)
        self.assertEqual(llamados, ["gemini-4-neon-medium"])

    def test_error_no_de_cuota_no_quema_candidatos(self):
        def f(rol, nombre, prompt, wt, salida, tope, modelo=None):
            f.n += 1
            return 2
        f.n = 0
        orquestar._ejecutar_agy = f
        rc = orquestar._cascada_agy("codigo", "factory-rev-codigo", "p", self.td.name, os.path.join(self.td.name, "x.json"), 10)
        self.assertEqual((rc, f.n), (2, 1))
        self.assertFalse(os.path.exists(self.cuotas))

    def test_modelo_invalido_con_rc0_pasa_al_siguiente(self):
        """agy devuelve rc=0 con un modelo inexistente (medido 2026-12-10): no vale como respuesta."""
        llamados = []

        def f(rol, nombre, prompt, wt, salida, tope, modelo=None):
            llamados.append(modelo)
            if len(llamados) == 1:
                with open(salida + ".stderr.log", "a") as e:
                    e.write('error: invalid model selection (--model "x"): model x is not recognized as a known model\n')
                return 0
            with open(salida, "w") as s:
                s.write(json.dumps(OK_VEREDICTO))
            return 0
        orquestar._ejecutar_agy = f
        rc = orquestar._cascada_agy("codigo", "factory-rev-codigo", "p", self.td.name, os.path.join(self.td.name, "i.json"), 10)
        self.assertEqual(rc, 0)
        self.assertEqual(len(llamados), 2)

    def test_todo_agotado_recurre_a_gateway_local(self):
        orquestar._ejecutar_agy, llamados = self._falso_agy(set(router._base_modelo(m) for m in router.MODELOS_GEMINI_FALLBACK))
        orquestar.gateway_local.esta_disponible = lambda timeout=1.5: True
        orquestar.gateway_local.inferir_json = lambda prompt, modelo=None, timeout=20: dict(OK_VEREDICTO)
        sal = os.path.join(self.td.name, "r1-ui.json")
        rc = orquestar._cascada_agy("ui", "factory-rev-ui", "p", self.td.name, sal, 10)
        self.assertNotEqual(rc, 0)  # el local es consultivo: no produce veredicto, la revision se pausa
        self.assertEqual(len(llamados), len(router.MODELOS_GEMINI_FALLBACK))
        self.assertFalse(os.path.exists(sal))
        with open(sal + ".consultivo.json") as f:
            self.assertEqual(json.load(f)["status"], "aprobado")
        with open(sal + ".herramientas.jsonl") as f:
            self.assertIn("gateway_local", f.read())

    def test_builder_sin_respaldo_local_y_sin_ollama_falla_en_voz_alta(self):
        orquestar._ejecutar_agy, _ = self._falso_agy(set(router._base_modelo(m) for m in router.MODELOS_GEMINI_FALLBACK))
        orquestar.gateway_local.esta_disponible = lambda timeout=1.5: False
        sal = os.path.join(self.td.name, "r1-builder.json")
        self.assertNotEqual(orquestar._cascada_agy("builder", "factory-builder", "p", self.td.name, sal, 10), 0)
        self.assertNotEqual(orquestar._cascada_agy("ui", "factory-rev-ui", "p", self.td.name, sal, 10), 0)


class TestAlertaCuota(unittest.TestCase):
    def test_definida_antes_de_main_y_cableada_en_parar(self):
        with open(os.path.join(RAIZ, "nucleo", "orquestar.py"), encoding="utf8") as f:
            src = f.read()
        self.assertLess(src.index("def evaluar_alerta_cuota"), src.index('if __name__ == "__main__":'))
        with tempfile.TemporaryDirectory() as td:
            st = os.path.join(td, "p")
            os.makedirs(st)
            with open(os.path.join(st, "x.coste"), "w") as f:
                f.write("4.60")
            orig = orquestar.proyecto.STATE_ROOT
            try:
                orquestar.proyecto.STATE_ROOT = td
                self.assertIsNone(orquestar.parar(st, tope_proy=5.0, tope_total=100.0))  # aviso, no parada
                self.assertTrue(orquestar.ULTIMA_ALERTA_CUOTA["pausar"])
                self.assertIn("92%", orquestar.ULTIMA_ALERTA_CUOTA["motivo"])
                with open(os.path.join(st, "x.coste"), "w") as f:
                    f.write("1.00")
                orquestar.parar(st, tope_proy=5.0, tope_total=100.0)
                self.assertFalse(orquestar.ULTIMA_ALERTA_CUOTA["pausar"])
            finally:
                orquestar.proyecto.STATE_ROOT = orig


class TestRevisorApi(_ConCuotasTemporales):
    def setUp(self):
        super().setUp()
        self.orig = (R.claves, R._urlopen)

    def tearDown(self):
        R.claves, R._urlopen = self.orig
        super().tearDown()

    def test_api_rota_modelos_y_registra_cuarentena_sin_exponer_claves(self):
        R.claves = lambda repo_dir=None: ["CLAVE-FALSA-1", "CLAVE-FALSA-2"]
        urls = []

        def urlopen(req, timeout=0):
            urls.append(req.full_url)
            if R.MODELO in req.full_url:
                raise urllib.error.HTTPError(req.full_url, 429, "Too Many Requests", {}, None)
            cuerpo = {"candidates": [{"content": {"parts": [{"text": json.dumps(OK_VEREDICTO)}]}}]}
            return io.BytesIO(json.dumps(cuerpo).encode())
        R._urlopen = urlopen
        txt = R._api("p", [])
        self.assertEqual(json.loads(txt)["status"], "aprobado")
        self.assertEqual(sum(R.MODELO in u for u in urls), 2)  # las dos claves antes de rotar de modelo
        self.assertIn(R.MODELO, self.cuarentena())
        self.assertFalse(any("CLAVE-FALSA" in u for u in urls))
        self.assertTrue(R.MODELO.endswith("-flash"))
        self.assertEqual(R.CADENA_DEFECTO, ["agy", "local"])

    def test_api_todo_429_error_sin_claves_en_mensaje(self):
        R.claves = lambda repo_dir=None: ["CLAVE-FALSA-1"]

        def urlopen(req, timeout=0):
            raise urllib.error.HTTPError(req.full_url, 429, "Too Many Requests", {}, None)
        R._urlopen = urlopen
        with self.assertRaises(RuntimeError) as cm:
            R._api("p", [])
        self.assertIn("429", str(cm.exception))
        self.assertNotIn("CLAVE-FALSA", str(cm.exception))

    def test_api_sin_claves_falla_como_infra_sin_peticiones(self):
        llamadas = []
        R._urlopen = lambda *a, **k: llamadas.append(1)
        with self.assertRaises(RuntimeError) as cm:
            R._api("p", [])
        self.assertIn("deshabilitad", str(cm.exception))
        self.assertEqual(llamadas, [])
        self.assertTrue(R.MODELO.endswith("-flash"))
        self.assertIn("api", R.ESLABONES)


class TestAprobarModo(unittest.TestCase):
    def test_args_orquestar_y_modo_de_entrada(self):
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "estados.json"), "w") as f:
                json.dump({"entradas": {"t-abc123": {"modo": "express"}}}, f)
            self.assertEqual(aprobar._modo_de_entrada(td, "t-abc123"), "express")
            self.assertEqual(aprobar._modo_de_entrada(td, "t-otra"), "auto")
        args = aprobar._args_orquestar("/x/spec.md", [], "blindado")
        self.assertEqual(args[-2:], ["--modo", "blindado"])
        self.assertIn("--aprobada-por", args)
        self.assertNotIn("--modo", aprobar._args_orquestar("/x/spec.md", [], "auto"))


if __name__ == "__main__":
    r = unittest.main(exit=False, verbosity=1, testRunner=unittest.TextTestRunner(stream=sys.stdout)).result
    sys.exit(0 if r.wasSuccessful() else 1)
