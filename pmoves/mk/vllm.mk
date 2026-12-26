# pmoves/mk/vllm.mk — vLLM OpenAI-compatible server (docker-compose.vllm.yml)
# ============================================================================
# The overlay in docker-compose.vllm.yml puts a service named `vllm` on the
# stack network — that hostname (http://vllm:8000/v1) is what the CARTOGRAPHER
# preset model-presets-a0-cartographer.yaml already points at.
#
# DECLARED, NOT RUNNING (measured 2026-12-26): no vllm container was up and
# nothing listened on 8000 or 8090. This module starts it and PROVES it.
# Nothing here claims the service is up until `GET /v1/models` answers.
#
# Host port 8132 is registered in configs/ports.yaml under service `vllm`
# slot VLLM_HOST_PORT and checked by tools/port_registry_ratchet.py.
#
#   make -C pmoves up-vllm-server      # start (GPU node + weights required)
#   make -C pmoves smoke-vllm-models   # prove GET /v1/models answers
#   make -C pmoves down-vllm-server
#   make -C pmoves vllm-server-status  # liveness only, NOT acceptance
#
# PRECONDITION for serving deepseek-v4.1-flash (full text in
# docs/operations/VLLM_LOCAL_SERVE_PRECONDITION.md): a GPU node with
# nvidia-container-toolkit and the model weights in ${VLLM_HF_CACHE}.
# ----------------------------------------------------------------------------

VLLM_OVERLAY := -f docker-compose.base.yml -f docker-compose.vllm.yml
VLLM_HOST ?= 127.0.0.1
VLLM_PORT ?= 8132
VLLM_MODELS_URL ?= http://$(VLLM_HOST):$(VLLM_PORT)/v1/models

.PHONY: up-vllm-server down-vllm-server smoke-vllm-models vllm-server-status vllm-render

vllm-render: ## Render base + docker-compose.vllm.yml, starts nothing
	@docker compose $(VLLM_OVERLAY) --profile gpu config --quiet && \
	  echo "=== vllm render: OK (base + docker-compose.vllm.yml) ==="

up-vllm-server: ## Start the vllm service (GPU node + weights required; see VLLM_LOCAL_SERVE_PRECONDITION.md)
	@if ! command -v nvidia-smi >/dev/null 2>&1; then \
	  echo "PRECONDITION FAILED: no nvidia-smi on this node — a GPU node with NVIDIA drivers + nvidia-container-toolkit is required."; \
	  echo "See docs/operations/VLLM_LOCAL_SERVE_PRECONDITION.md."; \
	  exit 1; \
	fi
	@docker compose $(VLLM_OVERLAY) --profile gpu up -d vllm
	@echo "vllm requested. Prove it with: make smoke-vllm-models"

down-vllm-server: ## Stop + remove the vllm service (weights kept)
	@docker compose $(VLLM_OVERLAY) --profile gpu down

vllm-server-status: ## Liveness only — NOT acceptance (use smoke-vllm-models)
	@docker compose $(VLLM_OVERLAY) --profile gpu ps vllm

smoke-vllm-models: ## Prove GET /v1/models answers on host port $(VLLM_PORT)
	@echo "=== vllm: GET $(VLLM_MODELS_URL) ==="
	@curl -fsS --max-time 10 "$(VLLM_MODELS_URL)" > /dev/null && \
	  echo "✓ vllm /v1/models answered" || { \
	  echo "✗ vllm NOT serving: $(VLLM_MODELS_URL) did not answer."; \
	  echo "  PRECONDITION: GPU node + weights. See docs/operations/VLLM_LOCAL_SERVE_PRECONDITION.md"; \
	  echo "  Start: make up-vllm-server"; \
	  exit 1; }
