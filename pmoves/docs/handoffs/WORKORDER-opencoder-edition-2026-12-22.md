# WORKORDER — the PMOVES OpenCode edition (OPeN-CoDeR): map, model suit, A0 overlay road, slice A, sequence

**Author:** delivery subagent (OpenCode, `zai-coding-plan/glm-5.4`) · 2026-12-22 · node `PMOVES-SPARK` (GB10, 128 GB unified)
**Status:** OPEN — one operator act only: the approval, from DARKXSIDE's room (§6.2, step 10). Everything else is an agent act through a named road.
**Revised 2026-12-22 — operator decision, which overrides the first verdict:** PMOVES-OPeN-CoDeR is **not** a pin and a bookmark. It becomes a full fork seated as a submodule, the way `PMOVES-Agent-Zero` is, and **a PMOVES build of OpenCode from that fork** is what runs on the node and ships in the PMOVES OS stack. The earlier verdict is kept in §1.4 marked superseded; §0, §1.2–§1.6, the map's first row and §6 are rewritten to match.
**Corrected 2026-12-22 (operator):** the finding "no PMOVES OS stack manifest exists" was wrong — it stopped at the PMOVES.AI tree. The manifests live in three sibling repositories (§1.6, cited by repo and path). With them: the dependency order of the lane (§1.5 c), the standalone-or-mesh split (§1.5 b) and a third cut of §6.
**Scope:** `note.md` (72 unique URLs: 65 POWERFULMOVES repos + OpenCode plugin/SDK docs, NVIDIA's Spark vLLM pages, LM Studio) — treated as the whole scope; **PMOVES-OPeN-CoDeR at the center.**
**Inputs read, not redone:** `roster-check.md`, `g1-opencode-harness.md`, `g2-vllm-inference.md`, `g3-services-platform.md`, `PLAN.md` (all in `/tmp/opencode/opencode-agint/`).
**Mode:** read-only everywhere except this file. Measured today: `gh api` reads, `GET /api/{version,tags,ps}` on both Ollama daemons, `git show`/`git grep` on `origin/main`, one `opencode --version`, one read-only `docker ps`. No stash, no state-changing docker or make, no env file opened, no secret printed, no other worktree edited, **no register row written** (by brief), `sign-trail` not run (state-changing make — for the lane owner).

---

## 0. The answer in brief

- **The edition is a PMOVES build plus an in-repo overlay.** It runs a **PMOVES build of OpenCode from the fork** `PMOVES-OPeN-CoDeR` (branch `PMOVES.AI-Edition-Hardened`, seated as a submodule like `PMOVES-Agent-Zero`) and adds, inside PMOVES.AI, the overlay that needs no fork code: the `opencode-pmoves` launcher, `.opencode/opencode.jsonc`, `.opencode/agents/{delivery,control,memory}.md`, the skills projected from `skills/PMOVES-skills`, and the model suits. PRs #3588 and #3646 already draft the overlay (§1.3 names the deltas).
- **Fork verdict — superseded 2026-12-22.** The first verdict (pin and a bookmark) is withdrawn by the operator's decision. The fork becomes a full fork: hardened branch, PMOVES code on it, gitlink promotion, PMOVES build, PMOVES OS membership (§1.4, §1.5).
- **The fork road (§1.5):** cut `PMOVES.AI-Edition-Hardened` at the latest release `v2.6.6`; land on it the PMOVES plugin, the build stamp, the image Dockerfile, `PMOVES.AI_INTEGRATION.md` **and the PMOVES config overlay** — providers, permissions, Three-Body agents, default suits — because *config is on the submodule*; keep in PMOVES.AI only the wiring that joins the component to the mesh; seat the submodule in one PR that mirrors A0's; publish through the existing GHCR make road; switch the node in three reversible layers.
- **PMOVES OS (§1.6) — corrected.** The stack manifest is not in PMOVES.AI; it is in the sibling repos: `POWERFULMOVES/PMOVES-omarchy` (`install/omarchy-base.packages`, `default/omarchy/omarchy-menu.jsonc`, `config/`), `POWERFULMOVES/Pmoves-gos-platform_manifest` (`config.yml` → the generated `default.xml`, 1062 projects) and `POWERFULMOVES/PMOVES-cloudflare-os` (`pnpm-workspace.yaml`, 38 packages). **Omarchy already ships OpenCode** — a lazy launcher, `config/opencode/opencode.json` and the menu row `setup.default.agent.opencode`.
- **Dependency order (§1.5 c):** OPeN-CoDeR first (the root; nothing in the roster precedes it), then CRuSH — the precedent, already a submodule with PMOVES commits — then CyPHeR, models.dev, the toolchain inside the build, the provider shape, the OS-seat clients and the vLLM set.
- **Model suit:** PR #3646's choice holds against the evidence — `qwen3-coder:30b` interactive default, `nemotron-3-super` offline — plus `qwen3:30b-a3b` as utility (the only tag on *both* Ollama daemons) and `qwen3:8b` as the small model. Every chat candidate's fit is **unmeasured** (§3).
- **A0: the operator's earlier premise did not hold as stated.** The fork's 61 commits are not additive config: 24 files are new, 18 edit upstream files in place, and upstream v2.16 still lacks three of those patches. The PMOVES layer is baked into an image, not mounted. §4.5 states both roads and recommends the thin overlay image; it stands as written, and notes that the OpenCode decision pulls the other way (§4.5).
- **Slice A:** validate in the lane's own worktree, commit the 7 applied items as 5 concern-split commits, rebase (15 behind), open one PR that names the 12 descoped items (§5).
- **Sequence:** 9 non-mutating steps, 1 approval, 15 mutating agent acts, each citing the approval and naming its make target or skill, **starting with OPeN-CoDeR and the fold-ins in dependency order** (§6). Rule conflicts are stated rather than relabelled (§6.4).

---

## 1. The center — the PMOVES OpenCode edition as an overlay

### 1.1 Facts measured (2026-12-22)

| Fact | Measurement |
|---|---|
| Fork `POWERFULMOVES/PMOVES-OPeN-CoDeR` | default branch `dev`; `dev...anomalyco:dev` = **0 ahead / 131 behind** (it was −10 at the roster scan, 2026-12-21 21:30 UTC); 919,411 KB; branches `dev`, `codex-mini`, `dontlook` (the last two are upstream-era, not PMOVES); 0 PMOVES commits |
| Fork shape | default branch `dev` at `2078fb6c2a5d`; branches `dev`, `codex-mini`, `dontlook` — **no `PMOVES.AI-Edition-Hardened`**; a Bun monorepo (`bun@1.4.4`; `packages/cli` = `@opencode/cli` 2.6.6, `build` = `bun run script/build.ts`, upstream's own `pack:docker` multi-arch script). Upstream's default branch is `dev`; latest release `v2.6.6` = `bd15a6c20e7f…` (25 assets incl. `opencode-linux-arm64`); upstream `dev` is 673 commits past it |
| Fork in the tree | not in `.gitmodules`, no clone on this node, referenced by nothing in `pmoves/configs`, `pmoves/config`, `deploy/provision` |
| Binary on this node | `opencode v2.6.5` at `~/.opencode/bin/opencode` — the path the **upstream** installer writes; 0 `powerfulmoves` strings (roster-check L99) |
| Upstream | latest release `v2.6.6` (2026-12-20) |
| Other pins | ACP registry `PMOVES-registry/opencode/agent.json` pins `v1.18.31`; `pmoves/configs/cli_tools.yaml` `host_clis.opencode` installs upstream **unpinned** |
| Project overlay today | no `.opencode/` on `origin/main`. Open: **#3588** (`feat/register-spark-opencode-identity`, 38 files: identity `spark-opencode`, the `opencode-pmoves` launcher family) and **#3646** (stacked on #3588, 22 files: V2 bootstrap check, V2 MCP shape, TensorZero provider, local suit, Three-Body agents) |
| Forks wired into OpenCode on this node | **zero** (roster-check §"Wired") |

### 1.2 What the edition IS

| Part | What runs / what PMOVES adds | Carrier | Status |
|---|---|---|---|
| **The binary** | **a PMOVES build of OpenCode from the fork** `PMOVES-OPeN-CoDeR` at its promoted hardened commit (operator decision 2026-12-22); until it ships, the node runs upstream v2.6.5 | the gitlink; `OPENCODE_IMAGE`; `pmoves/configs/cli_tools.yaml` `host_clis.opencode`; ACP registry pin | **ordered, not built** (§1.5) |
| **The launcher** | `opencode-pmoves` binds node identity (`spark-opencode`, signs as `PMOVES-SPARK-OPENCODE`) and the per-agent cipher token through `pm-cipher-token-bind.sh` | `deploy/provision/opencode-pmoves{,-spark}.{sh,ps1,cmd}` + installers | PR #3588 (open) |
| **The config overlay** | built-in `ollama` provider + `providers.tensorzero` (`/openai/v1`), the model pin, `mcp.servers.*` in the V2 shape — **on the fork's branch**, installed as the build's default config (standalone); PMOVES.AI keeps only the mesh joins | the fork's branch; PR #3646 is the seed | **moves onto the submodule** (§1.5 b) |
| **Three-Body** | `.opencode/agents/{delivery,control,memory}.md` with the denials each body carries — on the fork's branch, so governance exists without the mesh | the fork's branch; PR #3646 is the seed | **moves onto the submodule** |
| **Skills** | sourced from `skills/PMOVES-skills` (its own submodule — a separate component); the fork's overlay carries only the **discovery entries**, so the build runs without it | `skills:` entries on the fork; the source gitlink in PMOVES.AI | **delta** — #3646 deliberately adds none |
| **Model suits** | `qwen3-coder-30b` (interactive default), `nemotron-3-super` (offline), agent profile `opencode_spark.yaml` | `pmoves/configs/model-suits/`, `pmoves/configs/agent-profiles/` | PR #3646 (open); fit unmeasured |
| **Known Roads** | the damage-control table as `permissions` deny/ask on `shell` — on the fork's branch | the fork's config overlay | **delta** — #3646 carries no `permissions` key; it moves onto the submodule |
| **The plugin** | identity context in a bare session, `shell.create.before` redirect to Make targets, `/claim` and `/release`, push | **in the fork**, on `PMOVES.AI-Edition-Hardened`, shipped inside the build (§1.5 b) | **delta** — none exists (0 `@opencode/plugin` matches in PMOVES.AI) |

Two layers under the standalone-or-mesh principle (§1.5 b): the **fork** carries what makes the component run on its own — code *and* config; **PMOVES.AI** carries only the wiring that joins it to the mesh. Upstream code is still not edited in place — the fork's hardened branch adds to the upstream tree, and fork-sync keeps it current (§1.5).

### 1.3 Deltas against PR #3646 (and #3588) — build on them, do not redo them

| # | Delta | Evidence | Where it lands |
|---|---|---|---|
| D-a | **Pin the binary — now the gitlink.** `cli_tools.yaml` installs upstream unpinned; the ACP pin is a major version behind (`v1.18.31` vs v2.6.5) | G1 §0; `opencode --version` today | the seat PR (§1.5 c) + a PR in `PMOVES-registry` |
| D-b | **Permissions / Known Roads** are absent from `.opencode/opencode.jsonc` (top-level keys are `$schema`, `model`, `providers`, `mcp` only) | `git show a01a0d541:.opencode/opencode.jsonc` | lane `feat/opencode-permissions-known-roads`, stacked on #3646 |
| D-c | **Skills projection** is named but not done; it waits on the seat path from `feat/skills-constellation-root-fold` | #3646 body ("Where OpenCode skills install") | after the skills fold lane |
| D-d | **The model pin is repo-wide**: V2 has no per-node switch, so non-SPARK nodes fall back to the newest available model | #3646 body ("Only the operator can do", last bullet) | decide with the pins lane: keep repo-wide, or move behind a launcher-set variable |
| D-e | **The compose Ollama daemon is invisible to OpenCode.** The built-in `ollama` provider auto-discovers `127.0.0.1:11434` (the HOST daemon); `qwen3-coder-next:latest` lives only on the compose daemon (`:11435`) | §3 measurements | either a second provider entry, or leave that tag to the a0-spark lane (PR #3645) — recommended |
| D-f | **`{env:NAME}` inside `mcp.servers[].url` is unverified**; the `agent-zero` entry depends on it | #3646 "Left behind" | read-only check in the pins lane |
| D-g | **Every chat candidate is `fit_verdict: unmeasured`** | #3646 body | the measurement step (§6.3, step 17) |
| D-h | `pmoves/tools/bootstrap_opencode.py` may still write the V1 shape; the claws V1 reference files are not regenerated; `agent-zero` there still points at `:8080/mcp` | PLAN §7 | follow-up inside #3646's lane, not this sequence |
| D-i | The OpenCode harness doc has no row in `AGENTS.md`'s doc table | #3646 "Disclosures" | **not schedulable** — see rule conflict R1 |
| D-j | **#3646's project config is in the wrong place under the standalone-or-mesh rule.** Its provider block, model pin and agents belong on the fork's branch; PMOVES.AI should keep only the mesh joins | §1.5 b; `git show a01a0d541:.opencode/opencode.jsonc` | #3646 lands as written (it is the seed); a follow-up PR reduces the project config to the mesh joins once the fork carries the overlay |

### 1.4 Fork verdict — SUPERSEDED 2026-12-22 by operator decision

**The decision (operator, 2026-12-22):** *"will be full submodule like a0; time for OpenCode to get its shine and PMOVES; plus we are prepping for PMOVES os and this will be part of the stack."* PMOVES-OPeN-CoDeR becomes a full fork seated as a submodule, carrying PMOVES work on the fleet's hardened branch, promoted as a gitlink; a PMOVES build from it is what runs on the node and ships in the PMOVES OS stack. §1.5 is the road.

**The first verdict, kept for the record — superseded:**

**A patch series? No.** There is nothing to merge: 0 PMOVES commits, and no PMOVES seam needs upstream code (plugins, providers, MCP, skills, agents and permissions are all config or plugin-package surfaces — G1 §0).
**A plugin package? Not this repo.** If PMOVES needs code, it is a new PMOVES-owned plugin repo (or an in-tree local-dir plugin), referenced the way OpenCode already supports (`plugins: ["github:POWERFULMOVES/<repo>#<tag-or-sha>"]`), with no gitlink.
**A pin and a bookmark? Yes — that is all it is good for.** An 879 MB monorepo gitlink buys nothing; the fleet already records the binary where it records pins.

**Recommendation (superseded):** keep the fork as **pin + bookmark**. Record the edition's validated upstream version in `cli_tools.yaml` and the ACP registry (D-a); optionally give the fork a `PMOVES.AI-Edition-Hardened` branch pinned at that upstream SHA with zero patches, so a future patch has a seat and fork-sync stays a fast-forward. Do not build from it, do not add it as a submodule. The two stray branches (`codex-mini`, `dontlook`) should go — but there is no road for that write (R2).

---

### 1.5 The fork road — concretely (the decision, made operational)

**(a) Create the hardened branch from upstream latest.** Cut `PMOVES.AI-Edition-Hardened` at the latest **release**, `v2.6.6` — not at the `dev` tip: upstream `dev` moves about 131 commits a day and a build input cannot pin a moving tip. The fork's `dev` stays the byte-identical mirror, so fork-sync stays a fast-forward. Road: the `fleet-fork-sync` skill's manual pattern (blobless clone, pushes to fresh branches, never a force):

```bash
find /tmp/opencode/fork-opencoder -delete 2>/dev/null          # never rm -rf (guard)
git clone --filter=blob:none --no-tags https://github.com/POWERFULMOVES/PMOVES-OPeN-CoDeR.git /tmp/opencode/fork-opencoder
cd /tmp/opencode/fork-opencoder && git remote add upstream https://github.com/anomalyco/opencode.git
git fetch --filter=blob:none upstream dev refs/tags/v2.6.6:refs/tags/v2.6.6   # upstream default is dev, not main
git push origin upstream/dev:dev                               # mirror branch: clean fast-forward (fork dev is 0 ahead)
git push origin v2.6.6:refs/heads/PMOVES.AI-Edition-Hardened  # hardened = latest release
git ls-remote origin refs/heads/PMOVES.AI-Edition-Hardened    # record the full sha: it is the first gitlink
```

If the blobless push is refused for missing objects, drop `--filter=blob:none` for this first clone — the fork and its upstream share one object store on GitHub, so nothing needs to be built locally to create the branch.

**(b) The split under the standalone-or-mesh principle.** The operator's rule (2026-12-22): *"config is on submodule, and parent needs to run standalone or with mesh, like every other modular decentralized PMOVES.AI ecosystem component."* The repo says the same in its own words: every node is "a pore in the lattice — capacity-class, not expertise-lane" (root `AGENTS.md` L89); a standard agent is a guest molecule that benefits "from the framework but [is] not part of its structure" and "**does not define structure** — can be added, removed, or replaced without affecting framework integrity" (`pmoves/docs/architecture/PMOVES_MOF_ARCHITECTURE.md`, §"Standard Agents → Guest Molecules"); the seven principles include "preserve reversibility" (L306); and a standalone form already exists — "Sidecar deploy — standalone deployment on any device" (`AGENTS.md` L148). The phrase "node-agnostic activation" appears in neither file; L89 is the nearest statement.

The rule for this lane: **the fork's hardened branch carries everything that makes the component run on its own — code and config. PMOVES.AI carries only the wiring that joins it to the mesh.**

| Component | ON THE FORK'S BRANCH — self-contained, runs standalone | IN PMOVES.AI — the parent's mesh wiring | What moved |
|---|---|---|---|
| **OPeN-CoDeR** | the PMOVES plugin (identity context, Known Roads redirect, `/claim` and `/release`, push); the build stamp; the root `Dockerfile`; `PMOVES.AI_INTEGRATION.md`; **the PMOVES config overlay** — default providers (built-in `ollama`; `tensorzero` declared and env-gated), the `permissions` list that mirrors Known Roads, the Three-Body agents, the default suits and model pin, and the skills **discovery entries**. The build installs it as the default global config; the host installer writes `~/.config/opencode/`. Mesh MCP servers are declared but stay off until the mesh env is present | the gitlink and registries; the compose service, images overlay, `ports.yaml`, `AGENT_SERVICES`, `OPENCODE_IMAGE`; NATS subjects; the **mesh MCP roster values** (Cipher, NATS fleet, Hi-RAG, Agent Zero, Archon — URLs and tokens supplied by the launcher and `pmoves/.env.local`); the `opencode-pmoves` launcher family (identity + cipher token); `cli_tools.yaml` and the `opencode-host-install` target; node profiles (`opencode_spark.yaml`); the project-level `.opencode/`, reduced to the mesh joins | **onto the submodule:** providers, permissions, agents, default suits + model pin, skills discovery entries |
| **CRuSH** | already conforms: its hardened branch carries the PMOVES overlay `crush-pmoves` runs (TensorZero provider compiled in, Armor theme, launcher fixes) | gitlink `PMOVES-crush`; the `crush-pmoves` launcher; `pmoves-catwalk` | nothing |
| **CyPHeR** | already conforms: the A1-Shim, the MCP/NATS wiring and the per-agent tokens live on its hardened branch | gitlink `Pmoves-cipher`; the compose service; `cipher-token-provision` | nothing |
| **ai-SDK, sdk-provider** | a provider package that needs the gateway is mesh-only and is not folded; standalone OpenCode uses the built-in `ollama` provider | pinned npm dependencies where a PMOVES service uses them | nothing |
| **opencode-mobile, -rune, -android** | each is its own component with its own config; folded only when an OS seat needs it (§1.6) | the seats' wiring | — |
| **the vLLM set** | never a submodule: image digest and port; declared in the overlay as an env-gated provider | the registered port, the digest, `tensorzero.toml` | — |

**What this changes in PR #3646 (delta D-j):** its `.opencode/opencode.jsonc` (the TensorZero provider, the model pin) and `.opencode/agents/*` become the **seed of the fork's config overlay**; once the fork carries it, PMOVES.AI's project config keeps only the mesh joins. It also resolves delta D-d: defaults live on the build, node overrides come from the parent's profile through the launcher. The **provider is config, not code**, and no upstream file is edited in place.

**(c) Dependency order of the lane.** The stack starts with OPeN-CoDeR; each row lists what must exist before it.

| Order | Repo | Folds into | Depends on | Surface | Submodule state today |
|---|---|---|---|---|---|
| 1 | **PMOVES-OPeN-CoDeR** | the edition — the root of the lane and its build input | nothing in the roster (the upstream release `v2.6.6`; Bun) | binary + plugin | fork only: `dev`, 0 ahead / 131 behind, no hardened branch, not in `.gitmodules` |
| 2 | **PMOVES-CRuSH** | the lane's **precedent** — the hardened overlay OPeN-CoDeR's branch ports | PMOVES-CyPHeR (per-agent token); `pmoves-catwalk` (its own gitlink) | none — a peer harness | **seated**: `PMOVES-crush`, gitlink `d6fdf9304` = hardened tip (+28); GitHub default is `main`, not hardened |
| 3 | **PMOVES-CyPHeR** | the lane's memory — the MCP every harness points at | the mesh (the Cipher service, a per-agent token) to be useful; nothing to seat | MCP (remote `/mcp`), off by default standalone | **seated**: `Pmoves-cipher`, gitlink `a63831e96` = hardened tip (+54) |
| 4 | Pmoves-models.dev | OPeN-CoDeR — its runtime model catalog | OPeN-CoDeR | provider (catalog) | fork `dev`, 52 behind, not in tree; a mirror only for air-gapped nodes — the overlay lists models explicitly |
| 5 | PMOVES-psychoscript, Pmoves-opentui | OPeN-CoDeR — the Code Mode runtime and the TUI library, inside the build | OPeN-CoDeR | doc pin | forks, not in tree; they ship inside the binary |
| 6 | PMOVES-ai-SDK, PMOVES-opencode-ai-sdk-provider | the provider shape for AI SDK applications | OPeN-CoDeR (the reverse direction), TensorZero (mesh) | provider | forks, not in tree; not folded |
| 7 | PMOVES-opencode-mobile, Pmoves-opencode-rune, PMOVES-opencode-android | the OS seats — the phone relay, the desktop, the GrapheneOS app | OPeN-CoDeR's server form | plugin | forks, not in tree; folded when a seat needs them |
| 8 | PMOVES-vllm, Pmoves-vllm-recipes, lm-evaluation-harness, guidellm | the suit's serving path and the fit verdict | a registered port, the image digest | provider (env-gated) | forks, not in tree; image and wheel pins, never submodules |

Only rows 1–3 are or become submodules in this lane. CRuSH and CyPHeR are already seated, so **the seat PR is OPeN-CoDeR's alone**; rows 4–8 are pins unless a seat (§1.6) needs the client repos.

**(d) The seat — the mirror of `PMOVES-Agent-Zero`.** One PMOVES.AI PR:

| Artifact | `PMOVES-Agent-Zero` today | `PMOVES-OPeN-CoDeR` |
|---|---|---|
| `.gitmodules` | path `PMOVES-Agent-Zero`, the fork URL, `branch = PMOVES.AI-Edition-Hardened` | `[submodule "PMOVES-OPeN-CoDeR"]`: path = the repo name (no rename hazard), `url = https://github.com/POWERFULMOVES/PMOVES-OPeN-CoDeR.git`, `branch = PMOVES.AI-Edition-Hardened` |
| gitlink | `3290759a1` | the hardened tip: `git update-index --add --cacheinfo 160000,<sha>,PMOVES-OPeN-CoDeR`; commit `chore(submodules): seat PMOVES-OPeN-CoDeR …` |
| `pmoves/config/fork_registry.json` | `{upstream: agent0ai/agent-zero, sync: true, branch: PMOVES.AI-Edition-Hardened, reason}` | `{upstream: anomalyco/opencode, sync: false, branch: PMOVES.AI-Edition-Hardened, reason}` first; `sync: true` only together with step 22 |
| `pmoves/scripts/verify-submodules.sh` | `check_submodule "PMOVES-Agent-Zero" "$EXPECTED_BRANCH"` (L82) | the same line for `PMOVES-OPeN-CoDeR` |
| `pmoves/Makefile` `submodule-integrity` | `--required-initialized PMOVES-Agent-Zero` | add `--required-initialized PMOVES-OPeN-CoDeR` |
| `pmoves/config/agent_registry.yaml` | `agent_zero.submodule: "PMOVES-Agent-Zero"` | `opencode.submodule: "PMOVES-OPeN-CoDeR"`; fix `overlay.launcher`; `topology.compose_profile: agents` once the service exists |
| doc homes | `SUBMODULE_CODEX_HOMES/PMOVES-Agent-Zero.md`; rows in `.claude/context/submodules.md`, `SERVICE_DOCS_MATRIX.md` (L29, L108), `.claude/CATALOG.md` (L28) | `SUBMODULE_CODEX_HOMES/PMOVES-OPeN-CoDeR.md` **in the same PR** (the README's rule; `make -C pmoves codex-audit`) and the same three rows |

Gates the seat PR passes: `submodule-gitlink-gate` (the gitlink must be **on** the declared branch — `compare/<branch>...<gitlink>` reads `behind` or `identical`; it fails while the branch does not exist), `make -C pmoves submodule-integrity` before and after the pointer change, `make -C pmoves submodule-branch-policy-check`, `python3 pmoves/tools/fork_registry_ratchet.py` (rules 4 and 5), `make -C pmoves codex-audit`.

**(e) The build road — modelled on A0.** `pmoves/services/opencode/Dockerfile` with context `.` (the A0 shape): stage 1 clones the fork at the **promoted gitlink** (`ARG OPENCODE_REF`, cache-busted by the branch ref URL as the A0 Dockerfile does), `bun install --frozen-lockfile`, `bun run --cwd packages/cli build`; stage 2 is the hardened runtime (uid 65532, `cap_drop: ALL`, the compiled `opencode`) and **installs the fork's config overlay as the build's default global config**, so the image runs standalone. Publish: an entry in `pmoves/images.yaml` (`repo: PMOVES-OPeN-CoDeR`, `ref: heads/PMOVES.AI-Edition-Hardened`, `image: ghcr.io/powerfulmoves/pmoves-opencode`), a row in `.github/workflows/integrations-ghcr.matrix.json` (multi-arch, SBOM, its own Trivy ignore file, a verify port), and `OPENCODE_IMAGE` in `env.shared.example` under the `AGENT_ZERO_IMAGE` convention. Targets, in order: `make -C pmoves ghcr-build-one IMAGE=opencode` → `make -C pmoves ghcr-prepublish-one IMAGE=opencode` (the Trivy gate) → `make -C pmoves ghcr-dispatch-one IMAGE=opencode`.

**(f) How the node switches from the upstream binary to the PMOVES build** — three layers, each reversible:

1. **Server form.** Service `opencode` in the agents tier: `docker-compose.agents.yml` (`build:` as `agent-zero` has) and `docker-compose.agents.images.yml` (`image: ${OPENCODE_IMAGE:-ghcr.io/powerfulmoves/pmoves-opencode:pmoves-latest}`), a port from the `ports.yaml` allocator, `opencode` added to `AGENT_SERVICES` (`pmoves/Makefile:3088`). Up: `make -C pmoves up-agents`; published: `make -C pmoves up-agents-published`.
2. **Host CLI.** New target `opencode-host-install` (it exists only after step 17): extract the compiled binary from the published image and install it with **the fork's own installer flag** — `bash PMOVES-OPeN-CoDeR/install --binary <path>` — which writes `~/.opencode/bin`, the path every launcher and config already uses. `pmoves/configs/cli_tools.yaml` `opencode.install.linux` changes from the upstream `curl … | bash` to that target; `check` stays `opencode --version`. Verify: `make -C pmoves cli-check`.
3. **Launcher.** `opencode-pmoves` (#3588) resolves the PMOVES build first and never labels an upstream binary as the edition; the `opencode-bootstrap-check` target (#3646) gains a build line that reads the stamp.

Rollback: the recorded upstream line — the upstream installer with `VERSION=v2.6.5`.

**(g) Keeping it current.** After step 22, `fork-sync.yml` (daily 06:00 UTC) merges upstream `dev` into `PMOVES.AI-Edition-Hardened` — the branch `.gitmodules` names, never `dev` — and opens a PR on the fork; the gitlink follows by the `pmoves-submodule-fleet` promotion (the compare must read `ahead`; `diverged` = STOP).

### 1.6 PMOVES OS — the stack manifests, by repository and path

**Corrected 2026-12-22.** The first revision said no manifest existed. That search stopped at the PMOVES.AI tree. The PMOVES OS stack is being built in parts across Omarchy and two other bases, and each part keeps its own manifest in its own repository. None of the three is in `.gitmodules` or in `note.md`'s 65.

| Repository (read-only, `gh`) | The stack manifest | What it lists | How a component is added | OpenCode in it today |
|---|---|---|---|---|
| **`POWERFULMOVES/PMOVES-omarchy`** — fork of `omacom/omarchy` (Arch/Hyprland), default branch `quattro`, 0 ahead / **2997 behind** upstream `quattro` (it was 145 behind on 2026-09-22) | `install/omarchy-base.packages` + `install/omarchy-other.packages` — the package lists; `default/omarchy/omarchy-menu.jsonc` — the menu tree (54 KB, rows keyed by dotted IDs with `checked` / `disabled` shell conditions); `config/` — the dotfiles; `applications/` — the `.desktop` files; `install/config/enable-services.sh` — the services | the Arch packages pacstrapped by the ISO and read by the ISO builder for its offline mirror (base: `mise`, `yay`, `docker`, `hyprland`, …; optional and hardware packages in the other file); every menu row; per-app config; enabled systemd units | **packages:** a name in `omarchy-base.packages`, or a lazy CLI via `omarchy-mise-install <package> [command-name]` (`manual/17-ai.md`); **menu:** a row in `omarchy-menu.jsonc`; **config:** `config/<app>/`; **services:** a line in `enable-services.sh`; **apps:** a `.desktop` file | **already shipped**: `opencode` is one of the pre-wired lazy agent launchers (`manual/17-ai.md` L9; the terminal shortcut `c` starts it); `config/opencode/opencode.json` = `{theme: system, autoupdate: false}`; menu row `setup.default.agent.opencode` (`omarchy-menu.jsonc` L149). It is the **upstream** CLI. The seat: point that launcher at the PMOVES build and replace `config/opencode/` with the overlay from the fork's branch |
| **`POWERFULMOVES/Pmoves-gos-platform_manifest`** — fork of `GrapheneOS/platform_manifest`, branch `17-qpr2`, identical to upstream | **`config.yml`** (11.8 KB: `additional_remotes`, `additional_projects`) → **`default.xml`** (112 KB, **1062** `<project>` entries), which is *generated*: "To update it, edit config.yml and run 'adevtool generate-manifest'" | every source tree `repo sync` fetches — path, name, remote (`grapheneos`, `grapheneos-gitlab`, `aosp`), revision | a remote under `additional_remotes` and a project under `additional_projects` in `config.yml`, then regenerate `default.xml`; **never hand-edit the XML** | none — 0 PMOVES entries. The seat: the Android client (`PMOVES-opencode-android`) as an `additional_projects` entry on a PMOVES remote |
| **`POWERFULMOVES/PMOVES-cloudflare-os`** — fork of `cloudflare/cloudflare-os` (an agent workspace on Workers), `main`, 0 ahead / 122 behind | **`pnpm-workspace.yaml`** — `packages: [packages/*, scripts]`, a `catalog:` of shared toolchain versions, overrides, `minimumReleaseAge`; worker configs are code (`cloudflare.config.ts`, `scripts/generate-worker-configs.ts` — `configs:generate` / `configs:check`) | 38 workspace packages (`gatekeeper-*`, `workshop-*`, `api-*`, `mcp-*`, `router`, …); its agent loop is `@earendil-works/pi-agent-core` | a package directory under `packages/` (the glob picks it up), registered where the router and configurator wire workers, then `pnpm configs:check` | none — 0 PMOVES entries. The seat: a workspace package that reaches OpenCode through its SDK or the AI SDK provider — mesh-only |

**What PMOVES.AI itself says about the OS** (read this round): `pmoves/docs/operations/KNUCKLES_NVME_OMARCHY_STORAGE_2026-09-22.md` — NVMe2 is the "bare-metal Omarchy seat … Full PMOVES stack + CHIT-aware configuration deployed on top", and "PMOVES unattended answer file + CHIT-aware bootstrap … land as PRs against `POWERFULMOVES/PMOVES-omarchy`"; `pmoves/docs/operations/UNATTENDED_NODE_BOOTSTRAP.md` — four OS bases (Windows 11 Pro, Windows 11 IoT, GrapheneOS, omarchy), a proposed `bootstrap_flavor` axis, "PMOVES-omarchy unattended install → hermes-pmoves launcher", and "per-flavor `bootstrap-<flavor>` targets (OPS RULE: documented make targets only)"; `pmoves/docs/services/FLEET_TERMINAL_STRATEGY.md` L24 — "`sst/opencode` … in Arch extra + Gemini CLI + Codex CLI — standardize the agent-CLI trio"; `deploy/provision/nvme-provision.sh` — provenance from `omacom/omarchy-iso` and `PMOVES-omarchy @ 947e2fc`; `pmoves/configs/tac_trees/pinokio-p7.tac.yaml:335` — "the boundary between Pinokio JS space and PMOVES OS space"; `plans/HYPERAGINTZ_ORCHESTRATION_SCOPE_2026-09-19.md` §A.2 and lane W2-4 (never CLAIMed) — "base E2B template + PMOVES launcher set + CHIT carry pre-baked". The PMOVES launcher set is the generated `deploy/provision/launchers.manifest.json` (`identity_count 12`, `tool_count 8`).

**Where OpenCode's membership is recorded — three seats, one per base, each by that base's own rule:**

1. **Omarchy (the workstation and Danger-Room host).** On `POWERFULMOVES/PMOVES-omarchy`: the PMOVES build as the package behind the existing `opencode` launcher (an Arch package or a mise HTTP backend pointing at the fork's artifact — to choose in the fork's `PMOVES.AI_INTEGRATION.md`), `config/opencode/` replaced by the overlay from OPeN-CoDeR's branch, the menu row kept. In PMOVES.AI: only the gitlink, `OPENCODE_IMAGE` and the launcher-set entry.
2. **GrapheneOS (the device).** On `Pmoves-gos-platform_manifest`: `config.yml` gains a PMOVES remote and an `additional_projects` entry for the Android client; `default.xml` is regenerated.
3. **cloudflare-os (the Workers workspace).** A `packages/` workspace package registered in the router and configurator.

Nothing is added to any of the three by this workorder; each is a PR on that repository (§6.3, step 21).

---

## 2. The map — every repo in `note.md` by its role relative to the edition

Legend — role: **core** (OpenCode, its clients, its toolchain, the model catalog, the AI SDK, and the peer harnesses the same launcher family serves) · **skills+docs** · **inference** · **services** · **hardening**. Disposition is the final disposition from `PLAN.md` §1.2 (R = roster-check, G1/G2/G3 = group reports). Surface = the **one** integration surface the edition would use.

| # | Repo | Role | What it contributes to the edition | Disposition (source) | Surface |
|---|---|---|---|---|---|
| 1 | **PMOVES-OPeN-CoDeR** | core | **the fork the edition is built from** — hardened branch, PMOVES plugin, image build; seated as a submodule like `PMOVES-Agent-Zero` | **fold-as-submodule — operator decision 2026-12-22** (was reference-only in R, G1; not yet seated — §1.5) | plugin |
| 2 | PMOVES.AI | core | **the seat**: `.opencode/`, the launcher, the suits, the plugin all live here | superproject (R) | none |
| 3 | Pmoves-opencode-android | core | standalone Android client; superseded by opencode-mobile | archive (G1) | none |
| 4 | PMOVES-opencode-mobile | core | iOS/Android apps + notification relay — how a plugin's push reaches a phone | reference-only (G1) | plugin |
| 5 | PMOVES-opencode-console-cli | core | `@opencode/console` — SaaS workspace as cross-harness config plane; posture decision | needs-owner (G1) | none |
| 6 | Pmoves-opencode-drive | core | scripted driver (simulated LLM/tools, replay) for sandbox verification of plugin parts | reference-only (G1) | doc pin |
| 7 | Pmoves-opencode-rune | core | desktop client on Rune; a P7 stage panel would be a GUI plugin part | reference-only (G1) | plugin |
| 8 | Pmoves-rune | core | UI framework under Rune; no PMOVES code targets it | reference-only (G1) | none |
| 9 | Pmoves-anomaly-rune-ui | core | alpha, "internal", unlicensed; meaningful only inside a client fork | archive (G1) | none |
| 10 | Pmoves-opentui | core | TUI library; a pinned npm dep only if PMOVES ships a TUI plugin part | reference-only (G1) | plugin |
| 11 | PMOVES-textjs | core | React-in-browser-console framework; no PMOVES path | archive (G1) | none |
| 12 | **Pmoves-models.dev** | core | the model-facts database (TOML under `models/<lab>/`, `providers/<id>/models/`) behind §3 | reference-only (G1) | provider |
| 13 | PMOVES-ai-SDK | core | `ai` / `@ai-sdk/*` as pinned npm deps | reference-only (G1) | doc pin |
| 14 | PMOVES-opencode-ai-sdk-provider | core | the shape to copy for a PMOVES-owned AI SDK provider fronting TensorZero | vendor-a-piece (G1) | provider |
| 15 | PMOVES-psychoscript | core | the confined interpreter under Code Mode; arrives inside the binary | reference-only (G3) | doc pin |
| 16 | PMOVES-openmono | core | monospace family for the terminal/TUI; copy only the glyphs + OFL notice | vendor-a-piece (G3) | none |
| 17 | PMOVES-CoDeX | core (peer harness) | stock binary behind `codex-pmoves`; PMOVES settings belong in Codex config | reference-only (G1) | none |
| 18 | PMOVES-MiNiMaX-CoDeZ | core (peer harness) | +2 commits are sync merges; the seam is `minimax-pmoves` | reference-only (G1) | none |
| 19 | PMOVES-CRuSH | core (peer harness) | hardened branch carries the PMOVES overlay `crush-pmoves` runs (TensorZero provider compiled in) | fold-as-submodule, keep (R, G1) | none |
| 20 | PMOVES-CyPHeR | core (memory layer) | the Cipher MCP every harness, OpenCode included, points at (`/mcp`, Streamable HTTP) | fold-as-submodule, keep (R, G1) | MCP |
| 21 | Pmoves-opentui-index | skills+docs | MDX package index for a website | archive (G1) | none |
| 22 | PMOVES-social-cards | skills+docs | opencode.ai social-card generator | archive (G1) | none |
| 23 | Pmoves-vllm-skills | skills+docs | 6 vLLM skills (Claude-Code format); install 3 behind a PMOVES wrapper | skill-wrapper (G2) | skill |
| 24 | Pmoves-vllm-docs | skills+docs | renderer for docs.vllm.ai; a doc link is the only consumption | archive (G2) | doc pin |
| 25 | PMOVES-vllm-daily | skills+docs | generated PR summaries; the upstream atom feed covers it | archive (G2) | none |
| 26 | PMOVES-vllm-project.github.io | skills+docs | the vllm.ai site, 757 MB | archive (G2) | none |
| 27 | Pmoves-tear | skills+docs | deterministic simulation / model-based testing; ships its own `SKILL.md` | skill-wrapper (G3) | skill |
| 28 | **PMOVES-vllm** | inference | the engine — consumed as an image digest, never a gitlink | reference-only, image pin (G2) | provider |
| 29 | Pmoves-vllm-recipes | inference | per-model launch recipes; lift serve flags with a provenance comment | vendor-a-piece (G2) | doc pin |
| 30 | Pmoves-vllm-omni | inference | omni-modality serving; an image pin only if the voice room adopts one | reference-only (G2) | none |
| 31 | Pmoves-vllm-speculators | inference | draft heads; on Spark consume NVIDIA's prebuilt DFlash2 draft | reference-only, pin (G2) | doc pin |
| 32 | Pmoves-vllm-llm-compressor | inference | quantization; wheel pin only for in-house cuts | reference-only, pin (G2) | doc pin |
| 33 | Pmoves-vllm-router | inference | multi-replica router; redundant on one GB10 | reference-only (G2) | none |
| 34 | Pmoves-vllm-gr | inference | recommender inference; no consumer | archive (G2) | none |
| 35 | Pmoves-vllm-projects-guidellm | inference | `guidellm==0.9.0` — the perf half of the fit verdict | reference-only, pin (G2) | doc pin |
| 36 | PMOVES-perf-dashboard | inference | unlicensed WIP dashboard | archive (G2) | none |
| 37 | Pmoves-vllm-agentic-api | inference | Anthropic-shaped Messages API in front of vLLM (flips `fit.clawz`) | reference-only, image pin (G2) | provider |
| 38 | Pmoves-zero-mismatch-rl | inference | RL rollout/training parity; "known roads Danger Room" | needs-owner (G2) | none |
| 39 | Pmoves-compressed-tensors | inference | on-disk tensor format; ships inside the image | reference-only (G2) | none |
| 40 | Pmoves-flash-attention | inference | build-time dep baked into the image; never build for sm_121 in-tree | reference-only (G2) | none |
| 41 | Pmoves-lm-evaluation-harness | inference | quality half of the fit verdict — pin EleutherAI `lm-eval==0.4.13` instead | reference-only, pin (G2) | doc pin |
| 42 | Pmoves-semantic-router | inference | a second router beside the TensorZero-authoritative path | needs-owner (G2) | none |
| 43 | PMOVES-vllm-production-stack | inference | Helm chart `vllm-stack-0.1.14`; only under K8s | reference-only (G2) | none |
| 44 | PMOVES-grim | services | multiplayer Markdown notebook ("service darkxsides room open notebook"); **no LICENSE** | needs-owner (G3) | none |
| 45 | Pmoves-browser-control | services | relay + extension driving the operator's real browser; waits on the autoglm rule | skill-wrapper (G3) | skill |
| 46 | Pmoves-browse | services | native MCP server + Chromium extension; same rule question | reference-only (G1) | MCP |
| 47 | PMOVES-openauth | services | self-hosted OAuth2 ("supabase") — doc row as the GoTrue alternative | reference-only (G3) | doc pin |
| 48 | PMOVES-radiant | services | financial data hub ("base for wealth and tokenism"); **no LICENSE** | needs-owner (G3) | none |
| 49 | PMOVES-blood | services | README-only language placeholder | archive (G3) | none |
| 50 | PMOVES-crypt | services | mail client in Blood (compiler unreleased), unlicensed | archive, held (G3) | none |
| 51 | PMOVES-nightmail | services | SES-bound mail; the mail trio | needs-owner (G3) | none |
| 52 | Pmoves-isocast | services | OBS alternative with CLI + MCP; per-node binary behind a skill | skill-wrapper (G3) | skill |
| 53 | Pmoves-pipecat-context-hub | services | local-first MCP server with Pipecat context ("wire as MCP for the voice lanes") | skill-wrapper (G3) | MCP |
| 54 | PMOVES-OpenRoom | services | rooms on a stage; compose-built gitlink at the fork tip | fold-as-submodule, keep (R, G3) | none |
| 55 | Pmoves-Genesis | services | robotics simulator; no lane | needs-owner (G3) | none |
| 56 | PMOVES-Creator | services | ComfyUI fork with PMOVES nodes; 890 behind, `installs/` never landed | fold-as-submodule, keep (R, G3) | none |
| 57 | Pmoves-baku | services | headless Blender over CLI + MCP; **GPL-3.0** — separate binary only | reference-only (G1) | MCP |
| 58 | Pmoves-baku-upstream-mirror | services | pinned build inputs; only if PMOVES builds baku | reference-only (G1) | none |
| 59 | Pmoves-hex | services | local voice dictation — reviewed by no group | unreviewed, provisional skill-wrapper (R) | skill |
| 60 | Pmoves-transcribe.cpp | services | local STT binary behind a skill; overlaps `PMOVES-transcribe-and-fetch` | skill-wrapper (G1) | skill |
| 61 | Pmoves-darkline | services | PDF reader/editor on Rune; PMOVES uses the `pdf` skill | archive (G1) | none |
| 62 | PMOVES-apps.grapheneos.org | hardening | static app-catalog generator; hostable on Danger-infra (lane W2-4, unclaimed) | reference-only (G3) | doc pin |
| 63 | PMOVES-grapheneos.org | hardening | GrapheneOS server configs — an nginx-hardening reference | needs-owner (G3) | doc pin |
| 64 | Pmoves-hardened_malloc | hardening | allocator; its +4 commits are the upstream author's | needs-owner (G3) | none |
| 65 | PMOVES-Vanadium | hardening | hardened Chromium; a runtime on a phone-class node, not a build input | needs-owner (G3) | none |

Counts: core 20 · skills+docs 7 · inference 16 · services 18 · hardening 4 = **65**. Dispositions: fold-as-submodule **5** (4 already gitlinks, plus `PMOVES-OPeN-CoDeR` by the operator's decision of 2026-12-22) · reference-only 26 · skill-wrapper 6 (+1 provisional) · vendor-a-piece 3 · archive 13 · needs-owner 10 · superproject 1. This differs from `PLAN.md` §1.1 in exactly one row: the first.

**External links in `note.md` (not repos):** `opencode.ai/docs/build/plugins` and `/docs/cli/plugins/` — the plugin surface the edition's plugin will use (read by G1); `opencode.ai/docs/build/sdk/cloudflare/` and `ai-sdk.dev` — embedded-host and SDK surfaces, not recommended until the config path is proven (ai-sdk.dev was not fetchable by G1); `build.nvidia.com/spark/vllm` (listed twice) — the validated Spark recipes in §3 (read by G2); `build.nvidia.com/spark/comfyui` — the Creator lane, not the edition; `lmstudio.ai/docs/app` — opened by no report; LM Studio is not on this node.

---

## 3. Model selection — the suit table for OpenCode on this node

**Sources.** Model facts: `Pmoves-models.dev` read-only via `gh` (fork `dev`, 52 behind upstream; data is TOML — `models/<lab>/<model>.toml`). Tags: `GET /api/tags` on both daemons. Recipes: NVIDIA's validated DGX Spark vLLM recipes (G2 §2; #3646 control review). In the table, **measured** means measured today unless a cell names the PR it is taken from (#3645, #3646 — both read-only, 2026-12-21).

**The two daemons hold different tags — this is the fact that shapes the suit.**

| Daemon | Version | Tags | Resident |
|---|---|---|---|
| HOST `:11434` (what OpenCode's built-in `ollama` provider auto-discovers) | Ollama 0.30.0 | **19** | `qwen3-embedding:4b` (2.81 GiB VRAM) |
| COMPOSE `:11435` (`pmoves-ollama`, image `ollama/ollama:0.31.2@sha256:509fdf54…`) | Ollama 0.31.2 | **2**: `qwen3-coder-next:latest`, `qwen3:30b-a3b-q4_K_M` | none |

| # | Model (tag as pulled) | models.dev: release · tools · reasoning · context / output | On the node (measured) | NVIDIA Spark vLLM recipe | Role | Measured | Unmeasured |
|---|---|---|---|---|---|---|---|
| 1 | **`qwen3-coder:30b`** | Qwen3-Coder 30B-A3B Instruct · 2025-07-31 · yes · no · 262 144 / 65 536 · text · Apache-2.0 | HOST ✓ 17.28 GiB Q4_K_M (30.5B); COMPOSE ✗ | none (#3646 re-checked) | **interactive default** (#3646's pin) | pulled, size, daemon (today); 17.3 GiB < 32.4 GiB `MemAvailable` (#3646) | both fit halves; tok/s; served context; tool-call behaviour in the OpenCode loop |
| 2 | **`qwen3:30b-a3b-q4_K_M`** | Qwen3 30B-A3B · 2025-04-28 · yes · yes · 131 072 / 16 384 | **both** ✓ 17.34 GiB; the stock A0's live Default lane is its `-gpu` sibling via docker0 (#3645) | none | **utility** — the only zero-pull tag on both daemons | pulled on both (today); live as A0's lane (#3645) | fit for OpenCode |
| 3 | `qwen3:8b` | Qwen3 8B · 2025-04-29 · yes · yes · 32 768 / 32 768 | HOST ✓ 4.87 GiB (`qwen3:8b`, `qwen3:8b-gpu`) | none | **small model** (titles, summaries, `small_model`) | pulled | fit |
| 4 | `gemma4:26b` | Gemma 4 26B A4B IT · 2026-04-02 · yes · yes · 262 144 / 32 768 · 6 input modalities | HOST ✓ 16.75 GiB ×2 tags (`gemma4:26b`, `gemma4:26b-a4b-it-q4_k_m`); `gemma4:31b` is on **neither** daemon | none | **utility, multimodal** (documents, screenshots) | pulled | fit; whether the two tags are one blob (same byte size) |
| 5 | **`nemotron-3-super:120b`** | Nemotron 3 Super 120B A12B · 2026-03-11 · yes · yes · 262 144 / 262 144 · knowledge 2025-06 | HOST ✓ 80.86 GiB Q4_K_M (123.6B) | **validated**: NVFP4, vLLM 0.31.0, `vllm/vllm-openai:v0.31.0`, util 0.8, 128 GB, 26.93 tok/s declared | **offline** | pulled (today); cannot co-reside — 80.9 GiB weights vs 32.4 GiB available, 11 GiB already in swap (#3646) | load with the stack quiesced; fit; whether the NVFP4 form fits beside the stack (~97 of 121.6 GiB vs ~33 free, #3646) |
| 6 | `qwen3-coder-next:latest` | Qwen3 Coder Next · 2026-02-03 · yes · no · 262 144 / 65 536 | COMPOSE ✓ 48.19 GiB Q4_K_M (79.7B); HOST ✗ | none | **offline / dedicated** — the a0-spark chat model (#3645); invisible to OpenCode without a second provider (D-e) | pulled on the compose daemon (today) | co-residency (48 GiB of weights against #3646's ~33 GiB available → not beside the stack — arithmetic, not a load test); fit |
| 7 | `qwen3.5:35b-a3b-q8_0` | Qwen3.5 35B-A3B · 2026-02-23 · yes · yes · 262 144 / 65 536 · 13 input modalities | HOST ✓ 36.04 GiB Q8_0 | NVIDIA lists qwen3.5-9b, not 35B | **no role** (Q8 cannot co-reside) | pulled | everything |
| 8 | `nvidia/Qwen3.8-27B-NVFP4` (vLLM) | Qwen3.8 27B · 2026-08-14 · yes · yes · 262 144 / 131 072 · 13 input modalities | not pulled; no vLLM listener; no vLLM image on the node | **validated** (128 GB Spark): `nvcr.io/nvidia/vllm:26.10.pre1-py3@sha256:cb38bbef…` + draft `z-lab/Qwen3.8-27B-DFlash2`; 37.29 tok/s (NVIDIA's number) | **vLLM candidate** — a second serving path, a new suit | nothing here | everything here |
| 9 | `qwen2.5-coder:32b` | 2024-11-12 · yes · no · 131 072 / 8 192 | HOST ✓ 18.49 GiB | none | no role (same size class as #1, older) | pulled | — |
| 10 | `hermes3:8b` | **not in the database** (no `hermes-3-llama-3.1-8b` entry) | HOST ✓ 4.34 GiB | none | no role (uncatalogued) | pulled | — |
| 11 | `llama3.2:3b` | 2024-09-25 · **tools no** · 131 072 / 8 192 | HOST ✓ 1.88 GiB | none | no role for OpenCode (cannot drive the tool loop) | pulled | — |
| 12 | `kimi-k2.6:cloud` | cloud alias | HOST ✓ 0 bytes (no local weights) | none | no role | alias present | — |
| 13 | embeddings: `qwen3-embedding:4b` (+`-pmoves`), `-8b` (2025-06-05, ctx 32 768), `bge-m3` (2024-01-30, 8 192), `nomic-embed-text` (v1.5, 2024-02-10, 8 192), `embeddinggemma:300m` (2025-09-04, 2 048) | tools no | all HOST ✓ | none | **retrieval** — not a chat suit; already in service | pulled; one resident | — |

**Recommendation.** Accept #3646's suit decision and extend it by two roles: **interactive default `qwen3-coder:30b`**, **offline `nemotron-3-super:120b`**, **utility `qwen3:30b-a3b-q4_K_M`**, **small `qwen3:8b`**. **OpenCode needs no pull.** Two cross-checks to carry into their own lanes: (a) PR #3645's a0-spark lane names `gemma4:31b` on the compose daemon, which holds it on neither — that lane needs `make -C pmoves model-pull MODEL=gemma4:31b` before it can prove; (b) `model-pull` targets the **compose** daemon (`$(DC) exec pmoves-ollama ollama pull`); the host daemon's only road is `make -C pmoves spark-ollama-pull MODEL=<tag>` (ssh `root@pmoves-spark`; the hostname fix is in slice A's diff). The vLLM path stays G2's plan (a registered port, the digest, the two-part fit verdict) and is not needed for the edition's first session. No candidate gets a role on an unmeasured fit: every "measured" above is a tag, a byte count or a daemon answer — **no fit verdict exists for any of them.**

---

## 4. A0 upgrade, reviewed as an overlay

### 4.1 Is the fork's delta code or config? — measured, it is both

`agent0ai/agent-zero/compare/main...POWERFULMOVES:PMOVES.AI-Edition-Hardened`: **+61 / −217**, 42 files — **24 added, 18 modified**.

| Class | Files | Examples |
|---|---|---|
| **Additive new files — 24** | CI (5), docs (3: `CLAUDE.md`, `PMOVES.AI_INTEGRATION.md`, `docs/branching-strategy.md`), config (5: `docker-compose.pmoves.yml`, `env.shared`, `env.tier-agent.sh`, `envared`, `chit/secrets_manifest_v2.yaml`), new modules (7: `api/persona_agent_create.py`, `helpers/persona_integration.py`, `pmoves_announcer/`, `pmoves_common/`, `pmoves_health/`, `pmoves_registry/`, `agents/pmoves_custom/…`), scripts (2), tests (2) | what the operator means by "additive config" |
| **In-place edits to upstream files — 18** | the fork's own docker files (4: non-root `a0user`), `conf/model_providers.yaml` (+28, MiniMax provider), `requirements.txt` (+7), `docs/README.md`, `tests/test_fasta2a_client.py`, and **behaviour patches**: `helpers/settings.py`, `helpers/mcp_handler.py`, `models.py`, `helpers/files.py`, `prepare.py`, `helpers/fasta2a_{client,server}.py`, `helpers/file_transfers.py`, `api/{download,upload}_work_dir_files.py` | not config |

Which in-place patches upstream v2.16 still lacks (read at tag `v2.16` today):

| Patch | Fork purpose | Upstream v2.16 | Load-bearing for PMOVES? |
|---|---|---|---|
| `helpers/settings.py` — honour `A0_SET_mcp_server_token` instead of minting a token every start | the wrapper authenticates `X-API-KEY` against a **pinned** token (`AGENT_ZERO_MCP_TOKEN`) | **still absent** — `copy["mcp_server_token"] = create_auth_token()` at line 510 | **yes** — without it the wrapper's session path 401s after every restart |
| `helpers/mcp_handler.py` — drop schema-undeclared args (`filter_declared_args`) | strict MCP servers (postgrest, session_recall) reject the whole call | **still absent** (no match) | yes, mitigations only — strict servers fail without it |
| `models.py` — avoid a doubled `openai/openai/…` prefix when the model name already carries it (TensorZero) | LiteLLM routing (`openai/tensorzero::…`) | **still absent** — line 812 is the unpatched `f"{provider}/{model}"` | yes if embeddings route through TensorZero |
| `prepare.py` — skip root-password management under `--dockerized` | the PMOVES entrypoint runs it as uid 65532 | **absorbed upstream** (line 9 gates on `--dockerized`) | no longer needed |
| `helpers/files.py` — `move_dir` cross-device fallback | Docker volume mounts | not confirmed at v2.16 | unknown |

**The larger finding: what makes the container "PMOVES A0" is not in the fork at all.** It is baked by `pmoves/services/agent-zero/Dockerfile`: a PMOVES **supervisor** (`services/agent-zero/main.py`) as the ENTRYPOINT, the PMOVES Python namespace (`chit`, `contracts`, `configs`, `services`, `tools`), user `65532`, `/usr/local/bin/init-a0.sh`, a pinned docker CLI, `mcp-server-postgrest@0.1.1`, the `tunnel_manager.py` override and the PMOVES.Notes plugin. None of that is a compose or env overlay today.

### 4.2 Where the pins stand (measured)

| Item | Value |
|---|---|
| Dockerfile build input | `AGENT_ZERO_REF=PMOVES.AI-Edition-v2.13` → tip `3290759a1` (2026-09-24) = `PMOVES.AI-Edition-Hardened` tip = the `PMOVES-Agent-Zero` gitlink on `origin/main`. All three agree. |
| Upstream | latest release **v2.16** (2026-11-17); `main` is 217 commits past the fork. `v2.13 → v2.14` = **52** commits, `→ v2.15` +125, `→ v2.16` +39 (**216** total) |
| Upstream image | `agent0ai/agent-zero:v2.16` = `sha256:0490714bf25b…`, amd64 + arm64, 3,055 MB. A `v3` tag exists (2026-12-18, 646 MB) but is **not a GitHub release** — not a pin candidate |
| Running on this node | `pmoves-agent-zero-1` on local tag `pmoves-agent-zero`, created 2026-11-19, healthy. The tree inside it was not read (no `docker exec`), so "52 ahead of the running image" is reproducible only as the v2.13→v2.14 distance |

### 4.3 Road F — the earlier answer (fork merge → gitlink → rebuild → recreate)

1. Merge upstream v2.16 into the fork's `PMOVES.AI-Edition-Hardened` (manual CRITICAL path, `fleet-fork-sync`), keeping the four patches on every merge ("KEEP THIS OVERRIDE ON EVERY UPSTREAM MERGE" — the fork's own comment).
2. Promote the gitlink and move `AGENT_ZERO_REF` in the same PR.
3. Rebuild the image; `secrets-funnel`; recreate.

**Risks:** 216 upstream commits across 18 in-place edits, on a branch that has already taken ten hand-managed upstream sync merges; every merge re-applies patches upstream keeps rejecting; the gitlink bump and the Dockerfile input move together, so a partial landing builds a tree nothing tested; and it keeps the fork as a build input forever.

### 4.4 Road O — the operator's (upstream image at a pinned tag + PMOVES overlay, no fork merge, no rebuild)

**What is sound in it:** no fork merge, no gitlink move, upstream pinned by digest, PMOVES strictly additive, the fork demoted to a bookmark — the verdict §1.4 first gave OPeN-CoDeR, which the operator has since withdrawn for that fork. The overlay is a hand-maintained compose file in the PR #3645 pattern (`docker-compose.a0-instances.yml`): `image:` pinned, `no build:`, PMOVES `entrypoint`, read-only binds of the PMOVES layer straight from the checkout.

**What the overlay must carry:** the wrapper and namespace (`./services`, `./chit`, `./contracts`, `./configs`, `./tools/{__init__,chit_common,chit_security}.py`); the ENTRYPOINT string the Dockerfile uses today; `init-a0.sh`; a writable `/a0` owned by 65532; and the three surviving patches as single-file overrides (the `tunnel_manager.py` precedent).

**Three items cannot be mounted soundly — this is where "no rebuild" fails:**

| Item | Why it does not mount | Consequence if skipped |
|---|---|---|
| PMOVES-only Python deps (`jsonschema`, `nats-py`, `python-jose[cryptography]`, `PyYAML`, `requests`, plus `prometheus-client`, `fastapi`, `anthropic` declared in the *fork's* `requirements.txt`) | they must be importable by the image's interpreter inside `/opt/venv-a0`; a bind needs a host-built `uv pip install --target` vendor dir coupled to the image's Python | the wrapper (`main.py` imports `fastapi`, `prometheus_client`) does not start |
| docker CLI + `mcp-server-postgrest@0.1.1` | installed by `curl`/`npm` in the Dockerfile; a static binary and an npm prefix can be bind-mounted only from host-built artifacts | the Docker MCP toolkit and the Supabase MCP that `A0_SET_mcp_servers` names are dead |
| the `settings.py` token pin | a whole-file bind of a PMOVES-owned copy of v2.16's file | the wrapper's session path 401s after every restart |

**Risks of Road O as literally stated:** 10+ mounts whose targets are upstream file paths that move between releases (the Dockerfile already records one such silent miss); two host-built artifacts to re-cut at every image bump — a rebuild in all but name; whole-file overrides that drift exactly like a fork merge but are invisible to fork-sync.

### 4.5 Recommendation — Road T: the operator's road, shipped as a thin overlay image

**Take Road O's content and bake it once, with the existing Dockerfile's second stage.** Stage 1 (`FROM agent0ai/agent-zero-base`, clone the fork, install its requirements) is replaced by `FROM agent0ai/agent-zero:v2.16@sha256:0490714bf25b…`; `AGENT_ZERO_REPO`/`AGENT_ZERO_REF` are deleted; the three surviving patches become `services/agent-zero/overrides/{settings,mcp_handler,models}.py` (v2.16 files + patch, the `tunnel_manager.py` precedent); the three fork-declared deps move into `services/agent-zero/requirements.txt` under `make -C pmoves agent-zero-lock`; the MiniMax provider lines move to the presets road (`make -C pmoves a0-model-sync`) or a `conf/model_providers.yaml` override.

| | Road F (fork) | Road O (mounts only) | **Road T (recommended)** |
|---|---|---|---|
| Fork merge | yes, by hand, forever | no | **no** |
| Gitlink move | yes | no | **no** (the gitlink stays at `3290759a1`; the fork stops being a build input) |
| Image build | yes | no — but two host-built artifacts per bump | **yes, of the PMOVES layer only** (`make -C pmoves build-svc SVC=agent-zero`) |
| Upstream pinned by digest | no (branch tip) | yes | **yes** |
| Patches visible in PMOVES.AI review | no (in the fork) | yes | **yes** |
| Operator acts | several | one (approval) | **one (approval)** |

**What is lost or risked against the fork, on Road O or Road T:** the fork-only modules (`persona_agent_create`, `persona_integration`, `pmoves_announcer`, `pmoves_common`, `pmoves_health`, `pmoves_registry`, the `pmoves_custom` system prompt) are not carried — the wrapper imports none of them (grep of `main.py`: `fastapi`, `prometheus_client` only); whether `voice-relay/main.py` or `acp_registry_map.py` depend on one of those names was not read. Also lost: the fork's own docker files and CI, which the PMOVES image never used.

**The one point where the brief's "no rebuild" cannot be honoured:** a build of the PMOVES layer. It is an agent act through `build-svc`, not an operator act, so the operator's actual constraint — nothing to do but approve — holds.

**Note (2026-12-22):** the operator's OpenCode decision makes that fork a build input, seated "like a0". Whether A0 should follow the same doctrine — keep its fork as the build input, which would moot this section — is the operator's call. §4.5 stands as written until then; §1.5 is the OpenCode road the decision asked for.

---

## 5. Slice A — the stalled Antigravity lane

**State (read-only, 2026-12-22).** Worktree `.claude/worktrees/wt-spark-fixes-notebook`, branch `fix/spark-stack-ui-notebook-integrations`, HEAD `96d373919`, **15 behind `origin/main`, 0 ahead**; 7 files modified, uncommitted, **171 insertions / 32 deletions**; no register row names the lane; the 19-item list is not in the repo.

| # | Applied (in the diff) | File(s) | Verified while reading |
|---|---|---|---|
| 1 | `NEXT_PUBLIC_SUPABASE_URL` / `_ANON_KEY` build args restored on the UI service (PR #2261 regression after the #2275 overlay split) | `docker-compose.ui.yml`, `docker-compose.yml` | service is `pmoves-ui`; args only take effect on a rebuild |
| 2 | new worker `shape-attestation-bridge` (NATS, host-leak guard, hardened tier) | `docker-compose.yml` | build context `services/shape-attestation-bridge` **exists** on `origin/main`; anchor `tier-worker-hardened` defined at line 443 |
| 3 | Spark Ollama host `pmoves-dgx-spark` → `pmoves-spark` | `mk/nvidia-dgx-spark.mk` | this is the host-daemon pull road (`spark-ollama-pull`) |
| 4 | note: live Ollama carries `gemma4:26b`, not `31b` | `mk/unsloth.mk` | comment only |
| 5 | `created` / `updated` field fallbacks | `services/showtime-api/notebook_client.py` | — |
| 6 | notebook id resolution + `POST /sources/json` instead of `/sources` | `tools/cast_notebook_logger.py` | new `_resolve_notebook_id`; returns `None` (no write) when the notebook is unknown |
| 7 | dataset loading + `SFTTrainer` wired; `--max-steps`; dry-run returns before the heavy import | `tools/unsloth_finetune.py` | `--dry-run` now runs without unsloth installed — a real smoke |

**Plan (the lane owner's agent works in that worktree; this lane touched nothing there):**

1. **Validate** (all read-only or dry): `python3 pmoves/tools/validate_composes.py`, `compose_yaml_validate.py`, `validate_dockerfile_paths.py`, `port_registry_ratchet.py`, `compose_provenance_audit.py`, `silent_bind_ratchet.py`; `python3 -m pytest -q -p no:cacheprovider` on `pmoves/tools/tests/test_validate_composes.py`, `test_validate_dockerfile_paths.py`, `pmoves/tests/tools/test_compose_provenance_audit.py`, `test_port_registry_ratchet*.py`, `pmoves/tests/unit/test_showtime_updater.py`, `pmoves/tests/smoke/{test_port_conflicts,test_compose_structure,test_service_contracts}.py`, `pmoves/tests/test_no_bare_compose_calls.py`; `python3 pmoves/tools/unsloth_finetune.py --model x --dataset y --dry-run`; add one offline test for `_resolve_notebook_id` (stubbed `httpx`) and confirm `/sources/json` exists in the deployed notebook API (`GET <notebook>/openapi.json`, read-only) — a POST would create a source.
2. **Commit the work in progress so it stops being at risk — five commits by concern, staged by hunk** (`git add -p`, never `git add -A`; the two compose files each carry two concerns): `fix(ui): restore NEXT_PUBLIC_* build args on pmoves-ui`; `feat(compose): add shape-attestation-bridge worker`; `fix(spark): ollama host pmoves-spark in nvidia-dgx-spark.mk`; `fix(notebook): resolve notebook ids and post to /sources/json` (items 5–6); `fix(unsloth): wire dataset loading and SFTTrainer`.
3. **Rebase onto `origin/main`** (15 behind; `docker-compose.yml` is a hot file — expect conflicts), push (normal), **open one PR**.
4. **Descope the remaining twelve explicitly:** the PR body carries the lane's 19-item list verbatim with 7 checked and **12 named as out of scope**, each with a one-line reason or the follow-up lane it moves to. Until that list is pasted in, the descope is not on record anywhere.
5. Merge and any deploy happen after the approval (§6.3, step 19).

---

## 6. Sequence — exactly one operator act

### 6.0 How approval from DARKXSIDE's room is expressed

| Question | Answer (from `pmoves/config/rooms/darkxsides.room.json`, `catalog.json`, `ROOMS_ON_A_STAGE.md`, `ROOM_MANIFEST_CONTRACT.md`, the `p7-stage` skill) |
|---|---|
| **The room** | `darkxsides.room` — "DARKXSIDES", **owner-only** (`access.visibility: private`, `owner_only: true`), agent `darkxside-persona`, alter `darkxside`, stage `rehearsal`. The manifest: it "houses the dedicated publish-gate, surfaced in Open Notebook." |
| **What the operator does in it** | Opens the pub-gate notebook — app `pub-gate-notebook`, route `/notebook/darkxside`, thread `pub-gate-queue`, default page `gate` — selects the queued workorder entry and invokes the room's `pub-gate-approve` binding ("Publish Gate — Approve / Hold"; trigger "open the gate for …"), or holds it. The binding is explicit-invocation, `requires_selection: true`, `require_approval: true`, `fail_open: false`. |
| **What the agents wait for** | `content.publish.approved.v1` whose `approved_by` names DARKXSIDE and whose `artifact_uri` / `title` names this workorder — observed read-only (`nats sub 'content.publish.approved.v1'`, the p7-stage *observe* operation) and corroborated by the append to the notebook page `pages/gate-log`. **No step in Part 3 starts before it.** A hold, or no event, means nothing in Part 3 runs. |
| **How it is recorded** | The gate-open intent `geometry.publish.gate.v1` (`approved_by: DARKXSIDE`; the schema requires `artifact_uri` `s3://…`, `title`, `approved_by`) reaches the hi-rag-gateway-v2 pub-gate bridge, which enforces the fail-closed egress floor and, only on a clean verdict, emits `content.publish.approved.v1`; the notebook gets the `gate-log` append; the publisher records `approved_by` and the review time. Any problem is a **hold** — no event. Every step in Part 3 cites those three values as its authority. |
| **What it is not** | Not a stage transition. The room stays in `rehearsal`; the 7-item CHIT activation checklist gates only `rehearsal → live`. From the operator's own terminal the same single act is `make -C pmoves gate-emit ARTIFACT=s3://… TITLE=… APPROVED_BY=DARKXSIDE` (`operator-cli` is a declared publisher of the gate subject). |

### 6.1 Part 1 — before the approval: non-mutating only (docs, PRs opened, dry runs, read-only checks)

File edits on a lane branch and pushes to PMOVES.AI are PR preparation. **Nothing here writes to any fork or sibling repository, merges, builds, recreates, mints or pulls.**

| # | Lane | Act — and its road | Unblocks | Depends on |
|---|---|---|---|---|
| 1 | `docs/opencoder-edition-workorder-2026-12-22` | **This workorder PR** (#3651), opened against `main`; this commit is its third revision. | an artifact to approve | — |
| 2 | `darkxsides.room` (the room's agent) | **Queue the workorder at the pub-gate**: the `darkxside` notebook workspace, thread `pub-gate-queue`, page `gate`, namespaced internal. Read-only pre-checks: the bridge is enabled and the egress denylist is non-empty (else every gate-open is HELD — `PUB_GATE_BRIDGE.md`); the publisher files an internal approval instead of releasing it. Road: the notebook writeback — **no make target or skill performs it (R4)**. | 10 | 1 |
| 3 | #3588 and #3646 | Read-only re-verification: `python3 pmoves/tools/pmoves_launcher_generator.py --check`; `make -C pmoves pr-closeout-audit PR=3588 EXPECTED_HEAD=<full sha>` and the same for #3646 (fail-closed audit, no merge); read `pmoves/scripts/cipher_token_provision.py` and confirm it never prints. | 15, 16 | — |
| 4 | Lane readiness, in dependency order — read-only (`pmoves-submodule-fleet` skill) | `bash .claude/skills/pmoves-submodule-fleet/scripts/fleet_audit.sh` (local refs, exits 0). Then, in the §1.5 (c) order: **OPeN-CoDeR** — `gh api` compares (fork `dev` vs upstream `dev`, 0 / 131; tag `v2.6.6` = `bd15a6c20e7f…`), read `packages/cli/script/build.ts`, the version script and `packages/plugins/`; **CRuSH, CyPHeR** — `gh api` compares of each gitlink against its hardened tip (must read `identical` or `behind`, never `diverged`); list `pmoves/configs/ports.yaml` for a free slot. | 5, 6, 7 | — |
| 5 | The three OS seats — read-only | Re-confirm §1.6 by `gh api`: `config/opencode/opencode.json`, `omarchy-menu.jsonc` L149 and `manual/17-ai.md` in `PMOVES-omarchy`; the `config.yml` → `default.xml` rule in the GrapheneOS manifest; the `packages/*` glob in `pnpm-workspace.yaml`. Decide, in writing, the Omarchy package source for the PMOVES build. | 7, 21 | 4 |
| 6 | `feat/opencoder-submodule-seat` | **Open the seat PR as a draft** — OPeN-CoDeR only, the first in dependency order (§1.5 d): the `.gitmodules` entry, the gitlink at the planned hardened tip, `fork_registry.json` (`sync: false` + reason), `verify-submodules.sh`, `submodule-integrity`, `agent_registry.yaml` `submodule:`, the codex home and the three doc rows. Its `submodule-gitlink-gate` is **red by design** until step 11 (R7). CRuSH and CyPHeR need no seat. | 13 | 4 |
| 7 | `feat/opencoder-build-and-run` | **Open the PR** (§1.5 e–f): `pmoves/services/opencode/Dockerfile` (stage 2 installs the fork's config overlay as the default config), `pmoves/images.yaml`, the `integrations-ghcr.matrix.json` row, the compose service and images overlay, the `ports.yaml` slot, `AGENT_SERVICES`, `OPENCODE_IMAGE`, the `opencode-host-install` target, the `cli_tools.yaml` switch, the launcher's build resolution, the bootstrap-check build line. Read-only: `python3 pmoves/tools/validate_dockerfile_paths.py`, `validate_composes.py`, `port_registry_ratchet.py`, `make -C pmoves build-gate-dry`. | 17, 18, 19 | 4 |
| 8 | The fork's patch set and the overlay — **authored, not pushed** | Prepare, against `v2.6.6` in the lane's scratch clone (the `fleet-fork-sync` blobless clone, nothing pushed): the plugin, the build stamp, the root `Dockerfile`, `PMOVES.AI_INTEGRATION.md`, the lint/Trivy policy **and the config overlay** — providers, permissions, Three-Body agents, default suits, skills discovery entries — seeded from #3646's `.opencode/` (§1.5 b). Record `bun install --frozen-lockfile` and the tree's `check` output. Also open the in-repo PRs: the ACP-pin PR in `PMOVES-registry`, the skills lane's step 0, and `feat/opencode-config-mesh-joins` (the project `.opencode/` reduced to the mesh joins — lands only after the fork carries the overlay). | 12, 20 | 4 |
| 9 | A0 and slice A | **Open the PRs**: `feat/a0-upstream-overlay` (§4.5; Three-Body ACK block written before merge) and the slice-A PR (§5) — the latter in its own worktree, by the lane owner's agent. | 24 | — |

### 6.2 Part 2 — the approval: the single operator act

| # | Who | Act | Recorded as | Unblocks | Depends on |
|---|---|---|---|---|---|
| **10** | **The operator** | **In DARKXSIDE's room** (`darkxsides.room`): select the queued workorder in the pub-gate notebook (`/notebook/darkxside`, thread `pub-gate-queue`) and **open the gate for it** — or hold it (§6.0). | `content.publish.approved.v1` with `approved_by: DARKXSIDE` + the `pages/gate-log` append; the publisher's audit row. This event is the **authority** for 11–25. | 11–25 | 1–9 |

### 6.3 Part 3 — after the approval: mutating, each step citing step 10 and naming its road

Every "Kind" below — a fork write, a merge, a build, a container, a token, a pull — is an **agent act** through a sanctioned road. Each PR merged here carries an **Authority** line repeating the approval's `approved_by`, `artifact_uri` and timestamp. The order is the dependency order of §1.5 (c).

| # | Lane | Act — and its road | Kind | Unblocks | Depends on |
|---|---|---|---|---|---|
| 11 | **OPeN-CoDeR — the branches** | **Create `PMOVES.AI-Edition-Hardened` at `v2.6.6` and fast-forward the `dev` mirror** — the §1.5 (a) commands (the `fleet-fork-sync` manual pattern; fresh branches, no force). Road: the skill — **no make target wraps a fork write (R6)**. | fork write | 12, 13 | 6, 10 |
| 12 | **OPeN-CoDeR — the content** | Push the patch set as `feat/pmoves-overlay` (plugin, stamp, Dockerfile, `PMOVES.AI_INTEGRATION.md`, **the config overlay**); `gh pr create --repo POWERFULMOVES/PMOVES-OPeN-CoDeR --base PMOVES.AI-Edition-Hardened`; the fork's CI (lint, typecheck, Trivy) is the gate; merge with a **merge commit**: `gh pr merge <n> --repo POWERFULMOVES/PMOVES-OPeN-CoDeR --merge --admin` — valid on forks, never squash (the `fleet-fork-sync` skill). | fork write + merge | 13 | 8, 11 |
| 13 | `feat/opencoder-submodule-seat` | Move the gitlink to the new hardened tip (`git update-index --cacheinfo 160000,<sha>,PMOVES-OPeN-CoDeR`; the compare must read `ahead`); `make -C pmoves submodule-integrity` before and after; `make -C pmoves submodule-branch-policy-check`; `python3 pmoves/tools/fork_registry_ratchet.py`; `make -C pmoves codex-audit`; mark ready; `make -C pmoves pr-closeout-audit PR=<n> EXPECTED_HEAD=<sha>`; `make -C pmoves pr-closeout-merge PR=<n> EXPECTED_HEAD=<sha> CONFIRM='MERGE <n> @ <sha>'` (the `pmoves-pr-merge` skill). | merge | the fork is in the tree | 6, 12 |
| 14 | **CRuSH and CyPHeR — already seated** | Promote only if a hardened tip has advanced since the audit (`pmoves-submodule-fleet` skill: the compare must read `ahead`; `diverged` = STOP): `git update-index --cacheinfo 160000,<sha>,PMOVES-crush` and the same for `Pmoves-cipher`; `make -C pmoves submodule-integrity`; `make -C pmoves pr-closeout-merge …`. Nothing to do if both read `identical` (expected). | merge (conditional) | the lane's precedent and memory at their tips | 4, 10 |
| 15 | #3588, #3646 | `make -C pmoves pr-closeout-merge PR=3588 EXPECTED_HEAD=<sha> CONFIRM='MERGE #3588 @ <sha>'`; retarget #3646 to `main`, `pr-closeout-audit`, `pr-closeout-merge`. | merge | the launcher and the seed config | 3, 10 |
| 16 | `spark-opencode` token | `make -C pmoves cipher-token-provision AGENT=spark-opencode` — mints and binds into `pmoves/.env.local`, **never printed** (`pmoves/Makefile:6359`). Confirm only through the boolean `cipher_token` line of the bootstrap check #3646 adds (the `opencode-bootstrap-check` target), never by reading the file. | token | 19 | 15 |
| 17 | `feat/opencoder-build-and-run` | Merge it (`pr-closeout-merge`); then `make -C pmoves ghcr-build-one IMAGE=opencode` → `make -C pmoves ghcr-prepublish-one IMAGE=opencode` → `make -C pmoves ghcr-dispatch-one IMAGE=opencode`. | merge + build | the PMOVES build, standalone by default | 7, 13 |
| 18 | The server form | `make -C pmoves secrets-funnel` → `make -C pmoves up-agents` (published images: `make -C pmoves up-agents-published`); health on the registered port. | container | OpenCode as a stack service | 17 |
| 19 | The node switch | Run the `opencode-host-install` target (from the build-and-run PR: extract from the published image, then the fork installer's `--binary`); `make -C pmoves cli-check`; one session through `opencode-pmoves-spark`; run the `opencode-bootstrap-check` target and read the build line; one **standalone** session with no launcher and no mesh env, to prove the default config. Rollback: the upstream installer with `VERSION=v2.6.5`. | install (node-local) | the PMOVES build on the node | 16, 17 |
| 20 | The in-repo overlay | `make -C pmoves pr-closeout-merge PR=<n> EXPECTED_HEAD=… CONFIRM=…` for `feat/opencode-config-mesh-joins`, the skills lane's step 0; the `PMOVES-registry` ACP-pin PR through that repository's own road. | merge | the parent carries only mesh joins | 8, 15 |
| 21 | **The three OS seats** — one PR each, on the sibling repository | **Omarchy:** a PR on `POWERFULMOVES/PMOVES-omarchy` — `config/opencode/` replaced by the overlay, the `opencode` launcher pointed at the PMOVES build, the menu row kept; the fork is 2997 behind upstream, so the `fleet-fork-sync` manual CRITICAL merge comes first. **GrapheneOS:** a PR on `Pmoves-gos-platform_manifest` — `config.yml` `additional_remotes` + `additional_projects` for the Android client; `default.xml` regenerated with `adevtool generate-manifest`. **cloudflare-os:** a PR on `PMOVES-cloudflare-os` — a `packages/` workspace package registered in the router and configurator, `pnpm configs:check`. Merge each with a merge commit on that repository. Road: the fork route — **no make target covers a sibling repo, and `adevtool` has no road here (R8)**. | fork writes + merges | OpenCode in the PMOVES OS stack, by each base's own rule | 5, 13, 17 |
| 22 | Fold-ins and fork-sync enrollment | Only if a seat needs them: seat `PMOVES-opencode-android` (the GrapheneOS seat) through the step-13 road; everything else in §1.5 (c) rows 4–8 stays a pin. One PR: `fork_registry.json` → `sync: true` with its reason; the `FORKS` line `anomalyco/opencode\|PMOVES-OPeN-CoDeR\|\|dev` and the matching policy list and App-token `repositories:` block in `fork-sync.yml`; `python3 pmoves/tools/fork_registry_ratchet.py` (rule 5); merge via `pr-closeout-merge`. The daily cron (06:00 UTC) needs no dispatch. | merge | the fork stays current | 13, 21 |
| 23 | Fit verdict | Eval cassette (`uv` + `requirements.lock`: `lm-eval==0.4.13`, `guidellm==0.9.0`); Half A then Half B (G2 §5) against `ollama/qwen3-coder:30b` on the host daemon; record `fit.opencode` as measured with the pins; PR; merge. It loads a model, so it sits after the approval. | measurement | the suit's first measured verdict | 15 |
| 24 | A0 and slice A | A0: merge #3645 if its lane is ready, then the overlay lane (`pr-closeout-merge`; Three-Body ACK block in `AGNOTE4482_SIGNOFF_CHECKLIST.md`); `make -C pmoves build-svc SVC=agent-zero` → `make -C pmoves secrets-funnel` → `make -C pmoves recreate-svc SVC=agent-zero` → `make -C pmoves health-agent-zero` → `make -C pmoves agents-headless-smoke`. Slice A: `make -C pmoves pr-closeout-merge PR=<n> …`; deploy only if the lane owner wants it live (`make -C pmoves build-svc SVC=pmoves-ui && make -C pmoves recreate-svc SVC=pmoves-ui`; `make -C pmoves recreate-svc SVC=shape-attestation-bridge`). No pull is required for the recommended suit. | merge (+ build, container) | the two other lanes | 9 |
| 25 | Closeout | `make -C pmoves docs-reconcile`; `make -C pmoves sign-trail SUMMARY=… AGENT=<id>`; CLAIM/RELEASE rows written by each lane's own agent (this lane wrote none, by brief). | docs + CHIT | provenance | 11–24 |

### 6.4 Rule conflicts — stated, not relabelled as operator acts

| # | The step that cannot be an agent act under the repo's rules — or cannot run where the sequence would like it | Citation | Disposition |
|---|---|---|---|
| R1 | A row for the OpenCode harness doc in `AGENTS.md`'s doc table | root `AGENTS.md` §Hermes-Evolution, Normal Run Boundary: "A normal run must never directly edit … AGENTS.md" | excluded; it goes through the Hermes proposal flow |
| R2 | Flipping the fork's default branch to the hardened one (A0's shape); deleting the stray `codex-mini` / `dontlook` branches; archiving the 12 uncontested forks | GitHub writes with no make target or skill (`PLAN.md` §2.5: "an owner write on GitHub; no PR") | not scheduled. Not blocking: `.gitmodules` names the branch explicitly |
| R3 | Dispatching `fork-sync.yml` by hand (`gh workflow run fork-sync.yml`) | no make target wraps it, and raw `gh workflow` is hook-blocked (root `AGENTS.md`, Known Roads) | the first sync rides the skill's manual pattern (steps 11–12); the cron needs no dispatch once step 20 lands |
| R4 | Writing the pub-gate queue entry (step 2) | the manifest declares the writeback; no make target or skill performs it | stated; the room's agent does it through the notebook API |
| R5 | The approval flows on to the publisher, which releases approved content | `pmoves/services/publisher/publisher.py`; n8n `pmoves_content_approval.json` | a hazard rather than a conflict: the entry must be namespaced internal, or step 10 publishes the workorder |
| R6 | Any write inside the fork — creating the branch, pushing the patch set | the road is the `fleet-fork-sync` skill's git procedure, not a make target | stated; it runs after the approval as steps 11–12 |
| R8 | The three OS seats (step 21): writes in `PMOVES-omarchy`, `Pmoves-gos-platform_manifest` and `PMOVES-cloudflare-os`; `adevtool generate-manifest` needs an OS checkout | none of the three is in `.gitmodules`, `fork-sync.yml` or any make target; `UNATTENDED_NODE_BOOTSTRAP.md`: "documented make targets only" | stated: each rides the fork merge-commit route in its own scratch clone; no PMOVES.AI make target exists for them |
| R7 | The seat PR's `submodule-gitlink-gate` cannot pass before the branch exists | `.github/scripts/validate_submodule_gitlinks.sh`: "declared branch … does not exist" | an ordering fact: the PR is a draft with one red required check until step 11 |
| — | `pr-closeout-merge` runs `--admin --admin-author POWERFULMOVES` under the node's `gh` login | `pmoves/mk/preflight.mk:511` | sanctioned (AGENTS.md: it outranks every generic route) — disclosed: every merge commit is authored as the operator |

## 7. Not checked

- The tree inside the running A0 image (no `docker exec`); `move_dir` at upstream v2.16; whether `voice-relay/main.py` or `acp_registry_map.py` import a fork-only module; whether upstream v2.16 ships `fastapi`/`prometheus-client`/`anthropic`.
- `pmoves/scripts/cipher_token_provision.py` (added by #3588, not on `main`): the target's docstring says "never printed"; #3646's body says it prints a secret. Read it before step 13.
- How the pub-gate notebook emits `geometry.publish.gate.v1` for a queued entry (the `artifact_uri` it uses); whether the publisher releases an approval that is not namespaced internal; whether `PUBLISH_GATE_BRIDGE` and `EGRESS_PROTECTED_TERMS` are set on this node's hi-rag-gateway-v2.
- The 19-item list of slice A (not in the repo); whether `/sources/json` exists on the deployed notebook; whether `pmoves-ui` and `shape-attestation-bridge` are meant to run on SPARK.
- No fit verdict for any model; no benchmark; no vLLM image pulled; `qwen3-coder-next` co-residency.
- `~/.config/opencode` and `~/.opencode` contents (not opened); whether `{env:NAME}` is substituted inside `mcp.servers[].url`; whether v2.6.x still serves `opencode acp`.
- `lmstudio.ai/docs/app`, `build.nvidia.com/spark/comfyui`, `ai-sdk.dev` (not fetched). `Pmoves-hex` (unreviewed by every group).
- Contents of PRs #3588/#3646/#3645 beyond bodies and file lists; their CI state; whether #3646's stacked base still merges clean.
- The fork's build internals: what `packages/cli/script/build.ts` emits and where; where the version string is set; what `packages/plugins/` holds; whether the fork's Actions run on a fork at all; whether `install --binary` replaces an existing `~/.opencode/bin/opencode` cleanly.
- The server form's port (no `opencode` slot and no 4096 in `pmoves/configs/ports.yaml`); whether the hardened runtime needs anything beyond the compiled binary.
- Whether `pmoves/images.yaml` or `integrations-ghcr.matrix.json` is generated or hand-edited; which tool emits `submodule_skill_registry.json`.
- The PMOVES OS seats: which package source the PMOVES build takes on Omarchy (an Arch package or a mise HTTP backend); whether V2 MCP entries can be declared-but-disabled by env alone (the standalone switch — `enabled` / `disabled` semantics not read); how a GrapheneOS app project is built and signed; nothing was read in the three sibling repos beyond their manifests, the OpenCode rows and the manual page.
- The phrase "node-agnostic activation" was not found in `AGENTS.md` or `PMOVES_MOF_ARCHITECTURE.md`; the cited lines are the nearest statements.

## 8. Left behind

- This file, on `docs/opencoder-edition-workorder-2026-12-22` in the worktree `/home/powerfulmoves/agent-zero/PMOVES.AI-opencoder-plan` — revised 2026-12-22 for the operator's fork decision as a second commit; no clone, fetch, branch or push in the fork.
- Scratch under `/tmp/opencode/opencoder-plan/` (three read-only probe scripts: `ollama_tags.py`, `hubtags.py`, `mdfacts.py`/`mdtoml.py`). No secrets; safe to delete.
- No stash; no docker or make state changed; no env file opened; no other worktree edited; no register row; `sign-trail` not run.
