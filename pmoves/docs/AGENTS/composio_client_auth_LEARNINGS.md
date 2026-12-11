# Composio client auth — house defects LEARNINGS

**Date:** 2026-12-11
**Author:** Mavis (`mvs_ce8c1e6e34434db1ba42d3b822ecbd15`)
**Branch:** `fix/composio-client-auth-house-defects` (off `origin/main 09ea7f8d85e`)
**Worktree:** `C:\Users\russe\pmoves-wt-composioauth`
**Operator direction (verbatim):** "please also review settings for this client i notice it does not auth in composio and we forked repo" → "Fix house defects first"
**Scope of this slice:** the HOUSE defects only. Which credential route the fleet takes
(static consumer key / house proxy / fork-side MCP OAuth) was put to the operator and
deferred; this lane removes the false configuration, the false claims, and the missing
kit, and it makes the merge safe. It does **not** make the client authenticate.

## What the symptom actually was

The MiniMax Code client's `composio` entry in `~/.minimax/mcp.json` was `type: http`,
`enabled: true`, `configured: true`, `url: https://connect.composio.dev/mcp`, and it
carried one header, `x-consumer-api-key`, whose **value was the empty string**. The
runtime reported the server as configured; Composio Connect answered every request
with `401 {"error":"Authorization required","reason":"No Authorization: Bearer header on
request"}`. The 7 `COMPOSIO_*` meta-tools (search tools, connect apps, multi-execute,
remote workbench, remote bash) were unreachable from this client, and the in-band OAuth
the house's own inventory note promised could never be reached, because the transport
auth failed first.

## 4-bucket · 5-class taxonomy

| # | Class | Observation (rule) | Evidence / Why | Apply when |
|---|-------|---------------------|----------------|------------|
| 1 | **contract-correctness** | **In-band OAuth is not transport auth.** The inventory's `composio` note said *"Auth is in-band managed OAuth: the client's first connect returns the OAuth link, the operator authorizes, the connection is reusable — NOT a static X-API-Key header."* Those are two different OAuths. The in-band one is the APP connection (Gmail, Discord) **inside** a live session. The TRANSPORT auth is what the client presents to the MCP endpoint **before a session exists**. Read as one, the note licensed a client that carries no transport credential at all — and the in-band flow, being downstream of transport auth, can never start. | Measured 2026-12-11 against `connect.composio.dev`: `.well-known/oauth-protected-resource` → `resource: https://connect.composio.dev/mcp`, `authorization_servers: ["https://connect.composio.dev"]`, `bearer_methods_supported: ["header"]`; `.well-known/oauth-authorization-server` → `grant_types_supported: ["authorization_code","refresh_token"]`, `code_challenge_methods_supported: ["S256"]`, `registration_endpoint: https://login.composio.dev/oauth2/register` (DCR), `token_endpoint_auth_methods_supported: ["none"]` (public client), `scopes_supported: ["openid","profile","email","offline_access"]`. The live client reached NEITHER flow: it 401'd at the transport. | Any note that conflates a session's app-level auth with the session's own transport auth. |
| 2 | **reasoning-gap** | **A 401 PREFIX cannot distinguish "no credential presented" from "credential presented and rejected".** The house's 2026-10-21 proxy measurement recorded only `Authorization required` and concluded *"the header reaches Connect intact"*. That prefix is byte-identical for both cases, so the conclusion was unfalsifiable — and the fleet carried the `x-consumer-api-key` header for months on that evidence, against an upstream that had already moved to OAuth. | The discriminating measurement (same endpoint, dummy credentials only, error shape only): empty `x-consumer-api-key` → `401 No Authorization: Bearer header on request`; **no header at all** → identical; `x-consumer-api-key: ck_dummy…` → `401 Bearer token rejected: not a valid AuthKit JWT for this resource, or no matching Composio account`; `Authorization: Bearer` with a ck_-shaped, a JWT-shaped and an opaque dummy → identical to the row above. The empty and non-empty cases answer DIFFERENTLY, so Connect *does* read the header — it is the credential SHAPE that is wrong, not the header name. | Any measurement that records a prefix, a status code, or a shared substring of an error instead of the discriminating field. |
| 3 | **defense-in-depth** | **An empty header value is a credential-shaped hole: the file looks configured while nothing is sent.** The live roster's `x-consumer-api-key: ""` was the ABSENCE of a credential, spelled so that both the file and the runtime's `configured: true` claimed otherwise. `_deep_merge` unions header dicts, so a header the inventory no longer declares survives every regeneration — the merge is what kept the hole alive, not the inventory. | Fixed in `pmoves/tools/mcp_config_generator.py::_drop_empty_headers`: an empty-valued header is dropped on merge, and the drop is named on stderr (`DROPPED empty header(s) from mcp.json … composio.x-consumer-api-key`). The rule is deliberately NARROW — only the empty value; a non-empty header, including one the operator set through the `mcp` tool, is never touched, because the `mcp` tool is the sanctioned way to hand a credential to a client. Pinned by 6 new tests in `pmoves/tests/test_mcp_config_generator.py`. The live roster's empty header was removed through the `mcp` tool (the sanctioned path for `~/.minimax/mcp.json`), and the file diff shows that ONE delta: the header key. 7 servers, 4 concrete credentials, untouched. | Any credential that reaches a client through a config file. |
| 4 | **defense-in-depth** | **A merge that UNIONS can strip a credential silently, and a live render's unresolved `${...}` is the tell.** A LIVE per-node roster carries EXPANDED credentials (the agent-zero MCP token rides in the URL path; the cipher/flute/tailscale/nats values sit in headers and env). They were expanded by the launcher's provisioned environment, not by the file. Running the generator from a shell without that environment produced a render in which five of those values stayed `${...}` — and the merge would have written them over the working ones, printing `OK Wrote`. | Measured on this node's REAL roster: the refusal names exactly the five fields that would have been stripped — `pmoves-cipher-local.headers.Authorization`, `agent-zero.url`, `pmoves-nats-fleet.env.NATS_URL`, `tailscale.env.TAILSCALE_API_KEY`, `tailscale.env.TAILSCALE_TAILNET`. Before the guard, the same run diffed 5 credential fields plus 2 structural ones (`pmoves-cipher-local` transport `sse`→`http` and its URL `/mcp/sse`→`/mcp`, and `pmoves-nats-fleet.args` `./pmoves-nats-mcp` → the WORKTREE's absolute path). The guard (`_find_credential_downgrades` + the refusal in `write_client_config`) applies to live writes only: a tracked config is written WITH placeholders on purpose, and there a placeholder is the intent, not a strip. `--allow-credential-strip` is the explicit escape hatch, and it is off by default. | Any tool that merges a rendered config into a live one that holds expanded secrets. |
| 5 | **pattern-conformance** | **The house already shipped the byte-identity gate for the kit — the kit simply was never materialized, and the gate SKIPPED its own input.** `pmoves/tests/test_composio_mcp_proxy.py` asserts that the two kit files are byte-identical to the handoff doc's fenced blocks — but with `pytest.skip` when the file is absent. So the gate reported green for a kit that consisted of a README alone, and `make -C pmoves composio-mcp-preflight` failed with `MISSING kit file` for BOTH files. The reviewed content already existed, in the handoff, where the README itself said to get it from. | The fix was to materialize the files from the doc's blocks (the source of truth) rather than to hand-author them, so the same test now ASSERTS byte-identity instead of skipping: 19/19 pass, and the preflight's blocker count went 3 → 1 (the remaining one is the operator's secrets file, `COMPOSIO_MCP_ENV_FILE`, mode 600, absent on this host). `deploy/kvm2/composio-mcp/` is outside the house scope of both bind/port ratchets (`pmoves/docker-compose*.yml` + `pmoves/compose/*.yml`), so neither was perturbed. | Any house gate whose subject may be absent. |
| 6 | **reasoning-gap** | **The legacy endpoint is not merely "stale" — it is a DIFFERENT SERVICE now, and a config pointing there connects to it silently.** The 2026-09-02 inventory move off `mcp.composio.dev` was correct, but the reason was never recorded, so the entry read as housekeeping rather than as a safety fact. | Measured 2026-12-11: `https://mcp.composio.dev/mcp` answers `403` Cloudflare error 1010 (browser-signature block) to a default UA; with a browser UA it answers `HTTP 200` with `serverInfo {"name":"Cloudflare AI Search","version":"1.0.0"}` — and it accepted a DUMMY key. Composio's own `skills/composio/references/for-you.md` calls the endpoint removed and "not a substitute". A stale entry pointing there is not a failed connection; it is a successful connection to somebody else's server. | Any endpoint the house retired — the reason it was retired decides whether a stale reference is inert or dangerous. |
| 7 | **pattern-conformance** | **A live roster's repo-relative paths mean the generator must not be run FROM A WORKTREE.** The live roster's stdio entries carry repo-relative paths (`./pmoves-nats-mcp`), and `render_minimax` is the one renderer that absolutizes repo-relative paths (`ROOT_AWARE_RENDERERS`) because only this client reads its roster from outside the repo. Rendering from a worktree therefore rewrites those paths to the worktree's copy — a directory that is deleted when the lane closes. | Measured: the probe render produced `pmoves-nats-fleet.args = ["--directory", "C:\\Users\\russe\\pmoves-wt-composioauth\\pmoves-nats-mcp", …]` against the live `--directory ./pmoves-nats-mcp`. The live file is written by the LAUNCHER, from the install tree, with the environment provisioned. An agent must not regenerate it from a lane worktree: the sanctioned paths are the launcher, or the generator run from the install tree with the environment resolved, or the `mcp` tool for a single entry (which is what this lane used). | Any regeneration of a live per-node config from a checkout that is not the install tree. |

| 8 | **reasoning-gap** | **A guard must be evaluated on the RESULT it produces, not on the INPUT it was handed.** The credential guard compared the on-disk roster against the RENDER to decide whether a write would strip a credential. But the ownership merge does not write what the render says — it writes what it OWNS and leaves hand-configured entries untouched. So the guard flagged entries the write would never have touched, and a hand-configured bearer token sitting beside an unresolved inventory placeholder refused the whole write even though the merge preserves that token. The comparison is now BEFORE (the disk) against AFTER (what the write would land), which asks the only question that matters: does THIS write replace a concrete credential with a placeholder? | The review that caught it: `chatgpt-codex-connector` P2 on PR #3580, `pmoves/tools/mcp_config_generator.py:900` (`discussion_r4888652032`), reproduced and confirmed before it was acted on. Two new tests pin both halves: `test_ownership_merge_is_not_blocked_by_a_hand_configured_entry` (the write succeeds and the hand entry survives verbatim) and `test_ownership_merge_still_refuses_to_strip_an_owned_entry` (an OWNED entry is still protected, and the refusal names the field). The guard was re-proven against the real roster afterwards: it still names all five fields. | Any check whose decision depends on WHAT a merge will do — compare the merge's output, not its inputs. A gate that blocks writes which change nothing is a false positive, and the house's own precedent (the mcp-inventory lane) is that a crying-wolf ratchet gets switched off. |

## What is measured, and where

| Fact | Measured how | Where |
|---|---|---|
| Composio Connect is an OAuth 2.1 protected resource | `GET https://connect.composio.dev/.well-known/oauth-protected-resource` + `…/oauth-authorization-server` (read-only) | `pmoves/config/mcp_inventory.json` (`composio._note`), `pmoves/docs/handoffs/COMPOSIO_MCP_SELFHOST.md` |
| The 401 bodies, and that empty ≠ non-empty | Dummy-credential probes against `https://connect.composio.dev/mcp`, error shape only, no real credential, no auth that can succeed | handoff doc, "WHAT THE 2026-10-21 MEASUREMENT COULD NOT SEE" |
| The legacy host is a different service | `POST https://mcp.composio.dev/mcp` with a browser UA + a dummy key | handoff doc research table |
| The live client carried an empty credential header | `~/.minimax/mcp.json`, shape read only (no value printed) | this file, lesson 3 |
| The merge would have stripped 5 credential fields | A probe merge of the REAL roster into a COPY, diffed field-by-field with the token masked | this file, lesson 4 |
| The kit was missing | `make -C pmoves composio-mcp-preflight` (exit 2, 3 blockers) before; 1 blocker after | `deploy/kvm2/composio-mcp/README.md` |

## Reproducing the numbers

```powershell
# the generator suite (11 new tests; the file goes 22 -> 33 collected)
python -m pytest -q pmoves/tests/test_mcp_config_generator.py

# the proxy contract (19 tests; the kit-file test ASSERTS instead of SKIPPING)
python -m pytest -q pmoves/tests/test_composio_mcp_proxy.py

# the kit preflight (needs the operator's secrets file to go green)
make -C pmoves composio-mcp-preflight

# the guard, against the REAL roster, writing into a COPY
python pmoves/tools/mcp_config_generator.py --client minimax --endpoint local --output <copy>
# -> ERROR: REFUSING to write …: the render would replace concrete credential(s) already
#    on disk with UNRESOLVED ${...} placeholders: pmoves-cipher-local.headers.Authorization,
#    agent-zero.url, pmoves-nats-fleet.env.NATS_URL, tailscale.env.TAILSCALE_API_KEY,
#    tailscale.env.TAILSCALE_TAILNET.
```

## 4-bucket · 5-class cross-check

- **SDK provenance** — `pmoves/tools/mcp_config_generator.py` (`_drop_empty_headers`,
  `_find_credential_downgrades`, `_is_placeholder`, `_is_concrete_credential`, the refusal
  in `write_client_config`, `--allow-credential-strip`), `pmoves/config/mcp_inventory.json`
  (`composio._note`), `pmoves/configs/mavis_collection/clients/minimax-code.yaml` (the
  `composio` tool note), `deploy/kvm2/composio-mcp/{docker-compose.yml,
  docker-compose.pmoves-mesh.yml,README.md}`, `pmoves/docs/handoffs/COMPOSIO_MCP_SELFHOST.md`.
- **Doc** — this file, the handoff doc, the kit README, the AGNOTE CLAIM + RELEASE rows.
- **Agent memory** — "a prefix is not a measurement"; "an empty credential is a hole, not
  a value"; "a live roster is written by the launcher, not from a worktree"; "a guard
  judges the result it would produce, not the input it was given".
- **Lane/PR** — one lane, one PR: `fix/composio-client-auth-house-defects` off
  `origin/main 09ea7f8d85e`; CLAIM opens it, RELEASE closes it, both in the SAME PR.
- **Env/ops** — the live `~/.minimax/mcp.json` on the operator's host: ONE entry changed
  (the empty header, via the `mcp` tool), 7 servers, the other 4 concrete credentials
  byte-identical, `configured`/`builtin` runtime markers preserved.
- **Review** — one finding was raised and closed at the source, not suppressed:
  `chatgpt-codex-connector` P2 on PR #3580 (`discussion_r4888652032`), lesson 8. The
  guard was re-aimed at the write's RESULT, two tests were added for both halves, and
  the guard was re-proven against the real roster (it still names all five fields).

## Deliberately NOT in this slice

1. **Which credential route the fleet takes.** The operator chose "fix the house defects
   first" over the fork-side MCP OAuth wiring and the house-proxy route. The route
   decision needs a real credential to be testable at all (no real `ck_` has ever been
   presented by this fleet — the tool list stays UNVERIFIED), and that is the operator's
   step.
2. **A consumer-key slot for this client.** `pmoves/chit/secrets_manifest_v2.yaml`
   carries `composio_consumer_key_kimi` only. A Mavis-side slot has to be registered
   before a credential can be delivered to this client — and the inventory's `composio`
   entry is SHARED by claude/crush/minimax, so a per-agent env var needs either a
   per-client header mechanism or a separate entry. That is a design question for the
   route lane, not a note edit.
3. **The `flute-voice-mcp` inventory defect** and the `pmoves-cipher-local` transport
   drift (live roster `sse` + `/mcp/sse` vs the inventory's `http` + `/mcp`). The second
   was measured here (lesson 4) and is a separate lane: it reaches the roster of every
   client that renders that entry.
4. **`composio-local.clients` does not include `minimax`** — correct today (the proxy is
   not deployed on any node); it changes only when the proxy route is chosen.
