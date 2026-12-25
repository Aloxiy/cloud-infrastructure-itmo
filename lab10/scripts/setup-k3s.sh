#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
docker compose --profile ci up -d k3s
for i in $(seq 1 80); do
  if docker compose --profile ci exec -T k3s kubectl get nodes --no-headers 2>/dev/null | grep -q ' Ready '; then
    break
  fi
  sleep 3
done
docker compose --profile ci exec -T k3s kubectl get nodes
docker compose --profile ci exec -T k3s kubectl get namespace lab10-ci >/dev/null 2>&1 ||
  docker compose --profile ci exec -T k3s kubectl create namespace lab10-ci
docker compose --profile ci exec -T k3s cat /etc/rancher/k3s/k3s.yaml |
  sed 's/127.0.0.1:6443/k3s:6443/' > runtime/dynamic/kubeconfig
chmod 600 runtime/dynamic/kubeconfig

# Preload test dependencies so the smoke job does not contact PyPI.
docker build -f service/Dockerfile.ci -t technomarket/lab10-ci:1 service
docker save technomarket/lab10-ci:1 |
  docker compose --profile ci exec -T k3s ctr -n k8s.io images import -
