"""Initialise a fresh local Elasticsearch lab. Existing data are not deleted."""
import json
import pathlib
import urllib.request
import urllib.error

ROOT = pathlib.Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:9200"

def request(method, path, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as response:
        return json.load(response)

def read(name):
    return json.loads((ROOT / "elasticsearch" / name).read_text())

if __name__ == "__main__":
    print(request("PUT", "/_cluster/settings",
                  {"persistent": {"indices.lifecycle.poll_interval": "10s"}}))
    print(request("PUT", "/_ilm/policy/technomarket-logs-policy", read("ilm-policy.json")))
    print(request("PUT", "/_index_template/technomarket-logs-template", read("index-template.json")))
    try:
        existing = request("GET", "/_alias/technomarket-logs")
        print("Alias already exists:", list(existing))
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            raise
        print(request("PUT", "/technomarket-logs-000001",
                      {"settings": {"number_of_replicas": 1},
                       "aliases": {"technomarket-logs": {"is_write_index": True}}}))
