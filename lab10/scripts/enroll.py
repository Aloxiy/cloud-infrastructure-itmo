"""Create the project and runners on the local GitLab API; do not print tokens."""
import json
import os
import pathlib
import ssl
import sys
import urllib.error
import urllib.request
from urllib.parse import quote

root = pathlib.Path(__file__).resolve().parents[1]
runtime = root / "runtime"
os.umask(0o077)
token = (runtime / "root-token").read_text().strip()
if not token.startswith("glpat-"):
    raise RuntimeError("A local root API token is required in runtime/root-token")
ctx = ssl.create_default_context(cafile=str(runtime / "certs/lab.crt"))
base = "https://gitlab.tm-lab.test/api/v4"
def api(method, path, payload=None):
    req = urllib.request.Request(base+path, data=json.dumps(payload).encode() if payload is not None else None,
                                 headers={"PRIVATE-TOKEN":token,"Content-Type":"application/json"},method=method)
    with urllib.request.urlopen(req,context=ctx,timeout=120) as r:
        data=r.read()
        return json.loads(data) if data else None

project_path = "/projects/" + quote("root/technomarket-orders",safe="")
try:
    project = api("GET",project_path)
except urllib.error.HTTPError as exc:
    if exc.code != 404:
        raise
    project = api("POST","/projects",{"name":"technomarket-orders","visibility":"private",
                                      "initialize_with_readme":True,"default_branch":"main"})
pid=project["id"]
print("Project:",project["path_with_namespace"], "id:",pid)
(runtime/"project-id").write_text(str(pid))
users=api("GET","/users?username=lab-dev")
if users:
    try:
        api("POST",f"/projects/{pid}/members",{"user_id":users[0]["id"],"access_level":30})
    except urllib.error.HTTPError as exc:
        if exc.code != 409:
            raise
for mode,tag in [("static","static-docker"),("dynamic","dynamic-k8s")]:
    dest=runtime/mode/"config.toml"
    if not dest.exists():
        runner=api("POST","/user/runners",{"runner_type":"project_type","project_id":pid,
                                          "description":"technomarket-"+mode,"tag_list":tag,
                                          "locked":True,"run_untagged":False})
        text=(root/"runners"/(mode+".toml")).read_text().replace("__TOKEN__",runner["token"])
        dest.write_text(text)
        print("Registered",mode,"runner ID:",runner["id"])
    else:
        print(mode,"runner config already exists")

if len(sys.argv)>1 and sys.argv[1]=="publish":
    actions=[]
    for path in [root/".gitlab-ci.yml",*sorted((root/"service").glob("*"))]:
        if not path.is_file():
            continue
        rel=path.relative_to(root).as_posix()
        try:
            previous=api("GET",f"/projects/{pid}/repository/files/{quote(rel,safe='')}?ref=main")
            op="update"
        except urllib.error.HTTPError as exc:
            if exc.code!=404:raise
            op="create"
        import base64
        actions.append({"action":op,"file_path":rel,
                        "content":base64.b64encode(path.read_bytes()).decode(),"encoding":"base64"})
    commit=api("POST",f"/projects/{pid}/repository/commits",
               {"branch":"main","commit_message":"Deploy Technomarket Orders API","actions":actions})
    print("Commit:",commit["short_id"])
