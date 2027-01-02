PMOVES_HOME ?= $(if $(HOME),$(HOME),$(USERPROFILE))
# On Windows, GH Actions runner writes CGP to APPDATA; on Unix to XDG_CONFIG_HOME
ifeq ($(OS),Windows_NT)
CHIT_EXPORT_PATH ?= $(if $(APPDATA),$(APPDATA),$(PMOVES_HOME)/AppData/Roaming)/pmoves/chit/env.cgp.json
else
CHIT_EXPORT_PATH ?= $(if $(XDG_CONFIG_HOME),$(XDG_CONFIG_HOME),$(PMOVES_HOME)/.config)/pmoves/chit/env.cgp.json
endif
CHIT_EXPORT_ENV ?= env.shared
CHIT_NO_CLEARTEXT ?= 1
CHIT_MANIFEST_SOURCE ?= pmoves/chit/secrets_manifest_v2.yaml
CHIT_MANIFEST_DEST ?= pmoves/chit/secrets_manifest.yaml
SECRETS_ALLOW_MISSING ?= 1
SECRETS_FUNNEL_BOOT_USER ?= 0
CODEX_VENV_WIN ?= .venv-pmoves/Scripts/python.exe
CODEX_VENV_UNIX ?= .venv-pmoves/bin/python
# Prefer the project venv when it exists — the bare interpreter routinely
# lacks pyyaml, which fails secrets-funnel-sync/secrets_sync.py on otherwise
# healthy nodes (recurring papercut: Knuckles 2026-07-02, -10, -11). The
# fallback interpreter is only for nodes that never bootstrapped the venv.
ifeq ($(OS),Windows_NT)
CODEX_PY ?= $(if $(wildcard $(CODEX_VENV_WIN)),$(CODEX_VENV_WIN),py -3)
else
CODEX_PY ?= $(if $(wildcard $(CODEX_VENV_UNIX)),$(CODEX_VENV_UNIX),$(PYTHON))
endif

ifeq ($(CHIT_NO_CLEARTEXT),1)
CHIT_ENCODE_FLAGS := --no-cleartext
else
CHIT_ENCODE_FLAGS :=
endif

ifeq ($(SECRETS_ALLOW_MISSING),1)
SECRETS_SYNC_FLAGS := --allow-missing --merge
else
SECRETS_SYNC_FLAGS := --merge
endif

ifeq ($(SECRETS_FUNNEL_BOOT_USER),1)
SECRETS_FUNNEL_BOOT_USER_TARGET := supabase-boot-user
else
SECRETS_FUNNEL_BOOT_USER_TARGET :=
endif

.PHONY: codex-config codex-audit codex-parity-check codex-parity-check-strict codex-home codex-health-quick secrets-audit compose-hardening compose-hardening-write-baseline tooling-audit tooling-audit-strict chit-export chit-manifest-sync chit-manifest-check secrets-local-hydrate secrets-runtime-hydrate secrets-funnel-sync secrets-funnel secrets-ensure-generated secrets-ensure-check secrets-rotate secrets-untrack secrets-jwt-converge-durable a0-plugins-check a0-plugins-check-remote
codex-config: ## Install repo-pinned Codex config into ~/.codex/config.toml
	@pwsh -NoProfile -ExecutionPolicy Bypass -File scripts/codex_apply_config.ps1

codex-audit: ## Generate Codex/Claude parity audit across submodules
	@$(CODEX_PY) scripts/codex_submodule_audit.py
	@echo Wrote pmoves/docs/AGENTS/CODEX_SUBMODULE_INTEGRATION_AUDIT.md

codex-parity-check: ## Measure Claude command coverage in Codex parity map and write report
	@$(CODEX_PY) scripts/codex_parity_check.py
	@echo Wrote pmoves/docs/AGENTS/CODEX_CLAUDE_PARITY_GAPS.md

codex-parity-check-strict: ## Fail when any Claude command token is missing from Codex parity map
	@$(CODEX_PY) scripts/codex_parity_check.py --strict

codex-home: ## Show Codex operator docs for PMOVES agent workflows
	@echo Codex operator home:
	@echo   - docs/AGENTS/CODEX_OPERATOR_HOME.md
	@echo   - docs/AGENTS/CODEX_CLAUDE_PARITY_MAP.md
	@echo   - docs/AGENTS/CODEX_SUBMODULE_INTEGRATION_AUDIT.md
	@echo   - ../.codex/README.md

codex-health-quick: ## Fast Codex-oriented health check for core agent services
	@$(CODEX_PY) scripts/codex_health_quick.py

secrets-audit: ## Run secrets hardening audit (CHIT paths, sync workflow, export hygiene). Also runs in CI as the `Secrets Hardening Audit` job in .github/workflows/hardening-validation.yml — until 2026-09-20 this target was the ONLY way it ever ran (finding L4).
	@$(CODEX_PY) tools/secrets_hardening_audit.py

compose-hardening: ## Ratchet pmoves/docker-compose.hardened.yml against its baseline (exit 1 = new/stale finding, exit 3 = COULD NOT MEASURE — and `make` collapses BOTH to 2, so call the tool directly when the distinction matters)
	@$(CODEX_PY) tools/compose_hardening_ratchet.py $(if $(SERVICE),$(SERVICE),)

compose-hardening-write-baseline: ## Re-record the current compose-hardening findings as the baseline. The list may shrink and must never silently grow — adding an entry should require saying why in the PR.
	@$(CODEX_PY) tools/compose_hardening_ratchet.py --write-baseline

action-pin-audit: ## Verify every SHA-pinned GitHub Action resolves (exit 3 = API unreachable, NOT a pass)
	@$(CODEX_PY) tools/action_pin_audit.py

tooling-audit: ## Audit PMOVES tools/scripts overlap vs submodule tooling (auth/user/login focused)
	@$(CODEX_PY) tools/tooling_script_audit.py
	@echo Wrote pmoves/docs/AGENTS/TOOLING_SCRIPT_AUDIT.md

tooling-audit-strict: ## Run tooling-audit in strict mode (warnings fail)
	@$(CODEX_PY) tools/tooling_script_audit.py --strict

chit-export: ensure-env-shared ## Export env.shared into a user-scoped CHIT bundle (default no-cleartext). Refuses to clobber a CI-pulled bundle; CHIT_EXPORT_FORCE=1 overrides.
	@# REFUSE TO CLOBBER A CI BUNDLE.
	@#
	@# This writes CHIT_EXPORT_PATH, which is the SAME path `secrets-pull`
	@# installs the CI bundle to -- and chit-export runs as the second step of
	@# `secrets-rotate`. So rotating any unrelated secret silently replaced a CI
	@# bundle with a local export built from env.shared, which is a strict subset:
	@# prod-only keys (delivered by sync-secrets-local.yml) never live in
	@# env.shared at all.
	@#
	@# Measured 2026-09-03 on the 4090. MINIMAX_TOKEN_PLAN_API_KEY arrived by
	@# bundle, funnelled to env.tier-llm, TensorZero healthy. Three later
	@# secrets-rotate runs each overwrote the bundle; the next ordinary
	@# secrets-funnel regenerated env.tier-llm without the key; the gateway
	@# crash-looped hours later looking like an unrelated regression.
	@#
	@# The loss is silent and delayed, which is the expensive combination. Fail
	@# closed instead: pull_chit_bundle.sh now stamps <bundle>.provenance, and a
	@# local export refuses to overwrite a bundle it did not produce.
	@# The check, the write and the marker cleanup have to be indivisible, or a
	@# concurrent secrets-pull lands between them and the export clobbers a CI
	@# bundle it would have refused (raised in review on PR #2901). Both writers
	@# of this path now run under one lock.
	@bash scripts/chit_bundle_lock.sh bash scripts/chit_export_guarded.sh "$(CODEX_PY)" "$(CHIT_EXPORT_ENV)" "$(CHIT_EXPORT_PATH)" $(CHIT_ENCODE_FLAGS)
	@echo CHIT bundle written to $(CHIT_EXPORT_PATH)

chit-manifest-register: ## Idempotently add missing registry entries to the v2 CHIT manifest (ARGS='--check' to gate)
	@$(MAKE) --no-print-directory env-bootstrap-check
	@runner="$(CODEX_PY)"; \
	if [ -x "$(CODEX_VENV_WIN)" ]; then runner="$(CODEX_VENV_WIN)"; \
	elif [ -x "$(CODEX_VENV_UNIX)" ]; then runner="$(CODEX_VENV_UNIX)"; fi; \
	$$runner tools/chit_manifest_register.py $(ARGS)

chit-manifest-sync: ## Sync v1 CHIT manifest from v2 (file/key targets + alias hints)
	@$(MAKE) --no-print-directory env-bootstrap-check
	@runner="$(CODEX_PY)"; \
	if [ -x "$(CODEX_VENV_WIN)" ]; then runner="$(CODEX_VENV_WIN)"; \
	elif [ -x "$(CODEX_VENV_UNIX)" ]; then runner="$(CODEX_VENV_UNIX)"; fi; \
	$$runner tools/chit_manifest_sync.py --source "$(CHIT_MANIFEST_SOURCE)" --dest "$(CHIT_MANIFEST_DEST)"

chit-manifest-check: ## Verify v1 CHIT manifest is in sync with v2 source
	@$(MAKE) --no-print-directory env-bootstrap-check
	@runner="$(CODEX_PY)"; \
	if [ -x "$(CODEX_VENV_WIN)" ]; then runner="$(CODEX_VENV_WIN)"; \
	elif [ -x "$(CODEX_VENV_UNIX)" ]; then runner="$(CODEX_VENV_UNIX)"; fi; \
	$$runner tools/chit_manifest_sync.py --check --source "$(CHIT_MANIFEST_SOURCE)" --dest "$(CHIT_MANIFEST_DEST)"

secrets-local-hydrate: ensure-env-shared ## Overlay real API keys from local.env into env.shared (FORCE=1 to overwrite stale; KEYS=A,B limits it to those keys, e.g. FORCE=1 KEYS=GH_APP_SEC rotates one key without clobbering node-specific ones)
	@# KEYS is honoured only from the make command line (incl. a parent make's
	@# command line, via MAKEFLAGS). A generically-named KEYS exported in the
	@# shell must not silently narrow the funnel's hydrate step. An explicitly
	@# EMPTY KEYS= is passed through as --keys "" so the tool refuses it; the
	@# old $(strip $(KEYS)) guard dropped the flag instead, turning "rotate
	@# nothing" into an unscoped --force over every matching key.
	@$(CODEX_PY) tools/secrets_local_hydrate.py --env-shared env.shared $(if $(filter 1,$(FORCE)),--force) $(if $(filter command line,$(origin KEYS)),--keys "$(KEYS)")

secrets-runtime-hydrate: ensure-env-shared ## Pull runtime-emitted labels (Supabase/container) into env.shared
	-@$(MAKE) --no-print-directory supa-status
	@$(CODEX_PY) tools/runtime_secrets_hydrate.py --env-file env.shared --status-file .supabase.status.env

secrets-runtime-hydrate-dry: ## Show (masked) what secrets-runtime-hydrate WOULD pull from running containers; writes nothing
	@# Deliberately NO ensure-env-shared prerequisite: that step runs brand_defaults
	@# and rewrites env.shared on every invocation, which is exactly what a dry run
	@# must never do. supa-status is skipped for the same reason (it refreshes the
	@# status snapshot); the tool reads whatever snapshot already exists.
	@$(CODEX_PY) tools/runtime_secrets_hydrate.py --env-file env.shared --status-file .supabase.status.env --dry-run

secrets-funnel-sync: chit-manifest-sync chit-export ## Materialize generated env files from CHIT + secrets manifest
	@PYTHONPATH="$(CURDIR)/.." $(CODEX_PY) tools/secrets_sync.py generate --manifest pmoves/chit/secrets_manifest.yaml --cgp "$(CHIT_EXPORT_PATH)" $(SECRETS_SYNC_FLAGS)

.PHONY: secrets-pull secrets-funnel-from-prod chit-provenance-check
secrets-pull: ## Pattern B consumer: pull the newest sealed CI CHIT bundle, decrypt it with this node's CHIT_BUNDLE_KEY, install at the canonical user-scoped path (runnerless nodes)
	@# PMOVES_PY: the decrypt needs `cryptography`, which the project venv has
	@# and a bare interpreter often lacks. The script fails closed without a key.
	@PMOVES_PY='$(CODEX_PY)' bash scripts/chit_bundle_lock.sh bash scripts/pull_chit_bundle.sh

chit-provenance-check: ## Is this node's CHIT bundle CI-pulled, and is a pullable artifact still alive? (read-only; ARGS='--strict' to gate, '--offline' to skip the artifact query)
	@# STANDING, not rotate-triggered. The two existing warnings -- chit-export's
	@# refusal and secrets-rotate's notice -- both fire during a ROTATE. A node
	@# that has not rotated sits in the degraded state and is never told.
	@# Measured on Z890 2026-09-04, nothing having rotated for days: bundle 163h
	@# old, no provenance marker, 40 declared keys unprojectable, and the newest
	@# producer run held no unexpired bundle for this node.
	@#
	@# The urgency is the SHELF LIFE. sync-secrets-local.yml uploads with
	@# retention-days: 1, so `secrets-pull` only works if a producer ran today.
	@# Past that the remedy is a different, slower procedure -- and an operator
	@# discovers that at exactly the wrong moment.
	@#
	@# Read-only by construction: it never pulls, never writes, and prints key
	@# NAMES only, so it is safe to run inside an agent transcript.
	@$(CODEX_PY) tools/chit_provenance_check.py $(ARGS)

secrets-funnel-from-prod: secrets-pull secrets-funnel-sync-from-bundle ## One-shot prod funnel for runnerless nodes: pull bundle, materialize tiers, refresh local.env, force-hydrate env.shared
	@echo "→ Refreshing local.env from CHIT bundle (runnerless parity with sync-secrets-local.yml)"
	@PYTHONPATH="$(CURDIR)/.." $(CODEX_PY) tools/emit_local_env.py --cgp "$(CHIT_EXPORT_PATH)"
	@$(MAKE) --no-print-directory secrets-local-hydrate FORCE=1
	@# A FORCE overlay rewrites whatever keys the bundle carries; re-pin after it.
	@$(CODEX_PY) scripts/bootstrap_env.py --enforce-pinned
	@echo "✔ env.shared force-refreshed from prod bundle — prod-managed keys (incl. rotations) now current"
	@echo "  Note: local.env is the prod-secrets overlay; keep genuinely node-local overrides in env.shared, not local.env."

.PHONY: gh-secret-capacity-audit
gh-secret-capacity-audit: ## Reconcile CHIT manifest github_secret targets against GitHub's 100-per-scope cap (ENV=<name> for an environment; JSON=1). Exit 1 on findings, 3 if unmeasurable.
	@$(CODEX_PY) tools/github_secret_capacity_audit.py $(if $(ENV),--env "$(ENV)") $(if $(JSON),--json)

.PHONY: gh-app-token
gh-app-token: ## Mint a GitHub App installation token (dsh github agent). REPOSITORIES=a,b PERMISSIONS=contents:read[,x:write] OUT=<file> ALL=1(over-broad, needs CONFIRM=1)
	@$(LOAD_ENV_SHARED); args=""; \
	if [ -n "$(REPOSITORIES)" ]; then args="$$args --repositories $(REPOSITORIES)"; fi; \
	if [ -n "$(PERMISSIONS)" ]; then args="$$args --permissions $(PERMISSIONS)"; fi; \
	if [ -n "$(OUT)" ]; then args="$$args --out $(OUT)"; fi; \
	if [ "$(ALL)" = "1" ]; then \
	  if [ "$(CONFIRM)" != "1" ]; then echo "ALL=1 mints installation-default scope; pass CONFIRM=1 to acknowledge" >&2; exit 3; fi; \
	  args="$$args --all --yes"; \
	fi; \
	PYTHONPATH="$(CURDIR)/.." $(CODEX_PY) tools/gh_app_token.py $$args

.PHONY: docker-mcp-secrets-hydrate
docker-mcp-secrets-hydrate: ## Re-push funnel-managed values into the Docker MCP Toolkit secret store (recovery after a Docker Desktop VMM/migration wipes the MCP resolver). DRY_RUN=1 to preview. PROFILE=<id> to force a gateway profile (otherwise discovered from .mcp.json, else PMOVES_MCP_PROFILE_ID). Run AFTER Docker Desktop restart (resolver must be up).
	@PYTHONPATH="$(CURDIR)/.." $(CODEX_PY) tools/docker_mcp_secrets_hydrate.py $(if $(DRY_RUN),--dry-run) $(if $(PROFILE),--profile "$(PROFILE)")

.PHONY: secrets-funnel-sync-from-bundle
secrets-funnel-sync-from-bundle: chit-manifest-sync ## Materialize env files from a pre-installed CI CHIT bundle (skips chit-export so CI credentials are not overwritten)
	@if [ ! -f "$(CHIT_EXPORT_PATH)" ]; then \
	  echo "❌ No bundle at $(CHIT_EXPORT_PATH) — pull + decrypt it via:"; \
	  echo "   make -C pmoves secrets-pull   (artifacts are sealed; a raw gh run download yields ciphertext, not a bundle)"; \
	  exit 1; \
	fi
	@echo "→ Reading CHIT bundle from $(CHIT_EXPORT_PATH)"
	@PYTHONPATH="$(CURDIR)/.." $(CODEX_PY) tools/secrets_sync.py generate --manifest pmoves/chit/secrets_manifest.yaml --cgp "$(CHIT_EXPORT_PATH)" $(SECRETS_SYNC_FLAGS)

.PHONY: env-shared-repair
env-shared-repair: ## Self-heal env.shared: collapse raw multi-line PEM/SSH values that break Docker Compose env-file parsing; reset registry-pinned host-leak guards (SSL_CERT_FILE, *_PROXY, ...) to their defaults (idempotent)
	@$(CODEX_PY) tools/fix_env_shared_multiline.py
	@# The leak guards are declared "Always empty" in bootstrap/registry.json but
	@# were only applied at first bootstrap; a host value written later survived
	@# every funnel (Z890 2026-11-06: a dead miniconda SSL_CERT_FILE broke TLS
	@# in every launcher session). Key NAMES only are printed.
	@$(CODEX_PY) scripts/bootstrap_env.py --enforce-pinned

.PHONY: env-shared-pinned-check
env-shared-pinned-check: ## Report registry-pinned host-leak guards in env.shared that drifted from their defaults (writes nothing; exit 1 on drift)
	@$(CODEX_PY) scripts/bootstrap_env.py --enforce-pinned-check

# ORDER IS LOAD-BEARING: credential_urlencoder.py must run AFTER
# secrets-funnel-sync, not before it.
#
# The encoder merges env.shared THEN env.tier-supabase, later file winning, and
# compose loads its output (env.tier-supabase.urlencoded) LAST of all env files
# -- so whatever it emits overrides every other source. It also emits the
# _URLENCODED key unconditionally, even when the value needs no encoding.
#
# Run before the sync and it reads the PREVIOUS rotation's tier value and
# re-publishes it as the winning one. The funnel then reports success while
# every DSN built from the _URLENCODED fallback chain keeps the OLD password.
# Measured on B850 2026-08-23: postgrest, gotrue and storage came back 28P01
# while holding a correct POSTGRES_PASSWORD in their own environment. Running
# the funnel a SECOND time healed it, which is the signature of this ordering.

# ---------------------------------------------------------------------------
# Secrets the STACK mints, not the operator: declared `required: true` in
# bootstrap/registry.json WITH a generator, and `required: true` in the CHIT
# manifest -- but no step of the funnel ever ran that generator. They were
# therefore never in env.shared, never in the CGP bundle, and secrets_sync
# classified them as operator-missing. SECRETS_ALLOW_MISSING defaults to 1 so
# that was a WARNING, while build_outputs put them in `rejected_out` and
# write_env_files DELETED them from the generated tier file. Compose then failed
# `${SECRET_KEY_BASE:?}` -- and compose interpolates the ENTIRE project before
# acting, so four unset Supabase variables blocked `up -d cipher-api` and every
# other unrelated service on the node.
#
# NOT "every registry key that declares a generator". Deliberately curated:
#   * ANON_KEY / SERVICE_ROLE_KEY are HS256 JWTs derived from JWT_SECRET
#     (tools/secrets_self_generated.py). Minting a random 64-char token would
#     satisfy the `:?` gate with a value that is not a valid JWT.
#   * POSTGRES_PASSWORD is minted at db-init and must match the running
#     database; a funnel-invented value desyncs it (28P01).
# Those stay out. Add a key here only once you have checked it is pure random
# material with no derivation and no external consumer that pins its value.
#
# INVIDIOUS_HMAC_KEY / INVIDIOUS_COMPANION_KEY qualify: pure random, read only at
# container creation by invidious + invidious-companion from the same variable.
# They are here because compose now declares them `${VAR:?}` (they used to ship
# as public literal defaults), and compose interpolates the whole project even
# when the invidious profile is off -- so EVERY node needs them minted, including
# nodes that never run Invidious. A value equal to the old public literal counts
# as unprovisioned (bootstrap_env.slot_is_filled), so this also rotates it out.
# Their FORMAT is owned by tools/invidious_keys_preflight.py, which the
# ensure-env-shared prerequisite runs first; by the time --ensure looks, a
# vendor-invalid value has already been repaired.
SECRETS_ENSURE_KEYS ?= \
  SECRET_KEY_BASE \
  VAULT_ENC_KEY \
  LOGFLARE_PUBLIC_ACCESS_TOKEN \
  LOGFLARE_PRIVATE_ACCESS_TOKEN \
  INVIDIOUS_HMAC_KEY \
  INVIDIOUS_COMPANION_KEY

.PHONY: secrets-ensure-generated secrets-harvest-check
secrets-ensure-generated: ensure-env-shared ## Recover live secrets from the running fleet, THEN mint only what is genuinely absent. Idempotent; never overwrites a live value.
	@# HARVEST BEFORE MINT. THE ORDER IS THE WHOLE POINT.
	@#
	@# This step is unconditional and runs inside `make secrets-funnel`, so on a
	@# node where env.shared has lost one of these values while a running
	@# container still holds it -- the recovery state this change exists to serve
	@# -- minting is not a bootstrap. It replaces live cryptographic material, and
	@# secrets-funnel-sync materializes the replacement into the tier files on the
	@# very next line of the funnel. A later supabase-pooler recreation then gets a
	@# different VAULT_ENC_KEY and cannot decrypt the tenant credentials (or the yt
	@# OAuth cookies) already stored under the old one.
	@#
	@# secrets-runtime-hydrate runs earlier and does recover container values, but
	@# only Supabase aliases plus Meili/Firefly/Agent Zero/Invidious -- never these
	@# four. So without this guard the mint is reached with the slots still empty.
	@#
	@# Telling the operator in a PR body to harvest first does not work: the step
	@# fires automatically. The guard has to be in front of the mint, and it is
	@# `&&` rather than `;` so a refusal STOPS the funnel instead of being a
	@# warning the next line ignores.
	@#
	@# It lives here rather than in secrets-runtime-hydrate because
	@# secrets-ensure-generated is itself a public .PHONY target: a guard one
	@# target upstream leaves `make secrets-ensure-generated` destructive.
	@#
	@# Guard the empty list. bootstrap_env.py with NO key flags falls through to
	@# the full INTERACTIVE bootstrap(), which prompts and then dies with EOFError
	@# under make. An empty SECRETS_ENSURE_KEYS must mean "mint nothing", not
	@# "reconfigure the whole node".
	@if [ -z "$(strip $(SECRETS_ENSURE_KEYS))" ]; then \
	  echo "secrets-ensure-generated: SECRETS_ENSURE_KEYS is empty — nothing to mint"; \
	else \
	  $(CODEX_PY) tools/secrets_harvest.py $(foreach k,$(SECRETS_ENSURE_KEYS),--key $(k)) && \
	  $(CODEX_PY) scripts/bootstrap_env.py $(foreach k,$(SECRETS_ENSURE_KEYS),--ensure $(k)); \
	fi

# The funnel is a secrets WRITER: it may rotate a published or vendor-invalid
# Invidious key (the rollout is "funnel, then up-invidious"). Target-specific, so
# it reaches secrets-ensure-generated's ensure-env-shared prerequisite and nothing else.
secrets-ensure-generated: ENSURE_ENV_INVIDIOUS_KEYS := fix

secrets-harvest-check: ## Report what secrets-ensure-generated WOULD do (harvest / mint / refuse). Writes nothing. Exit 3 = refused.
	@if [ -z "$(strip $(SECRETS_ENSURE_KEYS))" ]; then \
	  echo "secrets-harvest-check: SECRETS_ENSURE_KEYS is empty — nothing to examine"; \
	else \
	  $(CODEX_PY) tools/secrets_harvest.py --dry-run $(foreach k,$(SECRETS_ENSURE_KEYS),--key $(k)); \
	fi

.PHONY: secrets-ensure-check
secrets-ensure-check: ## Fail if any stack-generated secret is still unprovisioned (the ${VAR:?} compose gate, checked before compose sees it).
	@if [ -z "$(strip $(SECRETS_ENSURE_KEYS))" ]; then \
	  echo "secrets-ensure-check: SECRETS_ENSURE_KEYS is empty — nothing to check"; \
	else \
	  $(CODEX_PY) scripts/bootstrap_env.py --ensure-dry-run $(foreach k,$(SECRETS_ENSURE_KEYS),--ensure $(k)); \
	fi
	@# Presence is not enough for the Invidious keys: ${VAR:?} accepts any
	@# non-empty value, including the published literal or a urlsafe companion key
	@# the companion rejects. The vendor-rule check names the key and the fix.
	@$(CODEX_PY) tools/invidious_keys_preflight.py --check

.PHONY: secrets-derive-nats-url
secrets-derive-nats-url: ## Re-derive NATS_URL credentials in env.shared from NATS_USER/NATS_PASSWORD (no-op when consistent; never prints values)
	@$(CODEX_PY) tools/derive_nats_url.py

.PHONY: secrets-jwt-converge-durable
secrets-jwt-converge-durable: ensure-env-shared ## Converge the Supabase JWT alias keys IN env.shared (the durable source) before the CGP bundle is sealed. Same decisions as the funnel's fill_self_generated, written back through the sanctioned rotate_secret writer: the next funnel finds a live donor per role and ADOPTS instead of re-minting. Announces by NAME; never prints values.
	@# PLACEMENT IS THE FIX. This runs BEFORE secrets-funnel-sync, whose
	@# chit-export prerequisite seals the bundle FROM env.shared. Converge the
	@# source first and the sealed bundle carries live keys, the in-funnel
	@# fill_self_generated pass adopts (no-op), and env.shared + bundle + tier
	@# files agree within one round. Before this step the funnel converged only
	@# its OUTPUTS, so every later rotate re-exported stale material and
	@# re-minted from scratch -- a never-converging treadmill (measured:
	@# kong_stale_for_env three times on SPARK; register lane
	@# ops/spark-jwt-secret-reconcile-2026-12-17 NOTE 2026-12-17T17:15:15Z).
	@# SECRETS_ENSURE_KEYS deliberately excludes the JWT keys because they need
	@# DERIVATION, not random material -- this step is that derivation road.
	@$(CODEX_PY) tools/secrets_jwt_durable_converge.py

.PHONY: secrets-nats-check secrets-nats-promote
secrets-nats-check: ## Compare NATS_URL/NATS_USER/NATS_PASSWORD in every env.tier-* with env.shared (prints match/MISMATCH only; exit 1 on mismatch)
	@$(CODEX_PY) tools/derive_nats_url.py --check

secrets-nats-promote: ## Mirror env.shared's NATS keys into each env.tier-* that declares them (never adds a key; never prints values)
	@$(CODEX_PY) tools/derive_nats_url.py --promote

.PHONY: secrets-jwt-check secrets-jwt-promote
secrets-jwt-check: ## Compare the Supabase JWT alias keys in every env.tier-* with env.shared (a match must be LIVE for its role; dead keys print NOT_LIVE with the named failure; never prints a value; exit 1 on MISMATCH or a key that is not live)
	@$(CODEX_PY) tools/promote_jwt_tiers.py --check

secrets-jwt-promote: ## Mirror env.shared's Supabase JWT alias keys into each env.tier-* that declares them (never adds a key; never promotes a dead key; never prints values)
	@$(CODEX_PY) tools/promote_jwt_tiers.py --promote

secrets-funnel: ## Portable secrets flow: env repair -> local hydrate -> CHIT export -> manifest sync -> urlencode -> audit gates (FORCE=1 to overwrite stale)
	@$(MAKE) --no-print-directory env-shared-repair
	@$(MAKE) --no-print-directory secrets-local-hydrate
	@$(MAKE) --no-print-directory secrets-runtime-hydrate
	@# Re-pin after BOTH hydrates and before chit-export seals the bundle. Hydrate
	@# skips pinned keys itself; this is the backstop for any other overlay.
	@$(CODEX_PY) scripts/bootstrap_env.py --enforce-pinned
	@# ORDER IS LOAD-BEARING: must precede secrets-funnel-sync, because that
	@# target's chit-export prerequisite encodes env.shared into the CGP bundle.
	@# Mint after this point and the bundle is already sealed without the value.
	@$(MAKE) --no-print-directory secrets-ensure-generated
	@# Same ordering rule, same treadmill: the JWT alias keys must be CONVERGED
	@# in env.shared before the seal, or chit-export encodes stale material and
	@# the funnel re-mints it on every later round (SPARK 2026-12-17). The
	@# step reuses fill_self_generated's own decisions at the source, so the
	@# in-funnel pass below adopts instead of re-minting.
	@$(MAKE) --no-print-directory secrets-jwt-converge-durable
	@# Same ordering rule: NATS_URL embeds NATS_PASSWORD, so re-derive it before
	@# the bundle is sealed or a password rotation ships a stale URL.
	@$(MAKE) --no-print-directory secrets-derive-nats-url
	@$(MAKE) --no-print-directory secrets-funnel-sync
	@# After the sync: it writes most tiers but not all (env.tier-ui), and a
	@# tier's stale NATS_URL overrides env.shared's for that tier's services.
	@$(MAKE) --no-print-directory secrets-nats-promote
	@# Same stale-override class, heavier key: the Supabase JWT alias keys. The
	@# sync writes only manifest-targeted tiers and compose resolves env files
	@# last-wins with env.tier-ui last, so a stale tier key overrides
	@# env.shared's for EVERY service. Measured on SPARK 2026-12-17..20: Kong
	@# came up on one service key, cipher-api presented another, live lookup
	@# 401 for three days (register lane ops/spark-jwt-secret-reconcile-2026-12-17).
	@$(MAKE) --no-print-directory secrets-jwt-promote
	@$(CODEX_PY) tools/credential_urlencoder.py
	@$(MAKE) --no-print-directory secrets-audit
	@$(MAKE) --no-print-directory tooling-audit
ifneq ($(SECRETS_FUNNEL_BOOT_USER_TARGET),)
	@$(MAKE) --no-print-directory $(SECRETS_FUNNEL_BOOT_USER_TARGET)
endif

secrets-rotate: ## Rotate ONE secret in env.shared then re-funnel. Usage: make secrets-rotate KEY=NAME [VALUE=v | export PMOVES_ROTATE_VALUE] [LEN=48]
	$(if $(strip $(KEY)),,$(error Usage: make -C pmoves secrets-rotate KEY=<env.shared key> [VALUE=<minted>] [LEN=<n>]. For values with shell-active chars ($$ ` \ " ') instead: export PMOVES_ROTATE_VALUE=<minted> first. Generates a random_urlsafe value when neither is set.))
	@echo "→ Rotating $(KEY) in env.shared (surgical, single-line)"
	@$(CODEX_PY) scripts/bootstrap_env.py --rotate "$(KEY)" $(if $(PMOVES_ROTATE_VALUE),--value-env PMOVES_ROTATE_VALUE,$(if $(VALUE),--value "$(VALUE)",)) $(if $(LEN),--length $(LEN),)
	@# NATS_URL embeds the NATS credential; keep it in step (no-op for other keys).
	@$(MAKE) --no-print-directory secrets-derive-nats-url
	@# Rotation is a LEGITIMATE reason to re-export, so force past the CI-bundle
	@# guard rather than failing the road -- but say plainly what was replaced.
	@# The defect this fixes was never the overwrite; it was the SILENCE. A local
	@# export drops prod-only keys, and the loss only surfaced hours later when a
	@# service that needed one restarted and looked like an unrelated regression.
	@# Warn on BOTH the transition and the standing state.
	@#
	@# This used to be `if [ -f provenance ]` only -- it announced the moment a
	@# CI bundle became a local export, and said NOTHING on every rotate after
	@# that. But the danger is not the transition, it is the STATE: once the
	@# bundle is a local export, every funnel regenerates tier files without the
	@# prod-only keys, and each subsequent rotate silently re-confirms that.
	@#
	@# Measured 2026-09-04 on the 4090: two rotates ran with the marker already
	@# absent, both silent, and MINIMAX_TOKEN_PLAN_API_KEY went missing from
	@# env.tier-llm again -- the exact regression this guard was added for, on a
	@# path the guard did not cover. A gate that only reports the edge misses
	@# everything that is already over it.
	@# THREE states, not two. The else-branch below used to absorb two of them:
	@# a bundle with no marker (genuinely a local export) AND no bundle at all.
	@# On a fresh node's first rotate it therefore announced that "this CHIT
	@# bundle is a LOCAL export" and that prod-only keys were "absent from every
	@# tier file the funnel just regenerated" -- diagnosing the provenance of a
	@# bundle that does not exist. Absence of a marker is not evidence about a
	@# file; it is only evidence about the marker. Test the bundle first.
	@if [ ! -f "$(CHIT_EXPORT_PATH)" ]; then \
	  echo "⚠ no CHIT bundle at $(CHIT_EXPORT_PATH) — nothing to judge the"; \
	  echo "  provenance of. chit-export below will create one locally, which"; \
	  echo "  means it starts WITHOUT the prod-only keys that"; \
	  echo "  sync-secrets-local.yml delivers. If this node needs them, pull"; \
	  echo "  first rather than rotating into a bundle that never had them:"; \
	  echo "    PMOVES_NODE=<node> make -C pmoves secrets-pull"; \
	elif [ -f "$(CHIT_EXPORT_PATH).provenance" ]; then \
	  echo "⚠ rotation replaced the CI-pulled CHIT bundle with a local export."; \
	  echo "  Prod-only keys delivered by sync-secrets-local.yml are NOT in"; \
	  echo "  env.shared and are now absent from the bundle. Re-pull before the"; \
	  echo "  next funnel, or services needing them will fail on their next"; \
	  echo "  restart:  PMOVES_NODE=<node> make -C pmoves secrets-pull"; \
	else \
	  echo "⚠ this CHIT bundle is a LOCAL export (no CI provenance marker)."; \
	  echo "  It was already local before this rotation, so prod-only keys"; \
	  echo "  delivered by sync-secrets-local.yml are absent from it and from"; \
	  echo "  every tier file the funnel just regenerated."; \
	  echo "  Restore before the next service restart:"; \
	  echo "    PMOVES_NODE=<node> make -C pmoves secrets-pull"; \
	  echo "  If the artifact has expired (1-day retention), produce one first:"; \
	  echo "    gh workflow run sync-secrets-local.yml --ref main -f targets=b850"; \
	fi
	@CHIT_EXPORT_FORCE=1 $(MAKE) --no-print-directory chit-export
	@$(MAKE) --no-print-directory secrets-funnel
	@echo "✔ $(KEY) rotated + funnelled. STILL TO DO: (1) restart consumers (e.g. make up-<svc> / supa-restart);"
	@echo "  (2) rotate any off-box copy (GitHub Actions / Docker secret); (3) for Postgres also run 'make supa-bootstrap-db' to ALTER roles; (4) revoke the OLD value at its source (e.g. Jellyfin /Auth/Keys DELETE)."

firefly-automint: ## Auto-mint a Firefly III API PAT and land it as FIREFLY_ACCESS_TOKEN via the canonical secrets flow (secrets-rotate). Firefly disables web /register under remote_user_guard, so this provisions the user via the trusted Remote-User header + mints a passport PAT in-container. Usage: make firefly-automint [FIREFLY_ADMIN_EMAIL=pmoves@pmoves.ai] [FIREFLY_CONTAINER=pmoves-firefly]
	@bash scripts/firefly_automint.sh

cf-dns-token-provision: ## Mint a pmoves.ai-scoped Cloudflare DNS-Edit token for Traefik ACME + funnel it as CLOUDFLARE_DNS_API_TOKEN. Needs CF_ADMIN_API_TOKEN in the env (API Tokens Write + Zone Read; never argv). Dry-run unless APPLY=1. Usage: export CF_ADMIN_API_TOKEN=...; make cf-dns-token-provision [APPLY=1] [ZONE=pmoves.ai]
	@$(CODEX_PY) tools/cf_dns_token_provision.py $(if $(ZONE),--zone "$(ZONE)",) $(if $(filter 1,$(APPLY)),--apply,)

secrets-untrack: ## Untrack a leaked generated secret env file (git rm --cached; then commit + rotate). Usage: make secrets-untrack FILE=pmoves/env.shared.pre-funnel [DRY_RUN=1]
	$(if $(strip $(FILE)),,$(error Usage: make -C pmoves secrets-untrack FILE=<repo-relative generated env path> [DRY_RUN=1]. Only untracks a gitignored generated-secret file (env.shared*/env.tier-*); the audit gate (secrets_hardening_audit.py #9) lists them.))
	@$(CODEX_PY) tools/secrets_untrack.py --file "$(FILE)" $(if $(DRY_RUN),--dry-run)

a0-plugins-check: ## Validate local Agent0 plugin catalog manifests (structure + field constraints)
	@$(CODEX_PY) tools/a0_plugins_check.py --catalog-root integrations/agent0-plugins/catalog

a0-plugins-check-remote: ## Validate local Agent0 plugin catalog + remote GitHub repo/plugin.yaml existence
	@$(CODEX_PY) tools/a0_plugins_check.py --catalog-root integrations/agent0-plugins/catalog --require-remote

# ---------------------------------------------------------------------------
# Submodule sync targets
# ---------------------------------------------------------------------------
# SUBMODULES LIVE AT THE SUPERPROJECT ROOT, AND MAKE RUNS FROM pmoves/.
#
# Every documented invocation in this repo is `make -C pmoves <target>`, so
# $(CURDIR) is pmoves/ -- a SUBDIRECTORY of the superproject, not its root. A
# bare `git submodule update -- "Pmoves-cipher"` therefore resolves the pathspec
# against pmoves/ and matches nothing:
#
#     $ make -C pmoves submodule-sync-one SM=Pmoves-cipher
#     error: pathspec 'Pmoves-cipher' did not match any file(s) known to git
#
# Measured 2026-09-15 promoting the cipher gitlink. The target could not work
# from the invocation its own help string documented, so the promotion was done
# by hand from the repo root -- which is the failure mode Known Roads exist to
# prevent: a road that cannot run teaches everyone to drive around it.
#
# `git -C` and not `cd ..`: a recipe that changes directory changes it for every
# line after it, and these recipes mix superproject commands with per-submodule
# ones. Naming the repo for each command keeps that explicit.
#
# Same spelling as mk/creator.mk and mk/kilo.mk. Identical value, so a
# redefinition across includes is harmless -- but it must stay identical.
REPO_ROOT := $(abspath $(CURDIR)/..)

.PHONY: submodule-sync-one submodule-sync-all submodule-promote

submodule-sync-one: ## Update single submodule: make -C pmoves submodule-sync-one SM=PMOVES-Agent-Zero
	@if [ -z "$(SM)" ]; then \
	  echo "ERROR: SM is required."; \
	  echo "Usage:  make -C pmoves submodule-sync-one SM=PMOVES-Agent-Zero"; \
	  exit 1; \
	fi
	@if [ ! -e "$(REPO_ROOT)/$(SM)" ]; then \
	  echo "ERROR: $(SM) is not a path in $(REPO_ROOT)."; \
	  echo "       Submodule names are repo-root relative; see .gitmodules."; \
	  exit 1; \
	fi
	@echo "=== Syncing submodule: $(SM) ==="
	git -C "$(REPO_ROOT)" submodule update --init -- "$(SM)"
	git -C "$(REPO_ROOT)" submodule update --remote -- "$(SM)"
	@echo "Updated $(SM) to latest remote commit:"
	@git -C "$(REPO_ROOT)/$(SM)" log -1 --oneline
	@echo "Stage with: git -C $(REPO_ROOT) add $(SM)"

submodule-sync-all: ## Update all submodules to latest hardened branch
	@echo "=== Syncing all submodules ==="
	git -C "$(REPO_ROOT)" submodule update --init --recursive
	git -C "$(REPO_ROOT)" submodule update --remote --recursive
	@echo ""
	@echo "Updated submodules:"
	@git -C "$(REPO_ROOT)" submodule status --recursive
	@echo ""
	@echo "Review changes with: git -C $(REPO_ROOT) diff --submodule"

# NOT REPO-ROOTED, DELIBERATELY. This target promotes a SUBMODULE's own
# integration branch and opens a PR on that submodule's fork, so it must run
# with the submodule as the working directory, not via `make -C pmoves`.
# Under `make -C pmoves` the branch check below reads the SUPERPROJECT's
# branch and `gh pr create` would target the SUPERPROJECT's repo -- both
# wrong, and the branch check is what stops it. Repo-rooting this one would
# make it run CONFIDENTLY on the wrong repository, which is worse than
# refusing, so it is left alone and the constraint is stated instead.
submodule-promote: ## Create PR from integration -> hardened (run from INSIDE the submodule)
	@echo "=== Promoting integration to PMOVES.AI-Edition-Hardened ==="
	@CURRENT=$$(git branch --show-current); \
	if [ "$$CURRENT" != "integration" ]; then \
	  echo "ERROR: Must be on integration branch (currently on $$CURRENT)"; \
	  exit 1; \
	fi
	gh pr create \
	  --base PMOVES.AI-Edition-Hardened \
	  --head integration \
	  --title "promote: integration → hardened" \
	  --body "Automated promotion from integration branch after CI gate passed."

secrets-rotate-db-role: ## Rotate a Postgres role password client-side (SCRAM verifier; plaintext never reaches the server) then funnel it. Usage: make secrets-rotate-db-role ROLE=juicefs_meta KEY=JUICEFS_META_PASSWORD [CONTAINER=..] [LEN=64] [DRY_RUN=1]
	$(if $(strip $(ROLE)),,$(error Usage: make -C pmoves secrets-rotate-db-role ROLE=<pg role> KEY=<env.shared key> [CONTAINER=<db container>] [LEN=<n>] [DRY_RUN=1]))
	@bash scripts/rotate_db_role.sh --role "$(ROLE)" $(if $(KEY),--key "$(KEY)",) $(if $(CONTAINER),--container "$(CONTAINER)",) $(if $(LEN),--length $(LEN),) $(if $(DRY_RUN),--dry-run,)

# -- Secret shapes + provider-auth verification ------------------------------
# secret_shapes.yaml holds per-label prefix/length/charset RULES (never values);
# secrets_sync enforces it at delivery. secrets-provider-verify is the live half:
# one read-only auth call per provider key, for the OPERATOR to run after a
# rotation. Not wired into any automatic path -- it makes real provider calls.
#
# The env is SOURCED (not exec'd) so the exit code is the tool's own. with-env.sh
# starts with `set -euo pipefail`, which a source carries into this shell; the
# `||` keeps a loader hiccup from aborting the recipe, and `set +euo pipefail`
# turns errexit back off before the tool runs. make itself still reports any
# non-zero exit as 2, so read the VERDICT line, not make's status.
.PHONY: secrets-shapes-check secrets-provider-verify

secrets-shapes-check: ## Validate pmoves/config/secret_shapes.yaml against its pydantic model (exit 3 = malformed rules file)
	@PYTHONPATH="$(CURDIR)/.." $(CODEX_PY) tools/secret_shape_rules.py

secrets-provider-verify: ## Post-rotation: ONE read-only auth call per provider key (model list / whoami). Prints provider, HTTP status, ok/fail/unmeasured -- never keys. ONLY="anthropic ghcr" to subset
	@bash -c '. scripts/with-env.sh >/dev/null || { echo "secrets-provider-verify: COULD-NOT-MEASURE -- scripts/with-env.sh failed to load"; echo "VERDICT: UNMEASURED exit=3"; exit 3; }; \
	  set +euo pipefail; \
	  PYTHONPATH="$(CURDIR)/.." "$(CODEX_PY)" tools/secrets_provider_verify.py $(if $(strip $(ONLY)),--only $(ONLY)) $(ARGS); \
	  rc=$$?; echo "secrets-provider-verify: tool exit $$rc (0 all ok / 1 auth failure / 3 could-not-measure)"; exit $$rc'

# Read-only pre-merge check for a node holder: load the v1 secrets manifest
# through the funnel's ManifestShape model and list every entry it would refuse
# (ids + problems only; no values, no CHIT decode). Agents cannot read the
# manifest, so this is how a parsing change gets measured against the real one.
.PHONY: secrets-manifest-check
secrets-manifest-check: ## Read-only: list manifest entries the funnel's models would refuse (ids + problems only). Exit 0 ok / 1 refusals / 3 unreadable. MANIFEST=<path> to override
	@PYTHONPATH="$(CURDIR)/.." $(CODEX_PY) tools/secrets_manifest_check.py --manifest "$(if $(MANIFEST),$(MANIFEST),$(CURDIR)/../$(CHIT_MANIFEST_DEST))"; \
	  rc=$$?; echo "secrets-manifest-check: tool exit $$rc (0 ok / 1 refusals / 3 could-not-measure)"; exit $$rc
