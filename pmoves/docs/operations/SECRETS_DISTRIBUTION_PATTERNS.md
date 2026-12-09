# Secrets Distribution Patterns

**Scope:** How GitHub Secrets reach the runtime nodes that need them. Three patterns indexed by fleet topology + node lifecycle stage.

**Last updated:** 2026-12-07

---

## Pattern A — Matrix workflow (currently in use)

**Workflow:** `.github/workflows/sync-secrets-local.yml`
**Use when:** Node has a registered, online ai-lab-labeled GitHub Actions runner.

```yaml
strategy:
  fail-fast: false
  matrix:
    target: [spark, z890, ...]   # ai-lab sub-labels
runs-on: [self-hosted, ai-lab, "${{ matrix.target }}"]
```

Each `workflow_dispatch` runs the job once per matrix entry, on the runner carrying both `ai-lab` and the per-node sub-label (`spark`, `z890`, future `5090`, `b850`). Each runner ends up with its own up-to-date CHIT bundle at the runner's `$XDG_CONFIG_HOME/pmoves/chit/env.cgp.json` plus `local.env`.

**Trigger:**
```powershell
gh workflow run sync-secrets-local.yml --repo POWERFULMOVES/PMOVES.AI \
  -f targets="spark,z890"
```

**Pros:**
- One trigger updates the whole fleet
- Each node owns its own bundle; no cross-node copy
- `fail-fast: false` tolerates one node being offline without breaking the others
- Already integrated with `_config_paths.sh` (canonical XDG config dir per OS)

**Cons:**
- Requires each capable node to host a self-hosted runner with the correct labels
- Runner runtime needs `uv`/`python3` + `openssl` + bash — small but non-zero footprint
- For Windows-native nodes, runner means WSL2 = the cross-running pattern `feedback_no_cross_running_services` warns against unless tightly scoped to CI work

**Required per-node labels:**
| Node | Labels to add to runner | Currently set? |
|---|---|---|
| SPARK | `self-hosted, ai-lab, spark` | ✅ all present (`pmoves-spark-ailab`) |
| Z890 | `self-hosted, ai-lab, z890` | ❌ runner offline + missing `z890` sub-label (see MLF-006) |
| 5090 | `self-hosted, ai-lab, 5090` | ❌ runner not registered |
| B850 | `self-hosted, ai-lab, b850` | ❌ runner not registered |

---

## Pattern B — Artifact upload + per-node pull (recommended for new nodes)

**Status:** SHIPPED (consumer side, 2026-07-24). The producer upload-artifact step has been live in `sync-secrets-local.yml` since Pattern A; the consumer is now `make -C pmoves secrets-pull` (installs the newest successful run's bundle at the canonical user-scoped CHIT path) and the one-shot `make -C pmoves secrets-funnel-from-prod` (pull + materialize tier files). No per-run path or run-id juggling — schedule the one-shot per node (Task Scheduler / cron) or run on demand. Use for any node whose runtime cannot host a GH Actions runner (5090, Z890) OR when secrets should be pushed to a specific path rather than landing in a runner-writable directory.

**Design:**

1. **Producer** is the existing `sync-secrets-local.yml` — not a separate workflow. It
   runs on any ai-lab runner, writes the CHIT bundle, and uploads it per target
   (`.github/workflows/sync-secrets-local.yml:402`):
   ```yaml
   - name: Upload bundle
     uses: actions/upload-artifact@v4
     with:
       name: chit-bundle-${{ matrix.target }}-${{ github.run_id }}
       path: pmoves/data/chit/env.cgp.json
       retention-days: 1
   ```
   The `matrix.target` segment matters: `secrets-pull` prefers the artifact for the
   node it is running on and only then falls back to any other target's bundle.

2. **Consumer step on target node** (cron, systemd timer, scheduled task, or operator
   one-shot) — one command, no run-id and no path juggling:
   ```bash
   make -C pmoves secrets-funnel-from-prod
   ```
   That is `secrets-pull` (find the newest unexpired `chit-bundle-*` for this node,
   validate it, install 0600 at `CHIT_EXPORT_PATH`) followed by
   `secrets-funnel-sync-from-bundle` (materialize the tier env files from it). Split
   them if you want to pull and materialize on different schedules.

   > **Do not run `make -C pmoves secrets-funnel` on a node that just pulled a
   > bundle.** It is the Pattern-A funnel: its `secrets-funnel-sync` step depends on
   > `chit-export`, which re-encodes *this node's local* `env.shared` over
   > `CHIT_EXPORT_PATH` — the exact file the pull just installed. The CI credentials
   > are destroyed before anything reads them, and the node then materializes tier
   > files from its own pre-existing local state while appearing to have succeeded.
   > `secrets-funnel-sync-from-bundle` exists precisely to skip that step; its own
   > `make help` line says so ("skips chit-export so CI credentials are not
   > overwritten"). See `pmoves/mk/codex.mk:111` (the `chit-export` dependency) and
   > `:130` (the bundle-safe variant).

   If you must download by hand, the artifact name carries the target segment and the
   destination is the bundle path itself, not an arbitrary directory:
   ```bash
   gh run download <run-id> --repo POWERFULMOVES/PMOVES.AI \
     --name chit-bundle-<target>-<run-id> \
     --dir "$(dirname "${XDG_CONFIG_HOME:-$HOME/.config}/pmoves/chit/env.cgp.json")"
   make -C pmoves secrets-funnel-sync-from-bundle
   ```

3. **Target node only needs:** `gh` CLI + authenticated session (PAT or device-flow). No GH Actions runner.

**Why this is the right answer for new hardware:**
- Secrets are **pushed to the exact path the runtime reads**, not a folder that might be blocked by Windows ACLs, immutable filesystem layers, container readonly mounts, or zeroAccessPath damage-control hooks.
- New node enrollment becomes: install `gh`, authenticate, schedule the pull. No runner registration, no CI infra on the node.
- Per-node pull schedule decouples freshness from workflow trigger time (each node can pull on its own cadence).

**Trade-off:**
- A scheduled pull per node. (No second workflow — the producer is the upload step
  already in `sync-secrets-local.yml`, and the pull script ships as
  `pmoves/scripts/pull_chit_bundle.sh` behind `make secrets-pull`.)
- Artifact retention costs apply (1-day retention recommended; bundles are CHIT-encrypted so storage is acceptable).
- **Two funnel targets that look interchangeable and are not** — see the warning in
  step 2. This is the pattern's sharpest edge: the wrong one fails by silently
  succeeding.

**Authorization signal (2026-05-18, DARKXSIDE):**
> "review B as method for new nodes when new hardware added — secrets are sent where they need to go not folder that might be blocked on system"

---

## Pattern C — Tailscale Drive shared filesystem (parked, depends on Longbow)

**Status:** Parked until Longbow integration is properly in place.

**Concept:** Mount a Tailscale Drive (or equivalent tailnet-only shared filesystem) across SPARK + ai-lab nodes. Producer writes bundle once. Every node reads from the same mount.

**Why parked:**
- Requires Longbow integration to be production-ready for the shared-volume access pattern
- Surface area review needed: secret bundle visible to any node holding the mount — fine within tailnet, but ACL discipline matters
- Tailscale Drive currently in beta; reliability profile for "primary secret distribution" not yet established

**Will revisit when:** Longbow is integrated + Tailscale Drive moves out of beta + ACL surface is reviewed.

---

## Decision matrix per node type

| Node type | Pattern | Rationale |
|---|---|---|
| Long-lived Linux service host (SPARK, 4090 Linux) | **A** | Runner footprint is acceptable; bundle freshness tied to CI cadence; matrix scales |
| Long-lived Windows-native host (Z890 post-migration) | **B** | Avoid WSL2-only-for-CI antipattern; pull on schedule into XDG path |
| Ephemeral / dev node | **B** | Short lifetime; runner registration overhead too high |
| VPS / KVM (kvm2, kvm4-*) | **A** *(separate `vps` label)* | Already has dedicated runners; per-VPS labels already isolate them |
| Future shared compute cluster | **C** (once Longbow ready) | Many nodes, low admin overhead, single source of truth |

---

## Operator runbook — add a new node

1. **Decide pattern** using the matrix above.
2. **If Pattern A:** register a self-hosted GH Actions runner with labels `self-hosted, ai-lab, <node-name>`. Edit `sync-secrets-local.yml` matrix default to include `<node-name>` (or pass via `targets` input).
3. **If Pattern B:** install `gh` + authenticate; schedule (cron / systemd timer / Task Scheduler) to run the pull script daily or on demand; verify `$XDG_CONFIG_HOME/pmoves/chit/env.cgp.json` lands; `make -C pmoves secrets-funnel`.
4. **If Pattern C:** N/A until Longbow.
5. **Verify** with `make -C pmoves secrets-audit` and a service smoke check that reads a synced secret.

## Operator runbook — move a node's stack to a new checkout

The bundle carries the fleet's secrets, not the node's own. Since #3498 the
Supabase JWT secret and DB password are **node-sovereign**: they never ship in
any pattern above, so a fresh checkout's `ensure-env-shared` invents new ones.
The database volume (`pmoves_supabase-db-data`, named, so it survives the move)
still holds the old ones, and Postgres role passwords are fixed at volume init.
Recreating Supabase from the new checkout without carrying them locks every
service out of its own data. Measured on the 4090 move off OneDrive to
`C:\dev` (2026-11-30): JWT secret, DB password, anon and service key all
mismatched the running stack after a clean funnel.

The old checkout is not needed: the RUNNING stack is both the referee and the
source. The funnel's harvest (`tools/secrets_harvest.py`) reads the JWT secret
from `supabase-postgrest` (`PGRST_JWT_SECRET`) and the DB password from
`supabase-db` (`POSTGRES_PASSWORD`) by compose service label, host-side
`docker inspect` only, and never prints a value. So the move is clone, init,
funnel, with the OLD stack still running:

1. Clone, then `git submodule update --init PMOVES-supabase` (Kong's
   declarative config and entrypoint are bind-mounted from it; a missing source
   becomes an empty directory on Docker Desktop, not an error).
2. `make -C pmoves secrets-funnel-from-prod` (pull, harvest, materialize). Init
   has just invented its own JWT secret and DB password, so the harvest REFUSES
   (exit 3) and names each key. That refusal is the safety: nothing has been
   materialized from the invented values.
3. Re-run naming the winner:
   `SECRETS_HARVEST_ADOPT_LIVE="JWT_SECRET SUPABASE_JWT_SECRET SUPABASE_DB_PASSWORD POSTGRES_PASSWORD SERVICE_ROLE_KEY SUPABASE_SERVICE_ROLE_KEY SUPABASE_SERVICE_KEY ANON_KEY SUPABASE_ANON_KEY" make -C pmoves secrets-funnel-from-prod`.
   The plan is all-or-nothing, so every refused key must be named. The five
   role keys are refereed by the running `supabase-kong` (its key-auth is an
   exact-string match on the key it started with), and Kong's value is adopted
   only when it is a LIVE role key: HS256, the right `role` claim, verifying
   under the running PostgREST secret, not expired. An unfit Kong key is
   neither harvested nor refused; the harvest says so and leaves the slot to
   step 4.
   The four ensure keys (`SECRET_KEY_BASE`, `VAULT_ENC_KEY`, both Logflare
   tokens) are harvested by the same step when the running containers agree;
   when they disagree it refuses, and the value is chosen with `secrets-rotate`.
   `make -C pmoves secrets-harvest-check` shows every verdict without writing.
4. When step 3 adopted Kong's live role keys, `fill_self_generated` leaves
   them alone (they verify under the adopted secret). It re-mints anon /
   service_role only where Kong's key was unfit or no Kong ran (any key
   `signed_with_other_secret`, and expired ones); Kong must then be recreated
   to serve the new key. Then `make -C pmoves supa-env-fix-tier-ui`.
5. Verify `SUPABASE_SECRET_KEY` / `SUPABASE_PUBLISHABLE_KEY` are EMPTY in the new
   env (a populated pair is the duplicate-credential Kong crash loop, #2593/#2595),
   then recreate Supabase and cipher from the new checkout and run
   `make -C pmoves cipher-auth-check CONTAINER=1 PROBE=1`.
6. Only then mint per-agent tokens (the `cipher-token-provision` target, #3540).

A deliberate rotation of one of these keys is not a disagreement to settle:
`secrets-rotate` passes `SECRETS_HARVEST_KEEP_SOURCE=<KEY>` to its own funnel
run. Rotating `JWT_SECRET` alone still refuses on `SUPABASE_JWT_SECRET`, by
design: compose reads `SUPABASE_JWT_SECRET` first, so a half-rotated pair splits.

The compose project name comes from the `pmoves/` directory, so the named
volumes are reused; nothing in this runbook copies or deletes volume data.

---

## See also

- `pmoves/docs/MINIMAX_API_KEY_SETUP.md` — per-key activation example (uses Pattern A today)
- `pmoves/docs/operations/MISSING_LINC_FINDINGS.md` — MLF-006 tracks the per-node sub-label gap on the offline Z890 runner
- `pmoves/scripts/_config_paths.sh` — canonical `$XDG_CONFIG_HOME` resolution shared across runners + service hosts
- `feedback_no_cross_running_services` memory — why WSL2 should be CI-scoped only, not service-runtime
