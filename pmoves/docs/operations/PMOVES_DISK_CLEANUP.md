# pmoves-disk-cleanup — Fleet Docker Disk Cleanup + Log Rotation

Prevents the recurring disk-fill issue across all PMOVES nodes (Linux + Windows).

## Quick start

### Linux (SPARK, KVMs, B850, Jetson)

```bash
# From any PMOVES.AI checkout.
# Routine (the script the daily systemd timer runs; bounds the shared CI builder, never deletes it):
make -C pmoves docker-fleet-cleanup-run

# Sick node (aggressive: ALL build cache + inactive builders, which DELETES the shared CI cache):
bash pmoves/scripts/pmoves-disk-cleanup.sh

# For daemon-level log rotation (needs root; merges deploy/provision/daemon.json):
sudo bash pmoves/scripts/pmoves-daemon-log-rotation.sh
make -C pmoves docker-host-policy-check
```

### Windows (Z890, 5090, 4090, Desktop, Missling-Link, Slate)

Run the make targets from **Git Bash** in the PMOVES.AI checkout (`make` is present
on the Windows nodes). Do not paste raw `docker ... prune` lines: the damage-control
guard routes them to these targets (`.claude/PATTERNS.md` rows 38-41 and 71-73,
`.claude/hooks/damage-control/patterns.yaml` DOCKER DESTRUCTIVE OPERATIONS).

```bash
# 1. Disk cleanup inside the Docker Desktop VM (data volumes are never touched):
make -C pmoves docker-prune        # safe: stopped containers + dangling images
make -C pmoves docker-prune-all    # aggressive: + unused images >72h, build cache >72h,
                                   #   inactive buildx builders and their buildx_buildkit_* state volumes

# 2. Is log rotation actually applied to running containers? (read-only)
make -C pmoves docker-host-policy-check
```

Neither prune shrinks the `docker_data.vhdx` file on the Windows disk. It frees
space *inside* the VM. See [Windows / WSL2 disk growth](#windows--wsl2-disk-growth-docker-desktop-nodes).

#### Log rotation on Docker Desktop (operator-owned; involves an engine restart)

The values to apply are **`deploy/provision/daemon.json`**. Do not restate numbers
from this page or anywhere else; mirror that file. The Linux helper
`pmoves-daemon-log-rotation.sh` reads the same file, and its header records the
drift this avoids (an older copy hardcoded a smaller `max-size` than the policy).

`docker-host-policy-check` prints a Linux-only fix (`sudo bash ...log-rotation.sh`).
On Docker Desktop the route is the Settings pane, in this order:

1. **Plan the window.** "Apply & restart" restarts the engine. On a data-tier node
   treat that as a full container outage; stop the stack first with
   `make -C pmoves down-all` if it is up (`GLANCES_RUNBOOK.md` §7).
2. **Preflight, before any restart:** `make -C pmoves docker-disk-preflight`
   (read-only). Tool exit 0 pass / 1 warn / 2 fail / 3 could-not-measure; `make`
   collapses any non-zero to its own error, so read the `RESULT:` line. Do not
   restart on anything but PASS. Why: Docker's WSL bootstrap cannot tell an
   unreadable data disk from a blank one and will format it
   (`.claude/PATTERNS.md` row 67, the comment above `docker-disk-preflight` in
   `pmoves/mk/infra.mk`, and
   [`z890-docker-data-disk-usb-spof-2026-10-14.md`](../handoffs/z890-docker-data-disk-usb-spof-2026-10-14.md)).
3. **Operator:** Docker Desktop -> Settings -> Docker Engine. **Merge** the keys
   from `deploy/provision/daemon.json` into the JSON shown (keep keys already
   there), then "Apply & restart". Whether Docker Desktop honours `live-restore`
   across its own restart is not measured on these nodes; assume it does not.
4. **After the engine is back:** `make -C pmoves docker-mcp-secrets-hydrate`
   (`DRY_RUN=1` to preview). The Docker MCP Toolkit resolver must be up; a restart
   can leave its secret store empty (`pmoves/mk/codex.mk:205`).
5. **Recreate containers.** A `daemon.json` written after a container started does
   not apply to it. Per service: `make -C pmoves recreate-svc SVC=<name>`
   (`make -C pmoves recreate-svc-list` lists them), or bring the stack back up from
   `down-all`.
6. **Verify:** `make -C pmoves docker-host-policy-check`. Exit 0 pass, 1 offenders
   listed, 3 could-not-measure (not a pass). `make` collapses these, so read the
   `PASS:` / `FAILED:` / `[unmeasured]` line.

Measured on 5090, 2026-12-08: `docker-host-policy-check` FAILED with 92 of 99
running containers logging without `max-size`, and took over 60 s to run. That is
the state this sequence fixes.

## What the scripts do

### pmoves-disk-cleanup.sh (Linux, no root needed)

1. Removes stopped containers (unblocks image deletion)
2. Removes dangling images
3. Prunes ALL build cache
4. **Reclaims inactive buildx builders and their orphaned `buildx_buildkit_*_state` volumes** (`docker buildx rm --all-inactive` + a name-filtered dangling-volume sweep). This **deletes the shared CI cache** (`buildx_buildkit_pmoves-shared0_state`) when no job is using it — the next build on that host starts cold. Right for a sick node; routine bounding is the nightly cap below.
5. Skips volume prune (banned by fleet policy)
6. Reports disk usage before/after
7. Checks if daemon.json + compose tier anchors have log rotation (reports if not)

**Known drift (reported 2026-12-08, not fixed here):** when run as root on a host
whose `/etc/docker/daemon.json` has no `max-size`, step 7 still writes a hardcoded
`max-size` of its own instead of merging `deploy/provision/daemon.json`. Prefer
`sudo bash pmoves/scripts/pmoves-daemon-log-rotation.sh`, which reads the policy file.

## The BuildKit builder leak — read this before diagnosing a full disk

`docker system df` will tell you **"Build Cache: 0B"** on a node that is full of build cache. Do not trust it. BuildKit cache for a `docker-container` builder lives inside that builder's `buildx_buildkit_<node>_state` volume, outside everything the usual prunes can see.

There have been two shapes of this leak.

**Before #2021 — one builder per CI run.** `setup-buildx-action` created a new builder (`builder-<uuid>`) per run and never removed it: a running container plus a `buildx_buildkit_builder-<uuid>_state` volume each. Measured 2026-08-06: kvm4-1 reached **193G/0 free**; kvm2 held **15 builders for four weeks (33GB)**. Fixed by the `pmoves-buildx` action (one reused builder, `pmoves-shared`); the nightly reclaim of `buildx_buildkit_builder-*` remains as a safety net.

**After #2021 — one shared builder, unbounded between jobs.** `pmoves-shared` is created at the start of each job and removed at the end with `keep-state`, so between jobs there is a volume (`buildx_buildkit_pmoves-shared0_state`) and **no builder**. Measured 2026-09-27: **139.5GB on kvm4-1, 146.4GB on kvm4-2**, growing 5-9 GiB/day against a 30GB GC cap, while the nightly maintenance succeeded:

| Command | Why it misses the shared volume |
|---|---|
| `docker system prune -af` | Skips volumes entirely |
| `docker builder prune -af` | Reaches only the **default** builder (0B on those hosts) |
| the `buildx_buildkit_builder-*` reclaim loop | Matches only the old per-run names |

**The fix:** [`deploy/provision/pmoves-buildx-cap.sh`](../../../deploy/provision/pmoves-buildx-cap.sh) re-attaches `pmoves-shared` by name (node `pmoves-shared0`, so it mounts the kept volume), runs `docker buildx prune --builder pmoves-shared --all` down to the cap, and detaches with `--keep-state`. It never removes the volume. The action's BuildKit GC config also gained an `all = true` catch-all rule: the single `keepDuration = 168h`, `all = false` rule could never select anything in daily use (`buildx du` on kvm4-2 showed 155.5GB, all of it reclaimable). It runs in every build job (right after attach, from the `pmoves-buildx` action), nightly from `runner-maintenance.yml` and `fleet-docker-cleanup.yml`, and daily from the `docker-fleet-cleanup.sh` systemd timer. Details and the single cap source: [`deploy/runners/BUILDX_PROVISIONING.md`](../../../deploy/runners/BUILDX_PROVISIONING.md).

To bound one host by hand: `bash deploy/provision/pmoves-buildx-cap.sh` (exit 0 bounded or nothing to do, 1 failed, 3 docker unavailable).

## Which hosts are cleaned automatically

`.github/workflows/runner-maintenance.yml` runs nightly at 03:00 UTC, one job per **physical host**, keyed on a label only that host carries — `b850`, `spark`, `kvm4-1`, `kvm4-2`. Its last step bounds the shared builder with `pmoves-buildx-cap.sh`.

Host labels must be unambiguous or coverage silently rots: `kvm4` is carried by *both* VPS runners, so the single job it replaced landed on whichever was free (kvm4-2 usually won; kvm4-1 filled to 100%). `ai-lab` is carried by both b850 runners *and* SPARK, with the same hazard.

**pmoves-kvm2 has no registered runner** and is therefore **not covered** — run the script by hand there. It is no longer a build host, so it accrues no new BuildKit state. If a runner is ever registered on kvm2, add `kvm2` to the workflow matrix.

### pmoves-daemon-log-rotation.sh (Linux, needs root)

1. Reads the policy from `deploy/provision/daemon.json` (the source of truth: log driver + `log-opts`, `live-restore`, builder GC)
2. **Merges** it into `/etc/docker/daemon.json` (keys the node already carries are kept)
3. Reloads first and verifies `live-restore` is in force, then restarts dockerd; aborts rather than restart without it unless `--allow-downtime` (`--no-restart` writes only)
4. Prints the reminder that `log-opts` reach only containers created afterwards; verify with `make -C pmoves docker-host-policy-check`

## Log rotation config

Every container's json-file log is capped by `log-opts` (`max-size` × `max-file`). This prevents the unbounded log growth that fills disks on long-running services (edge-functions restart loops, agent-zero verbose logging, etc.).

Applied at two levels, with **different values on purpose**; read the files, not this page, for the numbers:
- **Docker daemon** — `deploy/provision/daemon.json`. Catches ALL containers, including non-compose ones. Linux: `pmoves-daemon-log-rotation.sh`. Docker Desktop: Settings -> Docker Engine (see the Windows quick start).
- **Compose tier anchors** — the `logging:` blocks in `pmoves/docker-compose.yml`. Belt + suspenders for PMOVES services; a compose-level `logging:` overrides the daemon default for that container.

`DOCKER_DAEMON_HARDENING.md` sizes the daemon value per node class.

## Fleet deployment

| Node type | Nodes | Method |
|---|---|---|
| Linux with PMOVES checkout | SPARK, KVM4-1, KVM4-2, B850 | Nightly via `runner-maintenance.yml`; manually `make -C pmoves docker-fleet-cleanup-run && sudo bash pmoves/scripts/pmoves-daemon-log-rotation.sh` |
| Linux, no runner registered | KVM2 | **No nightly workflow** — `make -C pmoves docker-fleet-cleanup-run` by hand, or `sudo make -C pmoves docker-fleet-cleanup-install` for the daily systemd timer |
| Linux without checkout | Jetsons | Copy script via Tailscale SCP or run via Agent Zero `/mcp/execute` |
| Windows (Docker Desktop) | Z890, 5090, 4090, Desktop, Missling-Link, Slate | `make -C pmoves docker-prune` / `docker-prune-all` from Git Bash; log rotation via the Settings -> Docker Engine sequence in the Windows quick start |

The "disk-cleanup" make target this table used to name was never defined (it was
baselined as a GHOST_TARGET in `pmoves/configs/command_anchors/_known_gaps.yaml`).
The replacement is `docker-fleet-cleanup-run` (`pmoves/mk/infra.mk:289`), which runs
`deploy/provision/docker-fleet-cleanup.sh`: the same script the systemd timer runs,
so a manual run matches the nightly one (it bounds the shared CI builder and never
deletes it). `pmoves/scripts/pmoves-disk-cleanup.sh` is the sick-node tool, not the
routine one, because it removes all build cache including the shared CI state.

## Make-target map (reconciled 2026-12-08)

Every docker, volume, cleanup and buildx target, with where it is defined. Line
numbers were measured on the reconcile branch; `make -C pmoves help` is the live list.
"ro" = read-only.

| Target | Defined at | Purpose | ro / mutating | Platform |
|---|---|---|---|---|
| `volume-reset SERVICE=<s>` | `pmoves/mk/infra.mk:19` | Stop, remove and recreate ONE service's volume. `SERVICE` in: neo4j, tensorzero-clickhouse, meilisearch, qdrant, minio, supabase-db, nats | **mutating (data loss for that service)** | any |
| `volume-list` | `pmoves/mk/infra.mk:49` | List PMOVES volumes and their sizes | ro | any |
| `docker-prune` | `pmoves/mk/infra.mk:60` | Stopped containers + dangling images; volumes untouched | mutating | any |
| `docker-prune-all` | `pmoves/mk/infra.mk:77` | Also unused images >72h, build cache >72h, inactive buildx builders + their `buildx_buildkit_*` state volumes; data volumes untouched | mutating | any |
| `cleanup-parity-check` | `pmoves/mk/infra.mk:109` | Assert the 3 cleanup implementations still share the reclaim invariants and none acquired a volume prune | ro | any |
| `docker-host-policy-check` | `pmoves/mk/infra.mk:124` | Is log rotation applied to running containers? Exit 0 / 1 / 3 (3 = unmeasured) | ro | any |
| `docker-disk-preflight` | `pmoves/mk/infra.mk:135` | Docker Desktop data-disk check (junction/USB, vhdx header, disk events, health, VM log). Run BEFORE any Docker Desktop restart | ro | Windows |
| `docker-fleet-cleanup-install` | `pmoves/mk/infra.mk:263` | Install the daily cleanup script + systemd timer (`deploy/provision/docker-fleet-cleanup.timer`) | mutating, root | Linux |
| `docker-fleet-cleanup-status` | `pmoves/mk/infra.mk:281` | Timer status + last run log | ro | Linux |
| `docker-fleet-cleanup-run` | `pmoves/mk/infra.mk:289` | Run `deploy/provision/docker-fleet-cleanup.sh` now | mutating | Linux |
| `tailscale-docker-up` / `-down` / `-status` / `-ip` | `pmoves/mk/infra.mk:295-304` | The containerised Tailscale node (not cleanup; listed because of the name) | up/down mutating; status/ip ro | any |
| `branch-cleanup` | `pmoves/mk/infra.mk:732` | **git** branch archiving, not docker; dry-run unless `EXECUTE=1` | mutating with `EXECUTE=1` | any |
| `validate-dockerfile-paths` (+ `-json`, `-list-orphans`, `-copy-skips`, `-copy-baseline`) | `pmoves/Makefile:1823-1881` | Gates: every compose `build:` resolves to a real Dockerfile; COPY sources checkable | ro (`-copy-baseline` rewrites a baseline) | any |
| `docker-logs-brief` | `pmoves/Makefile:3545` | Recent WARN/ERROR lines + container health; writes `docs/evidence/docker_logs_brief_latest.txt` | ro (writes one evidence file) | any |
| `buildx-setup` | `pmoves/Makefile:4534` | Ensure a buildx builder exists and is bootstrapped | mutating | any |
| `docker-login` | `pmoves/Makefile:4540` | Log in to GHCR for pulls (`DRY_RUN=1` validates) | mutating (credential store) | any |
| `compose ARGS=...` | `pmoves/Makefile:5388` | `docker compose` with PMOVES env layering | depends on `ARGS` | any |
| `jellyfin-ai-compose ARGS=...` | `pmoves/Makefile:5615` | Same, for the Jellyfin AI overlay | depends on `ARGS` | any |
| `recreate-svc SVC=<s>` | `pmoves/Makefile:911` | Force-recreate one service with current env + image (how new `log-opts` reach it) | mutating | any |
| `docker-mcp-secrets-hydrate` | `pmoves/mk/codex.mk:205` | Re-push funnel-managed values into the Docker MCP Toolkit secret store. Run AFTER a Docker Desktop restart | mutating (`DRY_RUN=1` previews) | Docker Desktop |
| `docker-hub-inject` | `pmoves/mk/preflight.mk:581` | Copy Docker Hub credentials from the credential helper into the API tier env | mutating | any |
| `a0-elder-prune-build` | `pmoves/mk/a0-elder.mk:93` | Prune build cache after a failed A0 elder build | mutating | any |

Scripts behind them:

| Script | Called by | Notes |
|---|---|---|
| `pmoves/scripts/pmoves-disk-cleanup.sh` | by hand (sick node) | ALL build cache + inactive builders; deletes the shared CI cache; see "What the scripts do" |
| `pmoves/scripts/pmoves-daemon-log-rotation.sh` | by hand, root | Merges `deploy/provision/daemon.json`; Linux only |
| `deploy/provision/docker-fleet-cleanup.sh` | `docker-fleet-cleanup-run`, the systemd timer | Bounds the shared builder via the cap script, then reclaims |
| `deploy/provision/pmoves-buildx-cap.sh` | the fleet cleanup script, `runner-maintenance.yml`, the `pmoves-buildx` action | Bounds `pmoves-shared` to its cap; never removes its volume |

## Windows / WSL2 disk growth (Docker Desktop nodes)

### What grows

- **`docker_data.vhdx`**, Docker Desktop's data disk (images, containers,
  volumes, build cache). Default location is under `%LOCALAPPDATA%\Docker\wsl\`;
  on some nodes it is redirected by a junction (the z890 handoff above).
- **Each WSL distro's `ext4.vhdx`.**

Treat both as grow-only. Deleting data inside the VM frees space inside the
filesystem, but the vhdx file keeps its size. Measured on 5090 on 2026-12-08:
`docker-prune-all` freed about 327 GB inside the VM, the vhdx stayed at 1010.8 GB,
and C: free space went down, not up (table below). Nothing read for this page
documents a way to hand that space back to Windows for an existing, non-sparse
vhdx.

### Levers that have provenance

1. **Free space inside the VM** with `make -C pmoves docker-prune` or
   `docker-prune-all` (Git Bash). This stops further growth for a while. It does
   not shrink the file.
2. **`.wslconfig`** (`%USERPROFILE%\.wslconfig`), per `GLANCES_RUNBOOK.md` §6.1
   (lines 379-413) and Microsoft's wsl-config page:
   ```ini
   [experimental]
   sparseVhd=true
   autoMemoryReclaim=gradual
   ```
   - `sparseVhd` is a bool, default false, under `[experimental]`. Microsoft says
     "any newly created VHD will be set to sparse automatically". It says nothing
     about existing VHDs, so do not expect it to change `docker_data.vhdx` as it is.
   - `autoMemoryReclaim` is memory, not disk. Values are `disabled`, `gradual`,
     `dropCache`; an unknown value behaves as `dropCache`. Write it in lowercase;
     whether WSL accepts other casing is open item F14 in the Glances runbook.
   - Changes apply only after the VM fully stops (the 8-second rule).
     `wsl --shutdown` is the fast path and stops **every** distro, Docker Desktop
     included: a full container outage on a data-tier node. Planned window only;
     run `make -C pmoves docker-disk-preflight` first, and see the recovery ladder
     in `GLANCES_RUNBOOK.md` §7 (line 453).
3. **`wsl --manage <distro> --resize`** (WSL 2.5+) is the only `--manage` option
   on Microsoft's disk-space page. It sets a distro's maximum size; the page does
   not present it as a shrink.

### No provenance: operator-owned open items

None of these appear in-repo with a primary source, and none appear on the
Microsoft pages read 2026-12-08 (wsl/disk-space, wsl/wsl-config,
wsl/basic-commands). Those pages also do not say who manages Docker Desktop's
`docker_data.vhdx`. Do not run them from an agent session:

- compacting an existing vhdx (`Optimize-VHD`, `diskpart` `compact vdisk`, or any
  other procedure);
- `wsl --manage ... --set-sparse` on an existing distro;
- Docker Desktop's own disk-image size limit.

### Measured on 5090, 2026-12-08

`make -C pmoves docker-disk-preflight`: **PASS** (vhdx on internal NVMe, header
ok, 0 disk events in 72 h, disk Healthy, VM init logs clean).

Before the prune (`docker system df`):

| Item | Value |
|---|---|
| `docker_data.vhdx` size | 1,085,312,860,160 bytes (about 1011 GiB) |
| Images | 177 total / 101 active; 386.9 GB; 145.2 GB reclaimable |
| Containers | 108 / 99; 62.29 GB; 4.18 GB reclaimable |
| Local volumes | 113 / 37; 493.4 GB; 168.7 GB "reclaimable" by volume prune, which is banned, so not a lever |
| Build cache (default builder only) | 415 entries; 85.6 GB; 14.51 GB reclaimable |
| Largest PMOVES volumes | minio-data 135.5 GB; tensorzero-clickhouse-data 103.1 GB; hi-rag-gpu-hf-cache 16.12 GB |

`docker system df` cannot see BuildKit state held in `buildx_buildkit_*` volumes
(see the BuildKit section above), so the build-cache line is a floor.

`make -C pmoves docker-prune-all`, exit 0, before -> after inside the VM:

| Type | Before | After |
|---|---|---|
| Images | 177 (101 active), 386.9 GB | 94 (94 active), 220.2 GB |
| Containers | 108, 60.4 GB | 99, 56.3 GB |
| Local volumes | 113, 493.4 GB | 107, 339.3 GB (inactive buildx state volumes swept; `pmoves_*` data volumes untouched) |
| Build cache | 415 entries, 85.6 GB | 378 entries, 83.3 GB (`until=72h` left 38.4 GB marked reclaimable) |
| **Total** | **1026 GB** | **699 GB** |

Host side after the prune: `docker_data.vhdx` still 1010.8 GB; C: free 5.8 GB,
down from 8.5 GB the day before. The volume line is the BuildKit leak again:
the only volumes `docker-prune-all` removes are dangling `buildx_buildkit_*`
state volumes, so the 154 GB drop was builder state that `docker system df`
does not count as build cache.

Other host-side consumers on 5090's C:, measured read-only. They are listed as
operator-owned observations only; this page has no sourced procedure for any of them:

| Consumer | Size |
|---|---|
| Ubuntu-22.04 `ext4.vhdx` | 961.7 GB |
| a second WSL distro `ext4.vhdx` | 30.2 GB |
| `hiberfil.sys` | 75 GB |
| `pagefile.sys` | 84 GB |
| Docker Desktop log directory | 74 MB |
| user-profile Temp directory | 31 GB (du, read-only; some entries permission-denied, so a floor) |
