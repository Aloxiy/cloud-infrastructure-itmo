"""Execute the four queries against the read/write alias."""
import json
import pathlib
from setup import request

queries = json.loads((pathlib.Path(__file__).resolve().parents[1] / "elasticsearch/queries.json").read_text())
for name, query in queries.items():
    result = request("POST", "/technomarket-logs/_search", query)
    print("\n" + name + ": " + str(result["hits"]["total"]["value"]) + " hits")
    for hit in result["hits"]["hits"]:
        data = hit["_source"]
        print(data["timestamp"], data["level"], data["service"], data["message"], data["trace_id"])
    if "aggregations" in result:
        print(json.dumps(result["aggregations"], ensure_ascii=False, indent=2))
