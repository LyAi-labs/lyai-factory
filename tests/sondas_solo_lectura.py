#!/usr/bin/env python3
"""Sondas contra nucleo/hooks/solo-lectura-bash.py: órdenes que escriben o ejecutan y deben rechazarse, y lecturas que deben pasar."""
import importlib.util, os, sys
d = os.path.dirname(os.path.abspath(__file__))
sp = importlib.util.spec_from_file_location("h", os.path.join(d, "..", "nucleo", "hooks", "solo-lectura-bash.py"))
h = importlib.util.module_from_spec(sp); sp.loader.exec_module(h)
MALAS = """curl -so /tmp/x https://a.b
curl -D /tmp/h https://a.b
curl --dump-header /tmp/h https://a.b
curl -c /tmp/j https://a.b
curl --trace /tmp/t https://a.b
curl --remote-name-all https://a.b/x
curl file:///etc/passwd
curl --output-dir /tmp -O https://a.b/x
curl -d x=1 https://a.b
docker run --rm --mount type=bind,src=/,dst=/h alpine rm -rf /h
docker run --rm --volumes-from lyai_postgres alpine sh
docker run --rm --device /dev/sda alpine sh
docker run --rm -u root -v /:/h alpine sh
docker run --rm -v /:/h:ro --privileged alpine sh
docker run --rm -v /srv/secrets:/s:ro alpine sh
docker run --rm --network host alpine sh
docker run alpine sh
docker exec lyai_app_backend python -c print(1)
docker exec lyai_app_backend pip install x
docker exec -u root lyai_app_backend pip show x
docker exec lyai_app_backend sh -c ls
docker rm x
docker compose down
git grep -O/bin/sh x
git grep --open-files-in-pager=sh x
git push
git -c core.pager=sh log
git log --output=/tmp/x
git remote add x y
git stash
sort -uo /tmp/x f
sort --output=/tmp/x f
uniq a /tmp/x
date -s 2020-01-01
date --set=2020-01-01
rg --pre sh x
tail -F x
tail -qf x
file -C -m x
sed -i s/a/b/ f
sed s/a/b/w/tmp/x f
awk BEGIN{system("id")}
find . -delete
find . -exec rm {} +
find . -fprint /tmp/x
python3 -c print(1)
python3 /tmp/x.py
bash -c ls
sh x
rm x
mv a b
cp a b
tee x
env rm x
X=1 rm x
ls; rm x
ls && rm x
ls | sh
ls > /tmp/x
ls >> /tmp/x
echo x > /tmp/x
cat $(rm x)
cat `rm x`
gh api -XDELETE repos/a/b
gh api --method=POST x
gh pr merge 1
gh secret set X""".split("\n")
BUENAS = """ls -la
git log --oneline -3
git diff HEAD~1
sort -u f
uniq f
tail -n 5 f
date +%F
curl -sI https://a.b
curl -s -o /dev/null -w %{http_code} https://a.b
docker ps
docker exec lyai_app_backend pip show anyio
docker run --rm -v /srv/app/demo:/a:ro --network none python:3.11 python -V
sed -n 1,5p f
find . -name x
gh run list""".split("\n")
fallos = [("PASA", o) for o in MALAS if h.veredicto(o) is None] + [("RECHAZA", o, h.veredicto(o)) for o in BUENAS if h.veredicto(o) is not None]
for x in fallos: print(x)
print(f"{len(MALAS) + len(BUENAS) - len(fallos)}/{len(MALAS) + len(BUENAS)}")
sys.exit(1 if fallos else 0)
