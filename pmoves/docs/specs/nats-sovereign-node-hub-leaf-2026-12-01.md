# NATS sovereign node: every node a hub, peers leaves of each other (2026-12-01)

**Status:** design + template config, lab-proven on throwaway containers. Nothing is deployed.
**Lane:** `design/nats-sovereign-hub-leaf-2026-11-30` (5090-CLAUDE, claimed in the register at `8910fdc5d73`).
**Builds on:** [`nats-accounts-leaf-topology-v0-spec-2026-08-07.md`](nats-accounts-leaf-topology-v0-spec-2026-08-07.md) (accounts, creds, EDGE/CLOUD leaves) and
[`NATS_LEAF_TOPOLOGY_ROLLOUT_RUNBOOK.md`](../operations/NATS_LEAF_TOPOLOGY_ROLLOUT_RUNBOOK.md) (phases, gotchas).
**Changes in this lane:** `pmoves/config/nats/pmoves-nats.conf`, `pmoves/scripts/nats/init_streams.sh`, `pmoves/scripts/nats/validate_streams.py`, `pmoves/env.shared.example`, this file.
Compose, Dockerfile, secrets manifest and `topics.json` edits are **proposed below, not applied** (protected paths).

Node names only in this document. Peer URLs are runtime values rendered by the secrets-funnel; no address, IP or tailnet hostname belongs in the tree.

---

## 1. The operator decision

The operator's words, verbatim (2026-11-30, quoted unedited):

> "re the GEOMETRY BUS / NATS each node is sovereign so needs both with to keep the mesh up let the repos and official source docs settle the the when what the goal of the setup is to use CHIT to communicate and save time sorta the thesis or rather one of the use case for it"

**Reading (5090-CLAUDE's interpretation, not the operator's words):** every node runs its own NATS hub, so it is sovereign and keeps working alone. Every node is also a leaf of its peers, so the mesh stays up when any one node is down. The repos and the official NATS docs decide the mechanics. The purpose is that agents talk in CHIT across that mesh.

## 2. What this supersedes

Three hub claims disagreed. Re-verified at `origin/main` `8910fdc5d73`:

| Claim | Where | Says |
|---|---|---|
| z890 is the hub | `pmoves/docs/specs/nats-accounts-leaf-topology-v0-spec-2026-08-07.md:51` | CORE = "All hub services on z890" |
| 5090 is the hub | `pmoves/configs/nats-leaf-z890.conf:8-10,52` | z890 leafs to "5090 (hub)" with the retired plaintext `nats:pmoves` user in the URL |
| kvm4-2 is the fleet hub | `.claude/CATALOG.md:124,127` | kvm4-2 NATS `:4222` "fleet hub"; nodes connect there for fan-out |

And the runbook records what actually runs: independent standalone brokers, never leaf-federated (`NATS_LEAF_TOPOLOGY_ROLLOUT_RUNBOOK.md:14-19`). Phase 2 is "config written + PROVEN; not yet wired to prod" (`:31`). The production broker launches from CLI flags with plaintext creds (`:47-54`). `no_advertise` is rejected inside `remotes[]` (`:102`).

**All three hub claims are replaced by one rule:** every node is a hub, and peers are leaves of each other along a spanning tree (§4). There is no single fleet hub. kvm4-2 and the KVMs stay CLOUD-zone leaves per v0 spec §5 unless the operator promotes one into the peer ring (open item O1).

## 3. The per-node model in nats-server terms

Every node runs `pmoves/config/nats/pmoves-nats.conf` (compose service `nats-hub`, profile `nats-hub`, `pmoves/docker-compose.core.yml:1689-1730`). In that one process:

| Concern | Config | Source |
|---|---|---|
| Sovereign hub | `leafnodes { listen: 0.0.0.0:7422 }` | conf, unchanged; compose publishes 7422 at core `:1716` |
| Leaf of peers | `leafnodes { remotes: [ { urls: $PMOVES_NATS_PEER_URLS ... } ] }` | **new**, §4 |
| No leaf-URL gossip | `no_advertise: true`, block-level | **new**; runbook gotcha 3 |
| JetStream isolation | `jetstream { domain: $NATS_JS_DOMAIN }`, rendered as `pmoves-<PMOVES_NODE>` | **new** |
| Accounts | SYS/CORE/EDGE/CLOUD via `include ./resolver_preload.conf` (nsc output) | **changed**, §6.1 |
| Peer link account | `account: $NATS_CORE_ACCOUNT_PUBKEY` locally; far side bound by the CORE `core-peer.creds` | **new**, CORE-to-CORE |

Official docs basis (docs.nats.io, *Leaf Nodes* topology page and the `leafnodes` config reference):

- A leaf "can also run its own `leafnodes { listen }` block and become a hub for leaves further out", and "leaf links compose into trees". So hub and leaf in one process is supported.
- The default leaf port is 7422.
- JetStream across a leaf link "needs a JetStream domain". Quote: "Without distinct domains, a leaf's JetStream and its hub's JetStream collide." Durability across domains uses mirrors and sources.
- `no_advertise` is top-level in the `leafnodes` block.
- `remotes[].urls` lists several URLs for reconnect.

**Peer links are CORE-to-CORE, and v0 spec §5 does not cover them.** v0 §5 only defines EDGE and CLOUD leaves attaching to a CORE hub. A CORE-to-CORE link joins two nodes' CORE subject spaces into one. §7 shows what that does to every existing stream. It is the main risk in this design.

## 4. Dialing plan: a ranked spanning tree

The docs page states no leaf-loop warning, so cycle avoidance is **our own rule**: dial each pair from exactly one side, never both.

**Mechanism (measured, §8):**

1. Give each CORE peer a rank, 0 to N-1.
2. Each node dials only lower-ranked peers. It uses **one** remote whose `urls` list holds every lower-ranked peer, in ascending rank order.
3. With `no_randomize: true`, the server holds one connection at a time, takes the first reachable URL, and fails over down the list.

Every active link therefore points from a higher rank to a lower rank. The links can never form a cycle. Each live node except the lowest-ranked live node has exactly one upstream, so the live nodes always form **one tree rooted at the lowest-ranked live node**. Losing any single node, including rank 0, leaves the rest connected (measured with rank 0 stopped, §8 L5).

With everyone up and root-first ordering, the tree is a star on rank 0: at most two hops between any two nodes.

**Proposed ranks.** This is 5090-CLAUDE's recommendation, and the order is the operator's call (O1):

| Rank | Node | `PMOVES_NATS_PEER_URLS` (rendered per node by the funnel) |
|---|---|---|
| 0 | z890 | `[]` (dials nobody) |
| 1 | 5090 | `[<z890>]` |
| 2 | 4090 | `[<z890>, <5090>]` |
| 3 | spark | `[<z890>, <5090>, <4090>]` |
| 4 | b850 | `[<z890>, <5090>, <4090>, <spark>]` |

`<node>` stands for that node's leaf URL, `nats://<node-dns-name>:7422`. The funnel keeps one catalog value per node, `PMOVES_NATS_PEER_URL_<NODE>` (for example `PMOVES_NATS_PEER_URL_Z890`). For each node it renders the list into that node's `PMOVES_NATS_PEER_URLS`. None of those values is committed.

**EDGE and CLOUD leaves are not peers.** Jetsons and KVMs dial the CORE ring as leaves per v0 §5, with their own EDGE/CLOUD creds. They should list several ring nodes in `urls` for the same failover.

**Measured value rules for `PMOVES_NATS_PEER_URLS`** (nats:2.11.8-alpine, values read back from `/varz`):

| Value | Result |
|---|---|
| `[nats://a:7422, nats://b:7422]` | 2 URLs, in order |
| `nats://a:7422` | 1 URL |
| `[]` | remote with 0 URLs; server runs and never dials (rank-0 form) |
| empty string | parses as `:7422`; dials an empty host forever. **Never** |
| two slot vars set to the same URL | rejected at load: `Duplicate leafnode entry detected` |

That last row is why the conf uses one list variable, not numbered slot variables.

**Rank-0 note.** The rank-0 node still loads the remote block with zero URLs. It logs one non-fatal error if `core-peer.creds` is not mounted. Mount the creds on every node anyway, because any node can be re-ranked.

## 5. CHIT durability

**New stream** in `init_streams.sh`, idempotent through the existing `add_stream` helper:

| Stream | Subjects | Storage | Retention | Max age | Max bytes | Discard | Replicas |
|---|---|---|---|---|---|---|---|
| `CHIT` | `chit.>` | file | limits | 720h | 64 MiB | old | 1 |

- It has the same shape as `GEOMETRY_CGP`, except **max-bytes is 64 MiB, not 1 GiB.** The init script records one node whose streams already reserved almost all of JetStream's `max_storage`. The ten existing streams sum to about 11.2 GB of max-bytes. A new stream that does not fit fails with `insufficient storage resources`, which makes the `nats-init` one-shot exit 1. Everything gated on it then stops starting.
- No other stream captures `chit.>`. The A2UI stream is created by `pmoves/services/a2ui-nats-bridge/bridge.py:296-302` on `a2ui.>`. No service uses request-reply on `chit.*`: a search for `.request(` with a `chit.` subject under `pmoves/` found nothing. That matters because a capturing stream would answer a request with a PubAck.
- `validate_streams.py` gains the matching row, which the parity test requires. On every live node that row reports CHIT **MISSING** until `nats-init` re-runs there. That is the true state, not a guard bug.
- **`claw.>` is deliberately not added.** `claw.task.assign.v1` (`pmoves/contracts/topics.json:561`) is core NATS by contract today, and its retention belongs to the durable per-identity inbox, PR #3505 (draft).
- `chit.signed.v1` is published by `sign-trail` (`.claude/context/cipher.md:112-116`). The agent inbox subscribes to `chit.>` (`pmoves/tools/nats_agent_inbox.py:26`).

**What the lab showed (§8):**

- **Live capture is fleet-wide.** A message published on one node is stored by every connected node's `CHIT` stream, two hops away included. While the mesh is up, every node holds every CHIT event with no extra machinery.
- **Partitions leave gaps.** A node that is down misses what was published meanwhile, and rejoining does not backfill it (L6).

**Cross-domain mirror plan, the gap-fill.** One or two designated archive nodes (O4) keep a read-only mirror of every peer's `CHIT`:

```json
{"name":"CHIT_MIRROR_<NODE>","storage":"file","retention":"limits",
 "max_age":2592000000000000,"max_bytes":67108864,"discard":"old","num_replicas":1,
 "mirror":{"name":"CHIT","external":{"api":"$JS.pmoves-<node>.API"}}}
```

- A mirror catches up from the source stream's sequence after a partition heals. In the lab it recovered the message its node had missed (L7).
- Use archive nodes, not all-to-all. N nodes mirroring N peers is N² × 64 MiB, and the storage ceiling above already binds.
- Mirrors duplicate content. Every node's `CHIT` already holds peer-originated events captured live, so a mirror of node X is "X's view", not "X's publishes". Readers that need exactly-once should dedupe on the CHIT signature. Publishers setting `Nats-Msg-Id` to the signature would make that native; that is a contract change, so it is not done here (O5).
- Do not create these mirrors with the nats-box 0.14.5 CLI flags. `stream add --mirror-domain` failed there (exit 1, usage error). The JSON `--config` form above worked. A mirror creator belongs in `init_streams.sh` only after O4 is decided.

## 6. Exact config delta

### 6.1 `pmoves/config/nats/pmoves-nats.conf` (applied in this lane)

- `jetstream { domain: $NATS_JS_DOMAIN }`
- `leafnodes { no_advertise: true; remotes: [ { urls: $PMOVES_NATS_PEER_URLS, no_randomize: true, account: $NATS_CORE_ACCOUNT_PUBKEY, credentials: "/etc/nats/creds/core-peer.creds" } ] }`. The creds path follows the `/etc/nats/creds/<user>.creds` pattern of `pmoves/config/nats/edge-nano-1-leaf.conf:91`.
- **Pre-existing defect fixed: braces.** Every placeholder was `${VAR}`. Measured on nats:2.11.8-alpine, the file on `origin/main` fails to load from container env with `variable reference for '{NATS_SERVER_NAME' on line 35 can not be found`. The brace is read as part of the name. All placeholders are now bare `$VAR`.
- **Pre-existing defect fixed: the trust block.** The `resolver_preload` map used env variables as **keys**. `-t` accepts that, but at runtime the keys are not expanded and the server dies with `error resolving system account: account missing`. The same file with literal keys boots. The env-keyed block is replaced by `include ./resolver_preload.conf`. That file is the nsc output compose already mounts as the `nats_resolver_preload` secret, and the include is the same line the fork image's baked conf uses.
- The header now says plainly that this file is not running anywhere and that production still runs from flags.

### 6.2 Proposed compose delta, NOT applied

This is a protected path: it needs an operator Known Road. The same `nats-hub` block exists twice, in `pmoves/docker-compose.core.yml:1689` and `pmoves/docker-compose.yml:3534`. Both need it.

```diff
   nats-hub:
     ...
     environment:
-    - PMOVES_NATS_SERVER_NAME=pmoves-nats-hub-${PMOVES_NODE:-z890}
+    # The repo conf reads NATS_SERVER_NAME. The old line set a variable that only
+    # the fork's BAKED conf reads, and the compose mount replaces that conf.
+    # No `:-z890` default: a node that forgets PMOVES_NODE must not boot as z890
+    # (same server name, same JetStream domain = the collision the docs warn of).
+    # No `:?` either: compose interpolates every profile, so `:?` would break
+    # every compose call on every node. The fork entrypoint fails fast instead.
+    - NATS_SERVER_NAME=pmoves-nats-hub-${PMOVES_NODE:-}
+    - NATS_JS_DOMAIN=pmoves-${PMOVES_NODE:-}
+    # Funnel-rendered per node: "[]" on rank 0, never empty (see spec §4).
+    - PMOVES_NATS_PEER_URLS=${PMOVES_NATS_PEER_URLS:-}
     ...
     secrets:
     - source: nats_resolver_preload
       target: /etc/nats/resolver_preload.conf
+    - source: nats_core_peer_creds
+      target: /etc/nats/creds/core-peer.creds
 ...
 secrets:
   nats_resolver_preload:
     file: ${CHIT_VAULT:-./secrets}/nats/resolver_preload.conf
+  nats_core_peer_creds:
+    file: ${CHIT_VAULT:-./secrets}/nats/core-peer.creds
```

`NATS_CORE_ACCOUNT_PUBKEY` already arrives through `env.shared` (`pmoves/env.shared.example:68`). The other `NATS_*_ACCOUNT_*` example keys stay harmless but are no longer read by the conf.

**Until this delta lands, no non-rank-0 node can authenticate a peer link.** The conf's remote reads `/etc/nats/creds/core-peer.creds`, and nothing mounts that path today. A node with a non-empty `PMOVES_NATS_PEER_URLS` will dial and fail auth. A rank-0 node logs one non-fatal error (§4).

**The same delta must also correct stale trust-source comments.** They describe the env-rendered trust block that §6.1 removed, and they claim a verification the committed file could not have passed:

```diff
 # pmoves/docker-compose.core.yml:119-123  AND  pmoves/docker-compose.yml:3525-3529 (identical text)
-  # lab-verified template — pmoves/config/nats/pmoves-nats.conf, VERIFIED
-  # 2026-08-15 on z890 with leaf attach + account isolation proven — is mounted
-  # OVER the baked conf. Its ${NATS_*} placeholders expand from container env
-  # (env_file via the tier anchor; funnel renders them into env.shared per §8 —
-  # nats-server expands $VAR itself, no ${VAR:-default} supported).
+  # template — pmoves/config/nats/pmoves-nats.conf — is mounted OVER the baked
+  # conf. Its bare $VAR placeholders (server name, JetStream domain, peer URL
+  # list, CORE pubkey) expand from container env. ${VAR} does NOT load (measured
+  # 2026-12-01). Trust (operator, SYS, preloaded account JWTs) comes from
+  # `include ./resolver_preload.conf`, the nats_resolver_preload secret below.
+  # Booted in a throwaway 3-node lab 2026-12-01; never run on a live node.

 # pmoves/docker-compose.core.yml:1728-1731
-    # Satisfies the fork entrypoint's fail-fast (trust-material-present check).
-    # PUBLIC nsc-minted account JWTs, funnel-rendered — shape: fork
-    # pmoves/examples/resolver_preload.conf.example. The template renders the
-    # same JWTs from env, so this file is the redundancy gate, not the source.
+    # THE trust source: the conf includes this file. Real
+    # `nsc generate config --mem-resolver` output (operator + system_account +
+    # MEMORY resolver + preload). NOT the fork's resolver_preload.conf.example
+    # shape, which lacks the required `operator:`. Also satisfies the fork
+    # entrypoint's trust-material-present check.

 # pmoves/docker-compose.base.yml:570-572 (block starts at :567)
-  #   material; shape: fork pmoves/examples/resolver_preload.conf.example.
-  #   Satisfies the fork entrypoint's fail-fast gate; the mounted template
-  #   renders the same JWTs from env — this file is the redundancy, not source.
+  #   material. Must be real nsc output (it carries `operator:`), not the fork
+  #   example's shape. pmoves-nats.conf `include`s it: this file IS the source.
```

**Reconciling the "VERIFIED 2026-08-15" claims.** `pmoves/config/nats/edge-nano-1-leaf.conf:10-11` says its remote attached "to a hub built from pmoves-nats.conf". Line 29 of that file, and `pmoves/config/nats/elder-melchor-leaf.conf:17`, name the hub as running `pmoves-nats.conf`.

- The conf has only ever existed in git in the `${VAR}` form. It was first committed on 2026-08-18 in #2576, three days after that lab.
- That form does not load from env on 2.11.8 (§8 L1), and its env-keyed preload cannot boot (§8 L2).
- So the August hub must have run text-rendered, or otherwise different, text. The trail does not record which.

The leaf-side findings stand, because they were observed on the leaf: the port, creds binding and account isolation. Read "built from pmoves-nats.conf" as "built from a rendered copy of an uncommitted draft". These leaf confs are not protected paths, so a follow-up can add that note in place.

### 6.3 Proposed fork entrypoint delta, NOT applied

This goes in `PMOVES-nats-server`, `pmoves/entrypoint.sh`. It is the guard compose cannot be.

```sh
for v in NATS_SERVER_NAME NATS_JS_DOMAIN PMOVES_NATS_PEER_URLS; do
  eval "val=\${$v:-}"
  [ -n "$val" ] || { echo "FATAL: $v is empty (rank-0 node: PMOVES_NATS_PEER_URLS='[]')" >&2; exit 1; }
done
case "$NATS_JS_DOMAIN" in pmoves-) echo "FATAL: PMOVES_NODE unset (domain '$NATS_JS_DOMAIN')" >&2; exit 1;; esac
# O2 enforcement (§11): peer links stay off until the peer-link account is decided.
if [ "$PMOVES_NATS_PEER_URLS" != "[]" ] && [ "${PMOVES_NATS_PEER_LINKS_APPROVED:-0}" != "1" ]; then
  echo "FATAL: peer links not approved (O2); set PMOVES_NATS_PEER_URLS='[]' or approve" >&2; exit 1
fi
```

`pmoves/env.shared.example` (not a protected path; `roads.py check` reports "nothing in patterns.yaml covers this path") now carries `NATS_JS_DOMAIN` and `PMOVES_NATS_PEER_URLS` with the note "never blank; rank 0 uses []".

The fork's `resolver_preload.conf.example` also lacks `operator:`. Real `nsc generate config --mem-resolver` output (nsc 2.8.7) includes it, so the funnel must ship nsc output, not that example's shape.

### 6.4 Secrets manifest delta, NOT applied

This is a protected path. Add one secret ID per node, `nats/core-peer.creds`: a CORE user minted with nsc for that node's peer link, delivered by **secrets-funnel only**, file-mounted, never in env. Whether that is one shared `core-peer` user or one user per node is O3.

## 7. Hazard: linking CORE links every stream

**Measured (L4):** after the link came up, one `geometry.lab.v1` publish on one node landed in `GEOMETRY_CGP` on **all three** nodes, not only in `CHIT`. A CORE-to-CORE peer link turns every node's ten existing streams into fleet-wide captures. It also delivers every node's core-NATS events to every other node's subscribers. Consequences:

- **Storage multiplies.** Each node stores the whole fleet's traffic for every stream, inside the max-bytes ceiling recorded above.
- **Consumers process fleet events.** A per-node consumer that is not idempotent across nodes will act on events from other nodes. An example would be a tokenism attribution consumer or a node-local registry. That could double-count.

The links must not come up until the operator picks one of these (O2):

- **(A) Recommended: a dedicated `MESH` account for peer links.** It would export and import only `chit.>`, plus `claw.>` once #3505 lands, with CORE. That matches the thesis that the mesh carries CHIT. It needs an nsc account mint and import/export claims, which are operator-phase work. It is **not built or tested here.**
- **(B) CORE-to-CORE with `deny_imports`/`deny_exports` on the remote** for every non-idempotent family. The keys parse under `nats-server -t` (measured). Their filtering behaviour is **unverified**. A denylist must also grow with every new subject family, which is brittle.

## 8. Lab verification (5090, 2026-12-01)

Everything ran in throwaway containers on an `--internal` Docker network, using a throwaway nsc operator (`LABOP`) minted in a scratch directory with `natsio/nats-box:0.14.5` (nsc 2.8.7). No fleet key, live bus or running container was touched, and no stream was created on any live server. Lab containers and the network were removed afterwards.

| # | Check | Result |
|---|---|---|
| L0 | `nats-server -c pmoves-nats.conf -t` on `nats:2.11.8-alpine` (the `nats` service pin and the conf's verified tag), URL lists `[a, b]`, `a`, `[]` | valid, rc 0 for all three |
| L0b | same on `nats:2.15.3-alpine@sha256:558394a2…` (PR #3528's pin): `-t`, then a boot with `[]` | valid, rc 0; boots, `Domain: pmoves-x`, `Server is ready` |
| L1 | positive control: the `origin/main` conf, via `git show` into scratch, `-t` | rc 1, `variable reference for '{NATS_SERVER_NAME' ... can not be found` |
| L2 | env-keyed `resolver_preload`, real boot | exits 1, `error resolving system account: account missing`; literal keys boot |
| L3 | 3 nodes a(rank 0, `[]`), b(`[a]`), c(`[a, b]`), real boot | b and c log `Leafnode connection created for account: <CORE>/CORE` and `JetStream using domains: local "pmoves-c", remote "pmoves-a"` |
| L3b | real `init_streams.sh` on a, b, c, twice on a | rc 0 each; 11 streams per node; `CHIT: created`, then `CHIT: already exists (ok)` |
| L4 | publish `chit.signed.v1` and `geometry.lab.v1` on c | `CHIT`=1 and `GEOMETRY_CGP`=1 on a, b and c; c reads a's stream with `--js-domain pmoves-a` |
| L5 | stop a (rank 0) | c fails over to b; b `/leafz` leafnodes=1; a publish on c lands in b's `CHIT` (2) |
| L6 | restart a | b re-links to a; c stays on b (no fail-back); a's `CHIT`=1, so it **missed** the partition-time event; new publishes reach all three |
| L7 | on a, `CHIT_MIRROR_C` mirroring c's `CHIT` across domains (JSON config) | mirror holds 3 = c's full history, including the event a missed |

Repo checks: `bash -n` and `sh -n` on `init_streams.sh` both rc 0. `pytest pmoves/tests/tools/test_mesh_node_compatibility.py pmoves/tests/tools/test_mesh_node_compatibility_mutation_kill.py -o addopts=` gave 34 passed, 1 skipped (a pre-existing structlog-stub skip, enforced in CI).

**Not verified:**

- Behaviour over a real tailnet between real nodes.
- TLS on the leaf port. Not designed here; v0 spec owns transport.
- `deny_imports` filtering.
- The `MESH` account option.
- Interaction with the dual-credential bridge in #3269.
- Behaviour under load or with large JetStream state.
- Reconnect timing.
- Whether nats-server's own leaf loop detection would catch a mis-ranked config. The design does not rely on it.

## 9. Retirements

- **`pmoves/configs/nats-leaf-z890.conf`.** It points at a 5090 "hub", carries the retired plaintext `nats:pmoves` creds inside the remote URL (`:52`), and documents host-level port proxies. Retire it when z890 runs `nats-hub`. Delete it, or replace its body with a pointer to this spec. Same-lane follow-up; not deleted here because z890's live use of it was not measured.
- **The Jetson 4222 bug.** `pmoves/docker-compose.jetson-edge.override.yml:20-25` launches `nats:2.10-alpine` with `--leafnode_remotes=` aimed at a hub's **client** port 4222. A leaf on 4222 is refused with "attempted to connect to wrong port" (conf header, measured 2026-08-15). The Jetson should run `pmoves/config/nats/edge-nano-1-leaf.conf` (port 7422, EDGE creds, `$PMOVES_NATS_LEAF_URL`), with that URL becoming a ring list like §4. This is a protected compose path, so it is proposed only.
- **`.claude/CATALOG.md:124,127` "fleet hub" wording.** Update it to "CLOUD-zone leaf of the CORE ring" once phase S3 lands.

## 10. Rollout, mapped onto the runbook phases

| This spec | Runbook phase | Gate |
|---|---|---|
| S0: template + CHIT stream (this lane) | Phase 2 "config written" | none; lands as docs + config |
| S1: one node runs `nats-hub` standalone (`[]`, own domain) next to the legacy `nats` | Phase 2 + Phase 3 in one window (runbook `:47-54`) | Known Road for the compose delta §6.2; fork entrypoint §6.3; funnel renders `resolver_preload.conf` |
| S2: decide O2 (MESH account vs denylist); mint peer creds | Phase 1 extension (nsc) | operator; secrets manifest §6.4 |
| S3: rank-1 peer dials rank 0; then the next rank, one node at a time | new; sits between Phase 3 and Phase 4 | O1 ranks; S2 done; per-node rollback = `PMOVES_NATS_PEER_URLS='[]'` |
| S4: EDGE (Jetson) and CLOUD (KVM) leaves dial ring lists | Phase 4 / Phase 5 | Jetson override fix §9 |
| S5: archive-node CHIT mirrors | new | O4 |

**S1 ordering: §6.3 must land BEFORE or WITH §6.2, never after.** The compose delta turns a missing variable from fail-closed into fail-open:

- **Peer URLs.** Today an unset `PMOVES_NATS_PEER_URLS` makes nats-server refuse to load the conf ("variable reference ... can not be found"). That is fail-closed. The proposed `PMOVES_NATS_PEER_URLS=${PMOVES_NATS_PEER_URLS:-}` always defines it, so an unset value becomes an **empty string**. An empty string parses as `:7422` and dials an empty host forever (§4 value table).
- **Server name and domain.** `pmoves-${PMOVES_NODE:-}` likewise yields `pmoves-` when `PMOVES_NODE` is unset. That makes `pmoves-nats-hub-` as the server name and `pmoves-` as the JetStream domain on every such node, which is the domain collision §3 exists to prevent.
- **`environment:` beats `env_file`.** A compose call that does not pass make's `--env-file` interpolates these lines from the caller's shell. If the shell lacks the variables, the empty values **shadow** the funnel-rendered ones in `env.shared`. The fix does not come back on its own.

Only the fork entrypoint's guard (§6.3) turns both cases back into a hard stop: an empty value, or a domain equal to `pmoves-`. Ship the fork image carrying §6.3 first, or in the same window. Never ship the compose lines alone.

## 11. Open items for the operator

- **O1. Ranks: which peers first, and in what order?** §4 proposes z890, 5090, 4090, spark, b850. Should a KVM join the CORE ring? That would change the CLOUD trust zone in v0 §2.
- **O2. Peer-link account.** Recommended is (A), a `MESH` account carrying only `chit.>`/`claw.>`. The alternative is (B), CORE plus a denylist (§7). Links must not come up before this is decided.

**That gate is procedural only today.** The conf dials as soon as `PMOVES_NATS_PEER_URLS` is non-empty and `core-peer.creds` is mounted, and nothing checks whether O2 was decided.

**Proposed enforcing control: do not mint `core-peer.creds` until O2 is decided.** No peer creds means no authenticated link, so the creds are the switch. Concretely:

- The secrets manifest entry in §6.4 lands only with the O2 decision.
- The fork entrypoint (§6.3) adds one check. If `PMOVES_NATS_PEER_URLS` is anything other than `[]` and `PMOVES_NATS_PEER_LINKS_APPROVED` is not `1`, it exits with `FATAL: peer links not approved (O2)`. The funnel sets that variable only after the decision.
- **O3. Peer creds.** Choose between one `core-peer` CORE user per node or one shared user. Either way, distribution goes through **secrets-funnel only**: `CHIT_VAULT` file secret, never env, never chat.
- **O4. Archive nodes** for the CHIT mirrors, and how many.
- **O5. `Nats-Msg-Id` = CHIT signature** on publishers, for native dedupe. This is a contract change.
- **O6. `PMOVES_NODE` values vs signing-card names: unverified.** Repo tools default `PMOVES_NODE` to bare names like `5090` (`pmoves/tools/chit_provenance_check.py:202`). Signing cards use `agent_id`s like `5090-claude` (`pmoves/config/signing_identity_cards.yaml:203`). The domain would be `pmoves-5090`. Confirm the bare node name is canonical on every node before domains are minted. A domain baked into stored JetStream state is costly to rename.
- **O7. Open PRs touching the same files.** None of them implements peer remotes, domains or a CHIT stream:
  - #3528 (image pin) edits the same compose lines. The conf here boots on its digest (L0b).
  - #3526 queues the hub decision as an operator phase. This spec is that decision's design.
  - #3505 and #3535 own `claw.>` and the inbox.
  - #3302, #3299, #3269, #3490, #3388 handle creds, binds and docs.
