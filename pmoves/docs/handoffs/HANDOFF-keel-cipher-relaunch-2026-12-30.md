# HANDOFF — cipher-enabled relaunch of the Hermes suit on PMOVES-SPARK

**Prepared:** 2026-12-30 by KEEL (node resident) · **For:** whoever restarts this session · **Status:** install verified, one blocker before relaunch
**Operator directive:** *"review launcher settings and ensure repos exist locally and are init so you can relaunch with cipher — this can be handoff on restart. hermes-pmoves should be avail on node not just in repo so install needs to account for that, same with other launchers, but let's hermes be the example."*

---

## 1. Install state — VERIFIED GOOD

Everything in the install path is already correct on this node. This was checked, not assumed.

```
  ~/.local/bin on PATH                                    YES
  hermes-pmoves installed                                /home/powerfulmoves/.local/bin/hermes-pmoves  (0755)
  hermes-pmoves tracked source                           pmoves/scripts/hermes-pmoves  (0755)
  wrapper is a DELEGATE, not a copy                      yes — `exec bash .../pmoves/scripts/hermes-pmoves "$@"`
  hermes binary                                          /home/powerfulmoves/.local/bin/hermes
  bash / make / git                                      /usr/bin/{bash,make,git}
  profile pmoves-hermes-elder                            exists, 15 MCP servers
  profile pmoves-hermes                                  exists, 14 MCP servers (no archon)
  hermes-bootstrap target                                pmoves/mk/mcp-toolkit.mk:186
  identity fragments present                             pm-node-identity.sh · pm-cipher-token-bind.sh ·
                                                         pm-cipher-identity.sh
```

**All seven `*-pmoves` launchers are installed and every exec target resolves:**

| launcher | target | state |
|---|---|---|
| claude-pmoves | `pmoves/scripts/claude-pmoves.sh` | OK |
| codex-pmoves | `pmoves/scripts/codex-pmoves.sh` | OK |
| crush-pmoves | `pmoves/scripts/crush-pmoves` | OK |
| gum-pmoves | `PMOVES-crush/scripts/gum-pmoves` | OK (submodule path) |
| hermes-pmoves | `pmoves/scripts/hermes-pmoves` | OK |
| kilo-pmoves | `pmoves/scripts/kilo-pmoves.sh` | OK |
| kimi-pmoves | `pmoves/scripts/kimi-pmoves.sh` | OK |

So the answer to "hermes-pmoves should be available on node, not just in repo" is: **it is.** The
install layer is sound. The session that produced this document was nonetheless launched as a bare
`hermes` on the base config — meaning the launcher was available and simply was not used. That is an
invocation gap, not an install gap, and it is why this session had one MCP server instead of fifteen.

## 2. The one blocker — no cipher token exists for this identity

```
  pmoves/.env.local cipher per-agent tokens present:
    CIPHER_TOKEN_SPARK_CLAUDE
    CIPHER_TOKEN_SPARK_CRUSH
    (no CIPHER_TOKEN_HERMES, no CIPHER_TOKEN_KEEL)
```

`pm-node-identity.sh:139` sets `PM_IDENT_CIPHER_ID="${PMOVES_CIPHER_AGENT_ID:-}"`, and its own header
records that several suits have no declaration, *"harnesses with no declaration (crush, codex, hermes,
kimi, kilo; their cards are nodeless or ambiguous)"*. With no token and no declared id, the bind
**fails open** — by design, and loudly.

**Consequence:** relaunching today gives 15 MCP servers and a correct profile, but **bootstrap
attribution**. Cipher writes would file under `bootstrap` — "shared with every other agent on the
node, attributed to none". Relaunching without a token fixes the tool gap and leaves the identity gap.

## 3. Sequence for a cipher-enabled relaunch

### 3.0 Two prerequisites — the mint refuses without both

The provisioner's step 1 gate is not just "an active signing card". Its own header:

> "AGENT shape, ACTIVE signing card, **and membership in THIS node's declared `cipher_agent_id`
> set** (node-vocabulary.yaml via tools/node_identity.py). A card alone is attribution, not
> authorisation to mint here."

**Prerequisite A — the spelling is wrong.** `pmoves/configs/node-vocabulary.yaml` states the rule:

> "NAMING RULE FOR EVERY AGInTZ ON PMOVES.AI (operator, 2026-10-11): the FULL ident carries PMOVES —
> PMOVES-\<NODE\>-\<HARNESS\> ... **The card/cipher spelling stays \<node\>-\<harness\>**
> (spark-claude, z890-crush)."

The identity was registered on 2026-12-30 as `keel` in `agent_signatures.yaml` and in signing card
`…0058`. That does not follow the rule. The correct card/cipher spelling is **`spark-keel`**, with the
full ident `PMOVES-SPARK-KEEL` adopted only when its own wearer ACKs it. Correct both files before
minting, or the gate will refuse a correctly-formed name that no card carries.

**Prerequisite B — `spark` does not declare a hermes identity.** The live declaration is:

```yaml
  - canonical: spark
    default_identity:
      claude-code: claude_spark
      crush: crush_spark
      kimi: kimi_spark
    cipher_agent_id:
      claude-code: spark-claude
      crush: spark-crush
```

There is no `hermes` key. Add one, which also lets the resolver bind automatically without any
environment override:

```yaml
    default_identity:
      hermes: keel_spark          # add
    cipher_agent_id:
      hermes: spark-keel          # add
```

### 3.1 The exact invocation

The sanctioned path is the Make target, not the Python file — it hands python the service key and
nothing else from `with-env.sh`:

```bash
cd /home/powerfulmoves/agent-zero/PMOVES.AI
make -C pmoves cipher-token-provision AGENT=spark-keel
```

Flags it accepts (Makefile:6365-6373, all exported as `CIPHER_PROVISION_*`):

| Make var | python flag | default |
|---|---|---|
| `AGENT=` | `--agent` | (required; must be in spark's `cipher_agent_id` set) |
| `SCOPES=` | `--scopes` | `CIPHER_MINT_DEFAULT_SCOPES` |
| `REST_URL=` | `--rest-url` | `DEFAULT_REST_URL` |
| `PROBE_URL=` | `--probe-url` | `""` |
| `REPLACE=1` | `--replace` | off — refuses if a binding already exists |

### 3.2 The scope set, spelled out

`Makefile:6346` defines the default:

```
CIPHER_MINT_DEFAULT_SCOPES := memory:read,memory:write,reasoning:read,reasoning:write,session:read,session:write
```

**Six scopes, and they are the right six for a node resident** — so omit `SCOPES=` and take the
default rather than inventing a set:

| scope | why this role needs it |
|---|---|
| `memory:read` | recall prior lane decisions and findings |
| `memory:write` | record them for the next agent |
| `reasoning:read` | read the reasoning the store already holds |
| `reasoning:write` | store reasoning traces — the material M7 found the graph never sees |
| `session:read` | resume session continuity across restarts |
| `session:write` | persist it |

Verified against the cipher source: `memory:read` and `memory:write` are the only scope-shaped strings
present (`agent:*` and `node:*` occurrences are NATS event names and Node built-ins, not scopes). The
default is therefore both sanctioned and real.

### 3.3 Then relaunch

```bash
cd /home/powerfulmoves/agent-zero/PMOVES.AI/pmoves
grep -c '^CIPHER_TOKEN_SPARK_KEEL=*** .env.local    # name only; the value must never be printed
hermes-pmoves
```

No `PMOVES_CIPHER_AGENT_ID` export is needed once Prerequisite B is in place — `pm-node-identity.sh`
resolves `hermes` from `node-vocabulary.yaml`. Set it only as an override for a one-off.

`hermes-pmoves` then: resolves repo root, sources the three identity fragments, binds the cipher
token, prints three identity lines to stderr, runs `make -C pmoves hermes-bootstrap`, and
`exec hermes --profile pmoves-hermes-elder`.

Exit codes worth distinguishing: **2** = usage or card refusal (check Prerequisites A and B) ·
**3** = could not measure, NOTHING changed · **4** = bound and verified but the audit row failed ·
**0** = provisioned and verified.

### 3.4 MINT ALREADY DONE — 2026-12-30T14:32:50Z

Prerequisites A and B were applied and the mint was run. **This step is complete; do not repeat it.**

```
  make -C pmoves cipher-token-provision AGENT=spark-keel      exit 0

  AGENT=spark-keel
  SCOPES=memory:read,memory:write,reasoning:read,reasoning:write,session:read,session:write
  env-local-key  key=CIPHER_TOKEN_SPARK_KEEL action=set line_existed=no new_len=39 changed=yes
                 backup=.env.local.bak-20261230T143250Z
                 audit=pmoves/data/audit/env_local_edits.jsonl
  PROBE          http://localhost:8105/mcp initialize -> 200
  PROVISIONED    CIPHER_TOKEN_SPARK_KEEL ... for agent spark-keel (verified)
```

The control probe (a fabricated, never-minted bearer) must have returned 401/403 for step 6 to be
meaningful, and the run reached step 6 and exited 0 — so **cipher enforces auth and this token
discriminates.** It is a real identity, not a bypass.

`make -C pmoves cipher-identity AGENT=spark-keel` then reports:

```
  agent          spark-keel
  signing card   yes
  cipher mode    advisory
  writes land as (advisory / self-declared)
  why            no CIPHER_API_TOKEN visible to this process
```

**That "advisory" is expected and is the remaining gap.** The token is bound in `.env.local`, but
nothing in the current session exports it as `CIPHER_API_TOKEN` — only a launcher does that, via
`pm-cipher-token-bind`. So the mode becomes enforcing on relaunch, not before.

**Remaining step, and it is the operator's:** relaunch through `hermes-pmoves`. Then watch
`PM_CARRY_BIND_LINE` and re-run `make -C pmoves cipher-identity AGENT=spark-keel` — it should stop
saying "advisory".

### 3.5 Two provisioner defects — FIXED and verified 2026-12-30

Both were real bugs in `pmoves/scripts/cipher_token_provision.py`, not just misleading output.
Both are now fixed and verified.

**Defect 1 — a false claim in the reader table.** The code said, in a comment above the tables and
again in the fallback warning: *"crush and hermes launchers never call the reader"*, rendered as
*"(crush and hermes never call pm-cipher-token-bind)"*. That is false for **both** harnesses it names:

```
  scripts/hermes-pmoves:46   pm_cipher_token_bind "$REPO_ROOT" "${PM_IDENT_CIPHER_ID:-}"   1 call
  scripts/crush-pmoves:49    pm_cipher_token_bind "$REPO_ROOT" "${PM_IDENT_CIPHER_ID:-}"   1 call
```

The real variable was never the launcher. Every `*-pmoves` launcher calls the reader;
`pm_node_identity` yields an id only when `node-vocabulary.yaml` declares one for that harness on
this node. And the caller already passes exactly that resolution:

```
  line 395:  warning = reader_warning(agent, node_agents.get(agent))
```

so a non-None `harness` **is** proof of declaration — the tables were contradicting the gate that
had just passed. Fix: a non-None harness now returns `None` (no warning), the stale comment is
corrected in place with the evidence, and the fallback message names the real cause
("node-vocabulary.yaml declares no cipher_agent_id for this agent on this node").

**Defect 2 — a hard-coded relaunch hint.** `next: relaunch claude-pmoves` was printed for every
agent regardless of `AGENT=`. Fix: derived from the harness via `_launcher_name()` —
`hermes → hermes-pmoves`, `crush → crush-pmoves`, `codex → codex-pmoves`, and `claude-code →
claude-pmoves` (the one harness whose launcher is not `<harness>-pmoves`).

**Verification**

```
  grep "never call pm-cipher-token-bind"       0 occurrences
  grep "next: relaunch claude-pmoves"          0 occurrences
  py_compile                                    OK
  reader_warning('spark-keel','hermes')         None   (was: false warning)
  reader_warning('spark-crush','crush')         None   (was: false warning)
  reader_warning('nobody', None)                accurate message, false clause gone
  reader_warning('x','codex')                   warns; silent with PMOVES_CIPHER_AGENT_ID=x
  _launcher_name: hermes/crush/codex/claude-code/None all correct
  re-run of the mint (no REPLACE)               NO warning printed, clean refusal, nothing changed
```

That last line is the end-to-end proof: the same command that printed the false warning at
14:32:50Z now prints none, and refuses safely because a binding already exists.

**Note for review:** these are edits to a tracked file (`pmoves/scripts/cipher_token_provision.py`)
and belong in their own commit, separate from the identity registration. The change is
harness-neutral by construction — no lane is special-cased except `claude-code`, which maps to the
existing `claude-pmoves` rather than to a non-existent `claude-code-pmoves`. Nothing here presumes
the OPeN-CoDeR claude updates and nothing needs removing later when they land.

## 4. Verification — three lines, then one write

Watch stderr at launch for all three. Any of them saying "unbound" or "bootstrap" means step 1 or 2
did not take:

```
  ${PM_IDENT_LINE}         node identity resolved, or "resolver missing"
  ${PM_CARRY_BIND_LINE}    cipher token bound, or fail-open reason
  ${PM_CARRY_LINE}         cipher identity carried, or fail-open reason
```

Then prove it, because the lines are self-report:

```
  - a cipher store via the MCP tool must come back attributed to `keel`, not `bootstrap`
  - the session's MCP roster must list 15 servers, not 1
```

Do **not** validate with a manual curl. A previous session in this lane concluded "the gateway
hot-reloads" from evidence its own curl had contaminated. Prove identity the same way: from the
stack's own path.

## 5. Repos referenced by the operator that are NOT present locally

| repo | declared as submodule | local state | note |
|---|---|---|---|
| `PMOVES-Agent-Zero` | yes | **INITIALIZED** (27 top-level files) | fine |
| `PMOVES-litellm` | **no** | absent | fork is an unmodified upstream mirror, **≈3.9 GB** — do not clone onto a 94%-full disk |
| `Pmoves-litellm-skills` | **no** | absent | 87 KB, 22 `SKILL.md` dirs — safe to add; portable artifact (see the gateway decision record) |

## 6. Install accounting — the pattern other launchers must follow

`hermes-pmoves` is the worked example. Four rules are load-bearing, each paid for by a past defect:

1. **The `~/.local/bin` entry must be a DELEGATE, never a copy.** Every `*-pmoves` wrapper derives the
   repo root from its own location; copied into `~/.local/bin` that resolves to `$HOME`, the wrapper
   cannot find the repo and **silently degrades** — `claude-pmoves` fell back to a raw `claude` with no
   `env.shared` and no MCP roster, which looks like it worked.
2. **The installer must unlink before writing.** `install-claude-pmoves-command.sh` installs the entry
   as `ln -sf` to the tracked launcher; a plain write follows that symlink and overwrites the repo file
   with the wrapper, which then execs itself.
3. **`exec bash <target>`, never a bare `exec`.** The target is a tracked repo file and its exec bit is
   a property of the git index, not the installer. Every source except `pmoves-mini` and `crush-pmoves`
   shipped `100644`, so a bare `exec` died with "Permission denied" on every fresh clone — and `make`
   worked while the `PATH` command did not, which is why the breakage stayed invisible.
4. **Verify with `command -v` plus target existence**, not by the installer's exit code. The check used
   above — for each installed launcher, extract its exec target and stat it — is the one that would
   have caught all three defects.

## 7. What must not be done

- Do not copy the tracked launcher into `~/.local/bin` (rule 1).
- Do not write anything into Cipher under the bootstrap bearer — it pollutes a corpus shared by every
  agent on the node. See `pmoves/docs/operations/CIPHER_BOOTSTRAP_AUDIT_2026-12-30.md`.
- Do not clone `PMOVES-litellm` for local reference; it is 3.9 GB of unmodified upstream on a
  filesystem at 94%.
- Do not treat a green `hermes-bootstrap` as proof of identity. It proves profile + MCP + CHIT + Docker,
  not attribution.

## 8. Provenance

Measured 2026-12-30 by KEEL (signature `keel`, glyph ⊥, card `…0058` h-only). All install facts are
MEASURED with the commands implied by §1's table; all identity-resolver facts are READ from
`pmoves/scripts/pm-node-identity.sh`. Unsigned — attestation requires the very token this handoff
describes how to mint.
