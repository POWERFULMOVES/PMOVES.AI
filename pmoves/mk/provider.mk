# Provider Activation Cascade — Make Targets
# ============================================
# Entry channels for the provider activation cascade.
# All targets converge on secrets-funnel. No bypass possible.
#
# Usage:
#   make provider-activate PROVIDER=minimax KEY=mm-xxx
#   make provider-check PROVIDER=minimax
#   make provider-list
#   make provider-deactivate PROVIDER=minimax

PROVIDER ?=
KEY ?=

# NODE_PROFILE selects the hardware profile in pmoves/config/profiles/ that the cascade evaluates:
# its coding_stacks decide WHICH plan gets activated, and its vram_budget decides what fits.
#
# MEASURED 2027-01-01: `?=` meant every node silently inherited `laptop-4090`. On a DGX Spark that
# made the cascade read a laptop's coding stacks — so `kilocode_plan` (declared only in
# dgx-spark-grace-blackwell.yaml) was "not in node profile — skipping", and stage 4's skip still
# filled coding_stacks_activated, so the run reported the plan as activated while the harness fell
# through to pay-per-token API. Two defects compounded: the wrong profile, and a summary that
# believed the wrong one.
#
# NODE_PROFILE is therefore still defaulted for compatibility — other lanes' docs invoke these
# targets without it — but a defaulted value now announces itself, and `make provider-profile`
# shows what this node actually declares.
ifndef NODE_PROFILE
NODE_PROFILE := laptop-4090
PROVIDER_PROFILE_DEFAULTED := 1
else
PROVIDER_PROFILE_DEFAULTED :=
endif

define provider_profile_warning
	@$(if $(PROVIDER_PROFILE_DEFAULTED),printf '%s\n' \
	  "  WARN: NODE_PROFILE defaulted to '$(NODE_PROFILE)' — a coding stack this node declares may be skipped." \
	  "        Set NODE_PROFILE=<profile> (see: make provider-profile) before trusting stage [4].")
endef

.PHONY: provider-activate provider-check provider-list provider-deactivate provider-profile

provider-profile: ## Show the node profile the cascade will evaluate, and its coding stacks
	@printf '%s\n' "  NODE_PROFILE = $(NODE_PROFILE)$(if $(PROVIDER_PROFILE_DEFAULTED), (DEFAULTED — not declared by this node),)"
	@if [ -f "config/profiles/$(NODE_PROFILE).yaml" ]; then \
	  printf '%s\n' "  profile file = config/profiles/$(NODE_PROFILE).yaml"; \
	  printf '%s\n' "  coding_stacks:"; \
	  awk '/^coding_stacks:/{f=1;next} f&&/^[a-z_]+:/{exit} f&&/^  [a-z_]+:/{print "    - " $$1}' "config/profiles/$(NODE_PROFILE).yaml" | sed 's/:$$//'; \
	else \
	  printf '%s\n' "  profile file MISSING: config/profiles/$(NODE_PROFILE).yaml"; \
	fi
	@printf '%s\n' "  available profiles:"
	@ls config/profiles/*.yaml 2>/dev/null | sed 's#config/profiles/##; s#\.yaml##; s#^#    #'

provider-activate: ## Activate a provider: make provider-activate PROVIDER=minimax KEY=...
	$(provider_profile_warning)
ifndef PROVIDER
	$(error PROVIDER is required. Usage: make provider-activate PROVIDER=minimax KEY=...)
endif
	@cd .. && $(PYTHON) -m pmoves.tools.provider_cascade activate \
		--provider "$(PROVIDER)" \
		$(if $(KEY),--key "$(KEY)",) \
		--node-profile "$(NODE_PROFILE)" \
		--restart-tz

provider-check: ## Dry-run: show what provider-activate would do
	$(provider_profile_warning)
ifndef PROVIDER
	$(error PROVIDER is required. Usage: make provider-check PROVIDER=minimax)
endif
	@cd .. && $(PYTHON) -m pmoves.tools.provider_cascade check \
		--provider "$(PROVIDER)" \
		--node-profile "$(NODE_PROFILE)"

provider-list: ## List all known providers and activation status
	$(provider_profile_warning)
	@cd .. && $(PYTHON) -m pmoves.tools.provider_cascade list \
		--node-profile "$(NODE_PROFILE)"

provider-list-json: ## List providers as JSON (for programmatic use)
	@cd .. && $(PYTHON) -m pmoves.tools.provider_cascade list \
		--node-profile "$(NODE_PROFILE)" --json

provider-deactivate: ## Deactivate a provider: make provider-deactivate PROVIDER=minimax
ifndef PROVIDER
	$(error PROVIDER is required. Usage: make provider-deactivate PROVIDER=minimax)
endif
	@cd .. && $(PYTHON) -m pmoves.tools.provider_cascade deactivate \
		--provider "$(PROVIDER)"
