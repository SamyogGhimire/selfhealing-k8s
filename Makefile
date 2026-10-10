.PHONY: setup start stop stop-all demo train test lint kubeconfig dashboard experiments teardown

setup:        ## one-time: cluster, monitoring, images, RBAC, dependencies
	./scripts/setup.sh
	./scripts/make-engine-kubeconfig.sh
	./monitoring/grafana/dashboard-configmap.sh

start:        ## start cluster (if stopped), port-forwards, engine, dashboard, traffic
	./scripts/start.sh

stop:         ## stop engine, dashboard, port-forward, traffic (keeps cluster)
	./scripts/stop.sh

stop-all:     ## also stop cluster and database
	./scripts/stop.sh --all

demo: start   ## start the demo and print where to look
	@echo "Open http://127.0.0.1:5173 and see DEMO.md for the script."

train:        ## learn normal behaviour (needs load running) and save the Isolation Forest model
	healing-engine/.venv/bin/python healing-engine/train_detector.py --minutes 6

test:         ## unit tests (no cluster needed)
	cd healing-engine && .venv/bin/python -m pytest -q

lint:         ## style and common-bug checks
	cd healing-engine && .venv/bin/ruff check app tests train_detector.py ../experiments

kubeconfig:   ## refresh the engine's scoped (least-privilege) credentials
	./scripts/make-engine-kubeconfig.sh

dashboard:    ## re-provision the Grafana dashboard from monitoring/grafana
	./monitoring/grafana/dashboard-configmap.sh

experiments:  ## repeated-trial comparison (takes hours; see README)
	healing-engine/.venv/bin/python experiments/run_experiments.py --trials 3
	healing-engine/.venv/bin/python experiments/analyze_results.py

teardown:     ## remove the demo app and monitoring from the cluster (keeps the cluster)
	kubectl --context minikube delete namespace selfheal-demo --ignore-not-found
	helm --kube-context minikube -n monitoring uninstall kps || true
