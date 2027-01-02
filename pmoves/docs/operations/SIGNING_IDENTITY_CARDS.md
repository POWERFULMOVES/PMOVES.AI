# 5×5 Signing Identity Cards

**Companion to:** `pmoves/config/signing_identity_cards.yaml` (the registry)
**Schema:** `pmoves/contracts/schemas/identity/signing-card.v1.schema.json` (landed 2026-06-30, PR #1925)
**Plan reference:** `~/.claude/plans/we-need-work-and-partitioned-hearth.md` (Phase 2)

---

## What a card is

Every signed action in PMOVES.AI — every `git commit`, every CHIT trail entry, every PAT/App-token-authenticated call — has two identities behind it:

- **Machine-loadable (ML)**: the cryptographic credential that *the verifier* (CI, branch protection, sigstore, NATS HMAC) checks. SSH fingerprint, OpenSSH allowed-signers entry, GPG key id, GitHub App installation id, CI runner label.
- **Human-readable (H)**: the identity that *the operator* recognizes at a glance and that the trail records for audit. agent_id, glyph, color, voice, role.

A **Signing Identity Card** binds both halves into one record. The trail handshake (`signing_card_id` field on `signature.v1`) lets any audit walk from a CHIT entry → its card → independently verify both halves agree.

## The 5×5 invariant

> *Five-by-five = perfect-signal channel. When the agent emits its card, the operator confirms against their card, CI verifies the ML half, and the trail records both halves — and all four channels agree on one card_id — the signing is 5×5.*

If any channel disagrees the action is rejected (advisory at first; mandatory after the operator's card has its ML half populated — see plan Owner-Decision D).

The four channels:

| Channel | What it checks | Source |
|---|---|---|
| **Agent emit** | "Here is who I am, here is what I'm signing with" | Agent reads `signing_identity_cards.yaml`, looks up its `agent_id`, declares `signing_card_id` in the CHIT trail entry it produces |
| **Operator confirm** | "I recognize this glyph + role + agent_id" | Trail entry renders glyph/color/voice from the card; operator visually confirms before approving |
| **CI verify** | "The signature on this commit matches the ML half of this card" | branch protection runs `git verify-commit` against `allowed_signers`; runner-label gates on `ci_runner_label` for self-hosted lanes |
| **Trail record** | "The card_id is recorded alongside the signature for post-hoc audit" | `signature.v1.signing_card_id` (uuid) stamped by `pmoves/tools/sign_trail.py` |

## How to issue a new card (operator)

```bash
# 1. Generate an SSH signing key on Z890 (if not already present)
ssh-keygen -t ed25519 -C "darkxside@pmoves.ai" -f ~/.ssh/id_pmoves_signing

# 2. Capture the fingerprint (this is the ML.ssh_fingerprint field)
ssh-keygen -lf ~/.ssh/id_pmoves_signing.pub
# Output: 256 SHA256:abcDEF... darkxside@pmoves.ai (ED25519)

# 3. Build the allowed-signers line (this is ML.ssh_allowed_signers_line)
echo "darkxside@pmoves.ai $(cat ~/.ssh/id_pmoves_signing.pub)" >> ~/.config/git/allowed_signers
git config --global gpg.format ssh
git config --global commit.gpgsign true
git config --global gpg.ssh.allowedSignersFile ~/.config/git/allowed_signers
git config --global user.signingkey ~/.ssh/id_pmoves_signing.pub

# 4. Edit pmoves/config/signing_identity_cards.yaml — fill in the operator's
#    ml.ssh_fingerprint and ml.ssh_allowed_signers_line. Bump the rotated_at
#    timestamp. Keep the same card_id.
#    For an identity that signs from more than one node, populate ml.ssh_keys
#    instead — one key per node; see "Per-node keys (multi-key cards)" below.

# 5. Sign and push the card update — the very first signed commit is the
#    operator's own card landing
git commit -S -m "feat(signing): land DARKXSIDE 5x5 identity card"

# 6. Verify
git verify-commit HEAD
make -C pmoves naming-drift-check  # cards parse + drift gate clean
```

### Per-node keys (multi-key cards)

An identity that signs from more than one node (for example the `mavis`
passport: 5090, Z890, 4090, fresh nodes) must not share one private key
between machines. Put one SSH key per node under `ml.ssh_keys` instead of the
legacy single-key `ml.ssh_fingerprint` / `ml.ssh_allowed_signers_line` pair:

```yaml
ml:
  primary_method: ssh
  ssh_fingerprint:            # leave null on a multi-key card
  ssh_allowed_signers_line:
  ssh_keys:
    - node: "5090"
      ssh_fingerprint: "SHA256:..."
      ssh_allowed_signers_line: "mavis ssh-ed25519 AAAA... pmoves@pmoves.ai"
    - node: "z890"
      ssh_fingerprint: "SHA256:..."
      ssh_allowed_signers_line: "mavis ssh-ed25519 BBBB... pmoves@pmoves.ai"
```

Rules enforced by the schema and `audit_naming_drift.py`:

- Each entry needs non-empty `node`, `ssh_fingerprint`, and
  `ssh_allowed_signers_line`.
- `node` ids are unique within a card, and fingerprints are unique within a
  card — a key shared between two nodes is rejected (the per-node invariant).
- Do not populate both the legacy single-key pair and `ml.ssh_keys` on the same
  card; `card.ssh_key_shape` flags the mix.
- Legacy single-key cards are unchanged and still valid.
- `build_allowed_signers.py` adds every active entry's
  `ssh_allowed_signers_line` to `pmoves/config/allowed_signers`, so
  `git verify-commit` trusts each node's key.

Generate one key per node with the operator tool:

```bash
python3 -m pmoves.tools.keygen_cards generate --agent mavis --node 5090
python3 -m pmoves.tools.keygen_cards generate --agent mavis --node z890
```

The tool writes the new key at `pmoves/chit/keys/<agent>-<node>-signing`,
refuses to overwrite an existing node entry or a card still carrying the
legacy single-key pair, and appends the `ml.ssh_keys` entry. It also refuses
legacy single-key generation (`generate --agent <id>` without `--node`) when
the card already declares `ml.ssh_keys`, so an omission cannot turn a
multi-key card into a mixed shape. Keys stay operator-only: nothing in CI
generates, provisions or activates them.

## How agents use cards

Every CHIT trail entry written by `pmoves/tools/sign_trail.py` will (after Phase 4 ships):

1. Read `pmoves/config/signing_identity_cards.yaml`
2. Find the active card whose `h.agent_id` matches the calling `--agent-id`
3. Stamp `signing_card_id` on the `signature.v1` payload
4. Emit `agent.graphiti.signed.v1` with the card_id included

If no active card exists for the agent_id, the signing tool emits a stderr warning and (in mandatory mode) refuses to sign. This makes "agent without a card" a visible audit failure, not a silent gap.

## How to sign a trail entry

Use the Makefile target (preferred — it sets the correct `PYTHONPATH`):

```bash
CHIT_PASSPHRASE="..." make -C pmoves sign-trail AGENT=claude-opus SUMMARY="Completed X"
```

Environment defaults:
- `AGENT` defaults to `claude-opus`
- `PHASE` defaults to `Phase H`
- `SUMMARY` defaults to `Trail entry signed`

Direct invocation from the repo root also works now that `pmoves/tools/__init__.py` exists:

```bash
CHIT_PASSPHRASE="..." python pmoves/tools/sign_trail.py \
  --agent-id claude-opus \
  --summary "Completed X" \
  --phase "Phase H"
```

### Troubleshooting

- **`ModuleNotFoundError: No module named 'pmoves.tools'`**
  - Ensure `pmoves/tools/__init__.py` exists. Without it, `pmoves.tools` is not a real Python package and imports from services/tests fail.
  - If running the script directly, invoke it from the repo root or use `make -C pmoves sign-trail` so `PYTHONPATH` is set correctly.

## How to rotate

Cards are append-only — never delete. To rotate (e.g., new SSH key after the old one's compromise window):

```yaml
# Old card — flip to active: false, leave issued_at intact
- card_id: "00000000-0000-4000-8000-000000000001"
  issued_at: "2026-04-26T14:06:00Z"
  rotated_at: "2026-07-15T09:30:00Z"
  active: false
  ml: {...old key fingerprint...}
  h: {...darkxside...}

# New card — fresh card_id, supersedes_card_id points at the old one
- card_id: "00000000-0000-4000-8000-000000000099"
  issued_at: "2026-07-15T09:30:00Z"
  active: true
  supersedes_card_id: "00000000-0000-4000-8000-000000000001"
  ml: {...new key fingerprint...}
  h: {...darkxside...}
```

The audit script (Phase 4) follows the `supersedes_card_id` chain to verify there is exactly one active card per `h.agent_id` at any time.

## The CHIT HMAC layer: signing keys and `kid`

A card establishes *who* an agent is. It does not by itself make that agent's
CHIT signature distinguishable from anyone else's.

Every trail entry is HMAC-signed by `pmoves/tools/chit_security.py`, which
stamps a key id into `sig`:

```json
"sig": {"alg": "HMAC-SHA256", "kid": "chit-signing-v01", "hmac": "..."}
```

Until the `kid`-resolution change, `verify_cgp()` never read that field. Every
verifier resolved exactly one key from `CHIT_SIGNING_KEY`, so a signature
naming any other key id was still checked against the shared deployment key.
The `kid` was write-only, and **the HMAC authenticated the deployment, not the
agent named by `signing_card_id`.** Anyone holding the deployment key could
mint a trail entry under any agent's card.

Verification now resolves the key by `kid`.

### Provisioning a per-agent key

Same shape as `CHIT_SIGNING_KEY` / `CHIT_SIGNING_KEY_FILE`, with the kid
appended after a double underscore. The kid is upper-cased and every
non-alphanumeric run becomes one underscore:

| kid | env var |
|---|---|
| `chit-signing-v01` | `CHIT_SIGNING_KEY__CHIT_SIGNING_V01` |
| `agent-b850-claude` | `CHIT_SIGNING_KEY__AGENT_B850_CLAUDE` |

`CHIT_SIGNING_KEY__<KID>_FILE` points at a file containing the value. The
separator is a *double* underscore so the pre-existing `CHIT_SIGNING_KEY_ID`
and `CHIT_SIGNING_KEY_FILE` can never be misparsed as per-kid entries.

Issuing a key is an operator action requiring approval. Nothing in the code
generates or rotates one.

### Strictness — `CHIT_KID_STRICT`

| value | behaviour |
|---|---|
| unset (**default**) | AUTO: strict as soon as *any* per-kid key is configured |
| `1` / `true` | always strict — only provisioned per-kid keys and the default-kid aliases resolve |
| `0` / `false` | never strict — migration escape hatch, restores single-key behaviour |

In strict mode a `kid` with no configured key is a **hard failure** at both
sign and verify. It does not fall back to the default key: reporting "valid"
for a signature naming a key you do not have is a check that cannot fail.

AUTO is what lets fail-closed and don't-break-history coexist. No per-kid key
exists in the fleet today, so AUTO is currently non-strict and behaviour is
byte-identical to before. Provisioning the first per-agent key is the act that
turns strictness on — the gate keys off operator configuration, never off
payload content, so a crafted payload cannot talk the verifier out of it.

### Backwards compatibility

The existing trail history keeps verifying unchanged:

- `kid: "chit-signing-v01"` (what every current signature carries) resolves to
  the default key, in strict mode too.
- The value of `CHIT_SIGNING_KEY_ID`, if a deployment renamed its default kid,
  also resolves to the default key.
- A payload with no `kid` at all resolves to the default key.

### Reading a result

`verify_cgp()` returns a plain `bool` and is fail-closed. Where the difference
matters, call `verify_cgp_detailed()`, which returns a `VerifyResult` carrying
`status` and an `exit_code` on the fleet's 0/1/3 doctrine:

| status | exit | meaning |
|---|---|---|
| `OK` | 0 | verified against a key pinned to this signature's own `kid` |
| `OK_UNPINNED` | 0 | verified, but by the deployment key — authenticates the deployment, **not** the named agent |
| `MISMATCH` | 1 | key resolved, MAC did not match |
| `NO_SIGNATURE` | 1 | no `sig` block |
| `UNRESOLVED_KID` | 3 | names a key not configured here — could-not-verify, never a pass |

`OK_UNPINNED` is the honest status for every signature in the trail today.

`VerifyResult` never carries key material: `key_source` is an env var *name*,
and `KidResolutionError` is constructed from names only, so no error path or
log line can leak a key.

### Not yet covered

Two vendored signers still have the original write-only `kid` in their own
`verify_cgp()` and are unaffected by this change:

- `pmoves/services/flute-gateway/chit_signing.py`
- `pmoves/services/consciousness-service/chr_algorithm.py`

They use a different secret accessor (`get_secret`). The right fix is to have
them import the canonical resolver rather than grow a third copy of it; that
is a separate consolidation lane.

## Card roles

- **operator** — the human running PMOVES.AI. Exactly one card active at a time (DARKXSIDE).
- **agent** — AI contributors (claude-opus, codex, kilocode, gemini, cline, crush, plus node-bound personas like z890-claude / 5090-claude / 4090-claude). One card per agent identity; node-bound personas are separate cards from the underlying base agent because they sign with different node-affinity context.
- **service-account** — non-human, non-agent signers. Currently one: `github-app`. The PMOVES GitHub App. Its private key is the canonical replacement for PAT once §2 of the sitrep clears.
- **runner** — CI runners (ai-lab, kvm4, kvm2, cloudstartup, spark). They don't sign commits — their identity is the `ci_runner_label` they advertise to GitHub Actions, plus the workflow file that scheduled them. They get cards so the trail can attribute "this commit pushed by github-app, but the build that produced its artifact ran on kvm4-runner" when an ML pipeline crosses the line.

## How a `github-app` card gets its ML half (operator, once per node)

Cards whose `ml.primary_method` is `github-app` ship with
`ml.github_app_installation_id` left null and annotated *"populated from
GH_APP_INSTALLATION_ID secret at runtime"*. That annotation describes an
intent, not a mechanism — the value only arrives if the funnel put it in
`env.tier-agent` on that node. Run this once per node:

```bash
make -C pmoves chit-manifest-register   # add the entries to the v2 manifest
make -C pmoves chit-manifest-sync       # derive v1 from v2
make -C pmoves secrets-funnel           # project into the tier env files
```

`make -C pmoves chit-manifest-register ARGS='--check'` reports what is still
pending and writes nothing (exit 1 if any). Nothing in CI runs that gate, so
these three steps happen because an operator runs them, not because a build
turns red.

Until then the card is `h-only / pending-ml` on that node: the H half reads
fine, nothing verifies, and any activation checklist that requires resolvable
key material has nothing to resolve. This is node-shaped and therefore easy to
miss — a node where an operator hand-placed the value passes while every node
built from the funnel does not.

The schema types `github_app_installation_id` as `integer | null`, so the id is
numeric. The registry enforces a `min_length` floor on `GH_APP_INSTALLATION_ID`
and withholds an under-length value rather than emitting a truncated id; it
cannot check *numeric-ness* (the registry has no pattern field), so a
right-length non-numeric value would still reach the card.

`GH_APP_SEC`, the PEM half of the same identity, does **not** travel this path —
see `docs/GITHUB_APP_LOCAL_SETUP.md`.

## Why both halves matter

A signature with only the ML half is anonymous: the verifier knows the bytes match a key, but a human reading the trail months later has to look up the fingerprint to figure out who acted. Most audits never run that lookup, and "valid signature, unknown party" passes through.

A signature with only the H half is theatrical: a glyph in a trail entry is meaningful to readers but trivially forgeable.

Tying both halves to one `card_id` and recording it on every trail entry is the minimum a future auditor needs to walk back from any signed action to a verifiable identity in one read.

## Schema reference (canonical)

The schema lives at `pmoves/contracts/schemas/identity/signing-card.v1.schema.json` once landed. Until then, the canonical structure is reproduced here:

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "Signing Identity Card v1",
  "type": "object",
  "required": ["card_id", "ml", "h", "issued_at", "active"],
  "properties": {
    "card_id": { "type": "string", "format": "uuid" },
    "ml": {
      "type": "object",
      "description": "Machine-loadable identity. What the verifier checks.",
      "required": ["primary_method"],
      "properties": {
        "primary_method": { "enum": ["ssh", "gpg", "github-app"] },
        "ssh_fingerprint": { "type": ["string", "null"], "description": "SHA256:... format" },
        "ssh_allowed_signers_line": { "type": ["string", "null"] },
        "ssh_keys": {
          "type": "array",
          "description": "Per-node SSH signing keys (one entry per node; mutually exclusive with populated legacy single-key fields).",
          "items": {
            "type": "object",
            "required": ["node", "ssh_fingerprint", "ssh_allowed_signers_line"],
            "additionalProperties": false,
            "properties": {
              "node": { "type": "string", "minLength": 1 },
              "ssh_fingerprint": { "type": "string", "minLength": 1 },
              "ssh_allowed_signers_line": { "type": "string", "minLength": 1 }
            }
          }
        },
        "gpg_key_id": { "type": ["string", "null"] },
        "github_app_installation_id": { "type": ["integer", "null"] },
        "ci_runner_label": { "type": ["string", "null"] }
      }
    },
    "h": {
      "type": "object",
      "description": "Human-readable identity. What both sides recognize at a glance.",
      "required": ["agent_id", "glyph", "color", "role"],
      "properties": {
        "agent_id": { "type": "string" },
        "display_name": { "type": "string" },
        "glyph": { "type": "string", "maxLength": 2 },
        "color": { "type": "string", "pattern": "^#[0-9A-Fa-f]{6}$" },
        "voice": { "type": "string" },
        "role": { "enum": ["operator", "agent", "runner", "service-account"] }
      }
    },
    "issued_at": { "type": "string", "format": "date-time" },
    "rotated_at": { "type": ["string", "null"], "format": "date-time" },
    "active": { "type": "boolean" },
    "supersedes_card_id": { "type": ["string", "null"], "format": "uuid" },
    "notes": { "type": "string" }
  },
  "additionalProperties": false
}
```

When the schema file lands at the canonical path, `audit_naming_drift.py` (Phase 4) will validate `signing_identity_cards.yaml` against it on every run and fail the gate on schema drift.

**Interim:** the schema is currently embedded as a Python dict (`SIGNING_CARD_V1_SCHEMA`) at the top of `pmoves/scripts/audit_naming_drift.py` because `pmoves/contracts/schemas/` is read-only via damage-control policy. The audit gate validates cards against that inline copy. When the policy carve-out for new versioned schema files lands, move the dict to a JSON file at the canonical path and switch the audit to `_read_json()` — keep the inline dict as a fallback for environments without `jsonschema` installed.

<!-- GRAPHITI_MARK: CLAUDE-OPUS::SIGNING-CARDS-EXPLAINER::2026-04-26 -->
<!-- GRAPHITI_MARK: Z890-CLAUDE::CREDENTIAL-AUDIT-REVIEW::2026-04-26 -->
