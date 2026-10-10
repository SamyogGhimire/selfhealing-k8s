#!/usr/bin/env bash
# Start everything the demo needs: Prometheus port-forward, healing engine API,
# dashboard, and steady background traffic. PIDs are written to .run/ so stop.sh can end them.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
RUN="$ROOT/.run"
mkdir -p "$RUN"
CTX=minikube

start_bg() {
  local name=$1; shift
  if [ -f "$RUN/$name.pid" ] && kill -0 "$(cat "$RUN/$name.pid")" 2>/dev/null; then
    echo "$name already running (pid $(cat "$RUN/$name.pid"))"
    return
  fi
  nohup "$@" > "$RUN/$name.log" 2>&1 &
  echo $! > "$RUN/$name.pid"
  echo "started $name (pid $!, log .run/$name.log)"
}

if ! minikube status -p minikube 2>/dev/null | grep -q "host: Running"; then
  echo "starting minikube (takes about a minute)..."
  minikube start -p minikube
fi
docker compose -f "$ROOT/docker-compose.yml" up -d kb-postgres >/dev/null

start_bg prometheus-forward kubectl --context "$CTX" -n monitoring \
  port-forward svc/kps-kube-prometheus-stack-prometheus 9091:9090

start_bg engine "$ROOT/healing-engine/.venv/bin/uvicorn" app.main:app \
  --host 127.0.0.1 --port 8088 --app-dir "$ROOT/healing-engine"

start_bg dashboard bash -c "cd '$ROOT/frontend' && exec npx vite --host 127.0.0.1 --port 5173"

start_bg load "$ROOT/healing-engine/.venv/bin/python" -u "$ROOT/experiments/load_generator.py" --rate 5

echo
echo "dashboard : http://127.0.0.1:5173"
echo "engine API: http://127.0.0.1:8088/docs"
echo "prometheus: http://127.0.0.1:9091"
echo "grafana   : kubectl --context $CTX -n monitoring port-forward svc/kps-grafana 3001:80  (admin / prom-operator)"
