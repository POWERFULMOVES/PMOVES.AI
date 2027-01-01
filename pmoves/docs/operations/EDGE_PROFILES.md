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

The standalone Compose file is **not a fleet overlay**. Building may require internet access. At runtime the two containers share one loopback-only network namespace. No ports are published, no fleet env files are imported, and no host data is mounted. The sandbox broker deliberately needs no credential: the namespace is its trust boundary. Never expose it, attach other containers, or send private data. The registry uses RAM; JetStream uses temporary storage. Docker administrators can enter this namespace.

`edge-sandbox-check` runs inside the registry container, publishes a fresh synthetic `mesh.node.announce.v2` and checks the HTTP response for matching telemetry and zero allocatable capacity. This tests delivery, not durable replay. The host's `mesh-preview` still refers to the fleet registry. Only disposable fixtures belong in the sandbox. Remove both containers and transient state with `make -C pmoves edge-sandbox-down`. They do not auto-start on reboot.

## Fleet: separate operator gate

1. Verify machine identity, authorized service scope, local resources, private connectivity and scheduling policy. Run `make -C pmoves mesh-verify-local`. Do not change a scheduling veto to satisfy a test.
2. Use the node's authorized credential source. For a CI-bundle consumer, first provision GitHub artifact access and the designated bundle key through the approved channel. Do not paste keys or copy another machine's environment. Review bundle scope before running `PMOVES_BUNDLE_NO_DISPATCH=1 make -j1 -C pmoves secrets-funnel-from-prod`. This **writes** fleet credentials; never run it as a sandbox prerequisite. Do not substitute a fresh local export for a CI bundle.
3. Run `make -C pmoves edge-fleet-check` to check local prerequisites, offline bundle provenance and credential alignment. A pass does not validate the remote artifact, service endpoints or permissions. A failure leaves the sandbox usable.
4. Before any fleet launch, review the merged network bindings. Prefer loopback for private local services, with narrowly granted tailnet access only where explicitly authorized. Confirm existing broker topology before starting another broker. On a node approved to host a local bus and registry, use `make -C pmoves up-bus`, `make -C pmoves up-node-registry`, then `make -C pmoves node-registry-health` and `make -C pmoves mesh-preview`. No automatic fleet launch, work dispatch or settlement is part of either check.
