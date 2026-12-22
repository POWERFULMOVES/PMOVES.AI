# Secrets Distribution Patterns

**Scope:** How GitHub Secrets reach the runtime nodes that need them. Three patterns indexed by fleet topology + node lifecycle stage.

**Last updated:** 2026-12-21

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

> **Security correction (2026-12-21).** From 2026-05-26 (b99058d38) until the
> bundle-encryption fix, the producer uploaded `env.cgp.json` **itself** as the
> artifact. Its values are base16 hex -- an *encoding*, reversible with no key
> (`pmoves/chit/__init__.py` says so in its header) -- and this repository is
> **public**, so every signed-in GitHub account had read access to each artifact
> for its 1-day window. The bundle carried every prod secret in the map,
> including `CHIT_PASSPHRASE`, which is the fallback for both
> `chit_security._get_signing_key` and `_get_encryption_key`. This document
> previously said the bundles were "CHIT-encrypted"; that was false when written
> (ba375f245, a month after the module added its "NOT encryption" warning).
> **Rotation of everything that rode in those artifacts is owed**; the operator
> steps are in the PR that added the seal. The artifact is now sealed with
> AES-256-GCM (below).

**Status:** SHIPPED (consumer side, 2026-07-24; sealed artifact, 2026-12-21). The producer upload-artifact step has been live in `sync-secrets-local.yml` since Pattern A; the consumer is now `make -C pmoves secrets-pull` (installs the newest successful run's bundle at the canonical user-scoped CHIT path) and the one-shot `make -C pmoves secrets-funnel-from-prod` (pull + materialize tier files). No per-run path or run-id juggling — schedule the one-shot per node (Task Scheduler / cron) or run on demand. Use for any node whose runtime cannot host a GH Actions runner (5090, Z890) OR when secrets should be pushed to a specific path rather than landing in a runner-writable directory.

**Design:**

1. **Producer** is the existing `sync-secrets-local.yml` — not a separate workflow. It
   runs on any ai-lab runner, writes the CHIT bundle, **seals** it, and uploads only
   the sealed copy per target (steps "Seal CGP bundle for upload" and "Upload sealed
   CGP bundle artifact"):
   ```yaml
   - name: Upload sealed CGP bundle artifact (Pattern B support)
     if: steps.seal.outputs.sealed == 'true'
     uses: actions/upload-artifact@<pinned sha>  # v7.0.2
     with:
       name: chit-bundle-${{ matrix.target }}-${{ github.run_id }}
       path: pmoves/data/chit/env.cgp.json.enc   # never env.cgp.json
       retention-days: 1
       if-no-files-found: error
   ```
   The seal is `pmoves/tools/chit_bundle_crypto.py`: AES-256-GCM over the whole file,
   key derived with PBKDF2-HMAC-SHA256 (600 000 iterations, the
   `chit_security._derive_key` parameters), random salt and 96-bit nonce, and the
   run id, target, repository and workflow bound as associated data -- so an
   envelope cannot be replayed as another run's or another node's bundle. The key is
   the `CHIT_BUNDLE_KEY` secret, read **only** by the seal step; it is never in the
   bundle allowlist (`secrets_bundle_map_gap.NEVER_BUNDLE`), and the sealer refuses a
   key whose raw/hex/base64 form appears in the bundle (i.e. any bundled secret
   reused as the key). **No key → no upload**: the step emits an `::error::`
   annotation and the upload is skipped; nothing ever uploads `env.cgp.json`. The
   local runner copy (Pattern A) is unaffected.
   After the upload, the producer appends `artifact_id` and `artifact_digest`
   (upload-artifact's SHA-256) to the provenance marker, and
   `make -C pmoves chit-provenance-check` compares that digest with the artifacts API
   (plus a `bundle_sha256` of the installed file, checked offline).
   The `matrix.target` segment matters: `secrets-pull` prefers the artifact for the
   node it is running on and only then falls back to any other target's bundle.

2. **Consumer step on target node** (cron, systemd timer, scheduled task, or operator
   one-shot) — one command, no run-id and no path juggling:
   ```bash
   make -C pmoves secrets-funnel-from-prod
   ```
   That is `secrets-pull` (find the newest unexpired `chit-bundle-*` for this node,
   **decrypt** it with this node's bundle key, validate it, install 0600 at
   `CHIT_EXPORT_PATH`) followed by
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

   **Do not download by hand into the bundle path.** The artifact holds
   `env.cgp.json.enc` (ciphertext), not a bundle; `secrets-pull` is the road that
   decrypts and authenticates it. It refuses an unsealed (pre-2026-12-21) artifact,
   a wrong key, a tampered envelope, and an envelope sealed for a different run,
   target or repository -- and in every refusal it leaves the existing bundle alone.

   **The bundle key on a consumer node** is placed out of band by the operator (it
   can never arrive inside the bundle it opens), as one of: the file
   `<bundle dir>/chit_bundle.key` (mode 0600, the key on one line), a file named by
   `CHIT_BUNDLE_KEY_FILE`, or `CHIT_BUNDLE_KEY` in the environment. Without one,
   `secrets-pull` stops before any `gh` call -- nothing is dispatched or downloaded.

3. **Target node only needs:** `gh` CLI + authenticated session (PAT or device-flow),
   the bundle key (above), and a Python with `cryptography` (the project venv has it;
   `make` passes it as `PMOVES_PY`). No GH Actions runner.

**Why this is the right answer for new hardware:**
- Secrets are **pushed to the exact path the runtime reads**, not a folder that might be blocked by Windows ACLs, immutable filesystem layers, container readonly mounts, or zeroAccessPath damage-control hooks.
- New node enrollment becomes: install `gh`, authenticate, schedule the pull. No runner registration, no CI infra on the node.
- Per-node pull schedule decouples freshness from workflow trigger time (each node can pull on its own cadence).

**Trade-off:**
- A scheduled pull per node. (No second workflow — the producer is the upload step
  already in `sync-secrets-local.yml`, and the pull script ships as
  `pmoves/scripts/pull_chit_bundle.sh` behind `make secrets-pull`.)
- Artifact retention costs apply (1-day retention recommended). The artifact is
  **sealed** (AES-256-GCM, `CHIT_BUNDLE_KEY`), because this repository is public and
  any signed-in account can download its artifacts. CHIT/CGP hex is an encoding, not
  encryption -- it was never "CHIT-encrypted", whatever this line used to say.
- **One shared bundle key** for every consumer. Per-node recipient keys (X25519 /
  age, per the AGInT passport design, draft PR #3317) would let one node's key be
  revoked without re-keying the fleet; that is a follow-up, not shipped.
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
3. **If Pattern B:** install `gh` + authenticate; place the bundle key at `<bundle dir>/chit_bundle.key` (0600; operator, out of band); schedule (cron / systemd timer / Task Scheduler) `make -C pmoves secrets-funnel-from-prod` daily or on demand; verify `$XDG_CONFIG_HOME/pmoves/chit/env.cgp.json` lands. (Not `secrets-funnel` -- see the warning in Pattern B step 2.)
4. **If Pattern C:** N/A until Longbow.
5. **Verify** with `make -C pmoves secrets-audit` and a service smoke check that reads a synced secret.

---

## See also

- `pmoves/docs/MINIMAX_API_KEY_SETUP.md` — per-key activation example (uses Pattern A today)
- `pmoves/docs/operations/MISSING_LINC_FINDINGS.md` — MLF-006 tracks the per-node sub-label gap on the offline Z890 runner
- `pmoves/scripts/_config_paths.sh` — canonical `$XDG_CONFIG_HOME` resolution shared across runners + service hosts
- `feedback_no_cross_running_services` memory — why WSL2 should be CI-scoped only, not service-runtime
