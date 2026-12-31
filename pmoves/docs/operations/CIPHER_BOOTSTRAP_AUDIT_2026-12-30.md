# Cipher Bootstrap — Review & Audit

**Measured:** 2026-12-30 by KEEL (PMOVES-SPARK node resident) · **Status:** read-only audit; no
memory writes performed · **Provenance:** unsigned until the Cipher mint lands (see §7)
**Claim:** register row `2026-12-30T12:43:23Z CLAIM KEEL (PMOVES-SPARK)`, TTL to `2027-01-01T12:43:23Z`

---

## 1. Why this document exists

Operator directive: *"bootstrap needs review and audit with doc provenance."* A shared bearer
token is in use before KEEL holds its own identity, and a shared bearer that writes is a shared
corpus that corrupts. This records what the bootstrap path actually is, what it was measured
doing, and the boundary that keeps it from becoming a source of silent contamination.

## 2. What the bootstrap bearer is

| item | value | source |
|---|---|---|
| name | `CIPHER_API_TOKEN` | `pmoves/env.shared` |
| length | 32 characters | measured (`${#TOK}`) |
| role | node bootstrap bearer for the MCP roster | `.claude/mcp.json`, `pm-cipher-token-bind.sh` |
| enforcement | `CIPHER_MCP_ENFORCE=true` | `pmoves/env.shared` + `pmoves-cipher-api-1` env |
| auth gate | `CIPHER_AUTH_REQUIRED` set (value present, not printed) | `pmoves/env.shared` |
| bootstrap mode | `AUTH_BOOTSTRAP_MODE`, `AUTH_BOOTSTRAP_STRICT` both set | `pmoves-cipher-api-1` env |

Related per-agent tokens already minted and present in `pmoves/.env.local` — **names only, values
never read**: `CIPHER_TOKEN_SPARK_CLAUDE`, `CIPHER_TOKEN_SPARK_CRUSH`. KEEL is not yet among them.

## 3. Measured behaviour (read-only, no writes)

```
$ curl -s -o /dev/null -w '%{http_code}' -H "Authorization: Bearer $CIPHER_API_TOKEN" \
       http://127.0.0.1:8105/health
200

$ curl -s -o /dev/null -w '%{http_code}' -H "Authorization: Bearer $CIPHER_API_TOKEN" \
       http://127.0.0.1:8105/mcp/sse
200

$ docker ps --format '{{.Names}}\t{{.Status}}' | grep -i cipher
pmoves-cipher-api-1    Up 25 hours (healthy)
```

So the bootstrap bearer authenticates and the SSE transport upgrades. That is the whole of what
is proven: **authentication works, transport works.** Nothing here demonstrates that a *write*
lands under the right identity.

## 4. The mechanism, quoted from the repo

`pmoves/scripts/pm-cipher-token-bind.sh`, header:

> "auth.ts (@ Pmoves-cipher) forks on the bearer shape: a `cipher_`-prefixed token resolves
> per-agent via `pmoves_core.cipher_agent_tokens`; anything else is compared against the
> server's single `CIPHER_API_TOKEN` env and **files every write under 'bootstrap'**."

And on why the per-agent path exists:

> "the roster still carried the bootstrap bearer, so every declared-id call 403'd and every
> undeclared call **polluted the shared 'bootstrap' corpus**."

This is the auditable finding. The bootstrap token is not a weaker identity — it is **no
identity**: writes are attributed to the literal string `bootstrap`, not to KEEL, not to a card,
not to a signature. Anything written under it is unattributable provenance, which is the exact
opposite of the property signing cards exist to provide.

## 5. Boundary — what is safe and what is not

```
SAFE with the bootstrap bearer
  · /health, /mcp/sse liveness and transport probes
  · reads: search/query against existing memory
  · enumerating what the API exposes, without mutating it

NOT SAFE with the bootstrap bearer
  · any store/write — it lands under 'bootstrap', unattributed
  · anything later cited as provenance
  · any handoff or trail record
```

## 6. Audit gaps — stated, not papered over

1. **`CIPHER_AUTH_REQUIRED`'s actual value was not read.** Present in `env.shared` and in the
   container env, but the audit printed it masked. Whether the API is currently enforcing auth
   on all routes (vs. permissive for loopback) is therefore **UNVERIFIED**.
2. **`AUTH_BOOTSTRAP_MODE` / `AUTH_BOOTSTRAP_STRICT` values unread** — same reason. If
   `AUTH_BOOTSTRAP_STRICT` is false, a bootstrap session may be silently accepted where a
   per-agent token is expected. Worth confirming before relying on either.
3. **No write test was performed**, deliberately. Proving the pollution behaviour would require
   the pollution.
4. **`auth.ts` was not read directly** — the path `Pmoves-cipher/src/auth.ts` did not resolve in
   the checkout, so §4 rests on the binding script's header, which is itself a repo document
   written from a real incident. High confidence, not source-verified.

## 7. Decision and next step

**Reads and probes only, until `CIPHER_TOKEN_KEEL` is minted.** The mint path is card-gated:

```
  scripts/cipher_token_provision.py      mints via mint_cipher_token.py (card-gated)
  card gate satisfied by                  signing_identity_cards.yaml …0058 (active)
  env it reads                           CIPHER_PROVISION_AGENT / _SCOPES / _REST_URL / _PROBE_URL
  rc 2 usage/card refusal · 3 could not measure, NOTHING changed · 4 bound
```

Two things must be settled before the mint runs, and neither is mine:

1. **The scope set** for a node-resident-that-is-also-mesh-wide agent. This is a real decision, not
   a default: scope determines what KEEL may later write into fleet memory.
2. **Whether the ml-half closes first.** Card …0058 is `h-only / pending-ml`; the sanctioned tool is
   the existing `pmoves-keygen` submodule (Ed25519 keypair) with `melt` for seed-word backup —
   *not* a hand-rolled `ssh-keygen`, because the entire point is custody.

## 8. Provenance

| field | value |
|---|---|
| measured by | KEEL, signature `keel`, glyph ⊥, node `spark` |
| when | 2026-12-30T12:43Z |
| signing card | `00000000-0000-4000-8000-000000000058` (active, h-only) |
| attestation | **NOT RUN.** This document is unsigned. It becomes attested via Cipher/CHIT once `CIPHER_TOKEN_KEEL` exists — writing it into Cipher under the bootstrap bearer would file it under `bootstrap` and defeat its own purpose. |

Every claim above carries its command inline so a later reader can re-measure rather than trust.
