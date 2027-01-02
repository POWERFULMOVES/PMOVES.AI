# PMOVES Repo Fold-In — `note.md` v3 Review

- **Source:** operator `note.md` (repo root, untracked, read 2026-12-24) — 165 fork lines, **162 unique repos**
- **Companion to:** PR #3656 `docs/repo-foldin-plan` (spark-crush) — `REPO_FOLDIN_RESEARCH_AND_PLAN_2026-12-22.md`, called "the plan" below. Measurement started at `369b97280`. Crush pushed `3999a3691` (05:18Z) and `e7bb068a0` (06:33Z) while the review was under way; it was re-checked against `e7bb068a0` before publication.
- **Lane:** review only. Nothing was folded, pushed or filed. PR #3656's branch and `wt-foldin` were not touched.
- **Method:** every number here was measured 2026-12-24 from PMOVES-SPARK through the GitHub GraphQL/REST API and `git` against `origin/main` at `970394257` (§12 reproduces). No figure is carried over from the plan unverified.

---

## 1. Summary

1. **The note holds 162 unique repos, and the plan is still moving.** Crush's §12.3 (pushed during this review) now covers the 24 Charm forks it had not yet researched, and its §12.4 (pushed 06:33Z) delivers the Hermes verdicts. §5 reconciles this review's interim Hermes table with §12.4.
2. **Nine note repos are already submodules.** Four that the plan proposes to fold are already linked — `CyPHeR` (≡ `Pmoves-cipher`), `ollama`, `hermes-agent`, `pmoves-pipecat` — and §12.3 adds a fifth, `crush-keygen` (≡ `pmoves-keygen`). Three of these were invisible to the plan because GitHub renames answer at the old name.
3. **Three of §12.3's premises do not hold** (§3, rows 14–16). `crush-vhs` and `crush-gum` are not second forks of the wired `pmoves-vhs` / `pmoves-gum`; they are the same repositories, renamed. Soft Serve is sunset upstream. `crush-keygen` is already linked.
4. **Verdicts for the new repos.** Crush satellites: 5 fold (all agreeing with §12.3), 3 already in, 2 registry-only where §12.3 says submodule, 2 decisions carried from §12.1, 30 skip. Hermes family: reconciled with the plan's §12.4 — 17 of 23 agree, and of the four that differ three are a matter of timing.
5. **Mechanics gaps to close before Wave 1** (§9): resolve renames before the collision check; sync forks to upstream before cutting Hardened branches (50 forks that are not gitlinks are behind upstream — median 19 commits, worst 1,417); budget recursive CI checkouts (10 workflows do them; the plan says none).
6. **PR state.** Both #3610 (crush gitlink promotion) and #3656 (the plan) are blocked only on an approving review. On `e7bb068a0` the plan has 23 checks green and 14 skipped, and both Codex threads are resolved.
7. **No register CLAIM row exists for `docs/repo-foldin-plan`**, in the local checkout or on `origin/main`.

## 2. Count reconciliation

| Bucket | Count | Repos |
|---|---|---|
| Unique repos in `note.md` | 162 | 165 lines minus 3 duplicates (§6) |
| — the root itself | 1 | `PMOVES.AI` |
| — already a submodule (gitlink in `.gitmodules`) | 9 | `PMOVES-DoX`, `PMOVES-Creator`, `PMOVES-CRuSH`, `PMOVES-CyPHeR`, `PMOVES-OpenRoom`, `PMOVES-ollama`, `PMOVES-hermes-agent`, `Pmoves-crush-keygen`, `PMOVES-KeYlOkODe` |
| — already nested in `PMOVES-crush/.gitmodules` | 2 | `Pmoves-crush-vhs`, `Pmoves-crush-gum` |
| — already sync-registered, no gitlink | 1 | `Pmoves-pipecat-context-hub` |
| — Hardened branch exists, not linked | 2 | `PMOVES-CLaUDe-CoDe`, `PMOVES-garage` |
| **Remaining fold-in candidates** | **149** | 98 of the 162 are tip-identical to upstream and single-branch |

Across all 162: 100 tip-identical to upstream, 60 diverged, 2 first-party (`PMOVES.AI`, `PMOVES-DoX`). Combined hosting size is 12,301 MiB; gitlinks carry none of it.

## 3. Corrections to the plan (each verified)

| # | The plan says | Measured | Plan § |
|---|---|---|---|
| 1 | "4 already integrated" | 9 submodules + 2 nested + 1 sync-registered (§2) | §1 |
| 2 | `PMOVES-CyPHeR` → new "submodule" | Already the `Pmoves-cipher` submodule. `POWERFULMOVES/Pmoves-cipher` redirects to `PMOVES-CyPHeR`; one Hardened tip `a63831e9` | §4, §6 |
| 3 | ollama family: "3 fold", including `PMOVES-ollama` | Already a submodule (`PMOVES-ollama`, Hardened). Only the service overlay is new | §12.1 |
| 4 | Hermes: "`hermes-agent` fold (submodule)" | Already a submodule (`PMOVES-hermes-agent`, Hardened, in fork-sync). Acknowledged in §12.4 | §12.1 |
| 5 | Crush/Charm: "19" | 42 satellites; §12.1 researched 19 and §12.3 sweeps the other 24 (rows 14–16) | §12.1 |
| 6 | "current CI already checks out without submodules" | False — 10 of the 69 workflows using `actions/checkout` set `submodules: recursive`. **Addressed at `e7bb068a0`**; it names one workflow | §5 step 8 |
| 7 | adding to `fork_registry.json` registers sync | Not by itself: the ratchet also requires the `FORKS=` block **and** the GitHub App `repositories:` scope. **Addressed at `e7bb068a0`**; it names the two lists, not the scope | §5 step 4 |
| 8 | Hardened branch "existence" is the check | Existence is not currency: `CLaUDe-CoDe` Hardened is 617 behind its own `main`; `garage` Hardened has 0 PMOVES commits and is 186 behind `main-v2` | §5 step 2 |
| 9 | — (no upstream sync step) | 55 of the 60 diverged forks are behind upstream | §5 |
| 10 | collision pre-check: "diff new names" | A name diff misses renames; already-integrated repos would be re-folded | §5 step 7 |
| 11 | `pmoves-pipecat` is a gap to fold | Already a submodule | §8.2 |
| 12 | NATS / pipecat repos to register | `PMOVES-natscli-CHIT-EeZz`, `Pmoves-nats.net`, `Pmoves-pipecat-mcp-server`, `Pmoves-pipecat-client-web-transports` are already in the `fork-sync.yml` `FORKS=` block | §8.1–8.2 |
| 13 | Hermes research "in-flight (ctx `WAhin0TF`)" | Delivered as §12.4 at `06cb5852a`; §5 below reconciles | §12 |
| 14 | `Pmoves-crush-vhs` is "a second fork of the same upstream" as the wired `pmoves-vhs`; "same shape as `crush-gum` vs `pmoves-gum`" | Same repository. `pmoves-vhs` and `pmoves-gum` redirect to `Pmoves-crush-vhs` / `Pmoves-crush-gum` (identical repo IDs). Upstream's fork list holds exactly one POWERFULMOVES fork of `vhs`. There is nothing to dedupe — but the nested URLs are pre-rename (§7) | §12.3 |
| 15 | Soft Serve "+ `git-lfs-transfer` + `soft-serve-action`" → "fleet git-hosting candidate … submodule+integration" | Upstream README: "we've sunset Soft Serve … No further security updates" | §12.3 |
| 16 | `Pmoves-crush-keygen` + `melt` → "submodule" | `crush-keygen` is already the `pmoves-keygen` submodule (renamed). `melt` is new | §12.3 |

Items 6 and 7 were the two Codex P2 threads on #3656. Both held, the plan addressed both at `e7bb068a0`, and both threads are now resolved.

The 10 recursive-checkout workflows: `provider-verifier`, `build-images`, `submodule-smoke`, `submodule-freshness`, `integrations-ghcr`, `self-hosted-builds-hardened`, `yt-dlp-bump`, `self-hosted-builds`, `image-staleness-ratchet`, `dsh-build-check`.

## 4. Crush/Charm satellites — 42 repos against §12.3

38 of the 42 were forked 2026-12-23/24. The family was renamed at the same time (`pmoves-<lib>` → `Pmoves-crush-<lib>`). This is the measured view of all 42; where there is no contrary evidence, the verdict follows the plan's call.

**ahead / behind** = the fork's default branch against upstream's default branch. **last push** = months since the fork was pushed. **size** = GitHub hosting size in MiB.

| Note line · repo | Upstream | ahead / behind | size | last push | Verdict |
|---|---|---|---|---|---|
| L120 `Pmoves-crush-cvt` | `charmbracelet/cvt` | 0 / 0 | 2 | 0.0 | **SKIP** — Charm library/tool; tip-identical bookmark. §12.3 agrees |
| L121 `Pmoves-crush-fantasy` | `charmbracelet/fantasy` | 0 / 0 | 10 | 0.0 | **DECISION** — Go agent SDK (§12.1: go.mod replace only when PMOVES adds hooks) |
| L122 `Pmoves-crush-x` | `charmbracelet/x` | 0 / 0 | 4 | 0.0 | **SKIP** — Charm library/tool; tip-identical bookmark. §12.3 agrees |
| L123 `Pmoves-crush-lipgloss` | `charmbracelet/lipgloss` | 0 / 0 | 2 | 0.1 | **SKIP** — Charm library/tool; tip-identical bookmark. §12.3 agrees |
| L124 `Pmoves-crush-turtle` | `charmbracelet/turtle` | 0 / 0 | 9 | 0.2 | **SKIP** — Charm library/tool; tip-identical bookmark. §12.3 agrees |
| L125 `Pmoves-crush-nur` | `charmbracelet/nur` | 0 / 0 | 0 | 0.2 | **SKIP** — packaging mirror (Nix). §12.3 agrees |
| L126 `Pmoves-crush-sqlc` | `charmbracelet/sqlc` | 0 / 0 | 16 | 0.2 | **SKIP** — Charm library/tool; tip-identical bookmark. §12.3 agrees |
| L127 `Pmoves-crush-scoop-bucket` | `charmbracelet/scoop-bucket` | 0 / 0 | 0 | 0.2 | **SKIP** — packaging mirror. §12.3 agrees |
| L128 `Pmoves-crush-winget-pkgs` | `charmbracelet/winget-pkgs` | 0 / 0 | 1016 | 0.2 | **SKIP** — packaging mirror; largest repo in the note. §12.3 agrees |
| L129 `Pmoves-crush-ultraviolet` | `charmbracelet/ultraviolet` | 0 / 0 | 5 | 0.2 | **SKIP** — Charm library/tool; tip-identical bookmark. §12.3 agrees |
| L130 `Pmoves-crush-bubbles` | `charmbracelet/bubbles` | 0 / 0 | 1 | 0.6 | **SKIP** — Charm library/tool; tip-identical bookmark. §12.3 agrees |
| L131 `Pmoves-crush-bubbletea` | `charmbracelet/bubbletea` | 0 / 0 | 6 | 0.2 | **SKIP** — Charm library/tool; tip-identical bookmark. §12.3 agrees |
| L132 `Pmoves-crush-bubbletea-app-template` | `charmbracelet/bubbletea-app-template` | 0 / 0 | 0 | 0.3 | **SKIP** — Charm library/tool; tip-identical bookmark. §12.3 agrees |
| L133 `Pmoves-crush-glow` | `charmbracelet/glow` | 0 / 13 | 3 | 7.9 | **FOLD** — per §12.3, on the operator note “grim w opencode”. Fork is behind upstream |
| L134 `Pmoves-crush-vhs` | `charmbracelet/vhs` | 0 / 51 | 39 | 5.8 | **ALREADY** — nested `pmoves-vhs` in `PMOVES-crush/.gitmodules` — the same repo, renamed, not a second fork; behind upstream |
| L135 `Pmoves-crush-tree-sitter-vhs` | `charmbracelet/tree-sitter-vhs` | 0 / 0 | 0 | 4.4 | **REGISTRY** — §12.3 says add; tip-identical, no push for 4.4 months |
| L136 `Pmoves-crush-tone` | `charmbracelet/tone` | 0 / 0 | 0 | 0.6 | **DECISION** — Charm colour system (§12.1: agent-signature theme pipeline) |
| L137 `Pmoves-crush-glamour` | `charmbracelet/glamour` | 0 / 0 | 7 | 0.3 | **SKIP** — Charm library/tool; tip-identical bookmark. §12.3 agrees |
| L138 `Pmoves-crush-fang` | `charmbracelet/fang` | 0 / 0 | 1 | 0.5 | **SKIP** — Charm library/tool; tip-identical bookmark. §12.3 agrees |
| L139 `Pmoves-crush-confettysh` | `charmbracelet/confettysh` | 0 / 0 | 0 | 0.5 | **SKIP** — Charm library/tool; tip-identical bookmark. §12.3 agrees |
| L140 `Pmoves-crush-wish` | `charmbracelet/wish` | 0 / 0 | 1 | 0.6 | **SKIP** — Charm library/tool; tip-identical bookmark. §12.3 agrees |
| L141 `Pmoves-crush-huh` | `charmbracelet/huh` | 0 / 0 | 1 | 0.8 | **REGISTRY** — §12.3 says submodule; it is a tip-identical, single-branch library |
| L142 `Pmoves-crush-a2tea` | `charmbracelet/a2tea` | 0 / 0 | 0 | 1.4 | **FOLD** — A2UI → Bubble Tea bridge. Agrees with §12.3 (highest relevance). Upstream's default branch is a feature branch |
| L143 `Pmoves-crush-skate` | `charmbracelet/skate` | 0 / 0 | 0 | 1.7 | **FOLD** — per §12.3, on the operator note “5 by 5”. Local-only KV since v1.0.0 |
| L144 `Pmoves-crush-soft-serve` | `charmbracelet/soft-serve` | 0 / 0 | 22 | 1.9 | **SKIP** — SUNSET upstream — “No further security updates”. §12.3 proposes it for fleet git hosting |
| L145 `Pmoves-crush-sequin` | `charmbracelet/sequin` | 0 / 0 | 0 | 2.7 | **SKIP** — Charm library/tool; tip-identical bookmark. §12.3 agrees |
| L146 `Pmoves-crush-openai-go` | `charmbracelet/openai-go` | 0 / 0 | 8 | 3.1 | **SKIP** — provider SDK mirror. §12.3 agrees: go.mod |
| L147 `Pmoves-crush-anthropic-sdk-go` | `charmbracelet/anthropic-sdk-go` | 0 / 0 | 3 | 4.4 | **SKIP** — provider SDK mirror. §12.3 agrees: go.mod |
| L148 `Pmoves-crush-go-genai` | `charmbracelet/go-genai` | 0 / 0 | 1 | 14.1 | **SKIP** — provider SDK mirror, stale. §12.3 agrees: go.mod |
| L149 `Pmoves-crush-runway` | `charmbracelet/runway` | 0 / 0 | 0 | 17.1 | **SKIP** — stale 3D asset pack. §12.3 agrees |
| L150 `Pmoves-crush-freeze` | `charmbracelet/freeze` | 0 / 0 | 5 | 3.2 | **FOLD** — per §12.3 — screenshot-as-proof artifacts. Agrees |
| L151 `Pmoves-crush-git-lfs-transfer` | `charmbracelet/git-lfs-transfer` | 0 / 0 | 0 | 3.7 | **SKIP** — LFS-over-SSH for Soft Serve, which is sunset |
| L152 `Pmoves-crush-keygen` | `charmbracelet/keygen` | 1 / 0 | 0 | 3.0 | **ALREADY** — submodule `pmoves-keygen` (renamed; 1 feat + 1 CI-gate commit; Hardened). §12.3 proposes it as new |
| L153 `Pmoves-crush-harmonica` | `charmbracelet/harmonica` | 0 / 0 | 0 | 4.3 | **SKIP** — Charm library/tool; tip-identical bookmark. §12.3 agrees |
| L154 `Pmoves-crush-melt` | `charmbracelet/melt` | 0 / 0 | 0 | 4.4 | **FOLD** — per §12.3 — signing-card lane, alongside keygen. Agrees |
| L155 `Pmoves-crush-ssh` | `charmbracelet/ssh` | 0 / 0 | 0 | 4.4 | **SKIP** — Charm library/tool; tip-identical bookmark. §12.3 agrees |
| L156 `Pmoves-crush-hotdiva2000` | `charmbracelet/hotdiva2000` | 0 / 0 | 0 | 4.4 | **SKIP** — Charm library/tool; tip-identical bookmark. §12.3 agrees |
| L157 `Pmoves-crush-promwish` | `charmbracelet/promwish` | 0 / 0 | 0 | 8.4 | **SKIP** — Prometheus middleware for `wish`. §12.3 agrees |
| L158 `Pmoves-crush-wizard-tutorial` | `charmbracelet/wizard-tutorial` | 0 / 0 | 0 | 45.6 | **SKIP** — stale demo. §12.3 agrees |
| L159 `Pmoves-crush-soft-serve-action` | `charmbracelet/soft-serve-action` | 0 / 0 | 0 | 8.5 | **SKIP** — companion to a sunset server |
| L160 `Pmoves-crush-console` | `charmbracelet/console` | 0 / 0 | 2 | 22.3 | **SKIP** — Charm library/tool; tip-identical bookmark. §12.3 agrees |
| L161 `Pmoves-crush-gum` | `charmbracelet/gum` | 0 / 11 | 1 | 5.4 | **ALREADY** — nested `pmoves-gum` in `PMOVES-crush/.gitmodules` — the same repo, renamed; behind upstream |

What the table adds to §12.3:

- **38 are tip-identical bookmarks** — the fork's default-branch HEAD equals upstream's, and the fork has exactly one branch and no Hardened branch. They are consumed by `PMOVES-crush` through its `go.mod` and release builds, not by PMOVES.AI.
- **Three are already in the tree** (rows 14 and 16 above). `crush-keygen` is the `pmoves-keygen` submodule. `crush-vhs` and `crush-gum` are the nested `pmoves-vhs` and `pmoves-gum`.
- **`a2tea` is where both reviews land.** Its README: "A2UI → Bubble Tea bridge … renders the described surfaces as Bubble Tea models". Its default branch is `feat/markdown-text-rendering` — upstream's own default — so the tracked branch must be set explicitly at fold time.
- **Soft Serve is sunset upstream.** README: "we've sunset Soft Serve … No further security updates". A git server with no security updates is not a home for fleet git hosting or signing-card custody.
- **`winget-pkgs` is the largest repo in the note** (1,016 MiB) and a packaging mirror.
- **Two calls where the metadata suggests less than a submodule:** `huh` and `tree-sitter-vhs` are tip-identical, single-branch libraries.
- `glow` is 13 commits behind upstream. `skate` has been local-only since v1.0.0 (Charm Cloud sunset).

## 5. Hermes family — 23 repos (reconciled with §12.4)

This table was built from upstream metadata and each README's own header, before the DARKXSIDE a0 research landed. That research is now the plan's §12.4 (`06cb5852a`) and it prevails: it read the plugin manifests and their version floors, which this table did not.

**Reconciliation.** The two agree on 17 of the 23 (counting `REGISTRY` here as `skip` there). §12.4 settles the two this table left as decisions: `autonovel` and `atropos` are skipped, and upstream `atropos` is confirmed archived. Four differ:

- `collective-wisdom` and `plugin-solstice` — folded here, skipped in §12.4 until the Hermes core fork is synced, because their version floors exceed the fleet's core. Measured: the fork's Hardened `pyproject` says `0.21.4`; upstream released `v1.1.0` on 2026-12-23. The difference is timing.
- `self-evolution` — folded here for its pairing with the Hermes-Evolution policy; §12.4 skips it as stale. §12.4 prevails.
- `paperclip-adapter` — registry-only here; a submodule in §12.4.

§12.4 also adds a repo the note lacks (`Pmoves-hermes-mod`).

| Note line · repo | Upstream | ahead / behind | size | last push | Verdict |
|---|---|---|---|---|---|
| L175 `PMOVES-hermes-agent` | `NousResearch/hermes-agent` | 20 / 55759 | 874 | 1.1 | **ALREADY** — submodule `PMOVES-hermes-agent` (Hardened) |
| L176 `Pmoves-hermes-Automodel` | `NousResearch/Automodel` | 0 / 0 | 53 | 3.6 | **REGISTRY** — training library |
| L177 `Pmoves-Hermes-Bot-Mode` | `NousResearch/Hermes-Bot-Mode` | 0 / 0 | 10 | 4.2 | **SKIP** — README: ARCHIVED upstream — shipped into Hermes Desktop (#87886) |
| L178 `Pmoves-hermes-pokemon-agent` | `NousResearch/pokemon-agent` | 0 / 0 | 0 | 6.7 | **SKIP** — demo |
| L179 `Pmoves-autonovel` | `NousResearch/autonovel` | 0 / 0 | 1 | 9.1 | **DECISION** — creative lane? |
| L180 `Pmoves-atropos` | `NousResearch/atropos` | 0 / 0 | 152 | 5.7 | **DECISION** — RL environment framework — RL lane? |
| L181 `Pmoves-hermes-paperclip-adapter` | `NousResearch/hermes-paperclip-adapter` | 0 / 0 | 0 | 8.7 | **REGISTRY** — agent as managed employee; cross-ref rooms-on-a-stage |
| L182 `Pmoves-hermes-official-plugins` | `NousResearch/hermes-official-plugins` | 0 / 16 | 36 | 0.0 | **FOLD** — the harness's official plugin set = its skill surface |
| L183 `Pmoves-hermes-labs-plugins` | `NousResearch/hermes-labs-plugins` | 0 / 2 | 14 | 0.2 | **FOLD** — experimental plugins, same tier |
| L184 `Pmoves-hermes-language-packs` | `NousResearch/hermes-language-packs` | 0 / 0 | 10 | 0.1 | **REGISTRY** — i18n |
| L185 `Pmoves-hermes-math-and-science` | `NousResearch/math-and-science` | 0 / 0 | 27 | 0.2 | **REGISTRY** — results corpus (Lean) |
| L186 `Pmoves-hermes-proof-finder` | `NousResearch/proof-finder` | 0 / 2 | 1 | 0.3 | **REGISTRY** — research (Lean 4) |
| L187 `Pmoves-hermes-toolperf-evals` | `NousResearch/hermes-toolperf-evals` | 0 / 0 | 24 | 4.6 | **FOLD** — A/B eval harness — model-fitness lane |
| L188 `Pmoves-hermes-e2e-evidence` | `NousResearch/hermes-e2e-evidence` | 0 / 0 | 3 | 5.0 | **SKIP** — ephemeral evidence bucket |
| L189 `Pmoves-hermes-neural-steering` | `NousResearch/neural-steering` | 0 / 0 | 24 | 6.7 | **REGISTRY** — research |
| L190 `pmoves-hermes-agent-self-evolution` | `NousResearch/hermes-agent-self-evolution` | 0 / 648 | 0 | 6.2 | **FOLD** — DSPy+GEPA prompt/skill evolution; pairs with the Hermes-Evolution policy + Evo Controller |
| L191 `Pmoves-hermes-collective-wisdom` | `NousResearch/hermes-collective-wisdom` | 0 / 0 | 3 | 0.1 | **FOLD** — memory-sharing plugin — cipher/memory tier |
| L193 `Pmoves-hermes-nvidia` | `NousResearch/hermes-nvidia` | 0 / 0 | 2 | 0.3 | **FOLD** — nvidia-app / nvidia-broadcast / openshell plugins — SPARK + openshell lane |
| L194 `Pmoves-hermes-plugin-sprites` | `NousResearch/hermes-plugin-sprites` | 0 / 0 | 1 | 1.2 | **REGISTRY** — terminal backend plugin |
| L195 `Pmoves-hermes-foundry` | `NousResearch/hermes-foundry` | 0 / 0 | 1 | 1.3 | **REGISTRY** — runtime hosted on Autopilot |
| L196 `Pmoves-hermes-plugin-solstice` | `NousResearch/hermes-plugin-solstice` | 0 / 0 | 0 | 1.8 | **FOLD** — model-provider plugin — provider sweep (plan §7-D) |
| L197 `Pmoves-hermes-telegram-business` | `NousResearch/hermes-telegram-business` | 0 / 0 | 0 | 2.4 | **SKIP** — upstream: moved into hermes-labs-plugins |
| L198 `Pmoves-hermes-memory-wiki` | `NousResearch/hermes-memory-wiki` | 0 / 0 | 0 | 2.4 | **SKIP** — upstream: moved into hermes-official-plugins |

Notes:

- **`PMOVES-hermes-agent` is already a submodule** (Hardened, `sync: true`). Its fork carries 20 commits that are not in upstream. The 55,759 "behind" is history divergence, not a queue length (§12).
- **The two plugin monorepos are the Hermes harness's skill surface.** `official-plugins` (16 behind) and `labs-plugins` (2 behind) are where the two "moved" repos now live.
- **`self-evolution`** (DSPy + GEPA prompt and skill evolution, "no GPU training required") pairs with this repo's Hermes-Evolution policy (`hermes-gating-v6`) and the Evo Controller (`:8113`). Its fork is 648 commits behind an active upstream.
- **`hermes-nvidia`** ships three plugins — `nvidia-app`, `nvidia-broadcast` and `openshell` — which is SPARK-relevant and shares the `openshell` lane the plan already has.
- **`Bot-Mode` is archived upstream**: "Bot Mode now ships built into Hermes Desktop" (hermes-agent #87886). The standalone fork is superseded.

## 6. `note.md` hygiene

| Line(s) | Issue |
|---|---|
| 11, 29 | `PMOVES-juicefs` listed twice (L29 carries `/tree/main`, which is the default branch) |
| 18, 28 | `Pmoves-go-nfs-client` listed twice |
| 114, 168 | `PMOVES-ZCode` listed twice |
| 115–118, 169–172 | the same four `docs.z.ai` links, twice |
| 84, 104 | `build.nvidia.com/spark/vllm`, twice |
| 67 | `…/PMOVES-opencode-android.` — trailing full stop breaks the URL |
| 192 | `NousResearch/cloudflare-prometheus-exporter` is an upstream repo; no PMOVES fork exists |

11 lines carry an operator annotation. §12.3 now reads the two new Charm ones ("grim w opencode", "5 by 5"). Two older ones are still not wired to anything: `social-cards` "agent cards snapz" and `browser-control` "service" (§10-N).

## 7. Upgrades — repos already in the tree

**Pinned gitlink against its tracked branch**, on `origin/main` `970394257`:

| Note repo | Submodule path | Tracked branch | Pinned | Tip date | Pin behind tip | Fork vs upstream |
|---|---|---|---|---|---|---|
| `PMOVES-DoX` | `PMOVES-DoX` | Hardened | `912ebbdd` | 2026-10-15 | 0 | first-party |
| `PMOVES-Creator` | `PMOVES-Creator` | Hardened | `ae174f7f` | 2026-08-07 | 0 | +17 / −909 |
| `PMOVES-CRuSH` | `PMOVES-crush` | Hardened | `d6fdf930` | 2026-12-20 | **1,132** | +28 / −172 |
| `PMOVES-CyPHeR` | `Pmoves-cipher` | Hardened | `a63831e9` | 2026-12-17 | 0 | +54 / −0 |
| `PMOVES-OpenRoom` | `PMOVES-OpenRoom` | Hardened | `aec292e7` | 2026-11-24 | 0 | +39 / −0 |
| `PMOVES-ollama` | `PMOVES-ollama` | Hardened | `8d8c701d` | 2026-07-31 | 0 | +0 / −10 |
| `PMOVES-hermes-agent` | `PMOVES-hermes-agent` | Hardened | `43129fa8` | 2026-11-20 | 3 | +20 / divergent |
| `Pmoves-crush-keygen` | `pmoves-keygen` | Hardened | `6a79422e` | 2026-09-23 | 0 | +1 / −0 |
| `PMOVES-KeYlOkODe` | `PMOVES-KeYlOkODe` | `main` | `622ed1f5` | 2026-10-01 | 0 | +0 / −2,460 |

- **Crush is the one pin with a large gap, and the PR is already open.** #3610 promotes `PMOVES-crush` from `d6fdf930` (`v0.91.1-pmoves.1-9`, 2026-09-27) to `0da2fd29`, the Hardened tip. It is `BLOCKED` / `REVIEW_REQUIRED` with no failing checks. The node's own checkout is still at `d6fdf930`; the running binary reports `crush version devel`.
- **`PMOVES-KeYlOkODe` tracks `main`, not Hardened** — the only one of the nine. It is `sync: true` and in the `FORKS=` block, yet its fork measures 2,460 behind upstream default. The workflow's own comments say it syncs a pinned policy ref, so this may be by design; it needs a look, not an assumption.
- **Two `.gitmodules` URLs point at pre-rename names** (`Pmoves-cipher.git`, `pmoves-keygen.git`). They work through redirects today. That is the n8n rename trap waiting for someone to reuse the old names.
- **`PMOVES-crush/.gitmodules` has the same exposure twice.** It nests three repos — `pmoves-catwalk`, `pmoves-gum`, `pmoves-vhs`. The `gum` and `vhs` URLs are pre-rename, and those two forks are 11 and 51 commits behind upstream.

## 8. Pre-fold sync — forks not yet in the tree

Of the 60 diverged forks, 8 are already gitlinks. Of the other 52, 50 are behind upstream default (median 19 commits), one is level with upstream (`PMOVES-MiNiMaX-CoDeZ`) and one is unmeasurable (`PMOVES-NemoClaw`). The 50 include the two nested crush deps. The largest gaps:

| Fork | Behind | Fork | Behind |
|---|---|---|---|
| `PMOVES-blood` | 1,417 | `Pmoves-vllm-omni` | 104 |
| `pmoves-hermes-agent-self-evolution` | 648 | `PMOVES-CoDeX` | 102 |
| `PMOVES-OPeN-CoDeR` | 502 | `PMOVES-Vanadium` | 90 |
| `Pmoves-rune` | 468 | `PMOVES-ai-SDK` | 72 |
| `Pmoves-models.dev` | 265 | `Pmoves-baku` | 70 |
| `PMOVES-apps.grapheneos.org` | 230 | `Pmoves-semantic-router` | 67 |
| `PMOVES-vllm` | 228 | `Pmoves-darkline` | 66 |
| `Pmoves-hex` | 56 | `Pmoves-crush-vhs` | 51 |

This matters for plan §5 step 2. "Hardened ⊇ default" is checked against the **fork's** default branch. If Hardened is cut from a fork that is 502 commits behind upstream, the invariant passes and the fold-in pins stale code.

## 9. Additions to Wave 0

1. **Resolve canonical names first.** A rename answers at the old name, so a case-insensitive name diff cannot see it. Resolve every candidate through the API before building the collision table.
2. **Compute the three "already in the fleet" states per candidate** — gitlink, nested in another fork, sync-registered — before deciding anything (§2).
3. **Sync each fork to its intended upstream ref before cutting Hardened**, and record which ref. §8 is the backlog.
4. **Verify Hardened contains the fork's default HEAD** (ancestor test), not that the branch exists (§3 row 8).
5. **Registration is three surfaces**: `fork_registry.json` (`sync` + `reason`), the `FORKS=` block, and the GitHub App `repositories:` scope. The ratchet enforces all three (`pmoves/tools/fork_registry_ratchet.py`, rules 4–5).
6. **Decide the recursive-checkout budget per workflow** before adding ~150 gitlinks. 14 candidates exceed 300 MiB: `winget-pkgs` 1,016, `hex` 1,004, `OPeN-CoDeR` 898, `vllm-project.github.io` 757, `semantic-router` 630, `ai-SDK` 509, `CoDeX` 461, `Vanadium` 449, `vllm` 439, `vllm-omni` 423, `rune` 325, `nightmail` 316 (and already linked: `hermes-agent` 874, `KeYlOkODe` 593).
7. **Default branches are not all `main`.** The anomalyco family defaults to `dev`; `garage` is `main-v2`, `juicefs-minio` `new-base`, `a2tea` `feat/markdown-text-rendering`. The tracked branch of each `git submodule add -b` needs its own base.

## 10. Decisions for the operator

Numbering continues from the plan's §7 (A–I).

| # | Decision | Default if no answer |
|---|---|---|
| J | Soft Serve: drop the §12.3 fleet git-hosting candidate, given the upstream sunset? | drop |
| K | Hermes plugin tier — `official-plugins` + `labs-plugins` as nested sources, or parent-level submodules? | nested (as §7-H) |
| L | Fold `self-evolution`, `hermes-nvidia`, `toolperf-evals`, `collective-wisdom`, `plugin-solstice`? | fold |
| M | `atropos` (RL) and `autonovel` — which lane? | registry-only |
| N | The two unwired annotations (§6) — what do they ask for? | no action until answered |
| O | `NousResearch/cloudflare-prometheus-exporter` — fork it, or drop it from the note? | drop (not a PMOVES repo) |
| P | Re-point the four pre-rename `.gitmodules` URLs (§7)? | yes, in Wave 0 |
| Q | `fantasy`, `tone` — keep as go.mod / registry candidates? | registry-only |
| R | Who files the CLAIM row for `docs/repo-foldin-plan`? | spark-crush, through the register tooling |

## 11. Lane state on PMOVES-SPARK (measured 2026-12-24, 07:10Z)

- **Crush is live on the node and mid-lane.** `crush --continue` (PID 632331), working directory the main checkout, up about 29.5 hours. `agy --hub` (antigravity) is also running there. `note.md` is an untracked file in that checkout, so it is live input to that session.
- **The plan moved during this review.** `wt-foldin` was at `369b97280` when measurement started. Crush pushed `3999a3691` at 05:18Z (§12.3), then `06cb5852a` and `e7bb068a0` at 06:32–06:33Z (§12.4 and the two review fixes).
- **#3656**: `OPEN`, `MERGEABLE`, merge state `BLOCKED`. On `e7bb068a0`: 23 checks green, 14 skipped, none pending or failing. 461 lines in one file. Both Codex threads resolved. The ruleset needs one approving review from a write-access account.
- **#3610**: `OPEN`, `BLOCKED` / `REVIEW_REQUIRED`, no failing checks; touches the `PMOVES-crush` gitlink, the fleet-fork-sync skill and the register.
- **No CLAIM row for `docs/repo-foldin-plan`** on `origin/main` or in the local checkout. The companion lane is claimed as `PMOVES-SPARK-OPENCODE` on `docs/repo-foldin-note-v3-review` (this branch).
- **An overlapping lane exists only as an uncommitted row** in the local checkout: `PMOVES-SPARK-CLAUDE` claimed `feat/opencode-stack-forks-fold` on 2026-12-21 (TTL 48h, expired 2026-12-23T17:57Z) for eight of the same forks — `opentui`, `models.dev`, `rune`, `isocast`, `anomaly-rune-ui`, `darkline`, `baku`, `pmoves-sst-opencode`. No local branch or worktree carries that name. It overlaps the plan's Waves 1–2 and should be reconciled before Wave 1.

## 12. Caveats, and how to reproduce

**Caveats**

- **ahead / behind is against upstream's *default* branch.** fork-sync merges a pinned policy ref for some forks (its own comments, lines 104–110, describe the false "STALE" that produced). For already-registered forks these numbers can overstate staleness.
- **Very large counts mean divergent history, not pending commits** — `hermes-agent` 55,759, `blood` 1,417 on a days-old fork.
- **`PMOVES-NemoClaw` is unmeasured**: the cross-repo compare returns 404 (upstream default branch is `v1`).
- **"Local commits" are not always PMOVES work.** The commits ahead on `apps.grapheneos.org` (1) and `hardened_malloc` (4) are upstream-style hardening commits.
- **`diskUsage` is kilobytes**; sizes here are KB / 1024, matching the plan's figures.

**Reproduce**

```bash
# rename redirect (answers with the canonical name; compare .id under both names)
gh api repos/POWERFULMOVES/Pmoves-cipher --jq '.full_name + " " + (.id|tostring)'
# per-repo metadata: parent, default tips, branches
gh api graphql -f query='query{repository(owner:"POWERFULMOVES",name:"<repo>"){nameWithOwner isFork diskUsage pushedAt createdAt defaultBranchRef{name target{oid}} parent{nameWithOwner defaultBranchRef{name target{oid}}} refs(refPrefix:"refs/heads/",first:60){nodes{name}}}}}'
# ahead / behind
gh api repos/POWERFULMOVES/<fork>/compare/<upstream-owner>:<upstream-default>...POWERFULMOVES:<fork-default>
# pinned gitlink on main
git ls-tree origin/main <submodule-path>
```

Scratch data (`recs.json`, `compare.json`, generated tables) is in `/tmp/opencode/foldin/` on PMOVES-SPARK and is ephemeral.

## 13. Addendum — further corrections from upstream READMEs (2026-12-24)

Found while building the composition map (`REPO_FOLDIN_COMPOSITION_MAP_2026-12-24.md`, this branch). Each README line was re-read verbatim.

| # | The plan says | Upstream README | Plan § |
|---|---|---|---|
| 17 | `Pmoves-browser-control`: "submodule (pair with browse)" | "This project has moved to Browse … browser-control is no longer maintained." Fold `browse` only | §2, Wave 2 |
| 18 | `PMOVES-opencode-android`: mobile tier, "restored to the list" | "OpenCode for Android has moved to anomalyco/opencode-mobile". One fold, `opencode-mobile` | §2, §12.3 |
| 19 | `Pmoves-ollama-action`: "CI tooling for GPU smoke/model-readiness lanes" | "Review pull requests for bugs and regressions with Ollama" — a PR-review action through Ollama Cloud, not a CI runtime | §12.1 |
| 20 | `PMOVES-blood`: "submodule — systems language; long-horizon research" | `anomalyco/crypt` is "written in Blood"; blood is its build toolchain | §4 |

Rows 15, 17 and 18 share a cause: the upstream moved on after the fork was made. The README header is the cheapest check for it.

---
*Review of operator `note.md` (2026-12-24) against PR #3656 at `3999a3691`. Measured from PMOVES-SPARK by an opencode session; no registered identity claimed, no claim filed, no trail signed.*
