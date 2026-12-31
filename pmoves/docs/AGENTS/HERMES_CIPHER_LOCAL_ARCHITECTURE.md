# HERMES Cipher Local Architecture — Elder-Melchor

> **For:** Operators and agents integrating local Cipher + Neo4j + Hi-RAG on Elder-Melchor.
> **Status:** PLANNED — architecture spec for autonomous memory on each node.
> **Last updated:** 2026-07-12
> **Owner:** hermes-agent

---

## Why Local Cipher?

Currently Elder-Melchor depends on Z890's Cipher instance via Tailscale. This creates:
1. **Single point of failure** — if Z890 goes down, all nodes lose memory context
2. **Network latency** — every memory store/search crosses the mesh
3. **No autonomous operation** — nodes can't build their own mind maps offline
4. **Memory levels not separated** — each node should have its own local mind map

## Three-Tier Memory Architecture

### Memory Levels

| Level | Scope | Storage | Purpose |
|-------|-------|---------|---------|
| **L0 — Session** | Current conversation | Hermes state.db (SQLite) | Active turn context, tool results |
| **L1 — Local Cipher** | This node's mind map | Local Neo4j | Agent's own knowledge graph, session memories, reasoning patterns |
| **L2 — Fleet Cipher** | Cross-node shared memory | Z890 Neo4j (via Tailscale) | Shared fleet knowledge, cross-node context, AGNOTE4482 trails |
| **L3 — Hi-RAG** | Indexed document retrieval | Local Qdrant + Hi-RAG | Document search, codebase indexing, research retrieval |

### Data Flow

1. **Agent stores memory** → `pmoves_cipher_store` → local Cipher API (8105) → Neo4j (7687)
2. **Agent searches memory** → `pmoves_cipher_search` → local Cipher → Neo4j + embedding search
3. **Agent needs documents** → Hi-RAG gateway (8086) → Qdrant (6333) → ranked retrieval
4. **Fleet sync** → NATS (4222) → `hermes.cron.executed.v1` events → Z890 Cipher subscribes
5. **Fallback** → if local Cipher down → Tailscale → Z890 Cipher (TS_Z890:8105)

## Resource Budget (Elder-Melchor: 32GB RAM, GTX 1650 4GB)

| Service | RAM | GPU | CPU | Disk |
|---------|-----|-----|-----|------|
| Neo4j 5.26 | 2-4 GB | None | 1-2 cores | 2-10 GB |
| NATS 2.11 | 256-512 MB | None | 0.5 core | <1 GB |
| Cipher API | 256-512 MB | None | 0.5 core | <1 GB |
| Hi-RAG CPU | 512 MB-1 GB | None (CPU mode) | 1 core | 2-5 GB |
| Qdrant | 512 MB-1 GB | None | 0.5 core | 1-5 GB |
| Ollama (embeddings) | 512 MB | ~1 GB VRAM | 0.5 core | 1-2 GB |
| **Total** | **~4-7 GB** | **~1 GB VRAM** | **~4 cores** | **~10-25 GB** |

Docker Desktop currently allocated: ~16 GB RAM. Free physical RAM: ~6 GB.
Feasible but tight — recommend starting with Neo4j + NATS + Cipher first, add Hi-RAG later.

## Implementation Plan

### Phase 1: Local Neo4j + NATS + Cipher (Minimal)

```bash
git submodule update --init Pmoves-cipher
docker compose -f pmoves/docker-compose.yml --profile agents up -d neo4j nats cipher-api
curl -sf http://localhost:8105/health
hermes mcp add pmoves-cipher-local --url http://localhost:8105/mcp/sse
```

### Phase 2: Hi-RAG + Qdrant (Document Search)

```bash
docker compose -f pmoves/docker-compose.yml up -d qdrant hi-rag-gateway
curl -sf http://localhost:8086/hirag/admin/stats
hermes mcp add pmoves-hirag --url http://localhost:8086/mcp/sse
```

### Phase 3: Ollama Embeddings (Local)

```bash
ollama pull nomic-embed-text  # ~500MB, fits in GTX 1650 4GB
```

### Phase 4: Fleet Sync via NATS

```bash
# NATS leaf node to Z890 for cross-node memory event sync
```

## Hermes MCP Configuration

```yaml
mcp_servers:
  pmoves-cipher-local:
    type: sse
    url: http://localhost:8105/mcp/sse
    headers:
      Authorization: Bearer ${CIPHER_API_TOKEN}
    enabled: true
  pmoves-cipher-fleet:
    type: sse
    url: http://${TS_Z890}:8105/mcp/sse
    headers:
      Authorization: Bearer ${CIPHER_API_TOKEN}
    enabled: false  # Enable only when local Cipher is down
```

## Cipher MCP Tools

| Tool | Purpose | Level |
|------|---------|-------|
| `pmoves_cipher_store` | Persist findings, decisions, session summaries | L1 (local) |
| `pmoves_cipher_search` | Recall context from prior sessions | L1 → L2 fallback |
| `pmoves_cipher_store_reasoning` | Multi-step reasoning traces | L1 (local) |
| `pmoves_cipher_reasoning_patterns` | Reusable reasoning patterns | L1 → L2 |

## Key Design Decisions

1. **Local-first** — agents always try local Cipher before fleet
2. **Each agent creates its own mind map** — Neo4j graph per node
3. **NATS for sync, not direct API** — cross-node context via event bus
4. **Hi-RAG is separate from Cipher** — graph (relationships) vs retrieval (similarity)
5. **Ollama embeddings stay local** — nomic-embed-text fits in GTX 1650 VRAM
6. **CIPHER_API_TOKEN required** — never expose without auth

## Canonical References

- Cipher source: `Pmoves-cipher/src/app/api/server.ts` (SSE at `/mcp/sse`)
- Cipher compose: `pmoves/docker-compose.yml:2799-2840`
- CATALOG.md: `.claude/CATALOG.md` — Cipher at `:8105/mcp/sse`
- MCP topology: `pmoves/configs/tac_trees/mcp-topology.tac.yaml`
- Hermes integration: `pmoves/docs/AGENTS/HERMES_AGENT_INTEGRATION.md`

---

## Measured reality — 2026-12-30 (KEEL, PMOVES-SPARK)

This section records what was **measured**, so the tiers above stop being an unclosed loop. Everything
here is a command and a result, not a plan.

### 0. This document is scoped to Elder-Melchor, not to SPARK

The resource budget above is written for **Elder-Melchor: 32 GB RAM, GTX 1650 4 GB**. SPARK is a different
node class — GB10 Grace-Blackwell, 20 cores, **121.6 GiB unified** LPDDR5X where GPU and system RAM are one
pool. Porting that budget to SPARK would repeat the estate's most expensive recurring mistake. Keep the
document for the thin-laptop case and read SPARK's numbers from SPARK.

### 1. Phase 4 was never implemented

The section above reads:

```bash
# NATS leaf node to Z890 for cross-node memory event sync
```

That is an **empty code block with a comment**. There is no leaf-node configuration, no subject mapping,
no credential, and no verification step. The "fleet" tier in this document has always been an intention,
not a build. That is the loop this section closes.

### 2. L2 is reachable — and is a PEER, not a shared authority

Measured from PMOVES-SPARK across the tailnet, 2026-12-30:

```
  pmoves-z890 = 100.113.38.37   (online)

  z890:8105/health   no auth       -> HTTP 200   0.29 s     REACHABLE
  z890:8105/health   bootstrap     -> HTTP 200   0.40 s
  z890:8105/mcp/sse  bootstrap     -> HTTP 401
  z890:8105/mcp/sse  SPARK_KEEL    -> HTTP 401
  z890:8105/mcp/sse  SPARK_CLAUDE  -> HTTP 401
  z890:8105/mcp/sse  SPARK_CRUSH   -> HTTP 401

  control: the same per-agent tokens against 127.0.0.1:8105 -> accepted
```

So the transport is real and fast, and **no SPARK credential authenticates there**. The fleet cipher is a
separate credential domain — another node's *local* tier that happens to be visible on the tailnet. It is
not a shared memory authority, and the "L1 -> L2 fallback" described above still has no code behind it.

### 3. The model fabric is per-node too

Each node carries its own TensorZero. Measured on the same date:

```
  spark:3030/health -> HTTP 200        (published gateway)
  spark:3000/health -> HTTP 401        (in-network port, auth-gated)
  z890:3030, :3000, :3033 /health -> no answer from the tailnet
```

So "TZ-4090 / TZ-SPARK / TZ-Z890" are per-node fabrics, not one fleet gateway. Model routing does not
cross nodes today either.

### 4. CORRECTED — each node is sovereign, so the 401 is correct behaviour

An earlier draft of this section proposed provisioning `spark-keel` into **z890's** registry so a SPARK
identity could authenticate to the fleet cipher. **That was wrong and has been removed.** Operator
correction, verbatim: *"each node is sovereign — this is SPARK node and has its own local per agent and
node memory."*

Under `pmoves/docs/architecture/PMOVES_MOF_ARCHITECTURE.md` this is not an obstacle to route around; it is
the design. P2 ("Tune Pore Size") states it directly: *"CHIT configuration must provide fine-grained control
over which agents see which patterns. Selective permeability is a feature — not everything should be
visible to everything."* A node's memory being unreachable from another node's credentials is the pore wall
doing its job. Making SPARK's identity valid inside z890's authority would dissolve the boundary the
lattice is built from.

Cross-node memory is therefore achieved by **sync between sovereign nodes**, never by shared authentication:

1. **Sync copies that converge.** Each node keeps its own memory, its own registry, its own authority;
   `juicefs sync` (already installed) or an equivalent mover reconciles them. This is precisely what the
   operator's juicesync fork exists *for*: reachability **without** a shared authority.
2. **A shared storage layer with per-node namespaces.** A JuiceFS volume or Garage bucket may be shared as
   *transport*, provided each node writes its own subtree. Storage shared; memory authority not.
3. **Negotiated protocols, not borrowed credentials.** A2A, CHIT and a NATS leaf node let nodes exchange
   events as peers, each still answering for its own writes.

What is NOT the answer: declaring a SPARK agent inside z890's `node-vocabulary.yaml`, or minting a token
against another node's cipher. Both would work mechanically and both would break sovereignty.

### 5. The closure this document still needs

Either implement Phase 4 for real — a NATS leaf node with a subject map, a credential, and a verification
step — or state plainly that **L2 is a peer and not a fleet**, and remove the fallback implication. The
second is honest today; the first is a project. Do not leave the empty code block standing as though it
were a design.

*Measured by KEEL (`spark-keel`, card `…0058` h-only) on 2026-12-30T20:40:44Z. Unsigned pending Cipher attestation.*

