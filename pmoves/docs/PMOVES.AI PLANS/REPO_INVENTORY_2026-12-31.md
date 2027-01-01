# Repo inventory — derived from `note.md` (2026-12-31)

**Generated** by `pmoves/scripts/gen_repo_inventory.py` · **Machine-readable twin:** `repo_inventory_2026-12-31.json` · **Source is NOT tracked**

---

## Why this file exists

`note.md` is a scratchpad: 274 lines, no headings, no version history, one copy on this node,
and deliberately left **untracked**. It has been analysed three times — the fold-in plan
(2026-12-22), the V3 review (2026-12-24) and the composition map (2026-12-24) — and each pass
read a slightly different version of it, because nothing recorded which one. That is the
recurrence, and this file is the fix for it: the scratchpad stays a scratchpad, while the
inventory it implies becomes tracked and diffable.

## Fingerprint of the source it was built from

```
  path     /home/powerfulmoves/agent-zero/PMOVES.AI/note.md   (untracked by design)
  sha256   e4a0ab6866d393f4962f48c617508dc31ab455db76b6cfb7bbb5b9c9083ff382
  bytes    14184   lines 275
  urls     240 total · 213 GitHub
  repos    207 unique POWERFULMOVES
```

When the scratchpad changes, this fingerprint stops matching. Re-run the generator and diff
the JSON — that is the whole workflow. No one needs a git history for a file that was never
meant to have one.

## Totals

| metric | count |
|---|---|
| repos | 207 |
| wired | 10 |
| in research plan | 95 |
| in v3 review | 97 |
| in composition map | 19 |
| covered any | 149 |
| never analysed | 142 |
| uncovered and unwired | 58 |

## By layer

| layer | repos |
|---|---|
| harness/execute | 78 |
| unclassified | 50 |
| skills/content | 22 |
| serve | 18 |
| store | 17 |
| serve/model | 13 |
| route | 6 |
| ui/render | 3 |

## By verdict carried forward from the V3 review

| verdict | repos |
|---|---|
| never analysed | 142 |
| SKIP | 35 |
| FOLD | 12 |
| REGISTRY | 10 |
| ALREADY | 4 |
| DECISION | 4 |

`never analysed` is the honest bucket: the V3 review established verdicts for 65 repos and
nothing has adjudicated the rest. It is not a task list — the V3 review's own conclusion is that
most of a cluster is alternatives rather than additions.

## Uncovered and unwired

58 repos appear in no analysis and are not submodules.
Grouped by layer — this is the shortlist any future pass should read first, largest bucket first:

### skills/content — 17

- `Pmoves-claude-code-action`
- `Pmoves-claude-code-base-action`
- `Pmoves-claude-code-security-review`
- `Pmoves-claude-constitution`
- `Pmoves-claude-crypto-notes`
- `Pmoves-claude-defending-code-reference-harness`
- `Pmoves-claude-devcontainer-features`
- `Pmoves-claude-financial-services`
- `Pmoves-claude-healthcare`
- `Pmoves-claude-knowledge-work-plugins`
- `Pmoves-claude-launch-your-agent`
- `Pmoves-claude-multi-agent-political-economy`
- `Pmoves-claude-oncall-kit`
- `Pmoves-claude-oss-scanner`
- `Pmoves-claude-plugins-community`
- `Pmoves-claude-plugins-official`
- `Pmoves-claude-terraform-provider-anthropic`

### store — 15

- `PMOVES-JuiCe-Cli`
- `Pmoves--juicefs-go-fuse`
- `Pmoves-docker-volume-juicefs`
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

### serve/model — 13

- `Pmoves-deepseek-DeepSeek-LLM`
- `Pmoves-deepseek-DeepSeek-Math-V2`
- `Pmoves-deepseek-DeepSeek-MoE`
- `Pmoves-deepseek-DeepSpec`
- `Pmoves-deepseek-DreamCraft3D`
- `Pmoves-deepseek-EPLB`
- `Pmoves-deepseek-Engram`
- `Pmoves-deepseek-awesome-deepseek-coder`
- `Pmoves-deepseek-dsh-node-addon-require-builtin`
- `Pmoves-deepseek-open-infra-index`
- `Pmoves-deepseek-profile-data`
- `Pmoves-deepseek-recipe`
- `Pmoves-deepseek-smallpond`

### unclassified — 6

- `PMOVES-CaRE-BaeRz`
- `PMOVES-hf-mcp-server`
- `PMOVES.AI`
- `Pmoves-kubernetes-csi-docs`
- `Pmoves-sandbox-runtime`
- `pmoves-yt-dlp-mcp`

### route — 5

- `PMOVES-anthropic-cli`
- `PMOVES-litellm`
- `Pmoves-anthropic-sdk-python`
- `Pmoves-anthropic-sdk-typescript`
- `Pmoves-litellm-skills`

### harness/execute — 1

- `PMOVESxDISLER--claude-code-hooks-mastery`

### serve — 1

- `Pmoves-ollama-vscode`

## Full inventory

Every repo the scratchpad mentions, with what is already known about it. `—` means no analysis has been done.

| repo | layer | wired | plan | V3 | comp | upstream | a/b | verdict |
|---|---|---|---|---|---|---|---|---|
| `Pmoves--ms-agent-governance-toolkit` | harness/execute | — | yes | — | — | `—` | — | — |
| `PMOVES-AnTiGRaViTTi-CliZeli` | harness/execute | — | yes | — | yes | `—` | — | — |
| `Pmoves-baku` | harness/execute | — | yes | yes | — | `—` | — | — |
| `Pmoves-baku-upstream-mirror` | harness/execute | — | yes | — | — | `—` | — | — |
| `PMOVES-CoDeX` | harness/execute | — | yes | yes | — | `—` | — | — |
| `PMOVES-CRuSH` | harness/execute | yes | yes | yes | — | `—` | — | — |
| `Pmoves-crush-a2tea` | harness/execute | — | yes | yes | — | `charmbracelet/a2tea` | 0 / 0 | FOLD |
| `Pmoves-crush-anthropic-sdk-go` | harness/execute | — | — | yes | — | `charmbracelet/anthropic-sdk-go` | 0 / 0 | SKIP |
| `Pmoves-crush-bubbles` | harness/execute | — | — | yes | — | `charmbracelet/bubbles` | 0 / 0 | SKIP |
| `Pmoves-crush-bubbletea` | harness/execute | — | — | yes | — | `charmbracelet/bubbletea` | 0 / 0 | SKIP |
| `Pmoves-crush-bubbletea-app-template` | harness/execute | — | — | yes | — | `charmbracelet/bubbletea-app-template` | 0 / 0 | SKIP |
| `Pmoves-crush-confettysh` | harness/execute | — | — | yes | — | `charmbracelet/confettysh` | 0 / 0 | SKIP |
| `Pmoves-crush-console` | harness/execute | — | — | yes | — | `charmbracelet/console` | 0 / 0 | SKIP |
| `Pmoves-crush-cvt` | harness/execute | — | — | yes | — | `charmbracelet/cvt` | 0 / 0 | SKIP |
| `Pmoves-crush-fang` | harness/execute | — | — | yes | — | `charmbracelet/fang` | 0 / 0 | SKIP |
| `Pmoves-crush-fantasy` | harness/execute | — | yes | yes | — | `charmbracelet/fantasy` | 0 / 0 | DECISION |
| `Pmoves-crush-freeze` | harness/execute | — | yes | yes | — | `charmbracelet/freeze` | 0 / 0 | FOLD |
| `Pmoves-crush-git-lfs-transfer` | harness/execute | — | — | yes | — | `charmbracelet/git-lfs-transfer` | 0 / 0 | SKIP |
| `Pmoves-crush-glamour` | harness/execute | — | — | yes | — | `charmbracelet/glamour` | 0 / 0 | SKIP |
| `Pmoves-crush-glow` | harness/execute | — | yes | yes | yes | `charmbracelet/glow` | 0 / 13 | FOLD |
| `Pmoves-crush-go-genai` | harness/execute | — | — | yes | — | `charmbracelet/go-genai` | 0 / 0 | SKIP |
| `Pmoves-crush-gum` | harness/execute | — | yes | yes | — | `charmbracelet/gum` | 0 / 11 | ALREADY |
| `Pmoves-crush-harmonica` | harness/execute | — | — | yes | — | `charmbracelet/harmonica` | 0 / 0 | SKIP |
| `Pmoves-crush-hotdiva2000` | harness/execute | — | — | yes | — | `charmbracelet/hotdiva2000` | 0 / 0 | SKIP |
| `Pmoves-crush-huh` | harness/execute | — | yes | yes | — | `charmbracelet/huh` | 0 / 0 | REGISTRY |
| `Pmoves-crush-keygen` | harness/execute | — | yes | yes | — | `charmbracelet/keygen` | 1 / 0 | ALREADY |
| `Pmoves-crush-lipgloss` | harness/execute | — | — | yes | — | `charmbracelet/lipgloss` | 0 / 0 | SKIP |
| `Pmoves-crush-melt` | harness/execute | — | yes | yes | — | `charmbracelet/melt` | 0 / 0 | FOLD |
| `Pmoves-crush-nur` | harness/execute | — | — | yes | — | `charmbracelet/nur` | 0 / 0 | SKIP |
| `Pmoves-crush-openai-go` | harness/execute | — | — | yes | — | `charmbracelet/openai-go` | 0 / 0 | SKIP |
| `Pmoves-crush-promwish` | harness/execute | — | — | yes | — | `charmbracelet/promwish` | 0 / 0 | SKIP |
| `Pmoves-crush-runway` | harness/execute | — | — | yes | — | `charmbracelet/runway` | 0 / 0 | SKIP |
| `Pmoves-crush-scoop-bucket` | harness/execute | — | — | yes | — | `charmbracelet/scoop-bucket` | 0 / 0 | SKIP |
| `Pmoves-crush-sequin` | harness/execute | — | — | yes | — | `charmbracelet/sequin` | 0 / 0 | SKIP |
| `Pmoves-crush-skate` | harness/execute | — | yes | yes | yes | `charmbracelet/skate` | 0 / 0 | FOLD |
| `Pmoves-crush-soft-serve` | harness/execute | — | yes | yes | — | `charmbracelet/soft-serve` | 0 / 0 | SKIP |
| `Pmoves-crush-soft-serve-action` | harness/execute | — | — | yes | — | `charmbracelet/soft-serve-action` | 0 / 0 | SKIP |
| `Pmoves-crush-sqlc` | harness/execute | — | — | yes | — | `charmbracelet/sqlc` | 0 / 0 | SKIP |
| `Pmoves-crush-ssh` | harness/execute | — | — | yes | — | `charmbracelet/ssh` | 0 / 0 | SKIP |
| `Pmoves-crush-tone` | harness/execute | — | yes | yes | — | `charmbracelet/tone` | 0 / 0 | DECISION |
| `Pmoves-crush-tree-sitter-vhs` | harness/execute | — | yes | yes | — | `charmbracelet/tree-sitter-vhs` | 0 / 0 | REGISTRY |
| `Pmoves-crush-turtle` | harness/execute | — | — | yes | — | `charmbracelet/turtle` | 0 / 0 | SKIP |
| `Pmoves-crush-ultraviolet` | harness/execute | — | — | yes | — | `charmbracelet/ultraviolet` | 0 / 0 | SKIP |
| `Pmoves-crush-vhs` | harness/execute | — | yes | yes | — | `charmbracelet/vhs` | 0 / 51 | ALREADY |
| `Pmoves-crush-winget-pkgs` | harness/execute | — | — | yes | — | `charmbracelet/winget-pkgs` | 0 / 0 | SKIP |
| `Pmoves-crush-wish` | harness/execute | — | — | yes | — | `charmbracelet/wish` | 0 / 0 | SKIP |
| `Pmoves-crush-wizard-tutorial` | harness/execute | — | — | yes | — | `charmbracelet/wizard-tutorial` | 0 / 0 | SKIP |
| `Pmoves-crush-x` | harness/execute | — | — | yes | — | `charmbracelet/x` | 0 / 0 | SKIP |
| `PMOVES-hermes-agent` | harness/execute | yes | yes | yes | — | `NousResearch/hermes-agent` | 20 / 55759 | ALREADY |
| `pmoves-hermes-agent-self-evolution` | harness/execute | — | — | yes | — | `NousResearch/hermes-agent-self-evolution` | 0 / 648 | FOLD |
| `Pmoves-hermes-Automodel` | harness/execute | — | — | yes | — | `NousResearch/Automodel` | 0 / 0 | REGISTRY |
| `Pmoves-Hermes-Bot-Mode` | harness/execute | — | — | yes | — | `NousResearch/Hermes-Bot-Mode` | 0 / 0 | SKIP |
| `Pmoves-hermes-collective-wisdom` | harness/execute | — | — | yes | — | `NousResearch/hermes-collective-wisdom` | 0 / 0 | FOLD |
| `Pmoves-hermes-e2e-evidence` | harness/execute | — | — | yes | — | `NousResearch/hermes-e2e-evidence` | 0 / 0 | SKIP |
| `Pmoves-hermes-foundry` | harness/execute | — | — | yes | — | `NousResearch/hermes-foundry` | 0 / 0 | REGISTRY |
| `Pmoves-hermes-labs-plugins` | harness/execute | — | yes | yes | — | `NousResearch/hermes-labs-plugins` | 0 / 2 | FOLD |
| `Pmoves-hermes-language-packs` | harness/execute | — | — | yes | — | `NousResearch/hermes-language-packs` | 0 / 0 | REGISTRY |
| `Pmoves-hermes-math-and-science` | harness/execute | — | — | yes | — | `NousResearch/math-and-science` | 0 / 0 | REGISTRY |
| `Pmoves-hermes-memory-wiki` | harness/execute | — | — | yes | — | `NousResearch/hermes-memory-wiki` | 0 / 0 | SKIP |
| `Pmoves-hermes-neural-steering` | harness/execute | — | — | yes | — | `NousResearch/neural-steering` | 0 / 0 | REGISTRY |
| `Pmoves-hermes-nvidia` | harness/execute | — | yes | yes | — | `NousResearch/hermes-nvidia` | 0 / 0 | FOLD |
| `Pmoves-hermes-official-plugins` | harness/execute | — | yes | yes | — | `NousResearch/hermes-official-plugins` | 0 / 16 | FOLD |
| `Pmoves-hermes-paperclip-adapter` | harness/execute | — | yes | yes | — | `NousResearch/hermes-paperclip-adapter` | 0 / 0 | REGISTRY |
| `Pmoves-hermes-plugin-solstice` | harness/execute | — | — | yes | — | `NousResearch/hermes-plugin-solstice` | 0 / 0 | FOLD |
| `Pmoves-hermes-plugin-sprites` | harness/execute | — | — | yes | — | `NousResearch/hermes-plugin-sprites` | 0 / 0 | REGISTRY |
| `Pmoves-hermes-pokemon-agent` | harness/execute | — | — | yes | — | `NousResearch/pokemon-agent` | 0 / 0 | SKIP |
| `Pmoves-hermes-proof-finder` | harness/execute | — | — | yes | — | `NousResearch/proof-finder` | 0 / 2 | REGISTRY |
| `Pmoves-hermes-telegram-business` | harness/execute | — | — | yes | — | `NousResearch/hermes-telegram-business` | 0 / 0 | SKIP |
| `Pmoves-hermes-toolperf-evals` | harness/execute | — | yes | yes | — | `NousResearch/hermes-toolperf-evals` | 0 / 0 | FOLD |
| `PMOVES-opencode-ai-sdk-provider` | harness/execute | — | yes | — | yes | `—` | — | — |
| `PMOVES-opencode-android.` | harness/execute | — | yes | yes | — | `—` | — | — |
| `PMOVES-opencode-console-cli` | harness/execute | — | yes | — | — | `—` | — | — |
| `Pmoves-opencode-drive` | harness/execute | — | yes | — | — | `—` | — | — |
| `PMOVES-opencode-mobile` | harness/execute | — | yes | — | — | `—` | — | — |
| `Pmoves-opencode-rune` | harness/execute | — | yes | — | — | `—` | — | — |
| `Pmoves-opentui` | harness/execute | — | yes | — | — | `—` | — | — |
| `Pmoves-opentui-index` | harness/execute | — | yes | — | — | `—` | — | — |
| `PMOVESxDISLER--claude-code-hooks-mastery` | harness/execute | — | — | — | — | `—` | — | — |
| `PMOVES-anthropic-cli` | route | — | — | — | — | `—` | — | — |
| `Pmoves-anthropic-sdk-python` | route | — | — | — | — | `—` | — | — |
| `Pmoves-anthropic-sdk-typescript` | route | — | — | — | — | `—` | — | — |
| `PMOVES-litellm` | route | — | — | — | — | `—` | — | — |
| `Pmoves-litellm-skills` | route | — | — | — | — | `—` | — | — |
| `Pmoves-semantic-router` | route | — | yes | yes | — | `—` | — | — |
| `PMOVES-ollama` | serve | yes | — | yes | yes | `—` | — | — |
| `Pmoves-ollama-action` | serve | — | yes | yes | — | `—` | — | — |
| `Pmoves-ollama-claude-code` | serve | — | yes | — | — | `—` | — | — |
| `Pmoves-ollama-vscode` | serve | — | — | — | — | `—` | — | — |
| `PMOVES-vllm` | serve | — | yes | yes | yes | `—` | — | — |
| `Pmoves-vllm-agentic-api` | serve | — | yes | — | — | `—` | — | — |
| `PMOVES-vllm-daily` | serve | — | yes | — | — | `—` | — | — |
| `Pmoves-vllm-docs` | serve | — | yes | — | — | `—` | — | — |
| `Pmoves-vllm-gr` | serve | — | yes | — | — | `—` | — | — |
| `Pmoves-vllm-llm-compressor` | serve | — | yes | — | — | `—` | — | — |
| `Pmoves-vllm-omni` | serve | — | yes | yes | — | `—` | — | — |
| `PMOVES-vllm-production-stack` | serve | — | yes | — | — | `—` | — | — |
| `PMOVES-vllm-project.github.io` | serve | — | yes | — | — | `—` | — | — |
| `Pmoves-vllm-projects-guidellm` | serve | — | yes | — | — | `—` | — | — |
| `Pmoves-vllm-recipes` | serve | — | yes | — | — | `—` | — | — |
| `Pmoves-vllm-router` | serve | — | yes | — | — | `—` | — | — |
| `Pmoves-vllm-skills` | serve | — | yes | — | — | `—` | — | — |
| `Pmoves-vllm-speculators` | serve | — | yes | — | yes | `—` | — | — |
| `Pmoves-deepseek-awesome-deepseek-coder` | serve/model | — | — | — | — | `—` | — | — |
| `Pmoves-deepseek-DeepSeek-LLM` | serve/model | — | — | — | — | `—` | — | — |
| `Pmoves-deepseek-DeepSeek-Math-V2` | serve/model | — | — | — | — | `—` | — | — |
| `Pmoves-deepseek-DeepSeek-MoE` | serve/model | — | — | — | — | `—` | — | — |
| `Pmoves-deepseek-DeepSpec` | serve/model | — | — | — | — | `—` | — | — |
| `Pmoves-deepseek-DreamCraft3D` | serve/model | — | — | — | — | `—` | — | — |
| `Pmoves-deepseek-dsh-node-addon-require-builtin` | serve/model | — | — | — | — | `—` | — | — |
| `Pmoves-deepseek-Engram` | serve/model | — | — | — | — | `—` | — | — |
| `Pmoves-deepseek-EPLB` | serve/model | — | — | — | — | `—` | — | — |
| `Pmoves-deepseek-open-infra-index` | serve/model | — | — | — | — | `—` | — | — |
| `Pmoves-deepseek-profile-data` | serve/model | — | — | — | — | `—` | — | — |
| `Pmoves-deepseek-recipe` | serve/model | — | — | — | — | `—` | — | — |
| `Pmoves-deepseek-smallpond` | serve/model | — | — | — | — | `—` | — | — |
| `Pmoves-claude-agent-acp` | skills/content | — | yes | — | — | `—` | — | — |
| `PMOVES-CLaUDe-CoDe` | skills/content | — | yes | yes | — | `—` | — | — |
| `Pmoves-claude-code-action` | skills/content | — | — | — | — | `—` | — | — |
| `Pmoves-claude-code-base-action` | skills/content | — | — | — | — | `—` | — | — |
| `Pmoves-claude-code-security-review` | skills/content | — | — | — | — | `—` | — | — |
| `Pmoves-claude-constitution` | skills/content | — | — | — | — | `—` | — | — |
| `Pmoves-claude-crypto-notes` | skills/content | — | — | — | — | `—` | — | — |
| `Pmoves-claude-d3js-skill` | skills/content | yes | — | — | — | `—` | — | — |
| `Pmoves-claude-defending-code-reference-harness` | skills/content | — | — | — | — | `—` | — | — |
| `Pmoves-claude-devcontainer-features` | skills/content | — | — | — | — | `—` | — | — |
| `Pmoves-claude-financial-services` | skills/content | — | — | — | — | `—` | — | — |
| `Pmoves-claude-healthcare` | skills/content | — | — | — | — | `—` | — | — |
| `Pmoves-claude-knowledge-work-plugins` | skills/content | — | — | — | — | `—` | — | — |
| `Pmoves-claude-launch-your-agent` | skills/content | — | — | — | — | `—` | — | — |
| `Pmoves-claude-mem` | skills/content | — | yes | — | — | `—` | — | — |
| `Pmoves-claude-multi-agent-political-economy` | skills/content | — | — | — | — | `—` | — | — |
| `Pmoves-claude-oncall-kit` | skills/content | — | — | — | — | `—` | — | — |
| `Pmoves-claude-oss-scanner` | skills/content | — | — | — | — | `—` | — | — |
| `Pmoves-claude-plugins-community` | skills/content | — | — | — | — | `—` | — | — |
| `Pmoves-claude-plugins-official` | skills/content | — | — | — | — | `—` | — | — |
| `Pmoves-Claude-skills` | skills/content | — | yes | — | — | `—` | — | — |
| `Pmoves-claude-terraform-provider-anthropic` | skills/content | — | — | — | — | `—` | — | — |
| `Pmoves--juicefs-go-fuse` | store | — | — | — | — | `—` | — | — |
| `PMOVES-CyPHeR` | store | — | yes | yes | — | `—` | — | — |
| `Pmoves-docker-volume-juicefs` | store | — | — | — | — | `—` | — | — |
| `PMOVES-JuiCe-Cli` | store | — | — | — | — | `—` | — | — |
| `PMOVES-juicefs` | store | — | — | yes | — | `—` | — | — |
| `Pmoves-juicefs-charts` | store | — | — | — | — | `—` | — | — |
| `Pmoves-juicefs-csi-driver` | store | — | — | — | — | `—` | — | — |
| `Pmoves-juicefs-deeplearning-tutorials` | store | — | — | — | — | `—` | — | — |
| `Pmoves-juicefs-extsort` | store | — | — | — | — | `—` | — | — |
| `Pmoves-juicefs-gateway` | store | — | — | — | — | `—` | — | — |
| `Pmoves-juicefs-kubectl-jfs-plugin` | store | — | — | — | — | `—` | — | — |
| `Pmoves-juicefs-minio` | store | — | — | — | — | `—` | — | — |
| `Pmoves-juicefs-mpb` | store | — | — | — | — | `—` | — | — |
| `Pmoves-juicefs-operator` | store | — | — | — | — | `—` | — | — |
| `Pmoves-juicefs-streamcopy` | store | — | — | — | — | `—` | — | — |
| `Pmoves-juicefs-xorm` | store | — | — | — | — | `—` | — | — |
| `Pmoves-juicesync` | store | — | — | — | — | `—` | — | — |
| `Pmoves-anomaly-rune-ui` | ui/render | — | yes | — | — | `—` | — | — |
| `PMOVES-Creator` | ui/render | yes | yes | yes | yes | `—` | — | — |
| `PMOVES-perf-dashboard` | ui/render | — | yes | — | — | `—` | — | — |
| `PMOVES-ai-SDK` | unclassified | — | yes | yes | yes | `—` | — | — |
| `PMOVES-apps.grapheneos.org` | unclassified | — | yes | yes | — | `—` | — | — |
| `Pmoves-atropos` | unclassified | — | — | yes | — | `NousResearch/atropos` | 0 / 0 | DECISION |
| `Pmoves-autonovel` | unclassified | — | — | yes | — | `NousResearch/autonovel` | 0 / 0 | DECISION |
| `PMOVES-blood` | unclassified | — | yes | yes | yes | `—` | — | — |
| `Pmoves-browse` | unclassified | — | yes | — | — | `—` | — | — |
| `Pmoves-browser-control` | unclassified | — | yes | yes | yes | `—` | — | — |
| `PMOVES-CaRE-BaeRz` | unclassified | — | — | — | — | `—` | — | — |
| `Pmoves-compressed-tensors` | unclassified | — | yes | — | — | `—` | — | — |
| `PMOVES-crypt` | unclassified | — | yes | — | — | `—` | — | — |
| `Pmoves-darkline` | unclassified | — | yes | yes | — | `—` | — | — |
| `PMOVES-DoX` | unclassified | yes | — | yes | — | `—` | — | — |
| `Pmoves-flash-attention` | unclassified | — | yes | — | — | `—` | — | — |
| `PMOVES-garage` | unclassified | — | yes | yes | yes | `—` | — | — |
| `Pmoves-Genesis` | unclassified | — | yes | — | — | `—` | — | — |
| `Pmoves-go-nfs-client` | unclassified | — | — | yes | — | `—` | — | — |
| `PMOVES-grapheneos.org` | unclassified | — | yes | — | — | `—` | — | — |
| `PMOVES-grim` | unclassified | — | yes | — | yes | `—` | — | — |
| `Pmoves-hardened_malloc` | unclassified | — | yes | — | — | `—` | — | — |
| `Pmoves-hex` | unclassified | — | yes | yes | — | `—` | — | — |
| `PMOVES-hf-mcp-server` | unclassified | — | — | — | — | `—` | — | — |
| `Pmoves-isocast` | unclassified | — | yes | — | — | `—` | — | — |
| `PMOVES-KeYlOkODe` | unclassified | yes | — | yes | — | `—` | — | — |
| `Pmoves-kubernetes-csi-docs` | unclassified | — | — | — | — | `—` | — | — |
| `Pmoves-lm-evaluation-harness` | unclassified | — | yes | — | yes | `—` | — | — |
| `PMOVES-MiNiMaX-CoDeZ` | unclassified | — | yes | yes | — | `—` | — | — |
| `Pmoves-models.dev` | unclassified | — | yes | yes | — | `—` | — | — |
| `PMOVES-NemoClaw` | unclassified | — | yes | yes | — | `—` | — | — |
| `PMOVES-nightmail` | unclassified | — | yes | — | — | `—` | — | — |
| `PMOVES-OPeN-CoDeR` | unclassified | — | yes | yes | — | `—` | — | — |
| `PMOVES-openauth` | unclassified | — | yes | — | yes | `—` | — | — |
| `PMOVES-openmono` | unclassified | — | yes | — | — | `—` | — | — |
| `PMOVES-OpenRoom` | unclassified | yes | yes | yes | — | `—` | — | — |
| `PMOVES-openshell` | unclassified | — | yes | — | — | `—` | — | — |
| `Pmoves-pipecat-context-hub` | unclassified | — | yes | yes | — | `—` | — | — |
| `PMOVES-psychoscript` | unclassified | — | yes | — | — | `—` | — | — |
| `PMOVES-radiant` | unclassified | — | yes | — | yes | `—` | — | — |
| `PMOVES-registry` | unclassified | yes | — | — | — | `—` | — | — |
| `Pmoves-rune` | unclassified | — | yes | yes | — | `—` | — | — |
| `Pmoves-sandbox-runtime` | unclassified | — | — | — | — | `—` | — | — |
| `PMOVES-social-cards` | unclassified | — | yes | — | yes | `—` | — | — |
| `Pmoves-tear` | unclassified | — | yes | — | — | `—` | — | — |
| `PMOVES-textjs` | unclassified | — | yes | — | — | `—` | — | — |
| `Pmoves-transcribe.cpp` | unclassified | — | yes | — | — | `—` | — | — |
| `PMOVES-Vanadium` | unclassified | — | yes | yes | — | `—` | — | — |
| `pmoves-yt-dlp-mcp` | unclassified | — | — | — | — | `—` | — | — |
| `PMOVES-ZCode` | unclassified | — | yes | yes | yes | `—` | — | — |
| `Pmoves-zero-mismatch-rl` | unclassified | — | yes | — | yes | `—` | — | — |
| `PMOVES.AI` | unclassified | — | — | — | — | `—` | — | — |
| `PMOVES.YT` | unclassified | yes | — | — | — | `—` | — | — |

## Regenerate

```bash
python3 pmoves/scripts/gen_repo_inventory.py
```

The generator is deterministic given the same scratchpad: same fingerprint in, same JSON out.
