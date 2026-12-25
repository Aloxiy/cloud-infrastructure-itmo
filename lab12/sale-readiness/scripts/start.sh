#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p runtime/reports
docker compose up -d --build
until docker compose exec -T ollama ollama list >/dev/null 2>&1; do sleep 3; done
docker compose exec -T ollama ollama pull qwen3:1.7b
until curl -fsS http://127.0.0.1:5678/healthz/readiness >/dev/null; do sleep 3; done
first_setup() {
  curl -fsS http://127.0.0.1:5678/rest/settings | python3 -c 'import json,sys; print(str(json.load(sys.stdin)["data"]["userManagement"]["showSetupOnFirstLoad"]).lower())'
}
if [ "$(first_setup)" = true ]; then
  echo "Open http://localhost:5678 and create a local owner account."
  until [ "$(first_setup)" = false ]; do sleep 4; done
fi
docker compose exec -T n8n n8n import:credentials --input=/work/ollama-credential.json
docker compose exec -T n8n n8n import:workflow --input=/work/workflow.json
docker compose exec -T n8n n8n publish:workflow --id=TM12SaleReadiness
docker compose restart -t 30 n8n
until curl -fsS http://127.0.0.1:5678/healthz/readiness >/dev/null; do sleep 3; done
