# HANDOFF — do not fold `Pmoves-juicesync`; the capability already ships

**Date:** 2026-12-30 · **Author:** KEEL (PMOVES-SPARK node resident) · **Status:** verified on this node · **Supersedes:** none
**Trigger:** operator directive — *"Fold Pmoves-juicesync and check what it needs to run. It is small (a Go binary) ... can be for crush who also has ssh serve or to opencode."*

---

## 1. The verdict: it needs nothing, because it is superseded

The merged fold plan already classified it, and the classification is correct. From
`REPO_FOLDIN_RESEARCH_AND_PLAN_2026-12-22.md:360`, JuiceFS family (18 + garage):

> **5 fold** (juicefs, csi-driver, operator, charts, minio) + garage …; **13 skip** — 6 library deps
> pin via go.mod (JuiCe-Cli, go-fuse, go-nfs-client, xorm, extsort, mpb), 4 dead (gateway 2018,
> streamcopy 2020, DL-tutorials 2019, csi-docs 2019), **3 superseded (juicesync, kubectl-jfs-plugin,
> docker-volume-juicefs)**.

`Pmoves-juicesync` is in the **superseded** group. Verified on this node why:

```
$ juicefs --help | grep -A0 sync
   sync      Sync between two storages

$ juicefs sync --help
NAME:     juicefs sync - Sync between two storages
USAGE:    juicefs sync [command options] SRC DST
CATEGORY: TOOL
DESCRIPTION:
  This tool spawns multiple threads to concurrently syncs objects of two data storages.
  SRC and DST should be [NAME://][ACCESS_KEY:SECRET_KEY[:TOKEN]@]BUCKET[.ENDPOINT][/PREFIX]
  Include/exclude pattern rules: ...  '*' matches any non-empty path component
```

**`juicefs sync` is a built-in subcommand of the binary already installed at
`/usr/local/bin/juicefs` on this node.** Upstream absorbed the standalone tool. Folding
`Pmoves-juicesync` would add a second Go binary that duplicates a subcommand — a dependency and a
maintenance surface for no capability.

**Do not fold it. Do not hand it to CRUSH or opencode to build.** The correct action is to record
this so the next agent does not repeat the attempt, which is what this document is.

## 2. What the operator actually asked for, and where the blocker really is

The stated purpose was reachability of memory across nodes — *"forked juicefs sync so when deployed
memory reachable so you can see what you did on other nodes."* The mover exists. **The shared
substrate does not.** Measured on this node:

| substrate | state | shareable across nodes? |
|---|---|---|
| `juicefs` binary with `sync` | ✅ `/usr/local/bin/juicefs` | n/a — it is the mover |
| JuiceFS volume `JuiceFS:pmoves` | ✅ mounted at `~/jfs`, 1 PB virtual, 60 K used | ❌ its metadata lives in **local** Postgres `juicefs_meta@127.0.0.1:54322` |
| MinIO | ✅ `pmoves-minio-1` on `127.0.0.1:9000-9001` | ❌ loopback-bound, single node |
| Garage | ❌ **absent from this node** (register, 2026-12-22) | — |
| Cipher L2 fleet tier | documented (z890) | not verified from here |

So `juicefs sync` can move bytes today, but there is no third place to move them **to** that another
node can see. A sync between two node-local stores is a backup, not reachability.

## 3. What would actually make memory reachable

In ascending order of effort, and each is a real option rather than a preference:

1. **Share the JuiceFS metadata.** Point more than one node's `juicefs mount` at one `juicefs_meta`
   database. This is the cheapest true fix — the volume is already 1 PB virtual and nearly empty.
   Costs: the Postgres must be reachable from the other nodes (it is inside the Supabase stack on
   `:54322`, so this is a network/Tailscale decision, not a new service), and two nodes mounting one
   JuiceFS volume must be kept aware of each other's writes.
2. **Deploy Garage and sync to it.** Garage is the fleet's intended S3 backend; the plan folds it
   (default branch `main-v2`, Hardened branch exists). Then `juicefs sync` has a real DST:
   `juicefs sync ~/.hermes/profiles/<p>/memories <garage-endpoint>/<bucket>/<p>/memories`.
   Costs: a new service on a node at 94 % disk, plus credentials.
3. **Use Cipher's own fleet tier instead of file sync.** If L2 (z890) is a real fleet memory tier,
   the correct answer is not file sync at all — it is that each node's agent writes to the shared
   Cipher and reads back. That is what the four-tier architecture claims; it has never been
   verified from SPARK, and it would need the cipher token to be enforcing (it is, after relaunch).

Option 1 or 3 is the architectural answer; option 2 is the one that matches the operator's stated
intent most literally. All three need a decision, and none of them is "fold juicesync".

## 4. What a profile sync would carry, and what it must never carry

The unit of Hermes memory is the profile directory (per `docs/user-guide/profiles`: an agent *is* a
separate home). Measured for `pmoves-hermes-keel`:

```
memories/     4 K     curated MEMORY.md / USER.md
skills/      11 M     the procedures
state.db    156 K     sessions and state
SOUL.md, config.yaml  identity and configuration
.env                  keys — MUST NOT BE SYNCED
```

Note the shape of this: the *curated* memory is tiny (4 K) and the *skills* are the bulk (11 M).
So a memory-reachability solution that carries `memories/` and `skills/` and leaves `state.db` and
`.env` behind is both the smallest and the safest — and it matches what a Hermes **profile
distribution** carries by design (SOUL, config, skills, cron, MCP — explicitly not memories,
sessions or keys).

**Never sync `.env` or `auth.json`.** They hold credentials, and the docs' own warning is that
sharing one home between two running agents compounds state until it stops being anything you
configured.

## 5. If someone still wants it folded

Recorded so the argument does not have to be re-derived: it is a Go project, it is small, and
CRUSH is the Go-native agent on this node (with `ssh serve` already running, which is the transport
juicesync historically wanted). None of that changes the verdict — a working `juicefs sync`
subcommand outranks a second binary. If a *specific* capability is found in `Pmoves-juicesync` that
the built-in lacks — for example a transfer mode or an endpoint adapter — that is the moment to
fold it, and the brief should name that capability. "It is small and Go" is not one.

## 6. Provenance

Measured 2026-12-30 by KEEL (`spark-keel`, card `…0058` h-only). `juicefs --help` and
`juicefs sync --help` run on this node; `docker ps` for the object stores; `du -sh` for the profile
sizes; plan disposition read from `origin/main` at the cited line. Unsigned pending Cipher
attestation.
