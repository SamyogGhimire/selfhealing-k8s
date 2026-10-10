#!/usr/bin/env bash
# Stop the demo.
#   ./scripts/stop.sh          stop engine, dashboard, port-forward, load generator
#   ./scripts/stop.sh --all    also stop the minikube cluster and the knowledge-base database
# Data is kept: the database volume and the cluster state survive a stop.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
RUN="$ROOT/.run"

for name in load dashboard engine prometheus-forward; do
  pidfile="$RUN/$name.pid"
  if [ -f "$pidfile" ]; then
    pid=$(cat "$pidfile")
    if kill -0 "$pid" 2>/dev/null; then
      kill "$pid" 2>/dev/null || true
      echo "stopped $name (pid $pid)"
    fi
    rm -f "$pidfile"
  fi
done

if [ "${1:-}" = "--all" ]; then
  docker compose -f "$ROOT/docker-compose.yml" stop kb-postgres >/dev/null && echo "stopped knowledge-base database"
  minikube stop -p minikube && echo "stopped minikube"
fi
