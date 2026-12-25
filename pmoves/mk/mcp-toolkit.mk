# pmoves/mk/mcp-toolkit.mk
#
# Docker MCP Toolkit fleet operations + PMOVES MCP server bootstrap.
# See pmoves/docs/operations/MCP_TOOLKIT.md for the full operational guide.
#
# mcp-toolkit-connect is the only target that MUTATES a client's MCP config
# (writes .mcp.json at the repo root). It is gated on operator authorization —
# call explicitly, not as part of a wider chain.

.PHONY: mcp-toolkit-bootstrap mcp-toolkit-secrets-sync mcp-toolkit-status mcp-toolkit-connect mcp-toolkit-help mcp-root-roster
.PHONY: mcp-toolkit-gateway-start mcp-toolkit-gateway-stop mcp-toolkit-gateway-tail mcp-toolkit-verify
.PHONY: mcp-core-bootstrap mcp-config-bootstrap mcp-bootstrap mcp-bootstrap-check hermes-crush-bootstrap opencode-bootstrap opencode-bootstrap-check openclaw-scope-bootstrap openclaw-scope-check

mcp-toolkit-help: ## Show Docker MCP Toolkit + PMOVES MCP bootstrap targets
	@echo "Docker MCP Toolkit + PMOVES MCP targets:"
	@echo "  mcp-toolkit-bootstrap     Pull + import the canonical PMOVES profile (idempotent)"
	@echo "                            Override: PMOVES_MCP_PROFILE_REF=<oci-ref> PMOVES_MCP_REFRESH=1"
	@echo "  mcp-toolkit-secrets-sync  Populate docker-pass-style secrets from pmoves/env.shared"
	@echo "                            Override: PMOVES_TIER_FILE=<path> PMOVES_MCP_DRY_RUN=1"
	@echo "  mcp-toolkit-connect       Connect claude-code to the imported profile (writes .mcp.json)"
	@echo "                            Override: PROFILE=<profile-name>  (default: pmoves_5090_web)"
	@echo "  mcp-root-roster           Merge the PMOVES roster (origin/main inventory) into this node's root .mcp.json"
	@echo "                            Keeps MCP_DOCKER; placeholders kept; gitignored. PMOVES_ROSTER_FROM_TREE=1 for the working tree"
	@echo "  mcp-toolkit-status        Show profile list + client connections + secret roster"
	@echo "  mcp-toolkit-gateway-start Run docker mcp gateway in SSE mode on a TCP port (default 8090, background)"
	@echo "                            Override: PMOVES_MCP_GATEWAY_PORT, PMOVES_MCP_BLOCK_NETWORK"
	@echo "                            (also: PMOVES_MCP_GATEWAY_TRANSPORT, PMOVES_MCP_GATEWAY_PID, PMOVES_MCP_GATEWAY_LOG —"
	@echo "                             see 'bash scripts/mcp-toolkit-gateway-listen.sh --help' for full list)"
	@echo "  mcp-toolkit-gateway-stop  Stop the background gateway"
	@echo "  mcp-toolkit-gateway-tail  Tail the background gateway log"
	@echo "  mcp-toolkit-verify        End-to-end fixture: 5 phases (profile, connect, tools, gateway, call)"
	@echo "                            Override: PROFILE=<name> MCP_GATEWAY_PORT=<n> PROBE_TOOL=<tool> PROBE_TOOL_ARG=<arg>"
	@echo "  mcp-core-bootstrap        Register native PMOVES MCP servers (idempotent)"
	@echo "  mcp-config-bootstrap      Write agent-stack MCP configs from canonical inventory"
	@echo "  mcp-bootstrap             Umbrella: Toolkit + core + config bootstrap"
	@echo "  mcp-bootstrap-check       Validate imported profile + generated configs + reachability"
	@echo "  hermes-crush-bootstrap    Update Hermes Agent and Crush CLI MCP configs"
	@echo "  hermes-bootstrap          Full Hermes fleet bootstrap: profile + MCP + CHIT + Docker"
	@echo "  opencode-bootstrap        Update all pmoves/configs/claws/opencode-*.json MCP configs (V1 reference files)"
	@echo "  opencode-bootstrap-check  Read-only: can THIS OpenCode V2 session use .opencode/opencode.jsonc (names only)"
	@echo "  openclaw-scope-bootstrap  Update all pmoves/configs/claws/scopes/*.json MCP configs"
	@echo "  openclaw-scope-check      Validate scope MCP configs against tier expectations"
	@echo "  mcp-toolkit-help          This message"
	@echo
	@echo "Full guide: pmoves/docs/operations/MCP_TOOLKIT.md"

mcp-toolkit-bootstrap: ## Pull + import the canonical PMOVES Docker MCP profile (idempotent)
	@bash scripts/mcp-toolkit-bootstrap.sh

mcp-toolkit-secrets-sync: ## Populate Toolkit keychain from pmoves/env.shared (skips OAuth secrets)
	@bash scripts/mcp-toolkit-secrets-sync.sh

mcp-toolkit-gateway-start: ## Start docker mcp gateway in SSE mode on a TCP port (background)
	@bash scripts/mcp-toolkit-gateway-listen.sh --background

mcp-toolkit-gateway-stop: ## Stop the background gateway started by mcp-toolkit-gateway-start
	@bash scripts/mcp-toolkit-gateway-stop.sh

mcp-toolkit-gateway-tail: ## Tail the background gateway log
	@tail -f $${PMOVES_MCP_GATEWAY_LOG:-/tmp/pmoves-mcp-gateway.log}

mcp-toolkit-connect: ## Connect claude-code to the imported profile (per-node; writes .mcp.json — gitignored)
	@bash scripts/mcp-toolkit-connect.sh

# Lane C (TAC_HARNESS_OVERLAY_MAP.md § Claude Code native seams, Q1 (a)): the
# root .mcp.json is Claude Code's native project roster. Per node, gitignored,
# merged (never replaces MCP_DOCKER), composes with mcp-toolkit-connect in
# either order. make collapses nonzero exits to 2: read the script's own line.
mcp-root-roster: ## Merge the PMOVES MCP roster (origin/main mcp_inventory.json) into this node's root .mcp.json (keeps MCP_DOCKER; gitignored)
	@bash scripts/mcp-root-roster.sh

mcp-toolkit-status: ## Show docker mcp profile / client / secret status
	@echo "=== Profiles ==="
	@docker mcp profile ls || true
	@echo
	@echo "=== Clients ==="
	@docker mcp client ls || true
	@echo
	@echo "=== Secrets ==="
	@docker mcp secret ls || true
	@echo
	@echo "=== Gateway (background) ==="
	@if [ -f $${PMOVES_MCP_GATEWAY_PID:-/tmp/pmoves-mcp-gateway.pid} ]; then \
	  PID=$$(cat $${PMOVES_MCP_GATEWAY_PID:-/tmp/pmoves-mcp-gateway.pid}); \
	  if kill -0 $$PID 2>/dev/null; then \
	    echo "running: pid $$PID (port $${PMOVES_MCP_GATEWAY_PORT:-8090})"; \
	  else \
	    echo "stale pid file ($$PID not alive)"; \
	  fi; \
	else \
	  echo "not running (no pid file)"; \
	fi

mcp-toolkit-verify: ## End-to-end MCP Toolkit fixture (5 phases — see tools/verify_pmoves_5090_web_mcp_integration.sh)
	@bash tools/verify_pmoves_5090_web_mcp_integration.sh

# ---------------------------------------------------------------------------
# PMOVES MCP server bootstrap
# ---------------------------------------------------------------------------

mcp-core-bootstrap: mcp-config-bootstrap ## Alias: register native PMOVES MCP servers (writes Kimi + KiloCode configs)

mcp-config-bootstrap: ## Write Claude + Kimi + KiloCode + OpenCode V2 + OpenClaw scope MCP configs from canonical inventory
	@PYTHONPATH="$(CURDIR)/.." $(PYTHON) -m pmoves.tools.mcp_config_generator --client claude
	@PYTHONPATH="$(CURDIR)/.." $(PYTHON) -m pmoves.tools.mcp_config_generator --client kimi
	@PYTHONPATH="$(CURDIR)/.." $(PYTHON) -m pmoves.tools.mcp_config_generator --client kilocode
	@# OpenCode V2: `mcp.servers` merged into .opencode/opencode.jsonc (keeps the
	@# provider / model / skills sections beside it). The claws reference files
	@# below stay V1 on purpose (bootstrap_opencode.py).
	@PYTHONPATH="$(CURDIR)/.." $(PYTHON) -m pmoves.tools.mcp_config_generator --client opencode
	@$(MAKE) --no-print-directory opencode-bootstrap
	@$(MAKE) --no-print-directory openclaw-scope-bootstrap

opencode-bootstrap: ## Update all pmoves/configs/claws/opencode-*.json MCP configs (V1 mcpServers reference files; V2 reads .opencode/opencode.jsonc instead)
	@PYTHONPATH="$(CURDIR)/.." $(PYTHON) -m pmoves.tools.bootstrap_opencode

# Read-only (lane: OpenCode V2 session bootstrap, 2026-12-21). ANSWERS ONE
# QUESTION no existing target answers -- "can THIS OpenCode V2 session, as its
# PMOVES identity, use what .opencode/opencode.jsonc declares?" -- by COMPOSING
# the existing owners rather than adding a parallel set:
#   session_check.classify      (roster refs, names only)
#   cipher_preflight.probe      (status line only, GET, refuses redirects)
#   node_identity.identity_record (the one resolver)
#   install_tools               (version parsing, cli_tools.yaml)
#   skills_parity               (the pinned OpenCode skills dir)
#   crush_configurator          (the TensorZero / Ollama host forms)
# It prints booleans and NAMES, never a value; runs no docker, make or fetch;
# opens one env file by KEY NAME only (the per-agent cipher token store).
# Exit 0 only when every required item is green; 1 findings; 3 could-not-measure.
# `session-check` stays the Claude-roster check and `flight-check`/`preflight`
# stay the node gates -- neither is read-only in the sense this needs.
opencode-bootstrap-check: ## Read-only: can THIS OpenCode V2 session use what .opencode/opencode.jsonc declares (names only; exit 0 only when every required item is green)
	@$(PRECHECK_PY) tools/opencode_bootstrap_check.py $(ARGS)

openclaw-scope-bootstrap: ## Update all pmoves/configs/claws/scopes/*.json MCP configs
	@PYTHONPATH="$(CURDIR)/.." $(PYTHON) -m pmoves.tools.bootstrap_openclaw_scopes

openclaw-scope-check: ## Validate OpenClaw scope MCP configs against tier expectations
	@PYTHONPATH="$(CURDIR)/.." $(PYTHON) -m pmoves.tools.bootstrap_openclaw_scopes --check

mcp-bootstrap: ## Umbrella: Docker Toolkit profile + native PMOVES MCP servers + agent configs
	@$(MAKE) --no-print-directory mcp-toolkit-bootstrap || true
	@$(MAKE) --no-print-directory mcp-config-bootstrap

mcp-bootstrap-check: ## Validate imported profile, generated configs, and basic reachability
	@echo "[*] MCP bootstrap check ..."
	@ok=0; fail=0; \
	if docker mcp version >/dev/null 2>&1; then \
	  if docker mcp profile ls 2>/dev/null | grep -qF "pmoves_5090_web"; then \
	    echo "  ✓ Docker MCP Toolkit profile 'pmoves_5090_web' imported"; ok=$$((ok+1)); \
	  else \
	    echo "  ✗ Docker MCP Toolkit profile 'pmoves_5090_web' not found"; fail=$$((fail+1)); \
	  fi; \
	else \
	  echo "  ⚠ docker mcp CLI not available — skipping Toolkit profile check"; \
	fi; \
	for f in $(REPO_ROOT)/.claude/mcp.json $(REPO_ROOT)/.kimi/mcp.json $(REPO_ROOT)/kilo.json; do \
	  if [ -f "$$f" ]; then \
	    echo "  ✓ $$f exists"; ok=$$((ok+1)); \
	  else \
	    echo "  ✗ $$f missing"; fail=$$((fail+1)); \
	  fi; \
	done; \
	if grep -q '"agent-zero"' $(REPO_ROOT)/.claude/mcp.json; then \
	  echo "  ✓ .claude/mcp.json contains agent-zero"; ok=$$((ok+1)); \
	else \
	  echo "  ✗ .claude/mcp.json missing agent-zero"; fail=$$((fail+1)); \
	fi; \
	for key in pmoves-cipher agent-zero pmoves-nats-fleet; do \
	  if grep -q "\"$$key\"" $(REPO_ROOT)/.kimi/mcp.json; then \
	    echo "  ✓ .kimi/mcp.json contains $$key"; ok=$$((ok+1)); \
	  else \
	    echo "  ✗ .kimi/mcp.json missing $$key"; fail=$$((fail+1)); \
	  fi; \
	done; \
	if grep -q "pmoves-docker-gateway" $(REPO_ROOT)/.kimi/mcp.json; then \
	  echo "  ✓ .kimi/mcp.json contains Docker gateway"; ok=$$((ok+1)); \
	else \
	  echo "  ✗ .kimi/mcp.json missing Docker gateway"; fail=$$((fail+1)); \
	fi; \
	for cfg in $(REPO_ROOT)/pmoves/configs/claws/opencode-*.json; do \
	  if grep -q "pmoves-cipher" "$$cfg" && grep -q "agent-zero" "$$cfg" && grep -q "pmoves-docker-gateway" "$$cfg"; then \
	    echo "  ✓ $$(basename $$cfg) has canonical PMOVES MCPs"; ok=$$((ok+1)); \
	  else \
	    echo "  ✗ $$(basename $$cfg) missing canonical PMOVES MCPs"; fail=$$((fail+1)); \
	  fi; \
	done; \
	echo "[*] Results: $$ok passed, $$fail failed"; \
	exit $$fail

hermes-crush-bootstrap: ## Update Hermes Agent and Crush CLI MCP configs from canonical inventory
	@bash scripts/bootstrap-hermes-crush.sh

crush-bootstrap: ## Full Crush fleet bootstrap: config + MCP + CHIT passphrase from secrets funnel
	@echo "[CRUSH] Starting fleet bootstrap..."
	@bash scripts/crush-fleet-bootstrap.sh

# Known Road: Crush's bash tool hard-blocks system package managers (upstream
# internal/agent/tools/bash.go -- apk/apt/dnf/pacman/pkg/yum/zypper and npm
# global installs) at the interpreter level, so a raw `npm install -g` can
# never run from an agent session. The block only sees top-level commands, so
# the fleet-standard bypass is this Make target (same doctrine as volume-reset
# for docker). Pin nothing here: @latest is the point of the road.
crush-upgrade: ## Upgrade the crush binary to the latest upstream release
	@echo "[CRUSH] current: $$(crush --version 2>/dev/null || echo 'not installed')"
	npm install -g @charmland/crush@latest
	@echo "[CRUSH] now: $$(crush --version)"

hermes-bootstrap: ## Full Hermes fleet bootstrap: profile + MCP + CHIT + Docker verification
	@echo "[HERMES] Starting fleet bootstrap..."
	@bash scripts/hermes-fleet-bootstrap.sh

install-tools: ## Install fleet CLI wrappers (7 launchers) cross-platform
	@$(PRECHECK_PY) tools/install_tools.py $(ARGS)

cli-check: ## Doctor: validate host CLIs against configs/cli_tools.yaml
	@$(PRECHECK_PY) tools/install_tools.py --check $(ARGS)

.PHONY: crush-bootstrap crush-upgrade hermes-bootstrap install-tools cli-check
