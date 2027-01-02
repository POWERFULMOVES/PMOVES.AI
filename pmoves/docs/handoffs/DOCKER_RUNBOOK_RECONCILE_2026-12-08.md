# Docker runbook reconcile — 2026-12-08 (5090)

**Lane:** `ops/5090-docker-runbook-reconcile-2026-12-08` (claimed by 5090-CLAUDE in the register, operator-gated)
**Scope:** reconcile every docker-related make target with the docker runbooks; fix the drift; add a Windows/WSL2 disk section with honest provenance; enroll the disk runbook as a living doc; review fork drift. Docs only. No docker commands, restarts, gitlink promotions or fork syncs were run by the delivery agent.

## 1. Measured on 5090 (by 5090-CLAUDE, operator-gated, 2026-12-08)

| Check | Result |
|---|---|
| `make -C pmoves docker-disk-preflight` | **PASS**: vhdx on internal NVMe, header ok, 0 disk events in 72 h, disk Healthy, VM init logs clean |
| `docker_data.vhdx` size | 1,085,312,860,160 bytes (1010.8 GiB) |
| `make -C pmoves docker-host-policy-check` | **FAILED**: 92 of 99 running containers log without `max-size`. Took over 60 s |
| `make -C pmoves cleanup-parity-check` | OK: 3 cleanup implementations at parity |
| Engine uptime | 96 containers up 3 days, so no engine restart happened today |

Docker's figures are decimal GB as `docker system df` prints them; vhdx sizes are binary GiB.

`docker system df` before the prune (read-only run, about 15:00Z):

| Type | Total / active | Size | Reclaimable |
|---|---|---|---|
| Images | 177 / 101 | 386.9 GB | 145.2 GB |
| Containers | 108 / 99 | 62.29 GB | 4.18 GB |
| Local volumes | 113 / 37 | 493.4 GB | 168.7 GB (volume prune is banned fleet-wide, so not a lever) |
| Build cache (default builder only) | 415 entries | 85.6 GB | 14.51 GB |

Largest PMOVES volumes: minio-data 135.5 GB, tensorzero-clickhouse-data 103.1 GB, hi-rag-gpu-hf-cache 16.12 GB.

`make -C pmoves docker-prune-all` result: **exit 0** on 5090 at about 15:10Z.

Inside the Docker VM, before -> after. "Before" is the target's own first
`docker system df`, a separate run from the table above, so containers read
60.4 GB here and 62.29 GB there:

| Type | Before | After | Note |
|---|---|---|---|
| Images | 177 (101 active), 386.9 GB | 94 (94 active), 220.2 GB | step 2 reported 159 GB reclaimed |
| Containers | 108, 60.4 GB | 99, 56.3 GB | 4.18 GB of stopped containers removed |
| Local volumes | 113, 493.4 GB | 107, 339.3 GB | inactive buildx state volumes swept; `pmoves_*` data volumes untouched |
| Build cache | 415 entries, 85.6 GB | 378 entries, 83.3 GB | the `until=72h` filter left 38.4 GB marked reclaimable |
| **Total inside the VM** | **1026 GB** | **699 GB** | about 327 GB freed |

Host side, after the prune:

| Item | Value |
|---|---|
| `docker_data.vhdx` | still 1010.8 GiB |
| C: free | 5.8 GB after the prune (8.5 GB on the 2026-12-07 baseline; that drop is not attributed to the prune) |

No space was returned to the host. This is the measured proof that the vhdx does
not shrink when space is freed inside it. Compaction is the candidate lever; no
primary-source procedure was found (§3).

Other host-side consumers on C:, measured read-only. These are operator-owned
observations, not recommendations; nothing here has a sourced procedure. The GiB
figures were measured in binary units (file size / 1073741824, and `du -h`):

| Consumer | Size |
|---|---|
| Ubuntu-22.04 `ext4.vhdx` | 961.7 GiB |
| a second WSL distro `ext4.vhdx` | 30.2 GiB |
| `hiberfil.sys` | 75 GiB |
| `pagefile.sys` | 84 GiB |
| Docker Desktop log directory | 74 MB |
| user-profile Temp directory | 31 GiB (du, read-only; some entries permission-denied, so a floor) |

The policy-check fix the tool prints is Linux-only (`sudo bash pmoves/scripts/pmoves-daemon-log-rotation.sh`). On Docker Desktop the route is Settings -> Docker Engine, merging only `log-driver` and `log-opts` sized from the node's class row in `DOCKER_DAEMON_HARDENING.md`, then an operator-owned restart, then recreating containers. That sequence is now written down in `PMOVES_DISK_CLEANUP.md`.

## 2. Drift fixed

| # | Where | What was wrong | What it says now |
|---|---|---|---|
| 1 | `PMOVES_DISK_CLEANUP.md` Windows quick start | Raw container, image and builder prune lines, which the damage-control guard routes to make targets (`.claude/PATTERNS.md` rows 38-41, 71-73) | `make -C pmoves docker-prune` / `docker-prune-all` from Git Bash, plus `docker-host-policy-check` |
| 2 | same, log rotation | Hardcoded `max-size`/`max-file` values that disagreed with `deploy/provision/daemon.json`, plus a PowerShell writer carrying the same numbers | Sizing source for Docker Desktop is the per-node-class table in `DOCKER_DAEMON_HARDENING.md`; `deploy/provision/daemon.json` is named as the fleet baseline. Only `log-driver` and `log-opts` are merged into Settings -> Docker Engine; `live-restore` and `builder` are explicitly not merged. No numbers restated; PowerShell writer removed (review P2-1) |
| 3 | same, restart | "Then restart Docker Desktop" with no preflight | Planned window -> `docker-disk-preflight` (must PASS) -> operator Apply & restart -> `docker-mcp-secrets-hydrate` -> `recreate-svc` per service -> `docker-host-policy-check` |
| 4 | same, fleet table | Named a "disk-cleanup" make target that never existed (baselined GHOST_TARGET) | `make -C pmoves docker-fleet-cleanup-run` (`pmoves/mk/infra.mk:289`). It runs `deploy/provision/docker-fleet-cleanup.sh`, the same script the systemd timer runs, so a manual run matches the nightly one. The difference from `pmoves-disk-cleanup.sh` is the shared-builder guard, not aggressiveness: the fleet script is the more aggressive on images and non-docker files, and `pmoves-disk-cleanup.sh` deletes the shared CI cache (review P2-2) |
| 5 | same, "pmoves-daemon-log-rotation.sh" and "Log rotation config" | Described the helper as writing a fixed 10m/3 and promised a 30MB cap per container | Describes the merge of `deploy/provision/daemon.json`, the live-restore guard and `--no-restart`/`--allow-downtime`; says the daemon and compose anchors use different values on purpose and to read the files |
| 6 | same, new section | No map of docker make targets | "Make-target map (reconciled 2026-12-08)": 22 rows (targets or target families) and 4 scripts with `file:line`, purpose, ro/mutating, platform. Paths are written in the form the anchors ratchet validates |
| 7 | same, new section | Nothing on Windows vhdx growth | "Windows / WSL2 disk growth": levers with provenance, operator-owned items without provenance, the 5090 measurements |
| 8 | `DOCKER_DAEMON_HARDENING.md` "Stale Container Cleanup" / "Runner Host Hygiene" | Prescriptive raw prune lines and a cron example; claimed a filtered system prune was "equivalent to" `docker-prune`, which it is not | `docker-prune` for stopped containers; `docker-fleet-cleanup-install` / `-status` / `-run` and `runner-maintenance.yml` for scheduled hygiene |
| 9 | `BRING_UP_WSL2.md` "Reset Everything" | A system prune with the volumes flag (banned fleet-wide; baselined UNRUNNABLE_DOC) | `make docker-prune-all`, plus `volume-list` / `volume-reset SERVICE=<name>` for a deliberate data wipe |
| 10 | `pmoves/configs/command_anchors/_known_gaps.yaml` | Two baseline entries for items 4 and 9 | Removed; leaving them would fail the ratchet as STALE_BASELINE |
| 11 | `pmoves/configs/living_docs_registry.yaml` | Disk runbook not enrolled | Enrolled beside `GLANCES_RUNBOOK.md`: 90 days, P2 |

Left intact on purpose: the BuildKit-leak section (its table names a system prune to explain what it misses; that line stays baselined) and the CI host-coverage section.

### Found, not fixed (outside a docs lane)

- `pmoves/scripts/pmoves-disk-cleanup.sh` section 6 still writes its own hardcoded `max-size` into `/etc/docker/daemon.json` when run as root on a host without one, then runs `systemctl restart docker` with no `live-restore` check (`:107`). That is the outage `pmoves-daemon-log-rotation.sh` was rewritten to prevent. The runbook now says never to run it as root and routes readers to the log-rotation helper.
- `docker-prune-all` (`pmoves/mk/infra.mk:97-101`) has no shared-builder guard. It runs `--all-inactive` without checking whether `pmoves-shared` is registered, and its dangling `buildx_buildkit_` sweep does not exclude `buildx_buildkit_pmoves-shared0_state`. `deploy/provision/docker-fleet-cleanup.sh:41-71` has both guards. `cleanup-parity-check` passes because it does not test for the guard. The runbook map and `DOCKER_DAEMON_HARDENING.md` now warn that it deletes the shared CI cache on runner hosts (review P2-3).

## 3. Windows / WSL2 provenance (Microsoft Learn, read 2026-12-08)

Scope of the search: exactly three pages, all read live on 2026-12-08: wsl/disk-space, wsl/wsl-config, wsl/basic-commands.

- `sparseVhd`: documented on wsl-config under `[experimental]`, bool, default false; "any newly created VHD will be set to sparse automatically". Nothing about existing VHDs.
- `autoMemoryReclaim`: `disabled | gradual | dropCache`; an unknown value behaves as `dropCache`.
- `.wslconfig` changes need the VM fully stopped (`wsl --shutdown`, the 8-second rule).
- `wsl --manage` appears only for `--resize` (WSL 2.5+) on disk-space.
- **Not found on the three pages read 2026-12-08** (wsl/disk-space, wsl/wsl-config, wsl/basic-commands): `--set-sparse`, `Optimize-VHD`, `compact vdisk`, any compaction procedure, and anything saying who manages Docker Desktop's `docker_data.vhdx`. Other Microsoft pages were not searched.

So compaction of an existing vhdx has no primary-source provenance in-repo or on those three pages. It stays an operator-owned open item.

## 4. Fork drift (reported, not promoted)

Source: `bash .claude/skills/pmoves-submodule-fleet/scripts/fleet_audit.sh` on 5090, **local refs only, no network fetch**. "Behind" is against the locally known tracked branch, so it can understate real drift. Tracked branch is `PMOVES.AI-Edition-Hardened` unless noted.

| Submodule | Checked-out HEAD | Behind | Notes |
|---|---|---|---|
| PMOVES-Danger-infra | 44d80c7 | 6 | |
| PMOVES-Headscale | 00edb2c | 3 | DIRTY |
| PMOVES-Tailscale | 74facf6 | 1494 | |
| PMOVES-a0-plugins | 3f656e7 | 0 | |
| PMOVES-pinokio | 40a6295 | 6 | |
| PMOVES-registry | UNINIT | 42 | tracks `main` |
| PMOVES-supabase | a45b880 | 1884 | |
| Pmoves-cipher | a0ee231 | 7 | DIRTY |
| pmoves-cipher-mcp | c291296 | 0 | DIRTY |
| PMOVES-Pinokio-Ultimate-TTS-Studio | | 0 | |
| PMOVES-pinokiod | | 0 | |

Superproject gitlink pin differs from the checked-out HEAD:

| Submodule | Gitlink pin | Checked-out HEAD |
|---|---|---|
| Pmoves-cipher | 3491aec | a0ee231 |
| PMOVES-supabase | 511f611 | a45b880 |
| PMOVES-Headscale | fe38f35 | 00edb2c |
| PMOVES-Tailscale | 4527224 | 74facf6 |
| PMOVES-a0-plugins | 03ad00d | 3f656e7 |

Nothing here was promoted or synced. Gitlink promotion and fork sync belong to the `fleet-fork-sync` skill (GitHub App token road) and are out of this lane. **Recommendation:** run that road for fresh, network-fetched numbers before acting on any row above; PMOVES-supabase and PMOVES-Tailscale are the largest gaps.

## 5. Operator-owned items

1. **Docker Desktop log rotation on 5090** (and the other Docker Desktop nodes): planned window -> `make -C pmoves docker-disk-preflight` PASS -> Settings -> Docker Engine merge of `log-driver` + `log-opts` only, sized from the node's class row in `DOCKER_DAEMON_HARDENING.md` (5090 has no row yet; pick one and record it) -> Apply & restart -> `DRY_RUN=1 make -C pmoves docker-mcp-secrets-hydrate`, then without `DRY_RUN` if needed -> `make -C pmoves recreate-svc SVC=<name>` per service -> `make -C pmoves docker-host-policy-check`. Restart is operator-owned. Whether Docker Desktop honours `live-restore` across its own restart is unmeasured; plan for a full outage.
2. **vhdx compaction / sparse conversion of the existing `docker_data.vhdx`**: compaction is the candidate lever; no primary-source procedure found. Needs an operator decision and a source before anyone runs anything. The prune freed about 327 GB inside the VM and no space was returned to the host (§1).
3. **`.wslconfig` `sparseVhd` / `autoMemoryReclaim`** on 5090: applies only through `wsl --shutdown` (stops every distro). Planned window only. `sparseVhd` is documented for new VHDs only.
4. **Fork sync and gitlink promotion**: via the `fleet-fork-sync` road, after a fresh audit.
5. **Other C: consumers on 5090** (Ubuntu-22.04 `ext4.vhdx`, `hiberfil.sys`, `pagefile.sys`; §1): observations only. No change is recommended because none has a sourced procedure here.

## 6. Verification run by the delivery agent

| Command | Exit | Result |
|---|---|---|
| `make -C pmoves validate-command-anchors` (before edits) | 0 | 438 findings, all baselined |
| `make -C pmoves validate-command-anchors` (after edits) | 0 | 436 findings, all baselined, 0 new, no stale entries |
| `make -C pmoves cleanup-parity-check` | 0 | 3 implementations at parity |
| `make -C pmoves docs-reconcile-check` | make 2 (tool 1) | Pre-existing: the same 28 findings with and without this change; `PMOVES_DISK_CLEANUP.md` not reported |
| `python -m pytest pmoves/tools/tests/test_validate_command_anchors.py -q` | 0 | 60 passed |

No test under `pmoves/tests` reads `living_docs_registry.yaml` (`git grep` over tracked test files found none), so there was no registry test to run.
