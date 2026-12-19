"""_workspace · synthetic multi-project workspace for tests that need several project cards.

Call preparar() BEFORE importing any nucleo module: it points FACTORY_APP_ROOT and FACTORY_WIKI_PAGES at a
temporary tree with SLUGS projects (each with .factory/proyecto.json), so no test depends on a real server.
"""
import atexit
import json
import os
import shutil
import tempfile

SLUGS = ["demo-web", "demo-api", "demo-lab", "demo-docs", "demo-mobile", "demo-data", "demo-ops", "demo-shop"]


def preparar():
    if os.environ.get("FACTORY_TEST_WORKSPACE"):
        return os.environ["FACTORY_APP_ROOT"]
    td = tempfile.mkdtemp(prefix="factory-ws-")
    atexit.register(shutil.rmtree, td, True)
    app = os.path.join(td, "app")
    for slug in SLUGS:
        d = os.path.join(app, slug, ".factory")
        os.makedirs(d)
        with open(os.path.join(d, "proyecto.json"), "w", encoding="utf8") as f:
            json.dump({"slug": slug, "nombre": slug, "repo": "", "rama_principal": "main",
                       "topes_usd": {"dia_proyecto": 100.0, "dia_total": 100.0}}, f)
    os.environ["FACTORY_APP_ROOT"] = app
    os.environ["FACTORY_WIKI_PAGES"] = os.path.join(td, "wiki", "pages")
    os.environ["FACTORY_TEST_WORKSPACE"] = td
    return app
