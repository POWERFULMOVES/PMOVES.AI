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
#   a0-cartographer the RESEARCH identity (`a0-cartographer`), cloud lane
#                  8580 supervisor / 8581 UI -- same hardening as the others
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
#   make up-a0-darkxside | up-a0-spark | up-a0-cartographer        preflight, permissions, seed, start
#   make up-a0-spark DRY_RUN=1                the preflight only, as a plan
#   make a0-spark-prove | a0-darkxside-prove  acceptance: connector + model lanes
#                                              (up-a0-* runs it too, after a wait)
#   make a0-instances-stock-image             build the stock image, touch no container
#   make down-a0-darkxside | down-a0-spark    stop + remove (data kept)
#   make a0-darkxside-status | a0-spark-status   liveness only, NOT acceptance
#   make a0-darkxside-logs | a0-spark-logs
#   make a0-instances-presets-status          live presets vs checked-in variant
#
# BRING-UP REFUSES rather than assumes (scripts/a0_instance_up.sh): it reads
# the RENDERED project (tools/a0_instances.py) and the presets lane the
# runtime will actually use, and stops before changing anything when an
# external network is missing, the image is not local, an A0_SET_ override
# contradicts the lane, a bind dir belongs to neither the operator nor the
# runtime user, or the lane names a compose service that is not running /
# shares no network. That last check is the Ollama reach contract for a0-spark.
# On the host it grants the runtime uid (65532) rwX by ACL on OPERATOR-owned
# entries only -- no root, no chown, no EPERM on what the container wrote --
# and seeds presets only when none are live.
#
# ACCEPTANCE IS NOT /healthz. The supervisor answers 200 while its own probe
# masks a 404 on the connector path as ok, and it never touches the model.
# `a0-<name>-prove` calls the connector contract directly and runs a
# one-token completion on each lane INSIDE the instance (status only) -- and
# `up-a0-<name>` runs that same proof once the container is up, so bring-up
# itself fails when a lane is dead. A0_UP_ACCEPT=0 skips it; A0_UP_WAIT (600)
# bounds how long the connector is polled for.
#
# DRY_RUN -- the truth table of the sibling up-a0-archon-scoped (Makefile):
# plan unless the value is one of 0 / false / no / off or empty. `true`, `yes`
# and `on` are plan mode here too. $(value ...) reads a command-line value as
# text, so it is never expanded; the script receives a normalised 1 / 0.
#
# DRY-RUN SAFETY. GNU make executes a recipe line that contains $(MAKE) even
# under `make -n`. So no mutating recipe here contains $(MAKE): the public
# up-a0-* targets are $(MAKE) lines, and all the work is one script call.
# `make -n up-a0-spark` prints the plan and starts nothing.

.PHONY: a0-instances-render a0-instances-presets-status a0-instances-stock-image \
        _a0-instances-up _a0-instances-prove \
        up-a0-darkxside down-a0-darkxside a0-darkxside-status a0-darkxside-logs a0-darkxside-prove \
        up-a0-spark down-a0-spark a0-spark-status a0-spark-logs a0-spark-prove \
        up-a0-cartographer down-a0-cartographer a0-cartographer-status a0-cartographer-logs a0-cartographer-prove

A0_INSTANCES_DRY := $(filter-out 0 false no off,$(strip $(value DRY_RUN)))
A0_INSTANCES_ALLOWED := darkxside spark cartographer
# Empty unless given on the command line; every public target pins it.
A0_INSTANCES_PICK := $(strip $(or $(value A0_INSTANCE),))
A0_INSTANCES_BAD := $(filter-out $(A0_INSTANCES_ALLOWED),$(A0_INSTANCES_PICK))
# Acceptance after start: on unless A0_UP_ACCEPT=0; A0_UP_WAIT bounds how long
# the connector is polled for (a cold boot takes minutes).
A0_INSTANCES_ACCEPT := $(strip $(or $(value A0_UP_ACCEPT),1))
A0_INSTANCES_WAIT := $(strip $(or $(value A0_UP_WAIT),600))
A0_INSTANCES_WAIT_NON_DIGITS := $(subst 0,,$(subst 1,,$(subst 2,,$(subst 3,,$(subst 4,,$(subst 5,,$(subst 6,,$(subst 7,,$(subst 8,,$(subst 9,,$(A0_INSTANCES_WAIT)))))))))))

# The raw compose binary WITH the base layer, not $(DC): $(DC) carries
# STACK_FILES (the monolith), whose CHIT guards resolve project-wide, and the
# overlay alone fails "refers to undefined network". Same shape as OVERLAY_DC.
A0_INSTANCES_COMPOSE_ARGS = $(COMPOSE_ENV_FILES) \
	-f docker-compose.base.yml -f docker-compose.a0-instances.yml
A0_INSTANCES_DC = docker compose -p $(PROJECT) --project-directory $(CURDIR) $(A0_INSTANCES_COMPOSE_ARGS)

define a0_instances_refuse_bad_instance
$(if $(A0_INSTANCES_BAD),$(error A0_INSTANCE must be one of: $(A0_INSTANCES_ALLOWED) (refused: $(A0_INSTANCES_BAD))))
$(if $(filter-out 0 1,$(A0_INSTANCES_ACCEPT)),$(error A0_UP_ACCEPT must be 0 or 1 (refused: $(A0_INSTANCES_ACCEPT))))
$(if $(A0_INSTANCES_WAIT_NON_DIGITS),$(error A0_UP_WAIT must be a number of seconds (refused: $(A0_INSTANCES_WAIT))))
endef

# Render the project (base + overlay). Starts nothing; touches no container.
a0-instances-render: ## Validate the named Agent Zero overlay with the base layer (compose config -q; starts nothing)
	@$(A0_INSTANCES_DC) config -q
	@echo "=== a0-instances render: OK (base + docker-compose.a0-instances.yml) ==="
	@for service in a0-darkxside a0-spark a0-cartographer; do \
		render="$$($(A0_INSTANCES_DC) config --format json 2>/dev/null)" || exit 1; \
		printf '%s' "$$render" | $(PYTHON) tools/a0_instances.py fields $$service \
			| sed -e 's/^/  /' -e "s/^  service=$$service/  [$$service]/"; \
	done

# The stock image, and nothing else. `make up-agents` is a monolith `up -d`
# over ten shared services (AGENT_SERVICES) and recreates every one whose
# rendered config differs from its running container -- on a node that already
# runs the stock A0, that is the stock A0. This target builds the same image
# the stack names (compose's <project>_agent-zero) and touches no container.
# It does re-point the local pmoves-agent-zero:latest tag; a running container
# keeps its image until something recreates it.
a0-instances-stock-image: ## Build ONLY the stock Agent Zero image (no container is created, recreated or touched). The safe road when up-agents would recreate a running stack
	@$(OVERLAY_DC) $(OVERLAY_CORE) $(OVERLAY_AGENTS) build agent-zero

# One script call and no $(MAKE) on purpose (see DRY-RUN SAFETY).
_a0-instances-up:
	$(a0_instances_refuse_bad_instance)
	@A0_INSTANCE='$(A0_INSTANCES_PICK)' A0_INSTANCES_COMPOSE_ARGS='$(A0_INSTANCES_COMPOSE_ARGS)' \
		DRY_RUN='$(if $(A0_INSTANCES_DRY),1,0)' PROJECT='$(PROJECT)' PMOVES_DIR='$(CURDIR)' PYTHON='$(PYTHON)' \
		A0_UP_ACCEPT='$(A0_INSTANCES_ACCEPT)' A0_UP_WAIT='$(A0_INSTANCES_WAIT)' \
		bash scripts/a0_instance_up.sh

up-a0-darkxside: ## Start the OPERATOR Agent Zero instance a0-darkxside (8380 supervisor / 8381 UI; cloud lane), then prove its lanes. DRY_RUN=1|true|yes|on = plan only; A0_UP_ACCEPT=0 skips the proof; A0_UP_WAIT=<s> bounds the wait
	@$(MAKE) --no-print-directory _a0-instances-up A0_INSTANCE=darkxside DRY_RUN=$(if $(A0_INSTANCES_DRY),1,0)
	@$(MAKE) --no-print-directory a0-darkxside-status

up-a0-spark: ## Start the NODE Agent Zero instance a0-spark (8480 / 8481; local-first via the pmoves-ollama compose service), then prove its lanes. DRY_RUN=1|true|yes|on = plan only; A0_UP_ACCEPT=0 skips the proof; A0_UP_WAIT=<s> bounds the wait
	@$(MAKE) --no-print-directory _a0-instances-up A0_INSTANCE=spark DRY_RUN=$(if $(A0_INSTANCES_DRY),1,0)
	@$(MAKE) --no-print-directory a0-spark-status

up-a0-cartographer: ## Start the RESEARCH Agent Zero instance a0-cartographer (8580 / 8581; cloud lane), then prove its lanes. DRY_RUN=1|true|yes|on = plan only; A0_UP_ACCEPT=0 skips the proof; A0_UP_WAIT=<s> bounds the wait
	@$(MAKE) --no-print-directory _a0-instances-up A0_INSTANCE=cartographer DRY_RUN=$(if $(A0_INSTANCES_DRY),1,0)
	@$(MAKE) --no-print-directory a0-cartographer-status

# Acceptance. The rendered project supplies the container, its ports and the
# /a0/usr bind; the lane comes from the live presets file. The tool exits 1
# when something is dead and 2 when a lane could not be probed (make prints
# it as `Error 1` / `Error 2`). pipefail: a failed render must not pass as a
# successful pipeline.
_a0-instances-prove:
	$(a0_instances_refuse_bad_instance)
	@set -o pipefail; $(A0_INSTANCES_DC) config --format json 2>/dev/null | $(PYTHON) tools/a0_instances.py prove 'a0-$(A0_INSTANCES_PICK)'

a0-spark-prove: ## Acceptance for a0-spark: the connector contract, then a one-token completion on each model lane, run inside the instance (status only). Fails when a lane is dead
	@$(MAKE) --no-print-directory _a0-instances-prove A0_INSTANCE=spark

a0-darkxside-prove: ## Acceptance for a0-darkxside: the connector contract, then a one-token completion on each model lane, run inside the instance (status only). Fails when a lane is dead
	@$(MAKE) --no-print-directory _a0-instances-prove A0_INSTANCE=darkxside

a0-cartographer-prove: ## Acceptance for a0-cartographer: the connector contract, then a one-token completion on each model lane, run inside the instance (status only). Fails when a lane is dead
	@$(MAKE) --no-print-directory _a0-instances-prove A0_INSTANCE=cartographer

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

down-a0-cartographer: ## Stop and remove a0-cartographer (volumes and data kept)
	@$(A0_INSTANCES_DC) stop a0-cartographer || true
	@$(A0_INSTANCES_DC) rm -f a0-cartographer || true
	@echo "✔ a0-cartographer stopped (data kept under data/a0-instances/cartographer)"

# Liveness only. A 200 here proves the supervisor is up -- not that the
# connector loaded or that any model lane answers. Acceptance is a0-*-prove.
a0-darkxside-status: ## Liveness (NOT acceptance) for a0-darkxside (:8380) -- see a0-darkxside-prove
	@docker ps -a --filter name=pmoves-a0-darkxside --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'
	@curl -fsS -m 5 http://$${A0_DARKXSIDE_BIND:-127.0.0.1}:$${A0_DARKXSIDE_PORT:-8380}/healthz 2>/dev/null \
		|| echo "(supervisor not reachable on :$${A0_DARKXSIDE_PORT:-8380} -- a cold boot can take minutes; retry)"

a0-spark-status: ## Liveness (NOT acceptance) for a0-spark (:8480) -- see a0-spark-prove
	@docker ps -a --filter name=pmoves-a0-spark --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'
	@curl -fsS -m 5 http://$${A0_SPARK_BIND:-127.0.0.1}:$${A0_SPARK_PORT:-8480}/healthz 2>/dev/null \
		|| echo "(supervisor not reachable on :$${A0_SPARK_PORT:-8480} -- a cold boot can take minutes; retry)"

a0-cartographer-status: ## Liveness (NOT acceptance) for a0-cartographer (:8580) -- see a0-cartographer-prove
	@docker ps -a --filter name=pmoves-a0-cartographer --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'
	@curl -fsS -m 5 http://$${A0_CARTOGRAPHER_BIND:-127.0.0.1}:$${A0_CARTOGRAPHER_PORT:-8580}/healthz 2>/dev/null \
		|| echo "(supervisor not reachable on :$${A0_CARTOGRAPHER_PORT:-8580} -- a cold boot can take minutes; retry)"

a0-darkxside-logs: ## Tail a0-darkxside logs
	@$(A0_INSTANCES_DC) logs --tail 100 -f a0-darkxside

a0-spark-logs: ## Tail a0-spark logs
	@$(A0_INSTANCES_DC) logs --tail 100 -f a0-spark

a0-cartographer-logs: ## Tail a0-cartographer logs
	@$(A0_INSTANCES_DC) logs --tail 100 -f a0-cartographer

# Read-only: is there a live presets file, and does it still equal the
# checked-in variant? A difference is not an error -- the operator may have
# switched lanes in the UI -- it is just made visible.
a0-instances-presets-status: ## Compare each instance's live presets.yaml with its checked-in variant (reads only)
	@for service in a0-darkxside a0-spark a0-cartographer; do \
		render="$$($(A0_INSTANCES_DC) config --format json 2>/dev/null)" || exit 1; \
		usr="$$(printf '%s' "$$render" | $(PYTHON) tools/a0_instances.py fields $$service | sed -n 's/^usr_dir=//p')"; \
		eval "usr=$$usr"; \
		live="$$usr/plugins/_model_config/presets.yaml"; \
		variant="config/agent-zero/model-presets-$$service.yaml"; \
		if [ ! -f "$$live" ]; then echo "$$service: no live presets ($$live) -- the next up-a0-* seeds it from $$variant"; \
		elif cmp -s "$$live" "$$variant"; then echo "$$service: live presets == $$variant"; \
		else echo "$$service: live presets DIFFER from $$variant ($$live)"; fi; \
	done
