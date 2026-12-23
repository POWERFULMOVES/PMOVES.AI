# pmoves/mk/build-gate.mk — Local build validation gates
# ======================================================
# Pre-dispatch validation: verify Docker builds locally before
# sending work to CI runners.  Runners are execution muscle,
# not test beds.
#
# Usage:
#   make -C pmoves build-gate SERVICE=agent-zero
#   make -C pmoves build-gate-ci
#   make -C pmoves build-gate-dry

.PHONY: build-gate build-gate-all build-gate-ci build-gate-lint build-gate-dry \
       build-gate-check build-gate-audit build-gate-audit-all \
       build-gate-validate-ci build-gate-full

build-gate: ## Validate a single service Docker build locally (SERVICE=name)
	$(if $(strip $(SERVICE)),,$(error Usage: make -C pmoves build-gate SERVICE=<name>))
	@$(CODEX_PY) tools/build_gate.py --service "$(SERVICE)" $(ARGS)

build-gate-all: ## Validate ALL images in images.yaml build locally
	@$(CODEX_PY) tools/build_gate.py --all $(ARGS)

build-gate-ci: ## Validate only CI matrix images (integrations-ghcr.matrix.json)
	@$(CODEX_PY) tools/build_gate.py --ci-matrix $(ARGS)

build-gate-lint: ## Lint Dockerfiles with hadolint (if available)
	@$(CODEX_PY) tools/build_gate.py --ci-matrix --lint $(ARGS)

build-gate-dry: ## Dry-run: show resolved build contexts without building
	@$(CODEX_PY) tools/build_gate.py --ci-matrix --dry-run $(ARGS)

build-gate-check: ## Run BuildKit --check on CI matrix Dockerfiles (fast, no build)
	@$(CODEX_PY) tools/build_gate.py --ci-matrix --check $(ARGS)

build-gate-audit: ## Audit CI matrix Dockerfiles for hardening compliance
	@$(CODEX_PY) tools/build_gate.py --ci-matrix --audit $(ARGS)

build-gate-audit-all: ## Audit ALL images.yaml Dockerfiles for hardening compliance
	@$(CODEX_PY) tools/build_gate.py --all --audit $(ARGS)

build-gate-validate-ci: ## Validate CI matrix field references (trivy, build_args)
	@$(CODEX_PY) tools/build_gate.py --ci-matrix --validate-ci $(ARGS)

build-gate-full: ## Full pre-dispatch gate: audit + check + lint + CI validation (no build)
	@$(CODEX_PY) tools/build_gate.py --ci-matrix --audit --check --lint --validate-ci $(ARGS)

# ----------------------------------------------------------------------------
# Fork overlay gate + wger boot check (2026-12-21)
# ----------------------------------------------------------------------------
# A fork sync can BUILD clean and still not BOOT: the wger sync merge
# (Pmoves-Health-wger PR #9 @ 8a0a3621) built with exit 0 while the overlay's
# signals.py imported a module upstream had deleted. Run both before promoting
# a fork gitlink (.claude/skills/fleet-fork-sync Step 3).
#
# make collapses every nonzero recipe exit to 2, so each recipe prints the real
# code (FORK_OVERLAY_GATE_EXIT= / WGER_BOOT_CHECK_EXIT=) and can also write it
# to a file (FORK_RC_FILE= / WGER_RC_FILE=). Doctrine: 0 clean / 1 findings / 3 could
# not measure -- 3 is never a pass.
#
#   make -C pmoves fork-overlay-gate FORK_REPO=/abs/path/to/fork \
#        FORK_UPSTREAM=<new upstream tip> FORK_HARDENED=<sync PR head> \
#        FORK_OLD_BASE=<Hardened commit before the sync> [ARGS=--json] [FORK_RC_FILE=/tmp/rc]
#   make -C pmoves wger-boot-check WGER_IMAGE=<locally built image> [WGER_BOOT_TESTS=wger.observability] [WGER_RC_FILE=/tmp/rc]

.PHONY: fork-overlay-gate wger-boot-check

fork-overlay-gate: ## Static gate: overlay imports/model fields vs upstream deletions+renames (FORK_REPO FORK_UPSTREAM FORK_HARDENED [FORK_OLD_BASE]); prints FORK_OVERLAY_GATE_EXIT
	$(if $(and $(strip $(FORK_REPO)),$(strip $(FORK_UPSTREAM)),$(strip $(FORK_HARDENED))),,$(error Usage: make -C pmoves fork-overlay-gate FORK_REPO=/abs/fork FORK_UPSTREAM=<ref> FORK_HARDENED=<ref> [FORK_OLD_BASE=<ref>]))
	@rc=0; $(CODEX_PY) tools/fork_overlay_gate.py --repo "$(FORK_REPO)" --upstream "$(FORK_UPSTREAM)" \
		--hardened "$(FORK_HARDENED)" $(if $(strip $(FORK_OLD_BASE)),--old-base "$(FORK_OLD_BASE)") $(ARGS) || rc=$$?; \
	echo "FORK_OVERLAY_GATE_EXIT=$$rc"; \
	if [ -n "$(FORK_RC_FILE)" ]; then printf '%s\n' "$$rc" > "$(FORK_RC_FILE)"; fi; \
	exit $$rc

wger-boot-check: ## Boot a LOCALLY built wger image offline: manage.py check, migrate --plan, observability tests (WGER_IMAGE= [WGER_RC_FILE=]); prints WGER_BOOT_CHECK_EXIT
	$(if $(strip $(WGER_IMAGE)),,$(error Usage: make -C pmoves wger-boot-check WGER_IMAGE=<image> [WGER_BOOT_TESTS=wger.observability]))
	@rc=0; bash scripts/wger_boot_check.sh "$(WGER_IMAGE)" "$(or $(strip $(WGER_BOOT_TESTS)),wger.observability)" || rc=$$?; \
	if [ -n "$(WGER_RC_FILE)" ]; then printf '%s\n' "$$rc" > "$(WGER_RC_FILE)"; fi; \
	exit $$rc
