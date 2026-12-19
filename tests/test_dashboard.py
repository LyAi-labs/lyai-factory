#!/usr/bin/env python3
"""El dashboard enseña en rojo lo que está mal: latido caducado o ausente, veto activo y STOP; y en verde lo sano."""
import datetime, json, os, subprocess, sys, tempfile
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NUCLEO = os.path.join(RAIZ, "nucleo")
def corre(min_lat, veto=False, stop=False):
    with tempfile.TemporaryDirectory() as t:
        if min_lat is not None:
            ts = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=min_lat)
            json.dump({"last_run": ts.strftime("%Y-%m-%dT%H:%M:%SZ"), "sources_ok": 6, "sources_total": 6}, open(t + "/last-run.json", "w"))
        if stop: open(t + "/STOP", "w").close()
        v = t + "/v.json"; json.dump({"active": veto}, open(v, "w"))
        subprocess.run([sys.executable, NUCLEO + "/generar-dashboard.py", t + "/o.html"], check=True, env={**os.environ, "FACTORY_STATE": t, "AURELIUS_VETO_FILE": v})
        return open(t + "/o.html").read().count('class="pt mal"')
C = [(5, {}, 0), (120, {}, 1), (None, {}, 1), (5, {"veto": True}, 1), (5, {"stop": True}, 1)]
mal = [(m, k, corre(m, **k)) for m, k, e in C if corre(m, **k) != e]
print(f"{len(C) - len(mal)}/{len(C)}", mal); sys.exit(1 if mal else 0)
