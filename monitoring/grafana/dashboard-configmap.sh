#!/usr/bin/env bash
# Provision the dashboard into Grafana. The kube-prometheus-stack Grafana sidecar loads
# any ConfigMap labelled grafana_dashboard=1, so no manual import is needed.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
kubectl --context minikube -n monitoring create configmap selfheal-dashboard \
  --from-file=selfheal-dashboard.json="$ROOT/monitoring/grafana/selfheal-dashboard.json" \
  --dry-run=client -o yaml | kubectl --context minikube apply -f -
kubectl --context minikube -n monitoring label configmap selfheal-dashboard grafana_dashboard=1 --overwrite
echo "dashboard provisioned (Grafana > Dashboards > Self-Healing Platform)"
