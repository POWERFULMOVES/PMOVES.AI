# Release Notes — PMOVES-SPARK-OPENCODE Identity (2026-12-17)

**PR:** #3588 (`feat/register-spark-opencode-identity`)
**Suit concern:** `pmoves/config/*` identity, `pmoves/tools/pmoves_launcher_generator.py`,
`deploy/provision/*opencode*`

## What changed

OpenCode on SPARK has an identity of its own instead of launching unbound.
It is self-declared by the wearer, per the rule at the head of
`identity_vocabulary.yaml`:

- `spark-opencode` signature + signing card
  (00000000-0000-4000-8000-000000000058, interim, h-only), identity-vocabulary
  entry (register form `PMOVES-SPARK-OPENCODE`) and a `harnesses: opencode`
  entry, registry and team rows (`opencode_spark`), and the node-vocabulary
  default identity + cipher agent id for the `opencode` harness on spark.
- A new launcher family, generator-managed like `minimax-pmoves` (#3602):
  `deploy/provision/opencode-pmoves.{sh,ps1}` load `env.shared`, then bind the
  node identity under harness `opencode` and the per-agent cipher token
  (`IDENTITY_HARNESS_BY_FAMILY`), and the bash twin measures the cipher carry
  (`CARRY_REPORT_FAMILIES`). The `opencode-pmoves-spark` pin trio sets
  `PMOVES_NODE_ID=spark` and execs that launcher, so the pin binds
  `opencode_spark`. With it: the `cli_tools.yaml` wrapper row and the
  generator's `opencode` family tables. Regenerated: the launcher trio, the two
  installers, the pin trio and `launchers.manifest.json` (13 identities,
  9 tools).
- One install owner: `install-opencode-pmoves-command.{sh,ps1}`.
  `install_tools.py` does not list this family (see review round 2).
- `validate_agent_registry.py` learns `opencode` as a harness a launcher
  requests, so `spark.default_identity.opencode` is reachable.
- An AGInTZ awareness-ledger row in `AGNOTE4482.md`.

## What it does not do

- **No config flag.** The launcher passes none and does not set
  `$OPENCODE_CONFIG`. Provenance, exactly as far as it goes: measured
  2026-12-17 on OpenCode V2 v2.5.1 with `opencode debug config` — neither
  `$OPENCODE_CONFIG` nor `$OPENCODE_CONFIG_CONTENT` changed the resolved
  config. The upstream page https://opencode.ai/docs/config, read 2026-12-19,
  lists only config files under "Locations" (`~/.config/opencode/opencode.json`,
  project `opencode.json` / `.opencode/`, system / managed) and names neither
  variable nor a config-file flag. That is consistent with the measurement but
  is an omission, not a statement; upstream source was not checked. (A
  2026-10-11 docs read recorded in `TAC_HARNESS_OVERLAY_MAP.md` listed both
  variables as sources.)
- **Kilo is untouched.** Two programs, two registry rows.
- **Not in this slice:** the MCP roster in OpenCode's native `mcp.servers`
  shape, in-session identity context, and the form file and persona. Each is a
  following OpenCode lane.

## Review fixes (Codex review, first push)

- **Cipher token across the env layer (P1).** At the time, a hand wrapper
  bound the per-agent token and then execed the generated launcher, which
  exports every key it reads from `env.shared` — so an `env.shared`
  `CIPHER_API_TOKEN=` (the node bootstrap bearer, or the empty assignment in
  the example file) replaced the token just bound. (Round 2 moved the bind
  into the generated launcher, after `env.shared`; the blocklist stays for the
  case where no per-agent token is minted.) `CIPHER_API_TOKEN` is now in the `opencode` family's
  blocklist: the one place that load can be stopped. An unbound session then
  carries no token rather than the bootstrap bearer its declared agentId could
  not use.
- **Installer pin functions (P2, generator-wide).** The bash installer emitted
  per-node pin functions with an unescaped `$@` inside its unquoted heredoc (a
  normal install wrote `... "";`, an install with `--force` forwarded
  `--force` forever), and the PowerShell installer emitted `$env:PMOVES_NODE_ID`
  inside an expandable here-string (the profile received ` = 'spark'`). Both
  are fixed in the generator; the kilo and kimi installers pick up the corrected
  lines on regeneration. Two generator tests hold it.
- **The ratchet that should have caught the P1 was off.**
  `test-launcher-cipher-token-survives.sh` sat in `launcher-tests.yml`'s named
  exclusions for hanging at the kilo pair. Root cause: the fixture had no
  `kilo` stub, so on a node with Kilo installed it launched the real CLI.
  Stubs are added, the identity stub now exports `PMOVES_NODE` as the real
  fragment does, and each launch runs under a per-launch timeout. The exclusion
  is paid. The test now runs the generated `opencode-pmoves` launcher and was
  red against the pre-fix layering.

## Review fixes (round 2)

- **The pin did not bind.** `opencode-pmoves-spark.*` execs the generated
  launcher, which had no identity step; the binding lived only in a hand
  wrapper (`pmoves/scripts/opencode-pmoves.sh`) the pin never reached. The
  generator now emits the identity block for `opencode` (same mechanism as
  #3602 for minimax), the hand wrapper and its Windows `.bat` are removed, and
  a generator test pins it.
- **Two installers, one path.** `install_tools.py` and the generated installer
  both wrote `~/.local/bin/opencode-pmoves`, one to the hand wrapper and one to
  the env layer, so the last run won. The `install_tools.py` entry is gone;
  the generated installer is the only owner (as for minimax).
- **Stale text.** The `opencode` registry row and `TAC_HARNESS_OVERLAY_MAP.md`
  no longer say PMOVES sets `OPENCODE_CONFIG` or name `kilo-pmoves.sh` as
  OpenCode's launcher; the identity count above is the regenerated 13.

## Why it matters

The `opencode` harness row has declared `signature: "opencode"` with nothing
behind it, and every OpenCode session on this node launched with no node, no
identity and no cipher agent id. Cipher files an uncarried write under
`bootstrap`, attributed to none, so an unwired harness does not merely lose
its own attribution — it pollutes every other agent's recall on the node.

## The model that rides

The first rider is `glm-5.4` on the Z.AI coding plan, launched by the operator
on 2026-12-17. The model is attributed, never keyed (#3317): it is recorded in
the vocabulary entry and deliberately not added to `models:`, because no
provider-catalog entry declares that id yet. The claim-owner key carries no
model term, so the identity does not change when the model does.

## Operators affected

- **SPARK, after merge:** `make -C pmoves secrets-funnel`, then
  `make -C pmoves cipher-mint-token AGENT=spark-opencode`, then launch OpenCode
  through `opencode-pmoves`. Until the token is minted the launcher reports the
  carry gap and continues (fail-open, always loud).
- **Other nodes:** nothing changes. An OpenCode session on another node
  declares its own sibling card when it arrives.

## Merge order

Card 058 because 056 is #3352 (`spark-crush`) and 057 is #3573 (LEDGE); both
were open when this was written. This branch is off `origin/main`, not stacked:
#3352 is blocked, and the register's pattern for sibling PRs on shared files is
independent branches with a union rebase for whichever lands second. The
entries here sit a few lines clear of #3352's hunks; the one adjacent line is
`spark.cipher_agent_id` in `node-vocabulary.yaml`, and the register tail.
