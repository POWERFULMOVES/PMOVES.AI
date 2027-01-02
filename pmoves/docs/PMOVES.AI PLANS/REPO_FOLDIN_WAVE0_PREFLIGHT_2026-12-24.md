# Wave 0 Preflight Report — collision table + Hardened audit

Generated 2026-12-24 by spark-crush (plan §6 Wave 0 execution, PR #3656). Read-only measurement.
Inputs: org 669 repos (grew from 601 — a0 foldout activity), submodules 84, note v3 162 repos.

## 1. Collision audit (org 669 + submodules 84 + note v3)

- **Case-twin repos across the org: none possible** — GitHub repo names are
  case-insensitive-unique, so one lowercase name = one repo. The n8n-trap class
  (upstream RENAMES re-claiming a vacated name) cannot be caught statically; the
  re-check obligation before each wave stands.
- **note v3 entries already submodules (7):** `pmoves-creator`, `pmoves-crush`,
  `pmoves-dox`, `pmoves-hermes-agent`, `pmoves-keylokode`, `pmoves-ollama`,
  `pmoves-openroom` — all are the same repo under display-case variants
  (e.g. note's `Pmoves-hermes-agent` = submodule `PMOVES-hermes-agent`;
  note's `PMOVES-CRuSH` = submodule `PMOVES-crush`; note's `PMOVES-ollama`
  = the existing submodule). Also `PMOVES.AI` (the root, not a fold-in).
  Earlier pass additionally caught `pmoves-vhs` / `Pmoves-crush-vhs` and
  `pmoves-gum` / `Pmoves-crush-gum` as **separate fork pairs of the same
  upstream** — the wired one wins, the twin is recorded (plan §12.3).
- **Duplicate entries within note.md: none** (normalized lowercase).

## 2. Hardened-branch existence (note v3, 162 repos)

- Hardened branch EXISTS: 11
- Hardened branch MISSING: 151
- repo not found / not accessible: 0

### Missing Hardened branch (fold candidates need the §5.2 Hardened step first):

- `PMOVES-AnTiGRaViTTi-CliZeli`
- `PMOVES-CoDeX`
- `PMOVES-JuiCe-Cli`
- `PMOVES-KeYlOkODe`
- `PMOVES-MiNiMaX-CoDeZ`
- `PMOVES-NemoClaw`
- `PMOVES-OPeN-CoDeR`
- `PMOVES-Vanadium`
- `PMOVES-ZCode`
- `PMOVES-ai-SDK`
- `PMOVES-apps.grapheneos.org`
- `PMOVES-blood`
- `PMOVES-crypt`
- `PMOVES-grapheneos.org`
- `PMOVES-grim`
- `PMOVES-hf-mcp-server`
- `PMOVES-juicefs`
- `PMOVES-nightmail`
- `PMOVES-openauth`
- `PMOVES-opencode-ai-sdk-provider`
- `PMOVES-opencode-android`
- `PMOVES-opencode-console-cli`
- `PMOVES-opencode-mobile`
- `PMOVES-openmono`
- `PMOVES-openshell`
- `PMOVES-perf-dashboard`
- `PMOVES-psychoscript`
- `PMOVES-radiant`
- `PMOVES-social-cards`
- `PMOVES-textjs`
- `PMOVES-vllm`
- `PMOVES-vllm-daily`
- `PMOVES-vllm-production-stack`
- `PMOVES-vllm-project.github.io`
- `Pmoves--juicefs-go-fuse`
- `Pmoves--ms-agent-governance-toolkit`
- `Pmoves-Genesis`
- `Pmoves-Hermes-Bot-Mode`
- `Pmoves-anomaly-rune-ui`
- `Pmoves-atropos`
- `Pmoves-autonovel`
- `Pmoves-baku`
- `Pmoves-baku-upstream-mirror`
- `Pmoves-browse`
- `Pmoves-browser-control`
- `Pmoves-compressed-tensors`
- `Pmoves-crush-a2tea`
- `Pmoves-crush-anthropic-sdk-go`
- `Pmoves-crush-bubbles`
- `Pmoves-crush-bubbletea`
- `Pmoves-crush-bubbletea-app-template`
- `Pmoves-crush-confettysh`
- `Pmoves-crush-console`
- `Pmoves-crush-cvt`
- `Pmoves-crush-fang`
- `Pmoves-crush-fantasy`
- `Pmoves-crush-freeze`
- `Pmoves-crush-git-lfs-transfer`
- `Pmoves-crush-glamour`
- `Pmoves-crush-glow`
- `Pmoves-crush-go-genai`
- `Pmoves-crush-gum`
- `Pmoves-crush-harmonica`
- `Pmoves-crush-hotdiva2000`
- `Pmoves-crush-huh`
- `Pmoves-crush-lipgloss`
- `Pmoves-crush-melt`
- `Pmoves-crush-nur`
- `Pmoves-crush-openai-go`
- `Pmoves-crush-promwish`
- `Pmoves-crush-runway`
- `Pmoves-crush-scoop-bucket`
- `Pmoves-crush-sequin`
- `Pmoves-crush-skate`
- `Pmoves-crush-soft-serve`
- `Pmoves-crush-soft-serve-action`
- `Pmoves-crush-sqlc`
- `Pmoves-crush-ssh`
- `Pmoves-crush-tone`
- `Pmoves-crush-tree-sitter-vhs`
- `Pmoves-crush-turtle`
- `Pmoves-crush-ultraviolet`
- `Pmoves-crush-vhs`
- `Pmoves-crush-winget-pkgs`
- `Pmoves-crush-wish`
- `Pmoves-crush-wizard-tutorial`
- `Pmoves-crush-x`
- `Pmoves-darkline`
- `Pmoves-docker-volume-juicefs`
- `Pmoves-flash-attention`
- `Pmoves-go-nfs-client`
- `Pmoves-hardened_malloc`
- `Pmoves-hermes-Automodel`
- `Pmoves-hermes-collective-wisdom`
- `Pmoves-hermes-e2e-evidence`
- `Pmoves-hermes-foundry`
- `Pmoves-hermes-labs-plugins`
- `Pmoves-hermes-language-packs`
- `Pmoves-hermes-math-and-science`
- `Pmoves-hermes-memory-wiki`
- `Pmoves-hermes-neural-steering`
- `Pmoves-hermes-nvidia`
- `Pmoves-hermes-official-plugins`
- `Pmoves-hermes-paperclip-adapter`
- `Pmoves-hermes-plugin-solstice`
- `Pmoves-hermes-plugin-sprites`
- `Pmoves-hermes-pokemon-agent`
- `Pmoves-hermes-proof-finder`
- `Pmoves-hermes-telegram-business`
- `Pmoves-hermes-toolperf-evals`
- `Pmoves-hex`
- `Pmoves-isocast`
- `Pmoves-juicefs-charts`
- `Pmoves-juicefs-csi-driver`
- `Pmoves-juicefs-deeplearning-tutorials`
- `Pmoves-juicefs-extsort`
- `Pmoves-juicefs-gateway`
- `Pmoves-juicefs-kubectl-jfs-plugin`
- `Pmoves-juicefs-minio`
- `Pmoves-juicefs-mpb`
- `Pmoves-juicefs-operator`
- `Pmoves-juicefs-streamcopy`
- `Pmoves-juicefs-xorm`
- `Pmoves-juicesync`
- `Pmoves-kubernetes-csi-docs`
- `Pmoves-lm-evaluation-harness`
- `Pmoves-models.dev`
- `Pmoves-ollama-action`
- `Pmoves-ollama-claude-code`
- `Pmoves-ollama-vscode`
- `Pmoves-opencode-drive`
- `Pmoves-opencode-rune`
- `Pmoves-opentui`
- `Pmoves-opentui-index`
- `Pmoves-pipecat-context-hub`
- `Pmoves-rune`
- `Pmoves-semantic-router`
- `Pmoves-tear`
- `Pmoves-transcribe.cpp`
- `Pmoves-vllm-agentic-api`
- `Pmoves-vllm-docs`
- `Pmoves-vllm-gr`
- `Pmoves-vllm-llm-compressor`
- `Pmoves-vllm-omni`
- `Pmoves-vllm-projects-guidellm`
- `Pmoves-vllm-recipes`
- `Pmoves-vllm-router`
- `Pmoves-vllm-skills`
- `Pmoves-vllm-speculators`
- `Pmoves-zero-mismatch-rl`
- `pmoves-hermes-agent-self-evolution`

### Has Hardened branch (gitlink rides it per the branch-strategy gate):

- `PMOVES-CLaUDe-CoDe`
- `PMOVES-CRuSH`
- `PMOVES-Creator`
- `PMOVES-CyPHeR`
- `PMOVES-DoX`
- `PMOVES-OpenRoom`
- `PMOVES-garage`
- `PMOVES-hermes-agent`
- `PMOVES-ollama`
- `PMOVES.AI`
- `Pmoves-crush-keygen`

