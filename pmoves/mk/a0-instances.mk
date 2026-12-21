# pmoves/mk/a0-instances.mk — Agent Zero named instances (operator / node)
# ===================================================================
# Two Agent Zero runtime instances on the STOCK image, defined in
# docker-compose.a0-instances.yml and ALWAYS rendered with the base layer.
#
#   a0-darkxside   the OPERATOR identity (identity_vocabulary `darkxside`)
#                  8380 supervisor / 8381 UI -- cloud lane (zai_coding)
#   a0-spark       the NODE identity (node-vocabulary `spark`), local-first
#                  8480 supervisor / 8481 UI -- Ollama through the
#                  `pmoves-ollama` compose service (same network, no bridge)
#
# The stock `agent-zero` service is untouched. Each instance has its own data
# root (data/a0-instances/<name>, gitignored), its own checked-in presets
# variant (config/agent-zero/model-presets-a0-<name>.yaml) and its own mesh
# name. What each is for, and the bring-up order:
# docs/operations/A0_INSTANCES.md
#
# Known Roads only -- these targets wrap every operation; never raw compose.
#
#   make a0-instances-render                  validation only, starts nothing
#   make up-a0-darkxside | up-a0-spark        preflight, seed presets, start
#   make up-a0-spark DRY_RUN=1                the preflight only, as a plan
#   make down-a0-darkxside | down-a0-spark    stop + remove (data kept)
#   make a0-darkxside-status | a0-spark-status
#   make a0-darkxside-logs | a0-spark-logs
#   make a0-instances-presets-status          live presets vs checked-in variant
#
# BRING-UP REFUSES rather than assumes (scripts/a0_instance_up.sh): it reads
# the RENDERED project (tools/a0_instances.py) and stops before starting
# anything when an external network is missing, the image is not local, or a
# model URL names a compose service that is not running / shares no network.
# That last check is the Ollama reach contract for a0-spark. On the host it
# creates data/a0-instances/<name>/, grants the runtime uid (65532) rwX there
# by ACL -- no root, no chown -- and seeds presets only when none are live.
#
# DRY-RUN SAFETY. GNU make executes a recipe line that contains $(MAKE) even
# under `make -n`. So no mutating recipe here contains $(MAKE): the public
# up-a0-* targets are two $(MAKE) lines, and all the work is one script call.
# `make -n up-a0-spark` prints the plan and starts nothing.

.PHONY: a0-instances-render a0-instances-presets-status _a0-instances-up \
        up-a0-darkxside down-a0-darkxside a0-darkxside-status a0-darkxside-logs \
        up-a0-spark down-a0-spark a0-spark-status a0-spark-logs

DRY_RUN ?=

# The raw compose binary WITH the base layer, not $(DC): $(DC) carries
# STACK_FILES (the monolith), whose CHIT guards resolve project-wide, and the
# overlay alone fails "refers to undefined network". Same shape as OVERLAY_DC.
A0_INSTANCES_COMPOSE_ARGS = $(COMPOSE_ENV_FILES) \
	-f docker-compose.base.yml -f docker-compose.a0-instances.yml
A0_INSTANCES_DC = docker compose -p $(PROJECT) --project-directory $(CURDIR) $(A0_INSTANCES_COMPOSE_ARGS)

# Render the project (base + overlay). Starts nothing; touches no container.
a0-instances-render: ## Validate the named Agent Zero overlay with the base layer (compose config -q; starts nothing)
	@$(A0_INSTANCES_DC) config -q
	@echo "=== a0-instances render: OK (base + docker-compose.a0-instances.yml) ==="
	@for service in a0-darkxside a0-spark; do \
		render="$$($(A0_INSTANCES_DC) config --format json 2>/dev/null)" || exit 1; \
		printf '%s' "$$render" | $(PYTHON) tools/a0_instances.py $$service \
			| sed -e 's/^/  /' -e "s/^  service=$$service/  [$$service]/"; \
	done

# One script call and no $(MAKE) on purpose (see DRY-RUN SAFETY).
_a0-instances-up:
	@A0_INSTANCE='$(A0_INSTANCE)' A0_INSTANCES_COMPOSE_ARGS='$(A0_INSTANCES_COMPOSE_ARGS)' \
		DRY_RUN='$(DRY_RUN)' PROJECT='$(PROJECT)' PMOVES_DIR='$(CURDIR)' PYTHON='$(PYTHON)' \
		bash scripts/a0_instance_up.sh

up-a0-darkxside: ## Start the OPERATOR Agent Zero instance a0-darkxside (8380 supervisor / 8381 UI; cloud lane). DRY_RUN=1 = plan only
	@$(MAKE) --no-print-directory _a0-instances-up A0_INSTANCE=darkxside DRY_RUN=$(DRY_RUN)
	@$(MAKE) --no-print-directory a0-darkxside-status

up-a0-spark: ## Start the NODE Agent Zero instance a0-spark (8480 / 8481; local-first via the pmoves-ollama compose service). DRY_RUN=1 = plan only
	@$(MAKE) --no-print-directory _a0-instances-up A0_INSTANCE=spark DRY_RUN=$(DRY_RUN)
	@$(MAKE) --no-print-directory a0-spark-status

# stop + rm, never `down`: the instances share project pmoves, and `down`
# would try to remove the shared networks (same reason as the sidecars).
down-a0-darkxside: ## Stop and remove a0-darkxside (volumes and data kept)
	@$(A0_INSTANCES_DC) stop a0-darkxside || true
	@$(A0_INSTANCES_DC) rm -f a0-darkxside || true
	@echo "✔ a0-darkxside stopped (data kept under data/a0-instances/darkxside)"

down-a0-spark: ## Stop and remove a0-spark (volumes and data kept)
	@$(A0_INSTANCES_DC) stop a0-spark || true
	@$(A0_INSTANCES_DC) rm -f a0-spark || true
	@echo "✔ a0-spark stopped (data kept under data/a0-instances/spark)"

a0-darkxside-status: ## Container + healthz state for a0-darkxside (:8380)
	@docker ps -a --filter name=pmoves-a0-darkxside --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'
	@curl -fsS -m 5 http://$${A0_DARKXSIDE_BIND:-127.0.0.1}:$${A0_DARKXSIDE_PORT:-8380}/healthz 2>/dev/null \
		|| echo "(healthz not reachable on :$${A0_DARKXSIDE_PORT:-8380} -- a cold boot can take minutes; retry)"

a0-spark-status: ## Container + healthz state for a0-spark (:8480)
	@docker ps -a --filter name=pmoves-a0-spark --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'
	@curl -fsS -m 5 http://$${A0_SPARK_BIND:-127.0.0.1}:$${A0_SPARK_PORT:-8480}/healthz 2>/dev/null \
		|| echo "(healthz not reachable on :$${A0_SPARK_PORT:-8480} -- a cold boot can take minutes; retry)"

a0-darkxside-logs: ## Tail a0-darkxside logs
	@$(A0_INSTANCES_DC) logs --tail 100 -f a0-darkxside

a0-spark-logs: ## Tail a0-spark logs
	@$(A0_INSTANCES_DC) logs --tail 100 -f a0-spark

# Read-only: is there a live presets file, and does it still equal the
# checked-in variant? A difference is not an error -- the operator may have
# switched lanes in the UI -- it is just made visible.
a0-instances-presets-status: ## Compare each instance's live presets.yaml with its checked-in variant (reads only)
	@for service in a0-darkxside a0-spark; do \
		render="$$($(A0_INSTANCES_DC) config --format json 2>/dev/null)" || exit 1; \
		usr="$$(printf '%s' "$$render" | $(PYTHON) tools/a0_instances.py $$service | sed -n 's/^usr_dir=//p')"; \
		eval "usr=$$usr"; \
		live="$$usr/plugins/_model_config/presets.yaml"; \
		variant="config/agent-zero/model-presets-$$service.yaml"; \
		if [ ! -f "$$live" ]; then echo "$$service: no live presets ($$live) -- the next up-a0-* seeds it from $$variant"; \
		elif cmp -s "$$live" "$$variant"; then echo "$$service: live presets == $$variant"; \
		else echo "$$service: live presets DIFFER from $$variant ($$live)"; fi; \
	done
