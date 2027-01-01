---
name: pmoves-agint-operations
description: Operate as a named AGInT inside the PMOVES.AI estate — bind cipher identity, claim a lane in the register, keep uncommitted work off foreign branches, resume a compacted session, and write handoff artifacts. Use when working in ~/agent-zero/PMOVES.AI, when a cipher MCP call returns 403 about agentId, when lane work is parked on someone else's branch, or when asked to "review our last conversation and continue".
tags: [pmoves, cipher, chit, worktree, git, agent-identity, session-continuity, handoff, register]
---

# PMOVES AGInT operations

The PMOVES.AI repo is not a normal repo to work in. It is a monorepo with a permanently
dirty working tree, 60+ git worktrees, several AGInTZ (named agent identities) editing
shared config files concurrently, and a signing register that must be written before
shared files are touched. Most of the failure modes below are not git failures — they are
*lane* failures: your work landing on another agent's branch, or your identity not being
the one cipher thinks you are.

## When to use this

- Any work session rooted at `~/agent-zero/PMOVES.AI` (or a worktree of it).
- A cipher MCP tool returns `Forbidden: token belongs to agent 'X', but request specified 'Y'`.
- Uncommitted lane work is sitting on a branch that is not the lane's own.
- The operator says "review our last convo", "where did we leave off", "continue".
- You are about to edit any of: `pmoves/config/agent_signatures.yaml`,
  `pmoves/config/signing_identity_cards.yaml`, `pmoves/configs/node-vocabulary.yaml`,
  `pmoves/docs/AGENTS/AGNOTE4482PHI.t1.md`, `pmoves/tensorzero/config/tensorzero.toml`.
- A doc, audit, or handoff says *"unsigned pending Cipher attestation"*, or work needs a
  signed *"I was here"* record (→ `references/chit-trail-signing.md`).
- A store/checkpoint/ingest call fails with a context-size error, or a large memory seems to
  store and never surfaces in retrieval (→ `references/embedding-and-store-context-budgets.md`).
- Someone reports a service as "up / healthy" — including a finished job's own output — and you
  are about to repeat it (→ Step 6).

## Step 1 — resume: reconstruct, then measure

Never trust a compacted summary for current state. Reconstruct intent from the transcript,
then prove state with probes.

```bash
ls -la ~/.hermes/sessions/saved/          # hermes_conversation_<ts>.json
```

Structure is `{model, session_id, session_start, messages:[...]}`. A 362-message session is
~1.5 MB — do not dump it. Use `scripts/resume_last_session.py` (see below) to pull the two
things that matter: **every user message** (decisions, corrections, preserved task lists)
and **the last ~14 messages** (where work actually stopped).

Cheapest high-value probe set, run in parallel:

```bash
git status --porcelain | cat            # full list — 75 entries is normal here
git rev-list --left-right --count origin/main...HEAD
git diff --stat HEAD origin/main -- <files you intend to touch>
make -C pmoves cipher-identity AGENT=<node>-<harness>
df -h /
docker ps -a --format '{{.Names}}\t{{.Status}}' | grep -Ei "<service>"
```

The `[Your active task list was preserved across context compression]` block inside a user
message is usually the single best artifact in the whole file — it survives compaction
verbatim while the surrounding prose does not.

## Step 2 — confirm identity before writing anything

See `references/cipher-identity-binding.md` for the full rules. The short version:

- Card/cipher spelling is `<node>-<harness>` (e.g. `spark-keel`). The *full ident*
  `PMOVES-<NODE>-<HARNESS>` is display only.
- `cipher_agent_id` is **declared, never derived**, in `pmoves/configs/node-vocabulary.yaml`
  under the node's block. No declaration → bind fails open to `bootstrap`, attributed to none.
- Three files must agree: `agent_signatures.yaml` (registry), `signing_identity_cards.yaml`
  (card — the normative spelling cipher answers to), `node-vocabulary.yaml` (membership gate).
- `make -C pmoves cipher-identity AGENT=<id>` must report `mode per-agent` /
  `writes land as <id>`. If it says `advisory` / `bootstrap`, no token is visible to the
  process and your writes are unattributed — fix that before the work, not after.
- **`signing card: no` on an id that demonstrably *has* a token means the live branch is
  stale, not that a mint is missing.** Measured 2026-12-31: `cipher-identity
  AGENT=spark-opencode` answered `signing card: no` plus *"minted token in use, but
  'spark-opencode' has no active signing card — the token outlives the authority that issued
  it"*, purely because the live checkout was 21 commits behind `origin/main` and the card had
  landed on main. Diagnose before minting anything:

  ```bash
  git rev-list --left-right --count origin/main...HEAD
  git cat-file -e origin/main:pmoves/config/signing_identity_cards.yaml && echo "card on main"
  git show origin/main:pmoves/config/agent_signatures.yaml | grep -c "<agent-id>"
  ```

  An identity with a token and no card is the same defect class as an identity with no token:
  writes are attributed to authority the node cannot produce.
- **Launch through the `*-pmoves` wrapper, never the bare binary.** `hermes-pmoves-keel` exports
  the profile and `PMOVES_CIPHER_AGENT_ID` and delegates (`exec bash` to the tracked source).
  A bare `hermes` yields the base profile, 1 MCP server instead of 15, and a `bootstrap` bind —
  the tool gap and the identity gap look like two bugs but are one invocation mistake.

### The `*-pmoves` launcher may re-derive your model config on every launch

`crush-pmoves` runs `make -C pmoves crush-bootstrap` on **every** start
(`scripts/crush-pmoves:141`), and that path reaches
`pmoves/tools/crush_configurator.py::_fetch_ollama_models()`, which builds the model list from the
**live** Ollama roster (`GET /api/tags`): `role = large` when `parameter_size >= 30B` (or unit `T`),
else a **name** heuristic that includes `glm-5`.

Measured 2026-12-31: 17 chat-capable models, **ten** qualified as large, and the winner was simply
**roster order** — `crush.json` moved from `qwen3-coder:30b`/`qwen3:8b` to `glm-5.4:cloud`/`glm4:9b`
with nobody choosing it. The operator's report (*"running crush-pmoves did not restore what was
running previously"*) is exact, and the reason is sharper than a bad restore: **the previous value
was an inference, never a recorded setting**, so there is nothing to restore *from*.

Treat a launcher that infers config from a live registry as non-deterministic: record the resolved
pair per node (`pmoves/configs/claws/crush-<node>.json`, `node-vocabulary.yaml`) and honour it
rather than re-deriving. Mechanism, the measured roster, the safe inspection (models block only —
`providers`/`mcp` hold credentials) and the fix shape: `references/launcher-config-drift.md`.

## Step 3 — move lane work as a REBASE, never as a copy

This is the highest-consequence pitfall in the estate. Full recipe with conflict examples in
`references/lane-worktree-rebase.md`.

```bash
# 1. Is main already ahead on these same files?
git diff --stat HEAD origin/main -- <files>        # non-empty == DO NOT whole-file copy
# 2. Clean worktree on the lane's own branch
git worktree add -b <lane/branch> <path> origin/main
# 3. Apply only the delta, 3-way
git diff HEAD -- <file> > /tmp/x.patch
git -C <path> apply --3way /tmp/x.patch
```

Why not `cp`: on 2026-12-31, `origin/main` already carried **spark-opencode's** registration
inside `agent_signatures.yaml` and `node-vocabulary.yaml` — the same files a KEEL lane edit
touched. A whole-file copy would have silently deleted another lane's identity registration
and read as "moved cleanly". The 3-way apply is what surfaced it (2 of 7 files conflicted).

- **Resolve conflicts as a union**, keeping both lanes' declarations.
- **Keep main's set-membership additions.** When main added `opencode` to `READS_DECLARED`
  and the lane patch rewrote that same line, keeping the lane's older set would have
  reintroduced a false warning for the other lane's harness.
- **Append-only files** (`AGNOTE4482PHI.t1.md`) never get 3-way merged. Append only your own
  rows; merging the file wholesale duplicates or deletes other lanes' register entries.
- **Do not revert the working-tree copies** in the main checkout while live resolution reads
  them (`cipher-identity` reads `pmoves/config/*.yaml`). Duplicated state that hashes equal
  is safer than a broken identity. Record the duplication in a handoff instead.
- **LSP diagnostics right after a conflict resolution may cite line numbers of the deleted
  conflict block.** That is a stale buffer, not proof. Prove it with
  `grep -nE '^(<{7}|={7}|>{7})'`, `python3 -c "import yaml;yaml.safe_load(open(...))"`,
  `python3 -m py_compile`.

## Step 4 — claim before you edit; hand off before you stop

- The register (`pmoves/docs/AGENTS/AGNOTE4482PHI.t1.md`) is append-only. Village Rule: a
  CLAIM row goes in **before** shared-file edits, NOTE rows after findings, with a TTL.
- A signed row is a **presence record** ("I was here"), not access control — that is the
  estate's own doctrine. Write rows someone else can resume from.
- Handoffs live in `pmoves/docs/handoffs/` (lane work) and `pmoves/docs/operations/`
  (findings, audits, decision records). Name them `<KIND>-<topic>-<YYYY-MM-DD>.md`.
- Save a cipher checkpoint at the end: `pmoves_cipher_session_save` with the agentId that
  matches your token. Without one, the next cold start re-reads the register by hand.

## Step 5 — attest what you recorded

Writing a doctrine doc or decision record is not the same as signing it. Full recipe in
`references/chit-trail-signing.md`; the three things that actually bite:

- **`exit 0` does not mean signed.** With no key resolved, `sign_trail.py` warns on stderr and
  exits 0 with an unsigned payload. Grep the output for `sig`.
- **The glyph is the proof, not the HMAC.** A registry-load failure leaves the HMAC valid while
  presentation falls back to `◆ / #7C3AED`. `spark-keel` must show `⊥ / #8A8170`. A valid
  signature with the default glyph is *misattributed* provenance — worse than unsigned, because
  it reads as attested.
- **A fresh worktree has no `env.tier-*`**, and the signer does not read `env.shared`. Export
  the passphrase from the live checkout, report its length only.

```bash
make -C pmoves sign-trail AGENT=<id> PHASE="Phase H" SUMMARY="<what + why>"
```

Then replace the doc's `Unsigned pending Cipher attestation.` line with the measured facts, and
cite the cipher record id, the session checkpoint id, and the lane commit alongside it.

## Step 6 — verify claims about live services and stores

Job output, subagent summaries, and even a container's own last log line are *claims*. Two
measured misses from one session (2026-12-31):

- A completed job reported `pmoves-vllm Up 7 minutes (healthy)`, `health: 200`,
  `serving: ['Qwen/Qwen3-30B-A3B-Instruct-2507']`. On this node: `pmoves-vllm Exited (137) 2 days
  ago`, no vllm container start in the last 60 minutes, `:8117/health` → `000`. The commit it
  cited was real (`4496f91e8` on `feat/vllm-juicefs-node-lanes`) — the *runtime* claim was
  measured somewhere else. Report the split ("code landed, service is not up here") rather than
  repeating the claim.
- A cipher store call failed at 147,995 tokens against an 8,192 window. Locally the same
  oversized input returned **HTTP 200** with a perfect 2560-d vector built from the first 8,192
  tokens only. A 200 is not evidence the content was embedded.

```bash
docker ps -a --format '{{.Names}}\t{{.Status}}' | grep -Ei "<service>"   # "Exited (N)" = not up
docker events --since 60m --until 1s --filter event=start \
  --format '{{.Time}} {{.Actor.Attributes.name}}' | grep -i <service>     # blank = nothing started
docker logs --tail 25 <container>        # 137 = SIGKILL/OOM; KeyboardInterrupt = killed at startup
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:<port>/health
```

`docker ps -a` alone settles most of these in one line; `docker events` distinguishes "never
started here" from "started and died", which is the difference between a wrong host and a crash.

For anything that embeds or summarizes, prove the **tail** is represented, not that the call
returned 200 → `scripts/probe_embed_context.py` (fixed head vs head+growing tails; cosine ≈ 1.0
means the tail is being discarded). Background: `references/embedding-and-store-context-budgets.md`.

### A committed fix is not a deployed fix

Before concluding a fix "did not work", check whether the process is running it. Measured
2026-12-31: cipher's 3000-token chunking was committed (`6ea2cb7c`, 17 tests green) and the live
endpoint still returned the exact `exceed_context_size_error` it fixes — because
`docker inspect pmoves-cipher-api-1` showed `created=2026-12-22`, nine days older than the commit,
and `embedding-chunking.ts` did not exist under `/app` at all.

```bash
docker inspect <container> --format '{{.Config.Image}} {{.Created}}'   # when the artifact was built
git -C <repo>/<sub> log -1 --format='%h %ci %s'                         # when the fix landed
docker exec <c> sh -c 'grep -rl "<new-symbol>" /app --include=*.js'    # is it IN the artifact
```

For TypeScript/Python services, grep the **built** path (`/app/dist/…`), not the source tree inside
the image — they are separate, and only one of them executes. Rebuild needs
`build <svc>` + `up -d --force-recreate --no-deps <svc>`; a plain `restart` reuses the old layer.
If the rebuild is denied, that is a hard stop — report the timestamp, the command and the split
(*"code landed and is tested; the service runs an image from before it"*), and do **not** `docker
cp` the fix into the running container: the next recreate silently reverts it, which is worse than
a stale image because it looks fixed.

### `/healthz` is not a capability check

Measured 2026-12-31: `pmoves-clip-embed-1` and `pmoves-clap-embed-1` both answered
`/healthz` → 200 and reported `Up 2 days (healthy)` while **every** `/embed/image` and
`/embed/audio` call returned HTTP 500. The health endpoint never touches the model, so it
cannot see absent weights, an unmounted cache, a missing CA bundle, or code/API drift.

A service that returns vectors is verified only by **a real payload returning the expected
dimension**. Generate the fixtures rather than hunting for sample files:

```bash
ffmpeg -y -loglevel error -f lavfi -i color=c=blue:s=224x224 -frames:v 1 /tmp/probe.png
ffmpeg -y -loglevel error -f lavfi -i "sine=frequency=440:duration=3" -ar 48000 /tmp/probe.wav
```

→ `scripts/probe_multimodal_endpoints.py` runs the matrix (text / image / audio) and asserts
dims, with an exit-code contract. Full ladder, tells and fixes:
`references/service-health-vs-capability.md`.

### Expect the first fix to reveal the next one

Containerised embedders fail in layers, and each layer's error message tells you where you
are. The 2026-12-31 chain, in the order it surfaced after each repair:

| tell | layer |
|---|---|
| `Can't load the model … pytorch_model.bin` | weights absent from the cache |
| same error again after seeding a volume | volume name mismatch — compose prefixes the project (`pmoves_x` vs `pmoves-x`), so an empty volume got mounted |
| `Is a directory` / `Permission denied` on the cache | hardened non-root container vs root-owned volume contents |
| `SSL: CERTIFICATE_VERIFY_FAILED` | image ships no CA bundle → pull weights host-side, set `HF_HUB_OFFLINE=1` |
| `ConnectionRefused` to a *localhost* URL, port answers `000` | host-side env (`NATS_URL=…@localhost`) leaked into the container |
| `'BaseModelOutputWithPooling' object has no attribute 'detach'` | library API drift, not infrastructure |

Two habits that make this cheap: re-probe after **every** single change (do not batch fixes
and then interpret one error), and prefer `docker exec -i <c> python3 - < script.py` over
`docker cp` + run — a copied file lands root-owned in `/tmp` and the non-root container gets
`Permission denied`.

## Step 7 — relocate large data off the root disk (the 67G hf-cache pattern)

Root is chronically at 93–94% on this node, so "move the cache" is a recurring ask. Most of the
answer already exists; check before inventing a path.

- **The archive drive is the convention.** `/dev/sda` (3.6T ext4) mounts at
  `/media/powerfulmoves/pmoves-archive` and already holds `ollama/` (212G), `models/agentjev`
  (1.1G), `comfyui-h3-models/`, `uv-cache/`, `juicefs-*`. Model-ish data goes under `models/<name>/`.
- **The override already exists.** `docker-compose.gpu.yml` uses
  `${VLLM_HF_CACHE_DIR:-./data/vllm/hf-cache}`; `models_sync.py` writes env override files by
  design. Set the value in `pmoves/.env.local` — do not patch compose.
- **Check the ignore rule before the copy:** `git check-ignore -v <path>`. A 71G directory that is
  not ignored is one `git add -A` from disaster.
- **Copy:** `rsync -aH --no-inc-recursive --info=stats2 <src>/ <dst>/` (measured 917 MB/s, 71G in
  77s on sda).
- **Root-owned stragglers:** HuggingFace writes some cache/tree metadata as `root` (`-rw-------`).
  rsync reports `Permission denied (13)` and exits 23 while everything else transferred. Copy the
  single file with `sudo -n cp -p` if passwordless sudo exists — it is regenerable cache metadata,
  not a weight.
- **Verify parity** with `scripts/verify-dir-migration.py` (paths, sizes, symlinks; reports
  missing/extra/size-mismatch). Byte totals must differ by exactly the sum of the skipped files —
  "roughly the same size" is not verification.
- **Do not trust `fuser -m <dir>`.** With `-m` it lists every process using the *mount point*, so
  on this node it prints ~200 unrelated PIDs and reads as "everything has it open". Use
  `lsof +D <dir>`, or simply confirm the consuming service is stopped (`docker ps -a`).
- **Order of operations:** copy → verify → env override → gitignore → remove source (optionally
  `ln -s` the old path for anything not reading the env var).
- **Report the split.** "Copy verified, source removal awaiting approval" is a legitimate end
  state. Never report reclaimed space until `df -h /` confirms it — a denied `rm` leaves the data
  in two places and the disk unchanged.

## Step 8 — provision a vector-store collection someone will actually use

Only reach for this after Step 6 proved the embedder returns the right dimension: a collection
is the other half of the contract, and the two fail independently. Conventions measured in
this estate, plus the full schema/index/tuning review:
`references/qdrant-collection-conventions.md`.

- **One collection per model.** `pmoves_cipher_memory` (2560 named `dense` + `bm25`),
  `pmoves_chunks_qwen3` (2560 flat), and 768/512 for CLIP/CLAP. A dense size is fixed at
  creation and cannot be widened, so 768 and 512 physically cannot share a 2560-d collection.
- **Named vectors *within* a collection, separate collections *across* models.** `dense`+`bm25`
  coexist because both describe the same text. Do not put CLIP and CLAP as named vectors on one
  point — that asserts a point is both an image and a sound, which no caller believes.
- **No `bm25` for media.** `qdrant/bm25` tokenises the document text you send; an audio window
  is not text. CLIP's text tower returns a dense vector, which belongs in the CLIP collection.
- **Payload indexes are never automatic, and their absence is a defect, not tuning.** Every
  collection here had zero while `embedding.ts::search/deleteVector` build a payload filter on
  `agentId`/`memoryId` on every call — a full payload scan per query, invisible at 112 points.
  Create them inside the provisioner, not later.
- **A provisioner needs a Make target AND an init container or it will never run.** The
  sibling script's own post-mortem says exactly that about `provision_qdrant_pmoves_chunks_qwen3.py`.
- **Provisioner shape:** idempotent (second run = `matches`, exit 0), exit-code contract
  0 ok / 1 auth-or-network / 2 schema mismatch (never auto-drop) / 3 unexpected, and a
  `--self-test` that upserts a **synthetic unit vector**, queries it back, deletes by payload
  filter. Synthetic is the point: it proves the collection accepts what the writer sends, on a
  node whose embedder happens to be down.
- **Snapshots must not live on the source disk.** Default `snapshots_path` sits under
  `/qdrant/storage`, i.e. the same 88%-full root as the live data.

## Working style this operator expects

- Dense multi-item shorthand arrives as one message; approvals come back as
  `approved ok to proceed`. Answer with **numbered items** that mirror their numbering, and
  state which are already decided vs. still open.
- They attend several concurrent sessions and **frequently do not answer a clarify prompt**.
  After one timeout, pick the recommended option, act, and report the state — do not stall
  and do not ask again. (This session: two clarifies timed out; the productive move was to
  proceed and narrate.)
- Distinguish **claim from measurement**, explicitly, in prose. Their reviews hinge on it:
  "that is a claim, not a measurement" is the correction you will get if you blur them.
- **Verify an operator premise before building on it, then record the retraction in the doc.**
  "we forked qdrant and should review its settings" was false — 700 repos (12 private) had no
  name matching `qdrant`, `.gitmodules`/`note.md`/the fold-in plan had zero mentions, and the
  container was stock `qdrant/qdrant:v1.16.0` by tag. The line that read like a fork described
  *cipher's* Qdrant integration. Say the correction in the artifact, not just in chat, and say
  what it changes ("no upstream to rebase, so the durable form is config + digest pin").
  Never silently review settings *for a fork that does not exist*.
- **Never interpolate a secret into a shell one-liner.** `curl -H "api-key: $KEY"` gets the
  value redacted mid-command, which deletes characters and quoting and fails as a *syntax
  error* that has nothing to do with the task. Instead: write it to a `umask 077` file and read
  it inside python, run the call inside a container that already has it in its env, or assemble
  the variable name from parts when grepping for it. Report key **length**, never the value.
- `gh repo list --limit N` silently caps at 300. To answer "does this repo exist", paginate
  `gh api "users/ORG/repos?per_page=100&page=N"` and say how many you actually listed —
  300 vs 697 is the difference between "not found" and "not looked at".
- Plain terminal text, ASCII section rules, absolute paths. No markdown tables in chat.
- Never retry a denied command by another route. Stop, report exact state, list the
  verification commands for them to approve.
- No merges, pushes, table drops, or live-service changes without separate approval. Commits
  inside a lane worktree are fine when explicitly approved.

## Support files

- `references/cipher-identity-binding.md` — agentId spelling, 403 semantics, mint path, scopes, exit codes.
- `references/lane-worktree-rebase.md` — full 3-way recipe, real conflict resolutions, verification.
- `references/chit-trail-signing.md` — sign-trail, key resolution (incl. the files it does NOT read), the glyph check, attestation recording.
- `references/session-resume-reconstruction.md` — saved-transcript parsing, probe set, compacted-task-list recovery.
- `references/embedding-and-store-context-budgets.md` — 8k context ceilings, silent truncation vs
  hard 400, where cipher embeds, the Pmoves-cipher TDD contract, and the fix shape.
- `references/service-health-vs-capability.md` — "healthy" vs "works": real-payload probes, the
  layered-defect ladder, compose volume-name pinning, non-root volume permissions, host-env leaks,
  recovering the Makefile's `DC` invocation, and the secret-redaction shell trap.
- `references/launcher-config-drift.md` — why `crush-pmoves` changes your model without asking
  (live `_fetch_ollama_models()` + roster order + name heuristic), the safe way to inspect
  `crush.json`, the record/honour/stable-order fix shape, and the companion diagnostic for "the
  running image predates the committed fix". Read before blaming a fix or a setting that "did not
  take".
- `references/transformers-embedder-api-drift.md` — CLIP/CLAP on transformers 5.x: ModelOutput vs
  tensor, already-projected `pooler_output`, `audios`→`audio`, and the wrong-space trap.
- `references/qdrant-collection-conventions.md` — per-model collections vs named vectors, the
  payload-index gap, provisioner contract, snapshot placement, and what the live store actually is.
- `scripts/resume_last_session.py` — parse the newest saved transcript; prints user messages + tail + preserved task list.
- `scripts/probe_embed_context.py` — measures whether an embed endpoint errors or silently
  truncates, and at what size (exit 0 clean / 1 truncation / 2 error).
- `scripts/verify-dir-migration.py` — path/size/symlink parity check after a big `rsync`
  (`python3 verify-dir-migration.py <src> <dst>`; exit 0 perfect, 1 differences). Use it before
  deleting a source tree — it is what catches the 6 KB root-owned straggler.
- `scripts/probe_multimodal_endpoints.py` — generates a PNG and a 48 kHz WAV with ffmpeg, then
  probes CLIP/CLAP (and optionally a text embedder) asserting the returned dimension. Exit 0 all
  good / 1 dimension mismatch / 2 unreachable. This is the check that `/healthz` cannot do.
