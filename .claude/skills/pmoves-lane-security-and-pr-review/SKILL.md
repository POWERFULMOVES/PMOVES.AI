---
name: pmoves-lane-security-and-pr-review
description: Move uncommitted PMOVES.AI lane work off a shared/foreign branch onto its own branch without deleting other lanes' identity registrations, satisfy the Village Rule (claim + register row + known road), and open a PR that passes the review gate (checks green, threads addressed, learnings verified). Use when lane edits sit on someone else's branch, when files shared across lanes are dirty, when opening or reviewing a PMOVES.AI PR, or when a fold/identity claim needs to be made durable, before diagnosing a model-limit / embedding-chunking / model-registry question (see references/pmoves-config-authority-chain.md), before handing the operator a decisions-needed list, before any claim that a file or tool does not exist, and before changing code inside a PMOVES fork (TDD, lint, commit hook, submodule gitlink), or when a service reads healthy but fails / a tool's model changed itself — references/ carries the detail.
---

# PMOVES.AI — lane security, register discipline, PR review gate

## Session start — before anything else

```bash
make -C pmoves cipher-identity AGENT=<your-agent-id>
# expect:  signing card yes · cipher mode per-agent · writes land as <agent-id>
```

Run this **first**, not last. On 2026-12-31 a full session of embedding, Qdrant, skills and provider
work ran with no `agent_checkpoint` because this check was never made at the top — and it would have
passed: the card was live the whole time. The capability was there; the habit was not.

Two failure modes it catches:

- `signing card: no` — the token outlives the authority that issued it. Stop and mint before writing,
  because nothing this lane produces is durable until it is signed.
- `cipher mode` not `per-agent` — writes are landing under the wrong identity, and every memory row
  you create will need a re-home later.

Close the session with a checkpoint through the same path. Remember the real ceiling: cipher bounds
**every write at 10,000 characters** (`memory-manager.ts:21`), ~2,500 tokens, so a checkpoint is a
dense summary — what was done, decided, blocked, next — plus paths to the handoffs, never a
transcript.

## When to use

- Your lane's uncommitted edits are sitting in a working tree whose branch belongs to another lane.
- You are about to "move" uncommitted work to a new branch.
- You are opening or reviewing a PR and need the merge gate.
- You are about to write a claim of absence ("X does not exist"), a fold verdict, or a doctrine record.
- You are relocating a large cache or artifact (model weights, HF cache) and must prove the copy
  before anything irreversible happens to the source.
- You are changing code **inside a fork** (`Pmoves-cipher`, `PMOVES-HiRAG`,
  `PMOVES-transcribe-and-fetch`) and have to clear its own TDD rule, lint gate and commit hook —
  see `references/fork-change-checklist.md`.

## Start here — this skill already knows most of what you are about to discover

**Load it at the start of the session, not to write the summary.** Measured cost, 2026-12-31: a
single session re-derived roughly six findings that were already written in this file (the
10,000-char `MAX_CONTENT_LENGTH` cap, the five uncapped query embeds, the launcher's
`models[0]` re-derivation, the compose volume project-prefix trap, the transformers 5.x drift,
the volume-that-isn't-mounted failure) **and** repeated five pitfalls recorded below (secret
interpolated into a one-liner, `docker exec` without `-i`, two false-absence claims from grepping
the wrong file, a pre-commit-hook "green" read). The operator noticed before the agent did:
*"hmm where are your pmoves skills context and integrations?"*

Before running any probe, check the **Support files** index at the bottom — the answer is usually
a `references/` file, and `references/embedding-input-bounding.md` plus
`references/runtime-artifact-verification.md` answer the two hardest recurring questions
("is this fix actually deployed?" and "which layer served the failing request?").

The four `scripts/` files ship **mode 644**, so invoke them through an interpreter —
`bash scripts/probe-cipher-mcp.sh`, `python3 scripts/verify-move-parity.py` — or `chmod +x` them
once. They exist so you do not hand-write JSON-RPC session handshakes or ffmpeg payloads; a
hand-rolled probe is where most of the wrong answers in this file came from.

## THE ONE RULE THAT COSTS THE MOST IF MISSED

**Never move uncommitted lane work between branches with a whole-file copy (`cp`, checkout of the file, "save as"). Use a 3-way apply.**

Why: the identity/config files that lanes edit are *shared* —
`pmoves/config/agent_signatures.yaml`, `pmoves/config/signing_identity_cards.yaml`,
`pmoves/configs/node-vocabulary.yaml`, `pmoves/docs/AGENTS/AGNOTE4482PHI.t1.md`.
`origin/main` usually already carries a *different* lane's additions to those same files. A
whole-file copy from a stale working tree silently deletes them, and nothing errors.

Worked example (2026-12-31, PMOVES-SPARK): the live tree's copies predated main's
`spark-opencode` registration. A file copy would have deleted another lane's identity — a
token with no card. `git apply --3way` surfaced it as a conflict in two files, resolved by
hand to keep both lanes.

## Procedure

### 1. Measure before moving

```bash
cd <repo>
git status --porcelain | cat                 # full list — never trust a `head -60` cut
git worktree list
git rev-list --left-right --count origin/main...HEAD   # "N<tab>M" = N on main, M on yours
git diff --stat HEAD origin/main -- <candidate files>   # non-empty => main ALSO changed them
git cat-file -e origin/main:<path> && echo "exists on main" || echo "absent on main"
```

If `git diff HEAD origin/main -- <file>` is non-empty for a file you intend to copy, you are in
3-way territory.

### 2. Create the lane worktree off main (never off the shared branch)

```bash
git worktree add -b <lane-branch> ../<repo>-<lane> origin/main
```

### 3. Apply per file, 3-way, and expect conflicts

```bash
for f in <files>; do
  n=$(echo "$f" | tr '/' '_')
  git diff HEAD -- "$f" > "/tmp/patch-$n.patch"
done
cd ../<repo>-<lane>
for p in /tmp/patch-*.patch; do git apply --3way "$p" || echo "CONFLICT: $p"; done
```

Resolve each conflict by **keeping both lanes**, then verify:

```bash
grep -rnE '^(<{7}|={7}|>{7})' <conflicted files> || echo clean
python3 -m py_compile <changed .py> && python3 -c "import yaml;yaml.safe_load(open('<changed .yaml>'))"
```

### 4. Prove you did not delete another lane's work

```bash
git add -A <paths>
git diff --cached --unified=0 | grep -E "^-[^-]" | grep -ci "<other-lane-name>"   # MUST be 0
git show :<file> | grep -c "<other-lane-symbol>"                                    # MUST be >0
git diff --cached --numstat                                                          # eyeball deletions
```

Every deleted line must be one of *your own* replaced lines. If you cannot explain a deletion,
stop.

### 5. Register: claim before shared edits, NOTE after

The register is `pmoves/docs/AGENTS/AGNOTE4482PHI.t1.md`, a `- \`<ISO-8601 Z>\` CLAIM|NOTE \`<IDENT>\` branch: \`<branch>\` · <body>` log.

- Write the CLAIM **before** editing shared files (Village Rule).
- Append your NOTE **after**, with measured evidence, TTL (48h work / 72h doctrine), and what you
  deliberately did NOT do.
- **Check chronology first.** The tail is usually ordered even when the file as a whole is not:
  `grep -oE '^- \`2026-[0-9T:-]+Z\`' file | tail -3`, then insert between neighbours instead of
  appending. Determine monotonicity before choosing insert vs append.
- **Never 3-way merge the register.** Extract only your own rows
  (`git diff HEAD -- <register> | grep -E "^\+- \`2026-"`) and filter by your ident. Other lanes'
  uncommitted rows in the same tree are not yours to commit.
- **Retractions are appended, never edited in.** The register is history, so a wrong row is not
  rewritten — you add a later `NOTE` naming the earlier timestamp, stating what was wrong and
  what is true instead (`CORRECTION to KEEL's 13:24Z NOTE…`). In the *document*, do the same
  visibly: a `RETRACTION` section that quotes the dead claim and the measurement that killed it,
  plus a commit subject that says so (`docs(...): correct the refresh — the generator exists,
  only the reader is missing`). Quietly overwriting an error destroys the only evidence that the
  check was ever run, and the next agent re-derives the same false conclusion.

### 6. PR gate — merge only when all three hold

1. **Checks green** — relevant tests/lint/build actually run, not asserted. Re-run them on the
   *committed* tree (a pre-commit hook rewrites and re-stages files).
2. **Review threads addressed** — and the reviewer surfaces are **documented**, not improvised.
   `pmoves/docs/operations/PAIR_REVIEW_RECIPROCITY.md` defines four orthogonal surfaces: peer
   agent session (any harness), automated (`chatgpt-codex-connector`, CodeRabbit), self post-fix
   re-read, and the operator as Control. Two of them are live on SPARK right now
   (`pmoves-archon-1` can drive a tool-using review pass; `pmoves-hf-agent` is a discovery feed,
   not a recommender). Do **not** name a reviewer list from memory: this skill previously said
   "crush, opencode, codex", and the operator corrected it — the `Pmoves-claude-code-*` action
   forks are an optional fifth, *CI-integrated* surface, never the process. Full topology,
   guardrail (*"on-node observations are leads, not verdicts"*) and the closeout steps:
   `references/pr-review-topology.md`.
3. **Learnings gathered and verified** — write the `*_LEARNINGS.md` / handoff artifact and cite
   the measurement commands, not the conclusions.

Push only with explicit operator approval. `git push -u origin <lane-branch>`, then open the PR
with a body that names: what was measured, what was deliberately not done, and the register row.

**Read the merge mechanics before diagnosing a stuck PR.** `MERGE_MECHANICS.md:106` —
*"BLOCKED is almost always waiting on review threads, not CI."* `PR_CLOSEOUT.md` carries the five
closeout steps; step 2 is "inspect and address review threads", not "re-run CI".

## Before you write a "decisions needed" section, read the contract docs

A `decisions needed` list that asks the operator to re-decide something the repo already decided
is worse than no list: it invites re-litigation of settled architecture and makes the whole
document suspect. On 2026-12-31 three of four proposed decisions turned out to be policy already
on disk. Read in this order first:

| read | it answers |
|---|---|
| `pmoves/config/model_nexus.yaml` | `default_execution_lane`, `execution_order`, `registry_owner`, `exemption_rules` — the lane/ownership policy |
| the migration that defines the table (`pmoves/supabase/migrations/*<topic>*.sql`) | the *purpose line* usually states the policy ("Dynamic model configuration without hardcoded values"); the columns state the schema |
| `pmoves/configs/model-suits/*.yaml` + the framework doc | per-model authored config vs generated artifact — and shows drift counts (14 of 24 carried a hand-copied value) |
| `pmoves/docs/operations/*DECISION*.md` | operator decision records already made ("Keep the current topology") |
| the generator tool's docstring (`tools/models/models_sync.py`, `tools/tz_registry_sync.py`) | who owns what: "registry = config authority", "the static file owns everything outside the marker pair" |

Then split your list honestly into **ANSWERED BY THE REPO (do not re-decide)** with the citation,
and **STILL OPEN (needs the operator)**. Only the second list goes to the operator.

**Expect a one- or two-word answer, and decode it in one line.** This operator replies
`approved`, `larger`, `general`, `both` — and an either/or question like
`larger_clap_general vs larger_clap_music` can come back as the token both share. Do not stall and
do not re-ask. State the reading, name the reversibility window, and proceed:

> taking "larger" as `laion/larger_clap_general` — the larger CLAP family, general-domain, which
> is what media/audio/video needs. If you meant the music-tuned one it is one env var before the
> pull; after the corpus is embedded it is a re-embed.

That sentence is also the whole point: on decisions with a re-embedding/rebuild tail, the cheap
thing is to say where the door closes, not to demand certainty up front.

**Consequence check:** an already-decided policy often converts a "decision" into a *finding*.
Here, `default_execution_lane: tensorzero` + `exemption_rules` meant cipher's direct
`embedOllama()` fallback was not a choice to weigh but an **undeclared exemption** — no owner, no
parity evidence — and it was the code path that silently truncated. That is the useful output,
and it only appears if you read the contract before writing the question.

**But a policy is not a verdict about the architecture.** Second operator correction, same
session: *"tensorzero may be superseded by combination of whats in note.md we have not properly
explored each repo to crystalize … the list is a dependency puzzle that we should untangle"*.

So read the contract docs to learn what is **true today**, then say so in those words. Do not
promote them to "the authority" — `model_nexus.yaml` and a decision record describe the current
lane order; they do not adjudicate between candidates nobody has read. Keep the two claims
separate:

- *"the configured lane is X, and here is what that implies for the code in front of me"* — a
  finding, provable from the file.
- *"X is the right fabric for this estate"* — a verdict, and out of scope until the candidates in
  `note.md` have been read against the layer map in `references/model-fabric-layer-map.md`.

The reason this matters practically: a tool can only supersede what occupies **its own layer**.
TensorZero owns *route* (+ claims *verify*). It owns neither *serve* nor *store* — so no vLLM,
Ollama, HF or Unsloth repo can be "superseded" by it, and it cannot be superseded by them. The
puzzle lives in the seams (route↔serve: who declares and enforces the context window;
store↔serve: which store is canonical for deployable weights), and that framing is what turns a
118-repo list into four questions.

**A fork is an integration surface, not a black box** — corrected by the operator 2026-12-31, after
this skill got it wrong: *"thats why we forked there are multiple integrations and customizations
for cipher this one is not overlay neither is hirag or many of the mem layer components"*.

An earlier version of this section said a shared limit reader "cannot be a Python module because
cipher lives in another repo and another container". That is only true of a vendored binary.
`Pmoves-cipher/src/pmoves/` (`embedding.ts`, `hirag-client.ts`, `memory-routes.ts`,
`nats-emitter.ts`, `graph.ts`) is **our** code — the fork exists so integrations live in-tree.
Three transports are legitimate, and the choice is a design decision, not a constraint:

| transport | when it wins | cost |
|---|---|---|
| source in the fork | the contract is small and changes with the fork anyway | must re-sync on upstream pulls |
| mounted generated artifact (JSON snapshot) | the consumer must not depend on a network call at startup | compose must mount it; staleness is invisible unless you stamp it |
| HTTP read of the registry API | the number must be current at runtime | hard dependency on the API being up; needs a loud `unknown` state |
| env value written by the sync tools | zero code in the consumer; the seam already exists (`embedLimits()` reads env per call) | invisible in the repo; only audit-able where compose sets it |

Pick by durability, not by repo boundary. Note the fourth row is what `models_sync.py` already
does (`--check` drift control, env override files) — so it is the cheapest *starting* point
and the weakest *final* one.

## Pitfalls that have actually bitten

- **Searching a stale worktree and generalising.** The live PMOVES.AI checkout can lag
  `origin/main` by many commits. `find`/`grep` in it returning nothing does **not** mean the file
  is absent — it means this tree does not have it. Before any claim of absence, run
  `git cat-file -e origin/main:<path>` and/or search all worktrees:
  `find ~/agent-zero -maxdepth 5 -iname "<pattern>"`. This produced a false "the plan doc does not
  exist" retraction in `REFRESH-context-limits-generated-and-hf-datasets-2026-12-31.md`.
- **Whole-file copy across branches** — see the one rule above.
- **Reverting the live tree's copies too early.** Launchers read config from the *live* working
  tree (`pm-node-identity.sh` reads `node-vocabulary.yaml`). Reverting those files to committed
  state before the lane merges breaks the running identity. Keep the live copies as a documented
  mirror and verify hashes instead.
- **Self-reported job output.** "Container up, healthy, serving X" may have been measured on
  another host. Verify locally: `docker ps -a`, `docker events --since 60m`, curl the health port.
- **Wrong path depth reads as absence.** `ls pmoves/tools/models_sync.py` → missing, but the file
  is `pmoves/tools/models/models_sync.py`. This produced the *second* false claim of the
  2026-12-31 session ("the `tensorzero.toml` citation is a dangling reference") — it was not: the
  tool exists, already `select=…,context_length,…` from the registry, and its header says
  *"registry = config authority; TensorZero is one optional lane."* An earlier version of this
  very skill recorded the false version. Before claiming a tool is missing:
  `find pmoves -name "<name>.py" -not -path '*/node_modules/*'`, not one `ls` on a guessed path.
- **Two false-absence claims in one session ⇒ treat absence as a high-cost claim.** Both came
  from measuring a single path and generalising (one stale tree, one wrong depth). The rule:
  **absence requires at least two independent checks** — a `find` over the repo *and*
  `git cat-file -e origin/main:<path>`. A claim that survives only one check is not a finding.
- **Make targets are not in `Makefile`, so `grep` cannot answer "does this target exist".** A third
  false-absence of the same session: `grep -c 'pr-closeout' pmoves/Makefile` → `0` and
  `grep -ic floos pmoves/Makefile` → `0`, which read as "the documented PR Known Roads are
  missing / the docs have drifted". Both are defined in **`pmoves/mk/preflight.mk`**, a fragment the
  Makefile includes: `pr-closeout-audit`, `pr-closeout-merge`, `pr-monitor-chit-packet`, and all
  four `floos-*` targets (`floos-status`, `floos-pr-monitor-{validate,resolve,run-dry}`). Docs and
  targets matched 1:1 — there was no drift at all, only a wrong place to look. The authoritative
  test is **resolution, not text**:

  ```bash
  make -C pmoves -n <target> >/dev/null 2>&1 && echo "resolves" || echo "NO SUCH TARGET"
  grep -rn "^<target>:" pmoves/mk/*.mk pmoves/Makefile        # where it is defined
  ```

  Generalise it: any claim of the form "the docs promise X but the repo lacks it" needs a
  resolution/import/execution test, not a grep of the one file you happened to open.
- **Do not invent a convention that already exists.** `tensorzero.toml:1886/:1934` already carry
  `# BEGIN REGISTRY-MANAGED MODELS (generated — do not hand-edit)` / `# END REGISTRY-MANAGED MODELS`,
  written by `tz_registry_sync.py` (*"the static file owns everything outside the marker pair; the
  registry owns everything inside"*). Grep for `BEGIN .*MANAGED|BEGIN GENERATED` before proposing
  your own marker pair — a second convention is a second drift source.
- **Same rule for chunkers, and the operator will name them at you.** Correction received:
  *"see transcribe and fetch chunking strat and ciphers own docs"* — meaning: the pmoves surface
  already has ceilings and splitters, align to them instead of writing a new one. Known anchors to
  check first: `langextract/providers/rule.py` (`LANGEXTRACT_MAX_CHUNK_CHARS`, 2000, explicitly
  matched to `tools/ingest_docs.py`'s `chunk_markdown/chunk_yaml/chunk_file`), and the Qdrant
  collection name `pmoves_chunks_qwen3` in `Pmoves-cipher/src/pmoves/hirag-client.ts`. **The
  transcribe/fetch splitter is now recorded** — `apply_chunking=True`,
  `chunk_token_threshold=3000`, `chunk_overlap_rate=0.1`, tiktoken `cl100k_base` with a declared
  estimate fallback; see `references/pmoves-config-authority-chain.md` § *The chunk contract* for
  the file:line citations and the three separate axes (text=tokens, media=time, transcripts=
  segments). An invented character budget is not a neutral default, it is a second convention.
- **Prefer durable over quick, and say so.** The standing instruction is *"we should review to
  build something durable."* A hardcoded number that unblocks a 400 today is a debt; the acceptable
  fix names the contract it reads from and what happens when that source is unreachable.
- **Split a move into its reversible and irreversible halves, and never bundle them.** Relocating
  a large cache is four steps with different risk: copy (safe) → verify parity (safe) → repoint
  consumers via env/compose (reversible) → delete the source (irreversible). Do the first three,
  report the exact delete command, and let the operator fire it. On 2026-12-31 a bundled
  `rm -rf && ln -s` was refused while the copy had already succeeded — the correct outcome, and
  the reason the copy was verifiable independently (246/246 files by relative path + size, one
  root-owned file recovered with `sudo cp -p`). `rsync` exiting 23 with the bulk transferred is the
  trap: check parity, never the byte total. Use `scripts/verify-move-parity.py`; note that
  `fuser -m <dir>` lists every process on the *filesystem*, not the directory — for "who holds
  this open" use `fuser <dir>` or `lsof +D <dir>`.
- **A green pre-commit run is not evidence about the commit.** `lint-staged` runs `lint:fix`
  *after* staging and re-stages the result (observed on `Pmoves-cipher` commit `6ea2cb7c`). Re-run
  tests, lint and `git status --porcelain` **on the committed tree** and report those numbers.
  Claiming "checks green" from the pre-hook run is the cheapest available falsehood.
- **Container-written directories are root-owned, and that breaks all three steps.** Docker on
  Linux writes as root into bind mounts, so a container-populated tree needs `sudo -n rm -rf` to
  delete, `sudo cp -p` for any file the copy missed, and a `chown` on the **parent** directory
  before a symlink can replace the directory. On 2026-12-31 the copy hit `rsync` exit 23 on
  root-owned blobs while moving 71 GB at 917 MB/s, the delete emitted ~150 `Permission denied`
  lines, and `ln -s` then failed on the parent. Details and exact commands:
  `references/fork-change-checklist.md` § *Container-written data directories are root-owned*.
- **A commit inside a submodule moves the parent's gitlink — and the bump belongs on the lane.**
  You will see ` M Pmoves-cipher` in the parent tree. Leave that uncommitted in the shared
  checkout (it already carries four other lanes' dirt) and commit the gitlink on the lane branch
  instead. The trap is that the lane worktree's submodule is usually a *fresh clone with its own
  object store*, so `git submodule update --init` gives you the old SHA and
  `git checkout <new-sha>` fails with "pathspec did not match". Fetch it from the local clone
  where the commit actually lives:
  `git -C <lane-wt>/<sub> fetch -q <main-checkout>/<sub> <branch> && git checkout -q FETCH_HEAD`.
  Full procedure: `references/submodule-gitlink-bump.md`.
- **"Healthy" is a claim about the process, not about the capability.** 2026-12-31:
  `pmoves-clip-embed-1` and `pmoves-clap-embed-1` both read `Up 2 days (healthy)` and answered
  `/healthz` 200 while **every** `/embed/image` and `/embed/audio` call returned 500 —
  `OSError: Can't load the model … pytorch_model.bin`. Two causes and the second is worse: the
  weights were never pulled (the HF cache held two chat models, no CLIP/CLAP), *and* neither
  service mounts a persistent weights cache (`docker-compose.yml:2173-2181` gives clap-embed
  `CLAP_MODEL_ID` and no `HF_HOME`/volume), so a lazy download would die at the next recreate
  and take the evidence with it. `/healthz` never touches the model, so it cannot see either
  failure. Probe with a real payload before believing any embedder —
  `scripts/probe-embedding-modalities.sh` generates a 224×224 PNG and a 3 s 48 kHz WAV with
  `ffmpeg` and posts them, printing the actual dimension or the error. Apply the same suspicion to
  any service whose healthcheck only asks "is the process running". **And check TLS before
  concluding "no weights":** both images also shipped no CA bundle
  (`SSL: CERTIFICATE_VERIFY_FAILED: unable to get local issuer certificate`), so `from_pretrained`
  could never have completed a download even with a mount and open egress — the network path
  *existing* is not evidence that it works. Mitigation is `HF_HUB_OFFLINE=1` plus host-side
  pre-pull; the repair is `ca-certificates` in the Dockerfile.
  **Two further traps in that same repair, both silent.** (a) `docker compose -p pmoves` prefixes
  named volumes with the project (`pmoves_multimodal-hf-cache`, *underscore*), so a hand-created
  `pmoves-multimodal-hf-cache` (*hyphen*) sits next to the **empty** one compose actually mounts —
  the container then has `HF_HOME` set, an empty `$HF_HOME/hub`, and blames a missing
  `preprocessor_config.json`. Pin it with `name:` under `volumes:`. (b) Both embedders were written
  for transformers 4.x; on 5.27.1 `get_*_features()` returns a `BaseModelOutputWithPooling` rather
  than a tensor, `self.model(**inputs)` with one modality raises
  `You have to specify input_ids`, `audios=`→`audio=` raises instead of warning, and
  `pooler_output` is *already* the projected embedding (re-projecting gives
  `mat1 and mat2 shapes cannot be multiplied (1x768 and 1024x768)` — that error is the tell that
  the space was right). Symptom→layer table, the version probe, compose-invocation discovery via
  `make -p -n`, and the "code is baked into the image, verify `/app/…` then rebuild" loop:
  `references/multimodal-embedder-repair.md`.

- **A denied command ends the investigation on that axis — hand back the exact command, not a
  substitute.** Twice on 2026-12-31 a `docker compose build` / verification command was refused
  mid-diagnosis. The correct response is not to find another route to the same effect (a different
  build invocation, a scripted equivalent) but to stop, state precisely what remains **unverified**,
  and give the operator the literal command to run. Both times that turned into an explicit
  go-ahead on the next turn (`lets rebuild cipher`) and a clean, honest status line in the
  meantime — which beats a workaround that quietly does the thing the operator declined.

- **Source fixed is not capability deployed — and the artifact that serves the failing request is
  often not the one you just rebuilt.** 2026-12-31, `spark-crush`'s Cipher Store call returned
  `400 … 147995 tokens exceeds 8192`. The chunking fix was committed, tested (17 green) and
  **nine days newer than the running container** (`docker inspect` created `2026-12-22`; the
  image's `dist/pmoves/embedding.js` was dated the same December day). Rebuilding the container
  was necessary and *still not sufficient*: the failing call never goes through that REST route.
  `src/pmoves/mcp-sse.ts:821-824` calls `memoryManager.create()` then `sidecar.embed()`
  **in-process**, bypassing the REST middleware. But before you rebuild anything on that basis,
  **read the client's transport config to learn which artifact actually serves the call**:
  `~/.config/crush/crush.json` → `mcp.pmoves-cipher = {"type":"http","url":"http://localhost:8105/mcp"}`.
  It is HTTP to the *container*, so the container image was the right artifact and the repo's
  `dist/src/app/index.cjs` (Jun 5) was a red herring — a stdio `dist/` only matters for a
  `command`-based MCP entry. `grep -A3 '"mcp"' crush.json` costs one call and decides the whole
  investigation.
  **And the 147,995 tokens could not have come from a write at all.** `POST /api/memory` *and* both
  MCP write tools are capped at **10,000 characters** by
  `src/agent/infra/memory/memory-manager.ts:21` (`MAX_CONTENT_LENGTH`, enforced at lines 56/76/93),
  which `git log -S MAX_CONTENT_LENGTH` dates to **2026-01-25** — older than the 2026-12-22 image,
  so no build could have carried a bigger write. ~2,500 tokens cannot reach an 8192 ceiling.
  The uncapped paths are the five **query** embeds: `memory-routes.ts:96` and
  `mcp-sse.ts:740,787,833,866` all call `sidecar.embed(query)` with no length validation. An
  oversized search/recall is the only remaining explanation — and capping those **was** the live
  fix, landed 2026-12-31 (`f80a9032`). The design rule worth carrying: **documents chunk and
  mean-pool; queries truncate the head in one call.** Chunking a query blurs the specificity that
  makes it retrieve anything and costs N sequential embed calls; not bounding it is the one way
  left to overflow a window. Verified against the running service: a 300,030-char query
  (~75,007 est. tokens — 9.2× the 8,192 window) returns HTTP 200 with results and logs
  `pmoves-embed: query truncated to ~3000 tokens (was ~75008); queries are bounded, not chunked`.
  TDD shape, the three-ceiling table, and the probe: `references/embedding-input-bounding.md`.
  Testing a surface the request does not traverse produces a confident wrong answer — and so does
  blaming a layer the client never speaks to. Procedure, per-layer probes and the entry-point
  trace: `references/runtime-artifact-verification.md`.
  The rule: **before claiming a fix is deployed, name the process that served the failing
  request, then grep that process's artifact for the fix.**
- **A launcher that re-derives config from a live registry will silently change it.** Operator
  report: *"crush settings were changed and running crush-pmoves did not restore what was running
  previously."* Correct about the effect, one step off about the cause — the launcher is what
  changes it. `pmoves/scripts/crush-pmoves:141` runs `make -C pmoves crush-bootstrap` on **every**
  launch, which reaches `crush_configurator.py::_fetch_ollama_models()`: it reads live
  `localhost:11434/api/tags` and assigns `large` when `parameter_size >= 30B` **or** when the name
  matches a heuristic list that includes `glm-5`, then takes the **first** match. That node
  reported 17 chat models with **ten** qualifying as large, so the pick was roster order — and
  `crush.json` had gone `qwen3-coder:30b`/`qwen3:8b` → `glm-5.4:cloud`/`glm4:9b` without anyone
  editing it. The old choice was never *recorded*, only *inferred*, so re-running the launcher
  cannot restore it. When a tool's model/config "changed by itself", check whether its bootstrap
  re-derives from an unordered source before hunting for a settings file.
  **The repair is an explicit decision plus a deterministic fallback — and they are two different
  things.** Landed 2026-12-31 in `crush_configurator.py`: `PMOVES_CRUSH_LARGE` /
  `PMOVES_CRUSH_SMALL` (`provider:model`) now win over every heuristic including TensorZero, with
  malformed/unknown-provider values falling through instead of raising (it runs in the launcher,
  where an exception means the operator gets no harness); and `_pick_for_role()` replaces
  `models[0].id` with role-aware, id-sorted selection. Pin the operator's real choice with
  `make -C pmoves env-local-set KEY=PMOVES_CRUSH_LARGE` (value `zai:glm-5.2`). **But check the
  provider surface before inventing the pin:** `pmoves/providers/zai/custom_settings.yaml` already
  carries a `glm_coding_plan` section (alongside `provider`/`models`/`prompt_style`/
  `local_fallback`) and `pmoves/docs/TAC/TAC_ZAI_PROVIDER.md` marks that SDK "DONE". The provider
  SDK is the durable home for coding-plan selection; the env var is the fallback, not the
  authority. Same rule as `model_nexus.yaml`: read what the estate already decided before adding a
  second way to say it. **Stability is not
  correctness:** unpinned, the fixed selector resolves to `deepseek-v4.1-flash:cloud` on that node
  purely because it sorts first among large-role models — deterministic, still arbitrary, and the
  pin is what records a decision. The `models[0]` defect was worse than reported too: a *small*
  model (`glm4:9b`) could occupy the "large" slot.
- **Never interpolate a secret into a shell one-liner — the value can be redacted mid-command and
  corrupt the command itself.** Observed twice in one session: `curl -H "api-key: $KEY" …` came
  back as `curl -H "api-key: *** -o …` (unbalanced quote → shell syntax error, and the `$KEY`
  never reached curl), and `grep -m1 '^QDRANT_API_KEY=…'` matched nothing because the pattern was
  rewritten too. Also: a `sed` intended to mask a key printed half of it
  (`QDRANT__SERVICE__API_KEY=ywM6wH…Xoqg`) because the pattern was written against the wrong shape.
  Working pattern — the secret never appears in a command string:

  ```bash
  umask 077; docker exec <container-with-key> printenv <VAR> > /tmp/keyfile   # or read .env.local in python
  python3 - <<'PY'
  key = open("/tmp/keyfile").read().strip()          # never echoed
  req = urllib.request.Request(url, headers={"api-key": key})
  PY
  ```

  For curl specifically, `-H @/tmp/headerfile` keeps it out of argv and out of the transcript.
  And when *reporting*, print presence and length (`key present (43 chars)`), never a prefix.
- **`docker exec` without `-i` silently swallows a heredoc.** `docker exec <c> python - <<'PY' … PY`
  returns **empty output and exit 0** — indistinguishable from "the container has no python".
  Use `docker exec -i <c> python3 - < script.py` (or `-i` with the heredoc) to run a probe inside a
  container. Same family: `docker cp` into a non-root container leaves the file root-owned in
  `/tmp` and the process hits `Permission denied`; pipe on stdin instead.
- **A submodule gitlink must point at a commit that is ON the tracked branch — pushing the feature
  branch is NOT enough.** This line used to say "push the submodule branch before the lane", which
  is necessary but understates the gate. `submodule-gitlink-gate` reads
  `submodule.<path>.branch` from `.gitmodules` (for `Pmoves-cipher`: `PMOVES.AI-Edition-Hardened`)
  and compares that branch against your gitlink through the GitHub compare API. Only
  `behind`/`identical` pass; `ahead`, `diverged` and `error` FAIL by name —
  *"gitlink <sha> is AHEAD of '<branch>' — commits not merged to the tracked branch
  (off-strategy)"*. So the order is: push the submodule feature branch → open its PR → **merge it
  into the tracked branch** → only then push the lane and open the superproject PR. A lane branch
  can look perfectly clean and still be unpushable for this reason.
  The ahead/behind numbers also lie until you prune: `origin/main` in `Pmoves-cipher` had been
  **deleted upstream**, so the stale local ref reported a nonsensical `3,153 ahead / 808 behind`
  when the branch was in fact `2 ahead, 0 behind` `PMOVES.AI-Edition-Hardened`. Run
  `git fetch --prune` and re-measure before writing any divergence claim into a PR body — and
  check `.gitmodules` for the tracked branch instead of assuming `main` still exists.
  Gate statuses, the resolution order and the closeout `EXPECTED_HEAD` step:
  `references/lane-push-readiness.md`.

## After the code lands: reconcile docs, then measure the skill set

Landing the change is not the end of the task. Three corpora describe it — the handoffs, the
living index, the skill set — and all three drift. Each has a cheap measurement; use it instead of
any doc's own status line. Full detail: `references/docs-and-skills-reconciliation.md`.

```bash
ls -1 pmoves/docs/handoffs/*.md | wc -l                 # the corpus
grep -ci handoff pmoves/docs/DOCUMENTATION_MAP.md      # was 0 of 125 — the index hid it
grep -n "Last Updated" pmoves/docs/DOCUMENTATION_MAP.md
make -C pmoves skills-parity                           # present / missing / harness-only
```

Three rules that cost the least and are skipped the most:

1. **A handoff that was overtaken gets a dated `## UPDATE`, never an edit.** Keep the dead claim
   visible and quote the measurement that killed it — the retraction is the evidence the check ran.
2. **"proposed, not applied" is a claim to verify.** `PMOVES_SKILLS_REVIEW.md` still headed a delta
   as unapplied while both keys sat at `skill-pairings.yaml:472-473` and `cli_tools.yaml:163-167`.
   Docs describing their own incompleteness are the least likely to be re-read after landing.
3. **`skills-parity` reads as three numbers, not one**: `missing` (canonical the harness cannot
   see), `harness-only` (drift the other way — `kilo` carried 24), and `(dir absent)` (harness
   never launched here, so nothing ever projected). Measured 2026-12-31: only `claude-code` saw all
   39 canonical skills; five harnesses including `crush` and `hermes-agent` missed all 39 —
   *"PARITY GAP: 234 missing placements across 6 harnesses"*. A shrinking `missing` is not progress
   if `harness-only` grows.

**The blind spot that matters for this estate:** projection targets `.hermes/skills`, but work
runs under `~/.hermes/profiles/<profile>/skills/`. A profiled Hermes therefore reports
`present 0, missing 39` no matter what, and the skills it actually loads are never counted. Never
say "Hermes has the PMOVES skills" without naming which Hermes — and a skill authored only in a
profile inherits to no other node, so it cannot be addressed by a pairing or seen by parity.

## Support files

- `references/pr-review-topology.md` — the **documented** review process:
  `PAIR_REVIEW_RECIPROCITY.md`'s four orthogonal surfaces (peer session · Codex/CodeRabbit · self ·
  operator-as-Control), the local/private passes available on a node (Archon 0.6.0 can drive a
  tool-using review pass; `hf-agent` is a discovery feed, not a recommender; Ollama/TZ never leaves
  the node), the *"leads, not verdicts"* guardrail, the 12 agent containers observed on SPARK, and
  the merge mechanics (`MERGE_MECHANICS.md:106` — blocked means review threads, not CI). Read before
  naming any reviewer or opening a PR.
- `references/model-fabric-layer-map.md` — seven-layer map (serve/route/verify/embed/fine-tune/
  execute/store) with candidate repos, measured in-tree entanglement counts, the five-question
  exploration procedure, and the five questions only the operator can answer. Read before calling
  any model-layer tool "the authority" or "superseded".
- `references/pmoves-config-authority-chain.md` — the full authority chain
  (Supabase `context_length` → `models_sync.py` → `tz_registry_sync.py` → consumers), the
  `model_nexus.yaml` policy keys, the marker convention, the embedding truncation evidence
  table, where HF already sits, and cheap re-verification commands. Read this before touching
  any model-limit, chunking, or registry question.
- `scripts/probe-embed-context-limit.py` — escalating-size probe that distinguishes a **strict
  400** (gives you the real `n_ctx`) from **silent truncation** (200 that lies). Run it before
  trusting any embedding ceiling.
- `scripts/verify-move-parity.py` — compares a source tree to its copy by relative path + size,
  and only offers the delete when parity is exact. Run it after any large relocation (model
  weights, HF caches, artifacts) and before you `rm -rf` the original.
- `references/fork-change-checklist.md` — landing a code change inside a fork: the mandatory TDD
  loop, the strict lint set and how to disable a rule *with a reason*, `npm run typecheck`, the
  post-commit-hook re-verification, the submodule-gitlink rule, the root-owned-data-directory
  recipe, and **the exact-string editing recipe for the 6,500-line compose file** (when the patch
  tool reports "3 matches" for an anchor that grep says occurs once, stop nudging and assert).
  Read before touching code in `Pmoves-cipher`, `PMOVES-HiRAG` or `PMOVES-transcribe-and-fetch`, or
  before editing `docker-compose.yml` in either tree.
- `references/embedding-modalities-and-roster.md` — the three parallel ingestion paths, the
  per-modality model/dimension table (text 2560 · CLIP 768 · CLAP 512), why those dimensions cannot
  share one Qdrant collection, the fill plan for a modality whose service is "healthy" but unfilled,
  and the PR-review repo shortlist strategy (37 named → 6 to read first). Read before adding,
  changing or debugging any embedder or ingest path.
- `references/embedding-input-bounding.md` — **documents chunk and mean-pool; queries truncate the
  head in one call.** The three ceilings in binding order (10,000-char write cap · 3,000-token
  chunk/truncate budget · 8,192-token backend), why chunking a query is wrong rather than merely
  slower, the five unbound query call sites and their rewire, the TDD assertions that catch the
  defect class (`calls.length === 1`, `countTokens(input) <= budget`), and the live probe result
  (300,030-char query → 200 + `query truncated to ~3000 tokens`). Read before touching any
  embedder input path or claiming an embedding fix is deployed.
- `scripts/probe-embedding-modalities.sh` — generates a PNG and a WAV with `ffmpeg`, posts them to
  the image/audio/text embedders, and reports the real dimension or the error. The only honest way
  to answer "does this embedder work?".
- `references/multimodal-embedder-repair.md` — taking an embedder from `healthy` + every call 500
  to verified 768-d / 512-d: the **symptom→layer table** (weights vs mount vs TLS vs code vs env all
  look different), transformers 5.x drift and its gives-away error strings, the compose volume
  project-prefix trap and `name:` pin, discovering the sanctioned compose invocation with
  `make -p -n`, a host-side env value leaking into a container (`localhost` inside a container),
  and the rebuild loop. Read this the moment an embedder answers `/healthz` and nothing else.
- `references/submodule-gitlink-bump.md` — moving a submodule commit from a shared checkout onto a
  lane branch when the lane worktree's submodule is a fresh clone with its own object store, **and
  then shipping it**: the `ahead ⇒ FAIL ⇒ merge the submodule PR first` ordering, plus the dead-ref
  trap (`git fetch --prune` deleted a non-existent `origin/main`; the branch then measured 2 ahead
  instead of 3,153).
- `references/docs-and-skills-reconciliation.md` — bringing the three drifting corpora level after
  the work lands: the living index that indexed **0 of 125** handoffs, dated `## UPDATE` blocks
  instead of edits, verifying a doc's own "proposed, not applied" claim, and the
  `make -C pmoves skills-parity` / `skills-project` readings — including the gap the tool cannot
  see (a profiled Hermes lives outside `.hermes/skills`, so it always reads `missing 39`).
- `references/lane-push-readiness.md` — **what actually gates a lane with a submodule bump.**
  `submodule-gitlink-gate` fails a gitlink that is `ahead`/`diverged`/`error` against the branch in
  `.gitmodules` (`PMOVES.AI-Edition-Hardened` for `Pmoves-cipher`), so the submodule PR must be
  **merged** before the lane can be pushed — a pushed feature branch is not enough. Also carries the
  stale-ref trap (`origin/main` deleted upstream produced a nonsense `3,153 ahead / 808 behind`),
  the five-step resolution order, and the closeout `EXPECTED_HEAD` step. Read before saying "the
  lane is ready to push".
- `references/runtime-artifact-verification.md` — **the thing that runs is not the thing you
  edited.** The three artifact layers (container image · in-process MCP server `dist/` · the REST
  route you were testing) *and the step before all of them: read the client's MCP entry to see which
  layer it actually speaks to* — `type: "http"` means the container answers and no repo `dist/` is
  in the path. Carries the 10,000-**character** `MAX_CONTENT_LENGTH` cap
  (`memory-manager.ts:21`, dated 2026-01-25, so it predates the images and no write path can
  explain an 8192-token overflow), the five uncapped **query** embeds that are the real target, the
  landed `PMOVES_CRUSH_LARGE`/`_pick_for_role` launcher repair and why *stability is not
  correctness*, the `Z_AI_API_KEY` → `ZAI_API_KEY` bridge, the `PMOVES-registry` ACP entry shape, and
  the in-container probe patterns (`docker exec -i … python3 - < script.py`; never `docker cp` into a
  non-root container). Read before claiming any fix is live, and before diagnosing "the
  model/config changed by itself".
- `scripts/probe-cipher-mcp.sh` — drives cipher's **real** MCP transport (streamable HTTP JSON-RPC,
  SSE parsing, session header) rather than the REST route the client never uses; reports `too_big`
  vs `exceed_context_size_error` vs `embedded: true`. Run it before concluding anything about a
  cipher store/recall limit.

## Sessions are capped where you would least expect: 10,000 characters, not 8,192 tokens

Cipher's `memoryManager` bounds *every* write at `MAX_CONTENT_LENGTH = 10_000` **characters**
(`src/agent/infra/memory/memory-manager.ts:21`), so a session checkpoint — the artifact written at
the end of every session — has a hard ~2,500-token budget. A long session pasted as a transcript
fails with `{"code":"too_big","maximum":10000,... "path":["content"]}`; the embedding window is
never the binding constraint. Practical rules:

- Write the checkpoint as a dense summary (what was done / decided / blocked / next), never a log.
  If it does not fit in 10k characters, it is not a checkpoint, it is a handoff document — those go
  in `pmoves/docs/handoffs/` and get cited by path in the checkpoint.
- A successful save returns `{"embedded": true, "status": "checkpoint_saved", "id": ...}`.
  `embedded` is the field to read: the vector path can fail while the call still looks fine, so
  verify `embedded: true` rather than the absence of an error.

## Verification commands (copy/paste)

```bash
# lane is clean and on its own branch
git -C <lane-wt> status --porcelain | wc -l
git -C <lane-wt> log --oneline origin/main..HEAD

# live identity still resolves after all of it
make -C pmoves cipher-identity AGENT=<agent-id>     # expect: mode per-agent / writes land as <agent-id>

# CHIT signature is real and the registry actually loaded
#   glyph != ◆ and colour != #7C3AED, else sign_trail.py's yaml import silently fell back
python3 pmoves/tools/sign_trail.py --agent-id <agent-id> --summary "..." --phase "Phase H"
```
