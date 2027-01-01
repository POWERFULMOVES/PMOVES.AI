# pmoves/mk/node-registry.mk — node-registry deployment targets
# ============================================================================
# node-registry is a complete service (subscriber + storage + HTTP API) that
# had NO Dockerfile, NO compose service entry and NO Make target, so it never
# started in a normal bring-up. This file is the third of the three
# obligations; the Dockerfile and the compose entry live with the service.
#
#   make -C pmoves up-node-registry       # start it (orchestration profile)
#   make -C pmoves node-registry-build   # build its image
#   make -C pmoves node-registry-health  # curl /healthz
#   make -C pmoves node-registry-logs    # tail its logs
#   make -C pmoves node-registry-down    # stop and remove it
#
# The port is 8115. NOT 8082: 8082 is media-audio's live host binding, and
# `pmoves/docker-compose.yml` binds media-audio to it. The catalogue
# (`pmoves/tests/utils/service_catalog.py`, NODE_REGISTRY.port) and the
# service documentation already said 8115 -- the CODE was the outlier, and
# the consumers that carried the old default pointed at media-audio.
#
# BRING-UP PATH: the two rules below attach node-registry to the layered
# bring-up without editing the shared Makefile's targets. `up-agents` and
# friends live in pmoves/Makefile, and this file is INCLUDED BEFORE them, so
# GNU make merges the prerequisite declared here with the recipe declared
# there (a rule with prerequisites and no recipe, followed by a rule with a
# recipe, yields the later recipe and the union of the prerequisites -- no
# "overriding recipe" warning; verified with GNU make 4.4.1).

.PHONY: up-node-registry node-registry-build node-registry-down \
        node-registry-logs node-registry-health

node-registry-build: ## Build the node-registry image (:8115)
	@echo "🔨 Building node-registry image..."
	@$(DC) --profile orchestration build node-registry
	@echo "✅ node-registry image built"

up-node-registry: ## Start node-registry (orchestration profile, :8115)
	@echo "🧭 Starting node-registry (:8115)..."
	@$(DC) --profile orchestration up -d node-registry
	@echo "✅ node-registry up. Health: http://localhost:8115/healthz"

node-registry-health: ## Check node-registry's health endpoint
	@curl -fsS http://localhost:8115/healthz || { \
		echo "node-registry is not answering on :8115 -- is it up? (make -C pmoves up-node-registry)"; \
		exit 1; \
	}
	@echo ""

node-registry-logs: ## Tail node-registry logs
	@$(DC) logs --tail=100 -f node-registry

node-registry-down: ## Stop and remove node-registry
	@echo "🧭 Stopping node-registry..."
	@$(DC) stop node-registry >/dev/null 2>&1 || true
	@$(DC) rm -f node-registry >/dev/null 2>&1 || true
	@echo "✅ node-registry stopped"

# --- the bring-up path -----------------------------------------------------
# node-registry is a peer registry service: the model-management layer
# starts model-registry, and this layer also starts the node registry that
# vllm-orchestrator and work-marshaling declare as a dependency. Both the
# start and the stop are attached so the layered path stays symmetric --
# `down-model-management` is what the layered teardown calls, and without
# this hook node-registry would be left running after a teardown.
up-model-management: up-node-registry

down-model-management: node-registry-down

.PHONY: mesh-preview
mesh-preview: ## Preview fresh per-node capacity; REQUEST=1 reads a WorkRequest from stdin
	@cd .. && $(PYTHON) -B -m pmoves.tools.mesh_preview $(if $(filter 1,$(REQUEST)),--request,)

.PHONY: mesh-profile mesh-workflows
mesh-profile: ## Local counters only; optional WORKFLOW=id WINDOW=seconds labels an observation
	@cd .. && $(PYTHON) -B -m pmoves.tools.mesh_profile $${WORKFLOW:+--workflow="$$WORKFLOW"} --seconds="$${WINDOW:-0}"

mesh-workflows: ## Inventory HEAD Creator workflow and Flute provider IDs without executing them
	@cd .. && $(PYTHON) -B -m pmoves.tools.mesh_profile --inventory

.PHONY: mesh-verify-local
mesh-verify-local: ## Check this host's counters and offline mesh tests without fleet access
	@cd .. && $(PYTHON) -B -m pmoves.tools.mesh_verify_local

# Separate project and network namespace, never the fleet DC/STACK_FILES overlays.
override EDGE_SANDBOX_DC := docker --host unix:///var/run/docker.sock compose --env-file /dev/null -p pmoves-edge-sandbox -f docker-compose.edge-sandbox.yml
.PHONY: edge-sandbox-up edge-sandbox-check edge-sandbox-down edge-fleet-check
edge-sandbox-up: ## Run only isolated NATS and node registry on a local Linux engine
	@$(EDGE_SANDBOX_DC) config --quiet
	@$(EDGE_SANDBOX_DC) run --rm --no-deps -T prepare
	@$(EDGE_SANDBOX_DC) up --build --wait --wait-timeout 90 bus registry

edge-sandbox-check: ## Verify isolated announcement delivery via the registry HTTP API
	@$(EDGE_SANDBOX_DC) exec -T registry python -B - < tools/edge_sandbox_probe.py

edge-sandbox-down: ## Stop sandbox containers, retaining CHIT volumes
	@$(EDGE_SANDBOX_DC) down

edge-fleet-check: env-bootstrap-edge-check ## Verify preinstalled fleet credentials offline; no download or launch
	@test -s env.shared || { echo 'Fleet held: env.shared not provisioned'; exit 1; }
	@$(MAKE) --no-print-directory chit-provenance-check ARGS='--offline --strict'
	@$(MAKE) --no-print-directory secrets-ensure-check secrets-nats-check secrets-jwt-check auth-alignment-strict

.PHONY: edge-sandbox-status
edge-sandbox-status: ## Report sandbox container state without inspecting fleet services
	@$(EDGE_SANDBOX_DC) ps --all --format '{{.Service}} {{.State}} {{.Health}}'

.PHONY: edge-sandbox-chit-check
edge-sandbox-chit-check: ## Verify synthetic CHIT delivery, replay handling and receipt on isolated JetStream
	@$(EDGE_SANDBOX_DC) exec -T registry python -B - < tools/edge_chit_probe.py

.PHONY: edge-chit-up edge-chit-reset
edge-chit-up: ## Enable persistent sandbox volumes using already-built local images
	@$(EDGE_SANDBOX_DC) run --rm --no-deps -T prepare
	@$(EDGE_SANDBOX_DC) up --no-build --pull never --wait --wait-timeout 90 bus registry

edge-chit-reset: ## Explicitly destroy sandbox history and synthetic identities
	@test "$(CONFIRM)" = RESET-SANDBOX || { echo 'Requires CONFIRM=RESET-SANDBOX'; exit 1; }
	@bash tools/edge-chit.sh reset $(EDGE_SANDBOX_DC)

.PHONY: edge-chit-check edge-chit-recovery-check edge-chit-status edge-chit-export edge-chit-verify edge-chit-lookup
override EDGE_PYTHON := $(if $(wildcard .venv-pmoves/bin/python),.venv-pmoves/bin/python,$(PYTHON))
edge-chit-check edge-chit-recovery-check edge-chit-status edge-chit-export edge-chit-lookup: export EDGE_QUERY := $(value QUERY)
edge-chit-check edge-chit-recovery-check edge-chit-status edge-chit-export edge-chit-lookup:
	@EDGE_PYTHON="$(EDGE_PYTHON)" bash tools/edge-chit.sh $(@:edge-chit-%=%) $(EDGE_SANDBOX_DC)

edge-chit-verify: ## Verify the public export offline, without contacting the sandbox
	@PYTHONPATH=.. $(EDGE_PYTHON) -B tools/edge_chit.py verify out/edge-chit out/edge-chit/bundle.json

.PHONY: edge-chit-resources
edge-chit-resources: ## Inspect current sandbox container memory and CPU
	@$(EDGE_SANDBOX_DC) stats --no-stream --format '{{.Name}} {{.MemUsage}} {{.CPUPerc}}'

.PHONY: edge-chit-explore
edge-chit-explore: ## Render a verified offline snapshot of the exported evidence
	@PYTHONPATH=.. $(EDGE_PYTHON) -B tools/edge_chit.py explore out/edge-chit out/edge-chit/bundle.json

.PHONY: edge-chit-integration
edge-chit-integration: ## Recreate sandbox only, verify retained evidence, export and check registry
	@$(MAKE) --no-print-directory -j1 edge-chit-recovery-check edge-chit-export edge-chit-verify edge-chit-explore edge-sandbox-check
