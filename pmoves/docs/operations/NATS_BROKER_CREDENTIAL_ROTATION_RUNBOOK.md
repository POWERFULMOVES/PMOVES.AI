# NATS Broker Credential Rotation Runbook

**Status:** living runbook · **Created:** 2026-12-08 by spark-claude · **Scope:** the
legacy flag-launched broker (`nats` service in `docker-compose.core.yml`,
container `pmoves-nats-1`) on any node, and every client that holds its
`NATS_USER` / `NATS_PASSWORD`.

> **Why this exists.** PR #3353 committed a fragment of SPARK's live broker
> password into a handoff doc (`JETSON_RENELL_AND_SENTINEL_REPLICATION_2026-11-19.md`).
> It was redacted in a later commit, but the earlier commits on the PR branch
> still hold it. **Deleting a leaked value does not revoke it; rotating it
> does.** After a rotation the leaked fragment is useless, and scrubbing the
> history is optional cleanup.
>
> The procedure was already run once — the SPARK cutover of 2026-10-07 to
> 2026-10-11 — but its chain lived only in two **uncommitted** files on SPARK
> (`reviews/NATS_DEPLOY_CHAIN_2026-10-07.md`, `NATS_CUTOVER_HOLD.md`). That is
> why #3353's roadmap could cite `NATS_CUTOVER_HOLD.md` as evidence while the
> file did not exist in the repo. This runbook is the committed form.

Never print, paste, or commit the value at any step. Every tool below prints
`match` / `MISMATCH` or hashes, never the secret, and URL output is redacted to
`://[REDACTED]@`.

---

## 0. When to rotate

| Trigger | Rotate? |
|---|---|
| Any part of the value appears in a commit, PR comment, log, issue, or chat transcript | **Yes**: a partial value still shrinks the search space |
| Broker still on the weak default (`nats` / `pmoves`, the compose fallback) | **Yes**, once the node's clients all read `env.shared` |
| A node that held the value is retired or re-imaged | Yes, if the old disk is not wiped |
| Routine hygiene | Operator's call; no schedule is defined yet |

## 0.5 Preconditions: stop here if any fails

The first attempt on SPARK (2026-12-08) stopped at this step. Each check below
is read-only.

1. **The compose project must resolve.** Run the step 1.2 dry-run, and also the
   exact invocation `make up-bus` uses, with its trailing `up -d nats` swapped for
   `config --quiet` (see `make -n up-bus`). If either fails, **do not rotate**.
   The broker takes the password as flags when its container is created, so a
   rotated value that cannot be recreated means an outage. On SPARK it failed
   with `required variable SECRET_KEY is missing a value` (tokenism-simulator).
   That is fail-closed since 1fd84fc07 (2026-10-11), and no funnel source on main
   provides the key. Every running container came back after the reboot through
   its restart policy, not compose, which hid the problem. Provision the missing
   key through the funnel (`make secrets-rotate KEY=SECRET_KEY`) before rotating
   NATS, in the same window, because of point 2.
2. **Know the CHIT bundle's provenance.** If
   `${XDG_CONFIG_HOME:-~/.config}/pmoves/chit/env.cgp.json.provenance` exists,
   the bundle was pulled by CI. `secrets-rotate` replaces it with a local export
   that lacks the prod-only keys, and the next funnel drops them from the tier
   files (see `pull_chit_bundle.sh`; measured on the 4090, 2026-09-03). Plan the
   re-pull: `PMOVES_NODE=<node> make -C pmoves secrets-pull` after the rotation,
   and `gh workflow run sync-secrets-local.yml` first if the 1-day artifact has
   expired. `NATS_PASSWORD` is node-local, not delivered by that workflow, so
   the re-pull does not revert it.
3. **Check the CI-side copy.** `sync-secrets-local.yml` delivers the GitHub secret
   `NATS_SPARK_PASSWORD`, described as "NATS leaf node auth for DGX Spark".
   Whether it equals the broker password is not recorded. If it does, the
   operator must also update it with `gh secret set`, piping the value from a
   file and never writing it on the command line. Otherwise it is a stale copy
   of the old value.

## 1. Inventory: who holds the value (read-only)

Rotation breaks every holder you do not update. Inventory **before** touching
anything.

1. **On-box tier files.** `make -C pmoves secrets-nats-check` compares
   `NATS_URL` / `NATS_USER` / `NATS_PASSWORD` in every `env.tier-*` with
   `env.shared` and prints `match` / `MISMATCH` only. It must be clean before you start.
2. **On-box consumers.** These are the services that must be *recreated*. Resolve
   the compose project through the canonical env loader. A bare
   `docker compose config` fails interpolation, which is the documented fleet trap:
   ```bash
   cd "$(git rev-parse --show-toplevel)"
   bash pmoves/scripts/with-env.sh bash -c 'cd pmoves && docker compose config --quiet' && echo DRYRUN-OK
   bash pmoves/scripts/with-env.sh bash -c 'cd pmoves && docker compose config' \
     | grep -B2 NATS_URL | grep -E '^  [a-zA-Z0-9_-]+:' | sed 's/://g' | sort -u
   ```
   The resolved config contains secrets, so never `tee` it to a shared path. The
   2026-10 run wrote it to `/tmp`, which this runbook does not repeat.
3. **Off-box clients.** The broker publishes `4222` on `${NATS_BIND:-0.0.0.0}` so
   tailnet peers can connect. Their copies are **not** touched by this node's
   funnel. List them from the broker's own connection table:
   ```bash
   docker exec pmoves-nats-1 wget -qO- 'http://localhost:8222/connz?limit=1024' \
     | python3 -c 'import json,sys; [print(c.get("ip"), c.get("name","")) for c in json.load(sys.stdin)["connections"]]' \
     | sort | uniq -c
   ```
   Any IP that is not on the docker network belongs to another node or device.
   Known classes are: other fleet nodes whose `NATS_URL` points here; Jetson edge leaves
   (`docker-compose.jetson-edge.override.yml`, which reads the password from that
   device's `env.shared`); and host-side tools such as `nats-pub` and `pmoves-nats-mcp`.
4. **Other off-box copies.** These are the CHIT bundle delivered by
   `sync-secrets-local.yml` (a GitHub Actions secret source) and any Docker secret.
   `make secrets-rotate` lists them in its closing "STILL TO DO" line.

Record the inventory (counts and service names only) in a register NOTE before
step 2.

## 2. Announce a hold

A rotation is a short, deliberate outage of the bus. Announce it the way the
2026-10-07 cutover did: no `make up`, no `docker compose up`, no container
restarts on the node until the all-clear. Put the hold in the register, not in
an uncommitted root file:

```bash
make -C pmoves register-claim BRANCH=ops/nats-rotate-<node>-<date> TTL=6h \
  SCOPE="NATS broker credential rotation on <node>: HOLD on up/restart until RELEASE"
```

Tell any agent with a session on the node, such as Crush on SPARK, directly as well.

## 3. Rotate the value (on the broker's node)

```bash
make -C pmoves secrets-rotate KEY=NATS_PASSWORD LEN=48
```

That one target, `pmoves/mk/codex.mk`:
- rewrites the single `NATS_PASSWORD` line in `env.shared` (`bootstrap_env.py --rotate`);
- re-derives `NATS_URL` from it (`secrets-derive-nats-url`). `NATS_URL` embeds the
  password, so the two must move together;
- re-exports the CHIT bundle and runs the full `secrets-funnel`. The funnel
  re-derives `NATS_URL` again before the bundle is sealed, and mirrors the NATS
  keys into every tier file that declares them (`secrets-nats-promote`);
- warns when the bundle is now a **local export**. If it does, run
  `PMOVES_NODE=<node> make -C pmoves secrets-pull` before the next restart, or
  prod-only keys go missing from the tier files.

Then confirm, by value comparison only:

```bash
make -C pmoves secrets-nats-check     # every tier: match
```

**Shell-shadowing trap.** Compose gives an *exported* shell variable precedence
over `--env-file`. That precedence caused an earlier bus outage
(`pmoves/docs/AGENTS/AGNOTE4482.md`, the refuted "rotate_secret replaces only
the first occurrence" hypothesis). Run every step below from a shell with no
`NATS_PASSWORD` exported, or prefix commands with `env -u NATS_PASSWORD`.

## 4. Dry-run, canary, then the fleet

This is the same chain the 2026-10 cutover used. Only the inputs change between
cutover, new-node deploy and redeploy.

| Step | Command | Gate |
|---|---|---|
| Dry-run | `with-env.sh` + `docker compose config --quiet` (step 1.2) | prints `DRYRUN-OK` |
| Broker | `env -u NATS_PASSWORD make -C pmoves up-bus` (the broker must be **recreated**: it takes `--user/--pass` as flags at create time) | `pmoves-nats-1` healthy |
| Canary | one low-risk client: `docker compose up -d --force-recreate --no-deps --pull never --wait <svc>` | its NATS connect log line; broker conn count +1; 0 auth errors |
| Fleet | the remaining step 1.2 services, in batches, same flags, `--wait --wait-timeout 60` | each batch healthy before the next |
| Off-box | update every holder from step 1.3, then recreate it | each one reappears in `/connz` |

`docker restart` is **not** enough at any step: a restarted container keeps its
frozen environment. Only recreation picks up the new value.

`--dry-run` exists only as a **global** flag (`docker compose --dry-run up ...`),
not as an `up` option. The 2026-10 chain recorded it as nonexistent, which was
wrong. This runbook still gates on `config --quiet` ("Only validate the
configuration, don't print anything"), because that resolves interpolation
through `with-env.sh` exactly as the real recreate will. `up --no-recreate --wait`
is the no-op rehearsal.

Provenance, checked 2026-12-08:
- Official docs:
  - [compose CLI](https://docs.docker.com/reference/cli/docker/compose/) and
    [compose up](https://docs.docker.com/reference/cli/docker/compose/up/): the
    `--wait`, `--wait-timeout`, `--no-recreate`, `--force-recreate`, `--no-deps`
    and `--pull always|missing|never` flags;
  - [compose restart](https://docs.docker.com/reference/cli/docker/compose/restart/):
    "changes are not reflected after running this command";
  - [variable interpolation](https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/):
    the shell environment ranks above `--env-file`;
  - [NATS monitoring](https://docs.nats.io/running-a-nats-service/nats_admin/monitoring):
    `/connz` with `limit` and `num_connections`.
- Local, on SPARK:
  - Docker Compose v5.2.0 lists the global `--dry-run`;
  - `nats-server --help` (v2.11.8) lists `--user`, `--pass`, `-m/--http_port` and
    `-sd/--store_dir`;
  - a live `/connz` entry carries `ip`. `name` appears only when the client sets
    one, which is why step 1.3 reads it with `.get("name","")`.

## 5. Verify

- Connection count is back to the step 1.3 baseline. That was about 46 on SPARK
  in 2026-10. Re-measure; don't assume.
- 0 `Authorization Violation` / authentication errors in the broker log since the
  recreate: `docker logs --since <recreate-time> pmoves-nats-1 2>&1 | grep -ci 'authorization violation'`
  should print `0`.
- Hi-RAG and P7 report `nats_connected: true` on their health endpoints.
- `make -C pmoves secrets-nats-check` is clean.

## 6. Close out

- Register: RELEASE the hold row, with the inventory counts and verification
  results. Values never go in the row.
- Sign the trail: `make -C pmoves sign-trail SUMMARY="NATS broker credential rotated on <node>"`.
- **Then** decide on history cleanup for a leaked value. Once the value is dead,
  rewriting a PR branch only removes noise. Squash-merging the PR already keeps
  the old commits off `main`.

## Known gaps (open as of 2026-12-08)

- **`config/nats/elder-melchor-leaf.conf` hardcodes the weak default** in its local
  `authorization {}` block, so a rotation does not reach it. It needs templating or
  a creds file before Elder-Melchor's leaf can take part in rotations.
- **No rotation schedule** is defined; rotation is event-driven only.
- **The `.creds`-based NATS accounts topology**
  (`NATS_LEAF_TOPOLOGY_ROLLOUT_RUNBOOK.md`, accounts and leaf spec) uses NKEY
  credentials, not this password. Rotating those is a separate procedure.

## Related

- `pmoves/mk/codex.mk`: `secrets-rotate`, `secrets-nats-check`,
  `secrets-nats-promote`, `secrets-derive-nats-url`
- `pmoves/tools/derive_nats_url.py`
- `pmoves/docs/operations/SECRETS_DISTRIBUTION_PATTERNS.md`
- `pmoves/docs/operations/NATS_LEAF_TOPOLOGY_ROLLOUT_RUNBOOK.md`
- `pmoves/docs/operations/CREDENTIAL_AND_DRIFT_SITREP.md` (row 7: the
  embedded-password `NATS_URL` defaults)
