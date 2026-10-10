#!/usr/bin/env bash
# One-time setup: cluster, monitoring stack, demo images, knowledge-base DB, Python/Node deps.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
CTX=minikube
IMG_TAG=v3

echo "==> minikube"
if ! minikube status -p minikube >/dev/null 2>&1; then
  minikube start -p minikube --driver=docker --cpus=4 --memory=4096mb --disk-size=20g --addons=metrics-server
fi
kubectl --context "$CTX" get nodes

echo "==> Prometheus + Grafana (kube-prometheus-stack)"
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts >/dev/null 2>&1 || true
helm repo update prometheus-community >/dev/null
helm upgrade --install kps prometheus-community/kube-prometheus-stack \
  --kube-context "$CTX" --namespace monitoring --create-namespace \
  --set prometheus.prometheusSpec.serviceMonitorSelectorNilUsesHelmValues=false \
  --set prometheus.prometheusSpec.podMonitorSelectorNilUsesHelmValues=false \
  --set prometheus.prometheusSpec.resources.requests.cpu=100m \
  --set prometheus.prometheusSpec.resources.requests.memory=512Mi \
  --set grafana.resources.requests.cpu=50m \
  --set grafana.resources.requests.memory=128Mi \
  --set alertmanager.enabled=false \
  --wait --timeout 8m

echo "==> demo images (built into minikube's Docker daemon)"
eval "$(minikube -p minikube docker-env)"
for svc in dbsvc payments orders gateway; do
  docker build -q -t "selfheal/${svc}:${IMG_TAG}" "$ROOT/demo-app/${svc}" >/dev/null
  echo "built selfheal/${svc}:${IMG_TAG}"
done
eval "$(minikube -p minikube docker-env --unset)"

echo "==> chaos token (generated once, stored only in the cluster)"
if ! kubectl --context "$CTX" -n selfheal-demo get secret chaos-token >/dev/null 2>&1; then
  kubectl --context "$CTX" create namespace selfheal-demo --dry-run=client -o yaml | kubectl --context "$CTX" apply -f - >/dev/null
  kubectl --context "$CTX" -n selfheal-demo create secret generic chaos-token --from-literal=token="$(openssl rand -hex 24)"
fi

echo "==> demo app manifests"
kubectl --context "$CTX" apply -f "$ROOT/k8s/"
for svc in dbsvc payments orders gateway; do
  kubectl --context "$CTX" -n selfheal-demo rollout status "deploy/${svc}" --timeout=180s
done

echo "==> knowledge-base Postgres"
docker compose -f "$ROOT/docker-compose.yml" up -d kb-postgres

echo "==> healing engine venv"
python3 -m venv "$ROOT/healing-engine/.venv"
"$ROOT/healing-engine/.venv/bin/pip" install -q --upgrade pip
"$ROOT/healing-engine/.venv/bin/pip" install -q -r "$ROOT/healing-engine/requirements.txt"

echo "==> frontend deps"
(cd "$ROOT/frontend" && npm install --silent)

echo "==> local summary model (Ollama)"
if command -v ollama >/dev/null 2>&1; then
  ollama pull "${OLLAMA_MODEL:-llama3.2:3b}" || echo "could not pull model; summaries will use the template fallback"
else
  echo "ollama not installed; summaries will use the template fallback (https://ollama.com)"
fi

echo "setup complete. next: make train (once), then make start"
