#!/usr/bin/env bash
# Build a kubeconfig for the healing engine that holds only the selfheal-engine
# ServiceAccount's token (least privilege) instead of your admin credentials.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
CTX=minikube
OUT="$ROOT/healing-engine/.kube/engine.kubeconfig"
SERVER=$(kubectl --context "$CTX" config view --minify -o jsonpath='{.clusters[0].cluster.server}')
CA=$(kubectl --context "$CTX" config view --minify --raw -o jsonpath='{.clusters[0].cluster.certificate-authority-data}')
if [ -z "$CA" ]; then
  CA_FILE=$(kubectl --context "$CTX" config view --minify -o jsonpath='{.clusters[0].cluster.certificate-authority}')
  CA=$(base64 -w0 "$CA_FILE")
fi
TOKEN=$(kubectl --context "$CTX" -n selfheal-demo create token selfheal-engine --duration=24h)
mkdir -p "$(dirname "$OUT")"
umask 077
cat > "$OUT" <<KUBECONFIG
apiVersion: v1
kind: Config
clusters:
  - name: minikube
    cluster:
      server: $SERVER
      certificate-authority-data: $CA
users:
  - name: selfheal-engine
    user:
      token: $TOKEN
contexts:
  - name: selfheal-engine
    context:
      cluster: minikube
      user: selfheal-engine
      namespace: selfheal-demo
current-context: selfheal-engine
KUBECONFIG
echo "wrote $OUT (token valid 24h; rerun this script to refresh)"
