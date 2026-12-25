"""Create secrets and a self-signed certificate for the local lab only."""
import json
import os
import pathlib
import secrets
import subprocess

root = pathlib.Path(__file__).resolve().parents[1]
os.umask(0o077)
runtime = root / "runtime"
runtime.mkdir(exist_ok=True)
for name in ("static", "dynamic", "certs"):
    (runtime / name).mkdir(exist_ok=True)

env = root / ".env"
if not env.exists():
    values = {k: "TM-" + secrets.token_hex(14) for k in (
        "GITLAB_ROOT_PASSWORD", "KEYCLOAK_ADMIN_PASSWORD", "DEMO_PASSWORD",
        "GITLAB_OIDC_SECRET", "GRAFANA_OIDC_SECRET", "GRAFANA_ADMIN_PASSWORD")}
    env.write_text("".join(f"{k}={v}\n" for k, v in values.items()))
else:
    values = dict(line.strip().split("=", 1) for line in env.read_text().splitlines()
                  if line.strip() and not line.startswith("#"))
template = (root / "keycloak/realm-template.json").read_text()
template = template.replace("__GITLAB_SECRET__", values["GITLAB_OIDC_SECRET"])
template = template.replace("__GRAFANA_SECRET__", values["GRAFANA_OIDC_SECRET"])
template = template.replace("__DEMO_PASSWORD__", values["DEMO_PASSWORD"])
(runtime / "realm.json").write_text(template)
# Keycloak's container user reads the generated import file.
(runtime / "realm.json").chmod(0o644)
crt = runtime / "certs/lab.crt"
key = runtime / "certs/lab.key"
if not crt.exists():
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                    "-days", "30", "-keyout", str(key), "-out", str(crt),
                    "-subj", "/CN=gitlab.tm-lab.test",
                    "-addext", "subjectAltName=DNS:gitlab.tm-lab.test,DNS:registry.tm-lab.test,DNS:sso.tm-lab.test,DNS:grafana.tm-lab.test",
                    "-addext", "basicConstraints=critical,CA:TRUE",
                    "-addext", "keyUsage=critical,digitalSignature,keyEncipherment,keyCertSign"], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
crt.chmod(0o644)
print("Local .env, realm and TLS certificate prepared; no secrets printed.")
