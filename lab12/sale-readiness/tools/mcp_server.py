"""Two isolated read-only MCP services; snapshots are synthetic lab data."""
import json
import sys
from pathlib import Path
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from starlette.responses import JSONResponse

role = sys.argv[1]
if role not in {"stock", "health"}:
    raise ValueError("expected stock or health")
data = json.loads(Path("/data/sales.json").read_text())
mcp = FastMCP("technomarket-" + role, host="0.0.0.0", port=8000,
              stateless_http=True, json_response=True,
              transport_security=TransportSecuritySettings(
                  enable_dns_rebinding_protection=True,
                  allowed_hosts=["mcp-stock:8000", "mcp-health:8000", "localhost:8000",
                                 "127.0.0.1:8000"]))

def lookup(campaign_id):
    if campaign_id not in data:
        raise ValueError("Unknown campaign ID")
    return data[campaign_id]

if role == "stock":
    @mcp.tool()
    def get_campaign(campaign_id: str) -> dict:
        """Get campaign title, SKU and required stock. Input: campaign ID."""
        x = lookup(campaign_id)
        result = dict(campaign_id=campaign_id, title=x["title"], sku=x["sku"],
                      required_units=x["required"])
        print("get_campaign", campaign_id, flush=True)
        return result

    @mcp.tool()
    def get_stock(campaign_id: str) -> dict:
        """Get sellable inventory and whether it covers the campaign requirement."""
        x = lookup(campaign_id)
        available = x["on_hand"] - x["reserved"]
        print("get_stock", campaign_id, flush=True)
        return dict(campaign_id=campaign_id, on_hand=x["on_hand"], reserved=x["reserved"],
                    sellable_units=available, required_units=x["required"],
                    stock_ok=available >= x["required"])
else:
    @mcp.tool()
    def get_service_health(campaign_id: str) -> dict:
        """Get the test snapshot of catalog, orders and payments health for this campaign."""
        x = lookup(campaign_id)
        ok = all(s["status"] == "up" and s["p95_ms"] <= 400 and s["error_pct"] <= 1
                 for s in x["services"].values())
        print("get_service_health", campaign_id, flush=True)
        return dict(campaign_id=campaign_id, services=x["services"], services_ok=ok,
                    max_p95_ms=400, max_error_pct=1)

@mcp.custom_route("/health", methods=["GET"])
async def health(request):
    return JSONResponse({"status": "ok", "role": role})

mcp.run(transport="streamable-http")
