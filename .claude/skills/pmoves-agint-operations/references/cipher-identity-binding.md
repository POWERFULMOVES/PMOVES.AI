# Cipher identity binding (per-node, declared, never derived)

## The 403 that is actually a health signal

```
McpError: MCP error -32003: Forbidden: token belongs to agent 'spark-keel',
but request specified 'hermes-keel'
```

Read this as **good news plus one wrong argument**. The bearer bound to the MCP server is a
per-agent token; cipher enforces `agentId` against it. A 403 naming both sides proves:

1. enforcing mode is live (not `bootstrap`, not `advisory`), and
2. the token discriminates — a fabricated bearer would have returned 401.

Fix is to pass the token's own identity as `agentId` on **every** cipher tool call:
`pmoves_cipher_session_recall`, `_session_save`, `_search`, `_store`, `_reasoning_patterns`,
`_graph_expand`. The `agentId` argument is not a label — it is the credential's subject.

## Spelling rule

From `pmoves/configs/node-vocabulary.yaml` (declared by the operator 2026-10-11):

- **Full ident** — `PMOVES-<NODE>-<HARNESS>` (e.g. `PMOVES-SPARK-KEEL`). Display/registry only.
- **Card/cipher spelling** — `<node>-<harness>` (e.g. `spark-keel`, `spark-claude`,
  `z890-crush`). This is what cipher's `assertAgentId` answers to.

Never derive one from the other. The transform `claude_<x>` → `<x>-claude` holds on four nodes
and that is exactly what makes it a trap: knuckles' crush identity is `crush_glm52` while its
card is plain `crush`. `node_identity.py` deliberately reports *absence* rather than guessing a
spelling, because a wrong id gets a 403 rather than an error message.

## Three files must agree

| file | role |
|---|---|
| `pmoves/config/agent_signatures.yaml` | registry — glyph, colour, voice, `co_author`, node, resonance |
| `pmoves/config/signing_identity_cards.yaml` | the **card** — normative `agent_id` spelling cipher answers to |
| `pmoves/configs/node-vocabulary.yaml` | **membership gate** — `default_identity` (registry form) and `cipher_agent_id` (card form) per harness |

`cipher_agent_id` is *declared, never derived*. A node's block looks like:

```yaml
  - canonical: spark
    default_identity:
      claude-code: claude_spark
      crush: crush_spark
      kimi: kimi_spark
      opencode: opencode_spark
      hermes: keel_spark          # registry form
    cipher_agent_id:
      claude-code: spark-claude
      crush: spark-crush
      opencode: spark-opencode
      hermes: spark-keel          # card form
```

Signature `glyph`/`colour`/`voice`/`co_author` are the agent's "unique selections" — a signed
row is how a reconstituted agent later recognises its own work. Choose them once, keep them.

## Modes — verify before you write

```bash
make -C pmoves cipher-identity AGENT=spark-keel
```

```
agent          spark-keel
signing card   yes
cipher mode    per-agent          # <-- what you want
writes land as spark-keel
why            minted token + active card: writes carry 'spark-keel'
```

vs. the unattributed state:

```
cipher mode    advisory
writes land as (advisory / self-declared)
why            no CIPHER_API_TOKEN visible to this process
```

`advisory` means the token exists in `.env.local` but nothing exported it as
`CIPHER_API_TOKEN` — only a launcher does that (`pm-cipher-token-bind.sh`, sourced by
`scripts/hermes-pmoves:43-46` and `scripts/crush-pmoves:49`). So **mode becomes enforcing on
relaunch, not before**. Work in `advisory` files under the shared `bootstrap` corpus and is
attributed to nobody.

## The third state — token present, card absent

```
make -C pmoves cipher-identity AGENT=spark-opencode
signing card   no
cipher mode    per-agent
writes land as spark-opencode
why            minted token in use, but 'spark-opencode' has no active signing card --
               the token outlives the authority that issued it
```

This is **not** a missing mint. Measured 2026-12-31: the live checkout was 21 commits behind
`origin/main`, and that is where `spark-opencode`'s signature, card and vocabulary entry had
landed. The node held a token whose issuing authority was absent from its own tree — the same
defect class as an unbound identity, arriving from staleness rather than a missing mint. It is
easy to misread as "we need to mint this identity", which is the wrong fix.

Diagnose before touching credentials:

```bash
git rev-list --left-right --count origin/main...HEAD
git show origin/main:pmoves/config/agent_signatures.yaml | grep -c "spark-opencode"
git show origin/main:pmoves/configs/node-vocabulary.yaml | grep -c "spark-opencode"
```

Remedy is to bring main's content onto the running branch (merge, cherry-pick, or land the lane
branch that carries the union of identities). Never re-mint over a live token to paper over a
stale tree — that rotates a working credential to hide a version-skew problem.

## Prove the binding end to end

`cipher-identity` reads config files; it does **not** prove the server accepts your writes. Round-
trip once and check the id comes back:

1. `pmoves_cipher_store(agentId=<id>, category="decision", content=...)` → expect
   `{"status":"stored","id":"<x>","embedded":true}`
2. `pmoves_cipher_search(agentId=<id>, query=<phrase from that content>)` → the same record and
   the same id return, with `agentId` intact.

Both succeeding is the measurement that enforcing mode attributes writes to you. A store that
returns an id but never surfaces in search means it landed in a corpus you do not read.

## Minting

```bash
make -C pmoves cipher-token-provision AGENT=spark-keel
```

- Gate: AGENT shape + ACTIVE signing card + **membership in THIS node's declared
  `cipher_agent_id` set**. A card alone is attribution, not authorisation to mint here.
- Default scopes (`CIPHER_MINT_DEFAULT_SCOPES`, Makefile:6346) are the right six for a node
  resident — do not invent a set:
  `memory:read, memory:write, reasoning:read, reasoning:write, session:read, session:write`
- Omit `SCOPES=` to take the default. `REPLACE=1` only to rotate over an existing binding.
- Exit codes: **0** provisioned+verified · **1** refused (bad agent / no card / not a member)
  · **2** usage or card refusal · **3** could not measure, NOTHING changed · **4** bound and
  verified but the audit row failed.
- The run is only meaningful if the **control probe** (a fabricated, never-minted bearer)
  returned 401/403 before step 6. Check that it did.

Never mint against another node's cipher. Nodes are sovereign: a node refusing another node's
credentials is the pore wall working (MOF P2, "selective permeability is a feature"), not a
gap to route around. Cross-node memory is reached by **sync between sovereign nodes**, never
by shared authentication or cross-declaring an agent in someone else's vocabulary.

## Launcher wrappers

`~/.local/bin/<harness>-pmoves-<ident>` are **delegates, never copies** — they `exec bash` an
absolute path to the tracked launcher, because a copied wrapper derives repo root from its own
location and silently degrades. `exec bash` (not bare `exec`) because the tracked file's exec
bit is a property of the git index.

```bash
# pmoves/scripts/hermes-pmoves-keel
export PMOVES_HERMES_PROFILE="pmoves-hermes-keel"
export PMOVES_CIPHER_AGENT_ID="${PMOVES_CIPHER_AGENT_ID:-spark-keel}"
exec bash "$REPO_ROOT/pmoves/scripts/hermes-pmoves" "$@"
```

Profile and identity are two separate axes: a launcher can be correct on one and wrong on the
other. Verify both (`command -v`, `hermes mcp list` count, `cipher-identity`).
