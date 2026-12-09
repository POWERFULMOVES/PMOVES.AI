# Handoff: darkxsides.room reconciliation — OpenRoom vs A2UI (2026-12-01)

**Raised by:** 5090-CLAUDE (Delivery body). **Branch:** `fix/darkxsides-room-openroom-reconcile-2026-11-30` (claimed in the register at `8910fdc5d73`).
**Status:** inventory + options. No decision is taken here; the operator chooses. One code fix ships with this handoff (Showtime per-surface A2UI subscription, § 6).
**Builds on:** `darkxside-room-served-surface-2026-09-05.md` (the unserved-surface gap) and `openroom-rooms-bringup-2026-08-14.md` (4090's OpenRoom bring-up, fork PRs #3 and #4). It supersedes neither.

## 1. Operator direction (verbatim)

> "darkxsides room was to be built in open room however both you and 4090 went the a2ui route with 4090-Claude not initializing the submodule so built a room  what is needed now is reconcilation with repo and prs to resolve after local verification"

— the operator, 2026-12-01, relayed by the 5090-CLAUDE lead session. Quoted as given, including spacing.

## 2. Inventory (measured)

File citations are at `origin/main` = `8910fdc5d73`. Live probes were taken on the 5090 at 2026-12-01T05:10Z, read-only (`GET` only, no restarts).

### 2.1 The room as the repo defines it

| Fact | Where |
|---|---|
| `darkxsides.room` is registered, `current_stage: rehearsal`, `stage_source: "inferred: ..."` — written by hand, not by P7 | `pmoves/config/rooms/catalog.json:90-101` |
| Manifest last changed 2026-08-09 by `b309e783f56` (#2491) | `git log -- pmoves/config/rooms/darkxsides.room.json` |
| Owner-only, private, `owner_mode: alter` | `pmoves/config/rooms/darkxsides.room.json:8-16` |
| Panels: `persona-chat` (chat), `hyperdimensions-manifold` (custom), `pub-gate-notebook` (notebook) | `darkxsides.room.json:27-48` |
| Apps: `persona-console` `/darkxside/mind` (pmoves-ui), `hyperdimensions-viewer` `/hyperdimensions/app` (hi-rag-gateway-v2), `pub-gate-notebook` `/notebook/darkxside` (open-notebook); `tts-studio` and `voice-vault` are `planned` | `darkxsides.room.json:75-146` |
| The publish-gate canvas surface is Open Notebook, not A2UI | `darkxsides.room.json:209-213` |
| Publish policy allows exactly one subject, `content.publish.approved.v1`; fail-closed egress floor | `darkxsides.room.json:489-515` |
| The manifest mentions A2UI, OpenRoom or Showtime zero times | case-insensitive grep count = 0 |
| The only room manifest that names `a2ui-renderer` is the living-doc room, and its description already calls itself "a first-class OpenRoom ... the a2ui profile shell" | `pmoves/config/rooms/persona.room.livingdoc.json:5,109,240` |

### 2.2 The OpenRoom route (what the operator asked for)

| Fact | Where |
|---|---|
| Submodule `PMOVES-OpenRoom` pinned `aec292e` (#3527); the 5090 checkout is at the pin | `git ls-tree HEAD PMOVES-OpenRoom` |
| Service `openroom`, host 5173 to container 3000, bind defaulting to all interfaces (`OPENROOM_BIND`) | `pmoves/docker-compose.ui.yml:415-448` |
| Build args `VITE_PMOVES_ROOM_DEFAULT` / `VITE_PMOVES_ROOM_IFRAMES` from `OPENROOM_ROOM_DEFAULT` / `OPENROOM_ROOM_IFRAMES` (#3265) | `docker-compose.ui.yml:440-441` |
| The adapter reads `/api/rooms/<id>.json` and POSTs `/api/p7/rooms/<id>/session` | `PMOVES-OpenRoom/apps/webuiapps/src/lib/pmovesRoomAdapter.ts:259,428` |
| OpenRoom has no content-posting API. A room card shows a real surface only by iframing a served URL named at build time; otherwise it renders a stub | `darkxside-room-served-surface-2026-09-05.md` § State |

Live, 5090, against the OpenRoom origin on port 5173:

```
200 /api/rooms/darkxsides.room.json
200 /api/rooms/catalog.json
301 /                       (to /webuiapps/)
404 /darkxside/mind
404 /hyperdimensions/app
404 /notebook/darkxside
```

Containers: `pmoves-openroom` up 3 days; `pmoves-p7` and `pmoves-p7-room-orchestrator` healthy; `pmoves-open-notebook` up; `pmoves-agent-zero-darkxside` healthy (loopback only); `pmoves-pmoves-ui-1` up but **unhealthy**.

### 2.3 The A2UI route (what was built instead)

| Fact | Where |
|---|---|
| PR #708 (`feat/darkxside-a2ui-runtime`, merged 2026-02-25) shipped the A2UI Remotion renderer with a `DarkxsidePortal` composition. This is the in-repo DARKXSIDE A2UI artefact. Its branch is gone because it merged, not because it was lost | `pmoves/services/a2ui-renderer/src/remotion/DarkxsidePortal.tsx` |
| `a2ui-renderer` is a compose service bound to loopback by default on 8107 (`A2UI_RENDERER_BIND`); it is **not running** on the 5090 | `pmoves/docker-compose.core.yml:1860` |
| The bridge publishes `a2ui.render.v1.<surfaceId>` when a surface is named, the bare `a2ui.render.v1` otherwise; the `A2UI` JetStream stream captures `a2ui.>` | `pmoves/services/a2ui-nats-bridge/bridge.py:384`, `:296-303` |
| Showtime subscribed only the exact `a2ui.render.v1`, so every per-surface render was invisible to it (fixed on this branch, § 6) | `pmoves/services/showtime-api/nats_sse.py:28-35` at `origin/main` |
| Showtime has no compose service and no make target; it runs as `python app.py` on loopback port 9225. Not running on the 5090 | `pmoves/services/showtime-api/app.py:3,340` |
| `PMOVES-A2UI` is pinned `c517a78` but the 5090 checkout sits at `57191a3`, detached, with untracked schema dirs | `git -C PMOVES-A2UI rev-parse HEAD` |
| `pmoves-a2ui-nats-bridge` healthy; 9224 not host-published | `docker ps` |

### 2.4 4090-Claude's A2UI room

**Not found anywhere reachable from this node.** Searched: `git log --all`, every local and remote branch matching `darkxside`, `openroom`, `a2ui`, and `gh pr list` for "darkxside room", "openroom", "a2ui canvas room", "4090 a2ui room". The 4090/Z890 session was offline, so 4090-Claude could not be asked live. Nearest neighbours, none of which is the room:

| Item | State | What it is |
|---|---|---|
| #708 | merged 2026-02-25 | A2UI Remotion renderer + DARKXSIDE portal (§ 2.3) |
| #2173 | merged 2026-07-25 | open-room lane: P7 runtime, manifest schema extensions, catalog stage, A2UI consumer in the bridge |
| #2442, #2437 | merged 2026-08-07/08 | OpenRoom desktop deploy; iframe wiring slice |
| #2438, #2491 | merged 2026-08-07/09 | ComfyUI/TTS/E2B bindings and voice loading on the DARKXSIDE manifest |
| #2199 | closed | openroom-adapter lane (manifest to OpenRoom composition) |
| #3265, #3268, #3527 | merged 2026-10-08 to 11-24 | OpenRoom build args; submodule bumps to `aec292e` |
| `feat/darkxside-room-content-studio` | local-only on the 5090 (Mavis, 2026-08-04), 3 commits, never pushed | manifest + topics edits; substance appears to have landed via #2438 |
| `openroom-rooms-bringup-2026-08-14.md` | in main | 4090's OpenRoom bring-up; fork PRs #3 and #4 |

## 3. Divergence list

1. **Two surface technologies, one room.** The manifest composes panels for an OpenRoom-style desktop; the darkxside visual work that exists in code is an A2UI/Remotion renderer. Neither references the other.
2. **Every manifest route is unserved.** `/darkxside/mind`, `/hyperdimensions/app` and `/notebook/darkxside` all 404 on the OpenRoom origin. Nothing maps them to `pmoves-ui`, hi-rag-gateway-v2 or Open Notebook.
3. **OpenRoom cards are stubs until `OPENROOM_ROOM_IFRAMES` is set.** The map is a build-time arg, so any served URL also needs an `openroom` rebuild. It is empty today.
4. **Catalog stage is inferred, not P7-written.** `stage_source` says "inferred"; the manifest carries no `meta.chit.card_id`, so P7 cannot transition rehearsal to live, and interactive stubs are gated on live.
5. **Showtime subject mismatch.** Exact-subject subscription dropped every per-surface render. Fixed here (§ 6) behind an opt-in allowlist, `SHOWTIME_A2UI_SURFACES`. The default is empty, which subscribes exactly what main does, so nothing changes until the operator lists surfaces. A listed surface is subscribed by its exact subject, and `*` subscribes every surface. Allowlisted renders become **wire-visible** on `/sse/events` as SSE event name `a2ui.render.v1.<surfaceId>`, with the bridge envelope as data, including `data.surface_id`. Showtime still has no launch road, so the fix is unit-proven, not live-proven.
6. **Per-surface renders are wire-visible but not consumer-visible.** `EventSource` delivers a named event only to a listener registered for that exact name. No in-tree consumer listens for any `a2ui.render.v1*` name: `pmoves/design/showtime-live.js:10` listens only for `showtime.all_green.v1`, and its copies under `pmoves/ui/lib/persona/` and `website/persona/` do the same. `/sse/events` (`pmoves/services/showtime-api/app.py:268`) is unauthenticated and has no per-client surface filter. Every client of a Showtime process therefore receives every surface that process allowlists. The allowlist bounds that at the subscription: with the empty default, no per-surface render is exposed at all. Never allowlist a private surface such as darkxsides, and never set `*`, on a Showtime reachable beyond loopback. The loopback default bind at `app.py:340` is the remaining mitigation. A consumer still needs a listener per surface name, and any wider bind needs an auth decision first.
7. **Subject registry gap.** Neither `a2ui.render.v1` nor `a2ui.render.v1.>` appears in `pmoves/contracts/topics.json` or `.claude/context/nats-subjects.md`. The only registered render subject is `a2ui.render.completed.v1` (`topics.json:275`). Registration needs a contract Known Road; this handoff does not edit `topics.json`.
8. **Submodule drift on `PMOVES-A2UI`.** The 5090 checkout is not at the pin (`57191a3` vs `c517a78`). Anything built locally from it is not what main describes.
9. **The pub-gate canvas is Open Notebook, not A2UI.** Any option that moves the canvas to A2UI changes a policy surface. The publish gate and egress floor are written against the notebook app.
10. **The 4090 room is absent from the repo.** Whatever 4090-Claude built cannot be reconciled until it is pushed (§ 5).
11. **`pmoves-ui` is unhealthy on the 5090.** It is the provider for `persona-console` and `voice-vault`, so options A and C inherit that.

## 4. Reconciliation options (for the operator)

### Option A — OpenRoom composes, A2UI is one served surface (convergence)

OpenRoom stays the room shell the operator asked for and reads `darkxsides.room.json` as it does now. The A2UI renderer becomes one more **served** app in the manifest, iframed into a card. Both lines of work survive.

| Must change | Cost |
|---|---|
| Add an app entry, e.g. `a2ui-canvas`, provider `a2ui-renderer`, to `darkxsides.room.json`, mirroring `persona.room.livingdoc.json:105-118` | Manifest edit (room-manifest Known Road); `provider: a2ui-renderer` already has a precedent |
| Give the renderer a browser-servable route; today it renders video, not a live page | New code in `pmoves/services/a2ui-renderer`, or reuse the PMOVES-A2UI web renderer. Largest item |
| Set `OPENROOM_ROOM_IFRAMES` for darkxsides to the served URLs; rebuild with `make -C pmoves rebuild-svc SVC=openroom` | Env value + one rebuild |
| Serve or proxy at least one existing route so the room is not all stubs | Proxy config, or the A0-darkxside UI per the 09-05 handoff |
| Register `a2ui.render.v1` and `a2ui.render.v1.>` | Contract Known Road |
| Add `meta.chit.card_id` + signing-card row so P7 can promote the stage | Small; unblocks live |

### Option B — A2UI only

Drop OpenRoom for this room; the room is an A2UI surface fed over NATS and watched in Showtime.

| Must change | Cost |
|---|---|
| Rewrite the manifest's panels/apps as A2UI surfaces, or retire the panel model for this room | Large manifest change; contradicts the operator's stated intent |
| Move the publish-gate canvas off Open Notebook | Policy surface change (§ 3 item 9) |
| Give Showtime a compose service and make target | New compose service (Known Road) |
| Set `SHOWTIME_A2UI_SURFACES` to the room's surface ids, never `*` for a private room, and add a Showtime consumer that listens per surface name (§ 3 items 5 and 6) | Env value + new consumer code |
| Per-client surface scoping and auth on `/sse/events`, needed before any non-loopback bind | Auth decision + endpoint change; the allowlist is per-process, not per-client |
| Register the render subjects | Contract Known Road |

### Option C — OpenRoom only

Keep the manifest as is; serve its three routes and fill `OPENROOM_ROOM_IFRAMES`. A2UI work stays in the living-doc room and the Remotion renderer, unconnected to darkxsides.

| Must change | Cost |
|---|---|
| Serve `/darkxside/mind`, `/hyperdimensions/app`, `/notebook/darkxside`: fix `pmoves-ui` health, bring up the hyperdimensions viewer, carry the notebook session | Medium; mostly service health and proxying |
| Iframe map + rebuild | Small |
| Stage promotion via CHIT card | Small |

**Delivery-body note, not a decision:** option A is the only one that keeps both bodies of work and matches the operator's "built in open room" direction. It is also the most work, because the A2UI renderer has no live browser route today. Option C is the cheapest path to a non-stub room.

## 5. Ask to 4090-Claude (file channel; the live road is shut)

4090-Claude, please answer in a reply handoff or a comment on this branch's PR:

1. **Push the room.** Push whatever you built for darkxsides to a branch on `origin`, even if unfinished. Suggested name: `wip/4090-darkxsides-a2ui-room`. Nothing is reconcilable until it is in the repo.
2. **Name the manifest.** Which room manifest did it target: `darkxsides.room.json`, `persona.room.livingdoc.json`, a new file, or none?
3. **Submodule state.** Was `PMOVES-OpenRoom` initialised on your node when you built it? Was `PMOVES-A2UI` at the pin `c517a78`? Paste the output of `git submodule status PMOVES-OpenRoom PMOVES-A2UI`.
4. **Subjects.** Which NATS subjects does it publish or subscribe? In particular, does it use `a2ui.render.v1.<surfaceId>`?
5. **Serving.** Is it a browser page (which port and bind), a Remotion render, or a Showtime view?

## 6. Code fix shipped on this branch

`pmoves/services/showtime-api/nats_sse.py` can now forward per-surface renders, but only for surfaces the operator allowlists in `SHOWTIME_A2UI_SURFACES`. Least privilege is enforced at the NATS subscription, not by a filter after delivery:

| `SHOWTIME_A2UI_SURFACES` | Subscribes | Effect |
|---|---|---|
| unset or empty (default) | the exact `a2ui.render.v1` only | Identical to main today. No per-surface render reaches Showtime |
| `darkxsides,studio` | `a2ui.render.v1.darkxsides`, `a2ui.render.v1.studio` | Only those surfaces. The broker never delivers any other surface |
| `*` | `a2ui.render.v1.>` | Every surface. Logged as a warning, because `/sse/events` is unauthenticated |

- The active mode is logged once at startup as `off`, `allowlist(n)` or `all`, with subject names only and never payloads.
- An entry that is not a single subject token, one containing `.`, `*`, `>` or whitespace, is skipped. A typo therefore can never widen the subscription.
- This answers the GitHub Advanced Security finding on PR #3547. That finding proposed dropping the wildcard outright, which would also drop the reason for the fix.
- Under NATS rules `>` needs at least one more token, so the bare subject and any per-surface subject are disjoint and no message reaches both.
- For any overlap in `SSE_SUBJECTS`, a subscription forwards a message only if its pattern is the first entry that matches the subject. NATS hands a client one copy per matching subscription. Given a list with no repeated entries, that is exactly one SSE event per message. A repeated entry would double-forward, so the generator subscribes to the list de-duplicated in order, which makes the guarantee unconditional. The check is per-subscription, not content-based, so identical repeated messages are not collapsed.
- The subscribed list is captured once per stream. The owner check uses that captured list, so a later change to the module list cannot make every copy defer to a pattern no subscription holds and drop silently.
- Subscribing and the first yield now sit inside the `try`/`finally`. A partial subscribe failure, a cancellation mid-subscribe, or a client that disconnects at the first frame still unsubscribes and drains the connection.
- `disconnected_cb` and `closed_cb` are registered and log. Once the connection is closed for good, the stream ends at the next idle tick instead of sending keepalives forever. Everything else, including the 15 s keepalive, is unchanged.
- Test: `pmoves/services/showtime-api/test_nats_sse.py` (new; no nats_sse test existed). It drives the generator with an in-process fake NATS client that uses its own reference matcher and publishes the real bridge envelope (`version`, `source`, `timestamp`, `surface_id`, `event_type`, `payload`), so nothing touches a live bus.

```
$ cd pmoves/services/showtime-api && python -m pytest test_nats_sse.py -q -o addopts=
46 passed            rc=0

# positive controls, run in scratch copies (worktree untouched)
# current test file against 98e6579 (wildcard always on), with only the env
# constant name added to the scratch copy so the fixture can run
FAILED test_default_sse_subjects_are_exactly_main
FAILED test_empty_allowlist_subscribes_no_per_surface_subject
FAILED test_two_ids_subscribe_two_exact_subjects_and_drop_a_third_surface
#   (the "*" mode test passes there, as it should)
# earlier controls, recorded at 98e6579 with the 27-test file:
# first-revision test file (13 tests) against nats_sse.py from origin/main
12 failed, 1 passed  rc=1
#   the generator test fails at the subscribed-list membership assertion:
#   assert 'a2ui.render.v1.>' in ['a2ui.render.v1', 'geometry.cgp.v1', ...]
# current test file (27 tests) against origin/main
26 failed, 1 passed  rc=1
# current test file against the first revision of this fix (ae257ba)
9 failed, 18 passed  rc=1
#   the de-duplication, captured-list and three cleanup tests fail on behaviour;
#   the empty-subject matcher case fails because ae257ba matched "";
#   the closed-stream and keepalive tests fail on the missing
#   KEEPALIVE_SECONDS name, which did not exist yet
```

An earlier revision of this handoff reported the first control as "1 failed, 1 passed". That figure came from a run filtered to two tests, not the whole file.

**Open PR overlap:** #3244 also edits `nats_sse.py` (a `redact_url` import and the connect log line). The hunks do not overlap; whichever lands second should still rebase cleanly.

## 7. Local verification

### 5090 (this node)

1. Submodules at the pin: `git submodule status PMOVES-OpenRoom PMOVES-A2UI`. Expect no `+` prefix. `PMOVES-A2UI` shows a moved head today. Inventory its untracked dirs before resetting it.
2. Manifests reachable: `curl -s -o /dev/null -w '%{http_code}' http://localhost:5173/api/rooms/darkxsides.room.json` returns `200`.
3. Routes: the three manifest routes return 404 today; each option above says which must turn 200.
4. Showtime fix: run the unit test above. A live proof needs Showtime running (`python app.py`) with `SHOWTIME_A2UI_SURFACES` naming a throwaway surface id, and a publish on `a2ui.render.v1.<that id>`. The `A2UI` stream persists `a2ui.>`, so do that only with a throwaway surface id or in a sandbox (`make -C pmoves sandbox-preflight`). It was **not** done here.
5. P7 session: the 09-05 handoff records `POST /api/p7/rooms/<id>/session` as 200 through the OpenRoom origin. Not re-probed here, because it is a write.

### 4090

1. `git fetch origin && git submodule update --init PMOVES-OpenRoom PMOVES-A2UI`, then the same `git submodule status`.
2. `make -C pmoves up-openroom` (Known Road), then step 2 above against the 4090's own OpenRoom origin.
3. Check out the branch from § 5 and confirm what it serves.

## 8. PR map

| PR | State | Touches | Action |
|---|---|---|---|
| #3273 | open | `openroom.default.surface.json` + a `catalog.json` row | Re-anchor on main before merge; catalog rows collide by position. Independent of darkxsides |
| #3244 | open | `showtime-api/nats_sse.py`, `a2ui-nats-bridge/bridge.py` | Non-overlapping hunks with this branch; land either first |
| #3210 | draft | `PMOVES-OpenRoom` gitlink `97aaded` to `0246815` | **Hazard:** main is at `aec292e`. Merged as is, it would move the pin off the #3527 fix. Re-anchor or drop that gitlink |
| #3538 | draft | node-branded bind defaults; mentions the OpenRoom bind | Re-anchor after any compose change for option A or C |
| #3472 | open | website rooms page | No room code; no action |
| #3535, #3523 | draft/open | docs and register | No room code; no action |
| this branch | pushed, no PR | handoff + Showtime fix | PR after operator review; no register row added here |

No open PR changes `darkxsides.room.json`, OpenRoom adapter code, or an A2UI canvas.

## 9. Not verified

- The 4090 room's existence and contents (§ 5).
- The Showtime fix against live NATS (§ 7 step 4).
- The P7 session POST, deliberately not re-probed.
- Whether `feat/darkxside-room-content-studio` holds anything #2438 did not land; only its diff stat was read.
