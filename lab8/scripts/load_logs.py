"""Send the selected part of the fixture through the write alias."""
import argparse
import json
import pathlib
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument("phase", choices=["initial", "rollover", "after"])
args = parser.parse_args()
records = [json.loads(line) for line in (ROOT / "data/logs.ndjson").read_text().splitlines() if line.strip()]
start, end = {"initial": (0, 36), "rollover": (36, 44), "after": (44, 45)}[args.phase]
lines = []
for i, record in enumerate(records[start:end], start):
    lines += [json.dumps({"index": {"_index": "technomarket-logs", "_id": f"log-{i+1:03d}"}}),
              json.dumps(record, ensure_ascii=False)]
req = urllib.request.Request("http://127.0.0.1:9200/_bulk?refresh=true&require_alias=true",
                             data=("\n".join(lines) + "\n").encode(),
                             headers={"Content-Type": "application/x-ndjson"}, method="POST")
with urllib.request.urlopen(req, timeout=60) as response:
    result = json.load(response)
if result["errors"]:
    raise RuntimeError(result)
print("Indexed:", len(result["items"]))
print("Indices:", sorted({item["index"]["_index"] for item in result["items"]}))
