# WORKORDER — the PMOVES OpenCode edition (OPeN-CoDeR): map, model suit, A0 overlay road, slice A, sequence

**Author:** delivery subagent (OpenCode, `zai-coding-plan/glm-5.4`) · 2026-12-22 · node `PMOVES-SPARK` (GB10, 128 GB unified)
**Status:** OPEN — one operator act only: the approval, from DARKXSIDE's room (§6.2, step 10). Everything else is an agent act through a named road.
**Revised 2026-12-22 — operator decision, which overrides the first verdict:** PMOVES-OPeN-CoDeR is **not** a pin and a bookmark. It becomes a full fork seated as a submodule, the way `PMOVES-Agent-Zero` is, and **a PMOVES build of OpenCode from that fork** is what runs on the node and ships in the PMOVES OS stack. The earlier verdict is kept in §1.4 marked superseded; §0, §1.2–§1.6, the map's first row and §6 are rewritten to match.
**Scope:** `note.md` (72 unique URLs: 65 POWERFULMOVES repos + OpenCode plugin/SDK docs, NVIDIA's Spark vLLM pages, LM Studio) — treated as the whole scope; **PMOVES-OPeN-CoDeR at the center.**
**Inputs read, not redone:** `roster-check.md`, `g1-opencode-harness.md`, `g2-vllm-inference.md`, `g3-services-platform.md`, `PLAN.md` (all in `/tmp/opencode/opencode-agint/`).
**Mode:** read-only everywhere except this file. Measured today: `gh api` reads, `GET /api/{version,tags,ps}` on both Ollama daemons, `git show`/`git grep` on `origin/main`, one `opencode --version`, one read-only `docker ps`. No stash, no state-changing docker or make, no env file opened, no secret printed, no other worktree edited, **no register row written** (by brief), `sign-trail` not run (state-changing make — for the lane owner).

---

## 0. The answer in brief

- **The edition is a PMOVES build plus an in-repo overlay.** It runs a **PMOVES build of OpenCode from the fork** `PMOVES-OPeN-CoDeR` (branch `PMOVES.AI-Edition-Hardened`, seated as a submodule like `PMOVES-Agent-Zero`) and adds, inside PMOVES.AI, the overlay that needs no fork code: the `opencode-pmoves` launcher, `.opencode/opencode.jsonc`, `.opencode/agents/{delivery,control,memory}.md`, the skills projected from `skills/PMOVES-skills`, and the model suits. PRs #3588 and #3646 already draft the overlay (§1.3 names the deltas).
- **Fork verdict — superseded 2026-12-22.** The first verdict (pin and a bookmark) is withdrawn by the operator's decision. The fork becomes a full fork: hardened branch, PMOVES code on it, gitlink promotion, PMOVES build, PMOVES OS membership (§1.4, §1.5).
- **The fork road (§1.5):** cut `PMOVES.AI-Edition-Hardened` at the latest release `v2.6.6`; land the PMOVES plugin, the build stamp, the image Dockerfile and `PMOVES.AI_INTEGRATION.md` **in the fork**; keep providers, permissions, agents, skills and suits **in PMOVES.AI**; seat the submodule in one PR that mirrors A0's; publish through the existing GHCR make road; switch the node in three reversible layers.
- **PMOVES OS (§1.6):** no stack manifest exists in the repo. Membership is recorded in the two generated lists the planned host image already bakes — the PMOVES launcher set and the host-CLI list — plus the compose service. No manifest is invented.
- **Model suit:** PR #3646's choice holds against the evidence — `qwen3-coder:30b` interactive default, `nemotron-3-super` offline — plus `qwen3:30b-a3b` as utility (the only tag on *both* Ollama daemons) and `qwen3:8b` as the small model. Every chat candidate's fit is **unmeasured** (§3).
- **A0: the operator's earlier premise did not hold as stated.** The fork's 61 commits are not additive config: 24 files are new, 18 edit upstream files in place, and upstream v2.16 still lacks three of those patches. The PMOVES layer is baked into an image, not mounted. §4.5 states both roads and recommends the thin overlay image; it stands as written, and notes that the OpenCode decision pulls the other way (§4.5).
- **Slice A:** validate in the lane's own worktree, commit the 7 applied items as 5 concern-split commits, rebase (15 behind), open one PR that names the 12 descoped items (§5).
- **Sequence:** 9 non-mutating steps, 1 approval, 15 mutating agent acts, each citing the approval and naming its make target or skill (§6). Rule conflicts are stated rather than relabelled (§6.4).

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
| **The project config** | `.opencode/opencode.jsonc`: built-in `ollama` provider + `providers.tensorzero` (`/openai/v1`), `mcp.servers.*` in the V2 shape, `model: ollama/qwen3-coder:30b` | repo file | PR #3646 (open) |
| **Three-Body** | `.opencode/agents/{delivery,control,memory}.md` with the denials each body carries; `.opencode/README.md` (claim → sign → release) | repo files | PR #3646 (open) |
| **Skills** | projected from `skills/PMOVES-skills` (the source of truth) through `skills:` entries or `.opencode/skills/`; `.claude/skills` (39) is already visible by V2 compatibility | `skills:` config | **delta** — #3646 deliberately adds none |
| **Model suits** | `qwen3-coder-30b` (interactive default), `nemotron-3-super` (offline), agent profile `opencode_spark.yaml` | `pmoves/configs/model-suits/`, `pmoves/configs/agent-profiles/` | PR #3646 (open); fit unmeasured |
| **Known Roads** | the damage-control table as `permissions` deny/ask on `shell` | `.opencode/opencode.jsonc` | **delta** — #3646 carries no `permissions` key |
| **The plugin** | identity context in a bare session, `shell.create.before` redirect to Make targets, `/claim` and `/release`, push | **in the fork**, on `PMOVES.AI-Edition-Hardened`, shipped inside the build (§1.5 b) | **delta** — none exists (0 `@opencode/plugin` matches in PMOVES.AI) |

Two layers, per the operator's decision: the **fork** carries the code the edition needs (the plugin, the build stamp, the image build); **PMOVES.AI** carries everything that is config. Upstream code is still not edited in place — the fork's hardened branch adds to the upstream tree, and fork-sync keeps it current (§1.5).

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

**(b) What must be code in the fork, and what stays config in PMOVES.AI**

| Must be code in the fork (on `PMOVES.AI-Edition-Hardened`) | Why it cannot be config | Stays in PMOVES.AI |
|---|---|---|
| the PMOVES plugin package — identity context in a bare session, the Known Roads redirect (`shell.create.before`), `/claim` and `/release`, push | hooks and commands are plugin-only surfaces, and the plugin ships inside the build | `.opencode/opencode.jsonc`: `providers` (built-in `ollama`, `providers.tensorzero` on `/openai/v1`), `mcp.servers.*`, the model pin |
| a PMOVES build stamp on the binary (`+pmoves.<gitlink>`, through the fork's version script) | without it nothing on the node can tell the PMOVES build from the upstream binary | the `permissions` list that mirrors the Known Roads table |
| a root `Dockerfile` (the `PMOVES-Agent-Zero` `DockerfileLocal` precedent) and the lint / Trivy policy | the image must build from the fork alone for `pmoves/images.yaml` | `.opencode/agents/*`, the skills projection, the model suits, the agent profile |
| `PMOVES.AI_INTEGRATION.md` | the Integration Overlay Standard — every fork carries one (`.claude/context/submodules.md`) | the `opencode-pmoves` launcher family, `cli_tools.yaml`, the compose service, `ports.yaml`, `OPENCODE_IMAGE` |

The **provider is config, not code**: TensorZero is an openai-compatible provider entry. A provider package is needed only if routing or telemetry must sit in the request path. No upstream file is edited in place.

**(c) The seat — the mirror of `PMOVES-Agent-Zero`.** One PMOVES.AI PR:

| Artifact | `PMOVES-Agent-Zero` today | `PMOVES-OPeN-CoDeR` |
|---|---|---|
| `.gitmodules` | path `PMOVES-Agent-Zero`, the fork URL, `branch = PMOVES.AI-Edition-Hardened` | `[submodule "PMOVES-OPeN-CoDeR"]`: path = the repo name (no rename hazard), `url = https://github.com/POWERFULMOVES/PMOVES-OPeN-CoDeR.git`, `branch = PMOVES.AI-Edition-Hardened` |
| gitlink | `3290759a1` | the hardened tip: `git update-index --add --cacheinfo 160000,<sha>,PMOVES-OPeN-CoDeR`; commit `chore(submodules): seat PMOVES-OPeN-CoDeR …` |
| `pmoves/config/fork_registry.json` | `{upstream: agent0ai/agent-zero, sync: true, branch: PMOVES.AI-Edition-Hardened, reason}` | `{upstream: anomalyco/opencode, sync: false, branch: PMOVES.AI-Edition-Hardened, reason}` first; `sync: true` only together with step 20 |
| `pmoves/scripts/verify-submodules.sh` | `check_submodule "PMOVES-Agent-Zero" "$EXPECTED_BRANCH"` (L82) | the same line for `PMOVES-OPeN-CoDeR` |
| `pmoves/Makefile` `submodule-integrity` | `--required-initialized PMOVES-Agent-Zero` | add `--required-initialized PMOVES-OPeN-CoDeR` |
| `pmoves/config/agent_registry.yaml` | `agent_zero.submodule: "PMOVES-Agent-Zero"` | `opencode.submodule: "PMOVES-OPeN-CoDeR"`; fix `overlay.launcher`; `topology.compose_profile: agents` once the service exists |
| doc homes | `SUBMODULE_CODEX_HOMES/PMOVES-Agent-Zero.md`; rows in `.claude/context/submodules.md`, `SERVICE_DOCS_MATRIX.md` (L29, L108), `.claude/CATALOG.md` (L28) | `SUBMODULE_CODEX_HOMES/PMOVES-OPeN-CoDeR.md` **in the same PR** (the README's rule; `make -C pmoves codex-audit`) and the same three rows |

Gates the seat PR passes: `submodule-gitlink-gate` (the gitlink must be **on** the declared branch — `compare/<branch>...<gitlink>` reads `behind` or `identical`; it fails while the branch does not exist), `make -C pmoves submodule-integrity` before and after the pointer change, `make -C pmoves submodule-branch-policy-check`, `python3 pmoves/tools/fork_registry_ratchet.py` (rules 4 and 5), `make -C pmoves codex-audit`.

**(d) The build road — modelled on A0.** `pmoves/services/opencode/Dockerfile` with context `.` (the A0 shape): stage 1 clones the fork at the **promoted gitlink** (`ARG OPENCODE_REF`, cache-busted by the branch ref URL as the A0 Dockerfile does), `bun install --frozen-lockfile`, `bun run --cwd packages/cli build`; stage 2 is the hardened runtime (uid 65532, `cap_drop: ALL`, the compiled `opencode`). Publish: an entry in `pmoves/images.yaml` (`repo: PMOVES-OPeN-CoDeR`, `ref: heads/PMOVES.AI-Edition-Hardened`, `image: ghcr.io/powerfulmoves/pmoves-opencode`), a row in `.github/workflows/integrations-ghcr.matrix.json` (multi-arch, SBOM, its own Trivy ignore file, a verify port), and `OPENCODE_IMAGE` in `env.shared.example` under the `AGENT_ZERO_IMAGE` convention. Targets, in order: `make -C pmoves ghcr-build-one IMAGE=opencode` → `make -C pmoves ghcr-prepublish-one IMAGE=opencode` (the Trivy gate) → `make -C pmoves ghcr-dispatch-one IMAGE=opencode`.

**(e) How the node switches from the upstream binary to the PMOVES build** — three layers, each reversible:

1. **Server form.** Service `opencode` in the agents tier: `docker-compose.agents.yml` (`build:` as `agent-zero` has) and `docker-compose.agents.images.yml` (`image: ${OPENCODE_IMAGE:-ghcr.io/powerfulmoves/pmoves-opencode:pmoves-latest}`), a port from the `ports.yaml` allocator, `opencode` added to `AGENT_SERVICES` (`pmoves/Makefile:3088`). Up: `make -C pmoves up-agents`; published: `make -C pmoves up-agents-published`.
2. **Host CLI.** New target `opencode-host-install` (it exists only after step 14): extract the compiled binary from the published image and install it with **the fork's own installer flag** — `bash PMOVES-OPeN-CoDeR/install --binary <path>` — which writes `~/.opencode/bin`, the path every launcher and config already uses. `pmoves/configs/cli_tools.yaml` `opencode.install.linux` changes from the upstream `curl … | bash` to that target; `check` stays `opencode --version`. Verify: `make -C pmoves cli-check`.
3. **Launcher.** `opencode-pmoves` (#3588) resolves the PMOVES build first and never labels an upstream binary as the edition; the `opencode-bootstrap-check` target (#3646) gains a build line that reads the stamp.

Rollback: the recorded upstream line — the upstream installer with `VERSION=v2.6.5`.

**(f) Keeping it current.** After step 20, `fork-sync.yml` (daily 06:00 UTC) merges upstream `dev` into `PMOVES.AI-Edition-Hardened` — the branch `.gitmodules` names, never `dev` — and opens a PR on the fork; the gitlink follows by the `pmoves-submodule-fleet` promotion (the compare must read `ahead`; `diverged` = STOP).

### 1.6 PMOVES OS — what exists

**No PMOVES OS stack manifest or image list exists in the repo.** Searched: the whole tree for `PMOVES OS`, `pmoves-os`, `os stack`, `stack manifest`, `image list`, and the org for an OS-named repository. What exists:

- `plans/HYPERAGINTZ_ORCHESTRATION_SCOPE_2026-09-19.md` §A.2 names "the PMOVES OS forks" — `PMOVES-omarchy` (Arch/Hyprland: "Danger Room host-OS candidate" and "a PMOVES-branded dev desktop"), the GrapheneOS forks, `PMOVES-Darkmatter`, `PMOVES-warp`, `PMOVES-cloud` — and describes the host image in lane **W2-4** (never CLAIMed): *"base E2B template + PMOVES launcher set + CHIT carry pre-baked"*.
- The **PMOVES launcher set** is a generated manifest: `deploy/provision/launchers.manifest.json` (`identity_count 12`, `tool_count 8`; every file `managed_by: generator`; emitted by `pmoves/tools/pmoves_launcher_generator.py`). The `opencode-pmoves` family joins it with #3588 — there are 0 `opencode` relpaths on `main` today.
- `pmoves/configs/os-images.yaml` lists node install ISOs (Ubuntu, Proxmox) — not a PMOVES OS. `PMOVES-cloudflare-os` is an unrelated fork. One prose mention exists: `pmoves/configs/tac_trees/pinokio-p7.tac.yaml:335`, "the boundary between Pinokio JS space and PMOVES OS space".

**Where OpenCode's membership should be recorded — without inventing a manifest:** in the two generated lists the planned host image already bakes — the launcher set (through the generator; never hand-edited) and the host-CLI list (`pmoves/configs/cli_tools.yaml`) — plus the compose service the stack brings up. The stack itself has no membership list; that list belongs to the W2-4 lane's own image-build repo, which does not exist yet. Proposed: the W2-4 owner records the membership where the template build reads it, and OpenCode's entry cites the gitlink, `OPENCODE_IMAGE` and the launcher family. Nothing is created here.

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

File edits on a lane branch and pushes to PMOVES.AI are PR preparation. **Nothing here writes to the fork, merges, builds, recreates, mints or pulls.**

| # | Lane | Act — and its road | Unblocks | Depends on |
|---|---|---|---|---|
| 1 | `docs/opencoder-edition-workorder-2026-12-22` | **This workorder PR** (#3651), opened against `main` and revised by this commit. | an artifact to approve | — |
| 2 | `darkxsides.room` (the room's agent) | **Queue the workorder at the pub-gate**: the `darkxside` notebook workspace, thread `pub-gate-queue`, page `gate`, namespaced internal. Read-only pre-checks: the bridge is enabled and the egress denylist is non-empty (else every gate-open is HELD — `PUB_GATE_BRIDGE.md`); the publisher files an internal approval instead of releasing it. Road: the notebook writeback — **no make target or skill performs it (R4)**. | 10 | 1 |
| 3 | #3588 and #3646 | Read-only re-verification: `python3 pmoves/tools/pmoves_launcher_generator.py --check`; `make -C pmoves pr-closeout-audit PR=3588 EXPECTED_HEAD=<full sha>` and the same for #3646 (fail-closed audit, no merge); read `pmoves/scripts/cipher_token_provision.py` and confirm it never prints. | 16, 17 | — |
| 4 | Fork readiness — read-only (`pmoves-submodule-fleet` skill) | `bash .claude/skills/pmoves-submodule-fleet/scripts/fleet_audit.sh` (local refs, exits 0); `gh api` compares: fork `dev` vs upstream `dev` (0 ahead / 131 behind today), tag `v2.6.6` = `bd15a6c20e7f…`; read `packages/cli/script/build.ts` and the version script to fix the compile and stamp points; read `packages/plugins/` to place the PMOVES plugin; list `pmoves/configs/ports.yaml` for a free slot. | 5, 6, 7 | — |
| 5 | `feat/opencoder-submodule-seat` | **Open the seat PR as a draft** (§1.5 c): the `.gitmodules` entry, the gitlink at the planned hardened tip, `fork_registry.json` (`sync: false` + reason), `verify-submodules.sh`, `submodule-integrity`, `agent_registry.yaml` `submodule:`, the codex home and the three doc rows. Its `submodule-gitlink-gate` is **red by design** until step 11 creates the branch (R7). | 13 | 4 |
| 6 | `feat/opencoder-build-and-run` | **Open the PR** (§1.5 d–e): `pmoves/services/opencode/Dockerfile`, `pmoves/images.yaml`, the `integrations-ghcr.matrix.json` row, the compose service and images overlay, the `ports.yaml` slot, `AGENT_SERVICES`, `OPENCODE_IMAGE`, the `opencode-host-install` target, the `cli_tools.yaml` switch, the launcher's build resolution, the bootstrap-check build line. Read-only: `python3 pmoves/tools/validate_dockerfile_paths.py`, `validate_composes.py`, `port_registry_ratchet.py`, `make -C pmoves build-gate-dry`. | 14, 15, 18 | 4 |
| 7 | The fork's patch set — **authored, not pushed** | Prepare, against `v2.6.6` in the lane's scratch clone (the `fleet-fork-sync` blobless clone, nothing pushed): the plugin package, the build stamp, the root `Dockerfile`, `PMOVES.AI_INTEGRATION.md`, the lint/Trivy policy. Record `bun install --frozen-lockfile` and the tree's `check` output. A fork write is mutating, so the push waits for step 12. | 12 | 4 |
| 8 | The in-repo overlay | **Open the PRs**: `feat/opencode-permissions-known-roads` (stacked on #3646); the ACP-pin PR in `PMOVES-registry`; the skills lane's step 0 (commit the untracked workorder by explicit path). | 19 | — |
| 9 | A0 and slice A | **Open the PRs**: `feat/a0-upstream-overlay` (§4.5; Three-Body ACK block written before merge) and the slice-A PR (§5: validate, commit by concern, rebase, the twelve descoped items named) — the latter in its own worktree, by the lane owner's agent. | 22, 23 | — |

### 6.2 Part 2 — the approval: the single operator act

| # | Who | Act | Recorded as | Unblocks | Depends on |
|---|---|---|---|---|---|
| **10** | **The operator** | **In DARKXSIDE's room** (`darkxsides.room`): select the queued workorder in the pub-gate notebook (`/notebook/darkxside`, thread `pub-gate-queue`) and **open the gate for it** — or hold it (§6.0). | `content.publish.approved.v1` with `approved_by: DARKXSIDE` + the `pages/gate-log` append; the publisher's audit row. This event is the **authority** for 11–25. | 11–25 | 1–9 |

### 6.3 Part 3 — after the approval: mutating, each step citing step 10 and naming its road

Every "Kind" below — a fork write, a merge, a build, a container, a token, a pull — is an **agent act** through a sanctioned road. Each PR merged here carries an **Authority** line repeating the approval's `approved_by`, `artifact_uri` and timestamp.

| # | Lane | Act — and its road | Kind | Unblocks | Depends on |
|---|---|---|---|---|---|
| 11 | The fork's branches | **Create `PMOVES.AI-Edition-Hardened` at `v2.6.6` and fast-forward the `dev` mirror** — the §1.5 (a) commands (the `fleet-fork-sync` manual pattern; fresh branches, no force). Road: the skill — **no make target wraps a fork write (R6)**. | fork write | 12, 13 | 5, 10 |
| 12 | The fork's content | Push the patch set as `feat/pmoves-overlay`; `gh pr create --repo POWERFULMOVES/PMOVES-OPeN-CoDeR --base PMOVES.AI-Edition-Hardened`; the fork's CI (lint, typecheck, Trivy) is the gate; merge with a **merge commit**: `gh pr merge <n> --repo POWERFULMOVES/PMOVES-OPeN-CoDeR --merge --admin` — valid on forks, never squash (the `fleet-fork-sync` skill). | fork write + merge | 13 | 7, 11 |
| 13 | `feat/opencoder-submodule-seat` | Move the gitlink to the new hardened tip (`git update-index --cacheinfo 160000,<sha>,PMOVES-OPeN-CoDeR`; the compare must read `ahead`); `make -C pmoves submodule-integrity` before and after; `make -C pmoves submodule-branch-policy-check`; `python3 pmoves/tools/fork_registry_ratchet.py`; `make -C pmoves codex-audit`; mark ready; `make -C pmoves pr-closeout-audit PR=<n> EXPECTED_HEAD=<sha>`; `make -C pmoves pr-closeout-merge PR=<n> EXPECTED_HEAD=<sha> CONFIRM='MERGE <n> @ <sha>'` (the `pmoves-pr-merge` skill). | merge | the fork is in the tree | 5, 12 |
| 14 | `feat/opencoder-build-and-run` | Merge it (`pr-closeout-merge`); then `make -C pmoves ghcr-build-one IMAGE=opencode` → `make -C pmoves ghcr-prepublish-one IMAGE=opencode` → `make -C pmoves ghcr-dispatch-one IMAGE=opencode`. | merge + build | the PMOVES build | 6, 13 |
| 15 | The server form | `make -C pmoves secrets-funnel` → `make -C pmoves up-agents` (published images: `make -C pmoves up-agents-published`); health on the registered port. | container | OpenCode as a stack service | 14 |
| 16 | #3588, #3646 | `make -C pmoves pr-closeout-merge PR=3588 EXPECTED_HEAD=<sha> CONFIRM='MERGE #3588 @ <sha>'`; retarget #3646 to `main`, `pr-closeout-audit`, `pr-closeout-merge`. | merge | the launcher and config the build runs with | 3, 10 |
| 17 | `spark-opencode` token | `make -C pmoves cipher-token-provision AGENT=spark-opencode` — mints and binds into `pmoves/.env.local`, **never printed** (`pmoves/Makefile:6359`). Confirm only through the boolean `cipher_token` line of the bootstrap check #3646 adds (the `opencode-bootstrap-check` target), never by reading the file. | token | 18 | 16 |
| 18 | The node switch | Run the `opencode-host-install` target (from the build-and-run PR: extract from the published image, then the fork installer's `--binary`); `make -C pmoves cli-check`; one session through `opencode-pmoves-spark`; run the `opencode-bootstrap-check` target and read the build line. Rollback: the upstream installer with `VERSION=v2.6.5`. | install (node-local) | the PMOVES build on the node | 14, 16, 17 |
| 19 | The in-repo overlay | `make -C pmoves pr-closeout-merge PR=<n> EXPECTED_HEAD=… CONFIRM=…` for each PR of step 8; the `PMOVES-registry` ACP-pin PR through that repository's own road. | merge | Known Roads and skills inside OpenCode | 8, 16 |
| 20 | Fork-sync enrollment | One PR: `fork_registry.json` → `sync: true` with its reason; the `FORKS` line `anomalyco/opencode\|PMOVES-OPeN-CoDeR\|\|dev` and the matching policy list and App-token `repositories:` block in `fork-sync.yml`; `python3 pmoves/tools/fork_registry_ratchet.py` (rule 5); merge via `pr-closeout-merge`. From then on the daily cron (06:00 UTC) needs no dispatch. | merge | the fork stays current | 13 |
| 21 | Fit verdict | Eval cassette (`uv` + `requirements.lock`: `lm-eval==0.4.13`, `guidellm==0.9.0`); Half A then Half B (G2 §5) against `ollama/qwen3-coder:30b` on the host daemon; record `fit.opencode` as measured with the pins; PR; merge. It loads a model, so it sits after the approval. | measurement | the suit's first measured verdict | 16 |
| 22 | A0 | Merge #3645 if its lane is ready, then the overlay lane (`pr-closeout-merge`; Three-Body ACK block in `AGNOTE4482_SIGNOFF_CHECKLIST.md`); `make -C pmoves build-svc SVC=agent-zero` → `make -C pmoves secrets-funnel` → `make -C pmoves recreate-svc SVC=agent-zero` → `make -C pmoves health-agent-zero` → `make -C pmoves agents-headless-smoke`. Fork side: nothing. | build + container | latest upstream A0 under PMOVES | 9 |
| 23 | Slice A | `make -C pmoves pr-closeout-merge PR=<n> …`; deploy only if the lane owner wants it live: `make -C pmoves build-svc SVC=pmoves-ui && make -C pmoves recreate-svc SVC=pmoves-ui` and `make -C pmoves recreate-svc SVC=shape-attestation-bridge`. | merge (+ container, optional) | the WIP off the at-risk list | 9 |
| 24 | Model tags | **None required** for the recommended suit. Only if the suit decision changes: `make -C pmoves model-pull MODEL=<tag>` (compose daemon) or `make -C pmoves spark-ollama-pull MODEL=<tag>` (host daemon). | pull (conditional) | a changed suit | 23 |
| 25 | Closeout | `make -C pmoves docs-reconcile`; `make -C pmoves sign-trail SUMMARY=… AGENT=<id>`; CLAIM/RELEASE rows written by each lane's own agent (this lane wrote none, by brief). | docs + CHIT | provenance | 11–23 |

### 6.4 Rule conflicts — stated, not relabelled as operator acts

| # | The step that cannot be an agent act under the repo's rules — or cannot run where the sequence would like it | Citation | Disposition |
|---|---|---|---|
| R1 | A row for the OpenCode harness doc in `AGENTS.md`'s doc table | root `AGENTS.md` §Hermes-Evolution, Normal Run Boundary: "A normal run must never directly edit … AGENTS.md" | excluded; it goes through the Hermes proposal flow |
| R2 | Flipping the fork's default branch to the hardened one (A0's shape); deleting the stray `codex-mini` / `dontlook` branches; archiving the 12 uncontested forks | GitHub writes with no make target or skill (`PLAN.md` §2.5: "an owner write on GitHub; no PR") | not scheduled. Not blocking: `.gitmodules` names the branch explicitly |
| R3 | Dispatching `fork-sync.yml` by hand (`gh workflow run fork-sync.yml`) | no make target wraps it, and raw `gh workflow` is hook-blocked (root `AGENTS.md`, Known Roads) | the first sync rides the skill's manual pattern (steps 11–12); the cron needs no dispatch once step 20 lands |
| R4 | Writing the pub-gate queue entry (step 2) | the manifest declares the writeback; no make target or skill performs it | stated; the room's agent does it through the notebook API |
| R5 | The approval flows on to the publisher, which releases approved content | `pmoves/services/publisher/publisher.py`; n8n `pmoves_content_approval.json` | a hazard rather than a conflict: the entry must be namespaced internal, or step 10 publishes the workorder |
| R6 | Any write inside the fork — creating the branch, pushing the patch set | the road is the `fleet-fork-sync` skill's git procedure, not a make target | stated; it runs after the approval as steps 11–12 |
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
- The PMOVES OS: nothing beyond §1.6 was found; the W2-4 lane's image-build repo was not looked for outside this tree.

## 8. Left behind

- This file, on `docs/opencoder-edition-workorder-2026-12-22` in the worktree `/home/powerfulmoves/agent-zero/PMOVES.AI-opencoder-plan` — revised 2026-12-22 for the operator's fork decision as a second commit; no clone, fetch, branch or push in the fork.
- Scratch under `/tmp/opencode/opencoder-plan/` (three read-only probe scripts: `ollama_tags.py`, `hubtags.py`, `mdfacts.py`/`mdtoml.py`). No secrets; safe to delete.
- No stash; no docker or make state changed; no env file opened; no other worktree edited; no register row; `sign-trail` not run.
