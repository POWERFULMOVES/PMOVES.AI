# Edge profiles: development and fleet

Use separate commands, not a shared environment toggle. Both profiles may coexist. A successful sandbox check does not authorize a fleet connection.

## Local mesh checks

`make -C pmoves env-bootstrap-edge` installs the lightweight edge dependencies; use `env-bootstrap-edge-check` for a read-only check. With that Python environment active, `mesh-verify-local` checks Linux counters and runs mesh tests without a broker. `mesh-profile` samples local counters. `mesh-preview` queries the registry for planning only. The optional `docker-compose.mesh-telemetry.yml` overlay requires an explicit `PMOVES_TELEMETRY_NODE` and the mesh-agent base service; preview counters are not scheduling grants.

## Local Linux sandbox

Run from the repository root on a local Docker Engine with Compose v2 or newer:

```sh
make -C pmoves edge-sandbox-up
make -C pmoves edge-sandbox-status
make -C pmoves edge-sandbox-check
```

The standalone Compose file is **not a fleet overlay**. Building may require internet access. At runtime the two containers share one loopback-only network namespace. No ports are published, no fleet env files are imported, and no host data is mounted. The sandbox broker deliberately needs no credential: the namespace is its trust boundary. Never expose it, attach other containers, or send private data. The registry uses RAM; JetStream uses a sandbox-only named volume. One-shot CHIT roles reuse the registry image and loopback; a networkless ownership helper prepares the volume roots. Docker administrators can enter this namespace.

`edge-sandbox-check` runs inside the registry container, publishes a fresh synthetic `mesh.node.announce.v2` and checks the HTTP response for matching telemetry and zero allocatable capacity. This tests delivery, not durable replay. The host's `mesh-preview` still refers to the fleet registry. Only disposable fixtures belong in the sandbox. Remove both containers but retain named volumes with `make -C pmoves edge-sandbox-down`. They do not auto-start on reboot.

### CHIT round trip

With the sandbox running, run `make -C pmoves edge-sandbox-chit-check` from the repository root. Each run creates a private `sandbox.<run>.geometry.cgp.v1` subject and durable pull consumer. The consumer disconnects before publication. On reconnect it checks the signed CGP against a known synthetic clip: a click and flash share a time interval, constellation and SHA-256 source reference. It commits one SQLite row and disconnects without acknowledging the message.

The next connection must receive the same stream sequence again, recognize the committed digest and return a signed `sandbox.receipt.v1` over core NATS. The sender verifies the event, routes, result and digest of the original signed packet. The probe also publishes an exact replay, a signed same-ID revision and tampered evidence. It fails unless only the original row remains. The temporary journal, stream and consumer are removed at the end.

This tests consumer recovery while the broker stays up, **not** broker restart survival or replay protection across runs. Both roles use separate disposable HMAC keys in one process. The sandbox receipt is not a fleet contract, independent identity proof, verification of real-world events or payment authorization.

### Persistent evidence and independent roles

Use `make -C pmoves edge-chit-up` for existing local images, or `edge-sandbox-up` for a cold build. Run the following sequentially on Linux with `flock` and the local Python environment (`cryptography` 40+ for role key serialization). No other node is contacted.

```sh
make -C pmoves edge-chit-check
make -C pmoves edge-chit-recovery-check
make -C pmoves edge-chit-status edge-chit-resources
make -C pmoves edge-chit-lookup QUERY=clip-av
make -C pmoves edge-chit-export
make -C pmoves edge-chit-verify
make -C pmoves edge-chit-explore
```

**Recovery deliberately recreates only the sandbox bus and registry**, losing in-memory announcements. Do not run other probes concurrently. Both checks create a fresh event. The source publishes a signed CGP and a signed conflicting revision; the observer validates the fixture, commits the original and signed receipt atomically, and publishes the receipt. A new observer reads the retained messages by subject, checks the old receipt and rejects duplicate effects. A new source verifies the receipt. The recovery check additionally requires a different broker container ID between reads. This exercises retained JetStream messages, not consumer offsets (use the disposable round trip above for lost ACKs). It is not a power-loss or host reboot test.

All role commands and destructive resets take the same nonblocking lock under `pmoves/out/` in this checkout. Use only one checkout for a given sandbox. The source and observer run in separate short-lived containers with independent named volumes and synthetic Ed25519 identities. Signatures are detached sandbox envelopes over canonical JSON, not fleet `sig` blocks. Public keys are pinned on first use under `pmoves/out/edge-chit/`; a change fails closed. The local Docker operator is trusted. Keep the public pins independently of any untrusted bundle; replacing both pins and data defeats verification. Never transfer private volumes. No federation, work dispatch or settlement is enabled.

`edge-chit-lookup` lists up to 25 recent receipt bodies. Both lookup and export accept `QUERY=` with an exact event ID, packet digest, source digest or constellation. Export replaces `bundle.json` with the newest matching history entry only after verification. `edge-chit-verify` and `edge-chit-explore` run offline with the two public pins and `bundle.json`. Open `pmoves/out/edge-chit/evidence.html` locally after rendering; regenerate it after changing exports. The synthetic rule links different modalities from the same source with positive time overlap and Euclidean distance ≤ 5. The click and flash qualify; the distant and late points do not. The link does not prove causality.

The persistent stream is capped at 4 MiB (old messages roll off); the SQLite main file is capped at 8 MiB (fails closed when full, no replay eviction). These are not filesystem quotas. Use `edge-chit-status` for counts and bytes, `edge-chit-resources` for a live container snapshot. `edge-sandbox-down` retains volumes. **Destructive reset** only when history is no longer needed: `make -C pmoves edge-chit-reset CONFIRM=RESET-SANDBOX` archives the host public output directory, stops the sandbox and removes its named volumes including synthetic identities. Start again with `edge-chit-up`.

## Fleet: separate operator gate

1. Verify machine identity, authorized service scope, local resources, private connectivity and scheduling policy. Run `make -C pmoves mesh-verify-local`. Do not change a scheduling veto to satisfy a test.
2. Use the node's authorized credential source. For a CI-bundle consumer, first provision GitHub artifact access and the designated bundle key through the approved channel. Do not paste keys or copy another machine's environment. Review bundle scope before running `PMOVES_BUNDLE_NO_DISPATCH=1 make -j1 -C pmoves secrets-funnel-from-prod`. This **writes** fleet credentials; never run it as a sandbox prerequisite. Do not substitute a fresh local export for a CI bundle.
3. Run `make -C pmoves edge-fleet-check` to check local prerequisites, offline bundle provenance and credential alignment. A pass does not validate the remote artifact, service endpoints or permissions. A failure leaves the sandbox usable.
4. Before any fleet launch, review the merged network bindings. Prefer loopback for private local services, with narrowly granted tailnet access only where explicitly authorized. Confirm existing broker topology before starting another broker. On a node approved to host a local bus and registry, use `make -C pmoves up-bus`, `make -C pmoves up-node-registry`, then `make -C pmoves node-registry-health` and `make -C pmoves mesh-preview`. No automatic fleet launch, work dispatch or settlement is part of either check.

## Integration test (local sandbox only)

After `edge-sandbox-up`, run `make -C pmoves edge-chit-integration` explicitly.
This replaces sandbox containers and the local public export. Pytest exercises locks and offline export only; it never invokes Compose.
