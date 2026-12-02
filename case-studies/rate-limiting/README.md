# Map Tile API Admission Control

A fictional map vendor offers clients public basemap reads and asynchronous
custom export jobs. Many clients submit bursts after a new map revision.
Cache hits are inexpensive, but admitting too many export jobs can exhaust
the rendering queue. The service needs separate policies for each operation
class and a predictable response when shared counters are unavailable.

The design combines shared token buckets with a bounded fallback for cached
public-data reads. The export path favors a dependable shared allowance over
availability during ambiguous failover.

## Requirements and scope

- Identify the tenant and subject from trusted gateway authentication.
  Apply both caps within one operation class and let the more restrictive
  cap decide. Shape unattributed traffic at the edge before growing the
  shared counter inventory.
- Let short bursts use a bounded allowance. Return an explicit
  over-limit response with retry guidance. Keep quota exhaustion distinct
  from a failed limiter dependency.
- Ignore client clocks and apply policy versions coherently. A quota
  reduction must not introduce extra token credit.
- Target p95 admission latency below 6 ms and 99.95% monthly admission
  availability for cache-eligible reads in the modeled region. These are
  design objectives. Export requests are unavailable when strict authority
  cannot be confirmed.
- Exclude billing accuracy, arbitrary weighted jobs, coordinated multi-region
  counter writes, and local provisioning of Redis or export infrastructure.
  The design limits request admissions. Render concurrency remains a
  separate queue policy.

## Workload and sizing

The [scenario fixture](../../scenarios/rate-limiting.json) models synthetic
tenant traffic. Rates count attempts, including rejections. An admission
involves one operation against the authoritative shard for a tenant. The
traffic assumption covers that operation's two bucket checks in one store
call.

| Input | Assumption |
| --- | ---: |
| Average and peak requests for admission | 9,000/s and 45,000/s |
| Cache-eligible share at peak | 80% |
| Mean standalone admission path duration assumed | 3 ms |
| Sustainable decision rate assumed per shard; target utilization | 14,000/s; 65% |
| Active tenants; active verified subjects | 12,000; 240,000 |
| Bucket pools per tenant and subject | 2 per owner, one per operation class |
| Average stored bytes per bucket; copies | 200 bytes; 2 |
| Combined limiter round-trip payload | 200 bytes |

| Output | Derivation | Estimate |
| --- | --- | ---: |
| `peak_read_attempts` and `peak_export_attempts` | 45,000 × 0.8; 45,000 × 0.2 | 36,000/s; 9,000/s |
| `average_inflight` and `peak_inflight` | Rate × 0.003 s with unchanged mean | 27; 135 |
| `target_shard_attempts` | 14,000/s × 0.65 | 9,100/s |
| `balanced_shards` | ceil(45,000 ÷ 9,100) | 5 |
| `initial_hot_shard_rate` | 45,000/s × assumed 22% on five shards | 9,900/s |
| `configured_hot_shard_rate` | 45,000/s × assumed 19% on six shards | 8,550/s |
| `bucket_keys` | 2 × (12,000 + 240,000) | 504,000 |
| `replicated_working_set` | 504,000 × 200 bytes × 2 | 201.6 MB |
| `peak_limiter_wire_rate` | 45,000/s × 200 bytes | 9 MB/s |

Use six primary shards with one standby apiece. Measure the hottest shard,
because even placement by key count does not guarantee even work. At the
assumed distribution the largest tenant uses 7,200 decisions/s, or 16%
of peak demand. If it reached 25%, it would need 11,250/s on one shard.
Move it to a suitably sized dedicated authority, or redesign quota
coordination before splitting its single strict counter. Another shard
elsewhere cannot help that single key.

The wire budget describes aggregate limiter payloads before TLS and
protocol overhead. In-flight values use a mean and say nothing about p95.
Memory sizing includes a per-key allowance. Re-estimate allocator overhead,
peak distinct identities and failover duplication before reserving memory.

## Interfaces and data model

| Interface | Contract |
| --- | --- |
| `GET /tiles/{revision}/{z}/{x}/{y}` | Admit through the read pool. Authentication must identify an enabled client with read entitlement. Degraded mode is limited to already cached public tiles. |
| `POST /exports` | Require export entitlement and a confirmed strict admission before submitting a job. The export service separately handles idempotency keys and concurrency. |
| Gateway to limiter | Send trusted tenant ID, subject ID, operation class and a current policy version. Every eligible attempt has a cost of one token in each bucket. |
| `429 Too Many Requests` | Known capacity policy rejected the request. Return integer-second `Retry-After` based on the slower pool and use a non-cacheable response. |
| `503 Service Unavailable` | A required authority is unavailable or degraded mode cannot safely serve the request. The client should retry with backoff and jitter. |

`Policy` records policy version, route class, tenant and subject caps,
refill rates, idle retention, and applicability windows. `Bucket` holds
the integer-scaled remaining token amount, last logical update time and
policy version. Partition both bucket keys by tenant. For example, organize
logical keys by tenant, optional subject and read/export class. Cross-tenant
keys never share an atomic admission operation. Store control-plane policy
and ownership separately with a single authoritative update path.

The response describes the rejecting scope at a coarse level. It does not
reveal another tenant's throughput or subject activity. A retry delay is an
estimate under the state observed at the decision, since other callers may
use replenished capacity before the retry.
[RFC 6585, 429](https://www.rfc-editor.org/rfc/rfc6585.html#section-4) ·
[RFC 9110, Retry-After](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.2.3)

## Architecture and flows

```mermaid
flowchart LR
    Clients["Authenticated map clients"]
    subgraph Edge["Edge boundary"]
        Gateway["Gateway and route authorization"]
        Shed["Preallocated cached-read fallback"]
    end
    subgraph Authority["Shared quota boundary"]
        Router["Authority directory and versioned policy"]
        Limiter["Tenant shard enforcer"]
        Redis[("Authoritative Redis shard")]
        Replica[("Recovery replica")]
    end
    subgraph Delivery["Application boundary"]
        Cache[("Public tile cache")]
        Origin["Tile origin"]
        Exports["Export admission and queue"]
    end
    Clients -->|"HTTPS"| Gateway
    Gateway -->|"Current authority"| Router
    Gateway -->|"Verified tenant and subject"| Limiter
    Router -->|"Policy and epoch"| Limiter
    Limiter -->|"One atomic decision"| Redis
    Redis -.->|"Asynchronous replication"| Replica
    Gateway -->|"Normal read admission"| Cache
    Cache -->|"Authorized normal miss"| Origin
    Gateway -->|"Read-only degraded path"| Shed
    Shed -->|"Cache hit responses only"| Cache
    Gateway -->|"Strict export admission"| Exports
```

The gateway accepts identity only after authentication. The tenant enforcer
handles both shared bucket decisions and uses a single authorized shard.
Normal admitted reads may fetch from origin after a miss. Degraded reads
stay on the public cache hit path and never fetch from origin. The export
queue accepts the strict admission path only.

```mermaid
sequenceDiagram
    participant C as Client
    participant G as Gateway
    participant L as Tenant enforcer
    participant R as Authoritative shard
    participant Q as Export queue
    C->>G: Request export
    G->>L: Authenticated tenant and subject with policy version
    L->>R: Atomically check and debit both buckets
    alt Both buckets have credit
        R-->>L: Permit confirmed
        L-->>G: Confirm admission
        G->>Q: Enqueue authorized export with idempotency key
        Q-->>G: Accepted job reference
        G-->>C: Accepted job reference
    else Known quota denial
        R-->>L: Denial confirmed
        L-->>G: Deny with refill delay
        G-->>C: 429 with Retry-After
    else Authority uncertain
        L-->>G: Unavailable
        G-->>C: 503 without accepting an export
    end
```

The enforcer refills both balances and charges both only after both accept.
Neither pool pays a debit for a known quota denial. An export rejected by
the downstream queue may already have consumed rate allowance. The caller
has not bought a billable unit and does not receive a refund for that
attempt.

## Consistency and scaling

Within one healthy authority, a bounded atomic operation serializes
decision and debit for the two co-located keys. Use exact fixed-point token
arithmetic with bounded parameters, saturating refill and a server-owned
clock. An authoritative enforcer supplies elapsed monotonic time within
its epoch. Delayed requests cannot move bucket time backwards. Infrastructure
monitors time-source health and fails closed on detected anomalies for
strict operations. Cross-host wall times are excluded from the refill model.
[Redis programmability](https://redis.io/docs/latest/develop/programmability/) ·
[Redis cluster specification](https://redis.io/docs/latest/operate/oss_and_stack/reference/cluster-spec/)

A token bucket with burst `B` and rate `r` admits at most
`floor(B + r × elapsed)` with unit cost within a continuous healthy
epoch, conditioned on an accurate elapsed clock and the same policy.
The example export tenant refills at 120/s with a 240-token cap. Its
five-second envelope is 840 admissions, with potentially fewer after the
subject cap of 6/s and burst 12. Both example buckets refill from empty in
two seconds. The 300-second idle expiration is safe for those settings.
For other policies calculate the safe idle timeout from the applicable
capacity and refill rate. Eviction or accidental deletion is a fault,
since a fresh key could otherwise restore allowance early.

Publish policy changes with monotonically increasing versions. Clamp the
balance to any lower burst and carry forward only credit justified by the
effective policy. Conservative resets can start empty and cause temporary
denials. Reject requests carrying a stale authority epoch. A new
owner only accepts strict requests after the directory confirms the old
owner is fenced and in-flight approval responses from the old epoch will
be rejected by the admission path. Use current state when its provenance
is intact. With lost or ambiguous state, reopen from empty after fencing
and break-before-make, using a fresh epoch clock. If keys are missing
after recovery, initialize them empty or keep the entire affected policy
closed through a full refill interval before restoring normal initialization.
If exclusive operation cannot be established, leave the route unavailable.
Asynchronous copies alone do not prove exclusive authority or preserve
all acknowledged debits.

Perform no synchronous cross-tenant or cross-region counter transaction.
Additional gateways and shards increase placement capacity. Isolate
noisy tenants with tenant quotas and subject caps, and shape untrusted
or unidentified traffic before admission. This controls interference and
does not guarantee equal bandwidth among contenders.

## Failure and recovery

| Trigger and signal | Observable behavior | Recovery and residual risk |
| --- | --- | --- |
| Quota exhausted, known denials rise | `429` with integer-second delay under current rates. | Refill during the wait and use bounded backoff at clients. A retry can still be denied under competing demand. |
| Shard timeout or ambiguous result, dependency errors rise | Strict route returns `503`. Cached public reads may use local allowance. | An ambiguous debit is treated as spent. Re-establish ownership and reliable state or restart conservatively. Temporary under-admission is acceptable. |
| Store failover or network partition, epoch and replica lag alarms | Stop strict admissions through the affected authority. | Fence the old owner, confirm current state or use empty state after transition. Do not treat asynchronous replica promotion as exact counters. Recovery RTO depends on fencing and clock readiness. |
| Hot tenant, skewed per-shard utilization or service latency | Reject some work before store saturation and preserve bounded queues. | Move tenant to a bigger authority after a fenced handover. Local edge shedding may deny more traffic than tenant quotas alone. |
| Gateway process restart during degraded mode, slot ownership gap | Some public cache hits return `503`. | Reuse a gateway slot only after exclusive ownership is proven and restart with an empty allowance. Otherwise keep the replacement inactive for degraded admission. |
| Cache miss or cache dependency unavailable during degradation | No origin fetch under fallback. Return unavailable. | Restore cache dependency or regain confirmed normal authority. Local shaping protects the existing cache, with hit availability tied to its state. |
| Time source anomaly or out-of-date policy, health or version alerts | Decline strict admissions until clock or policy authority is established. | Freeze refill/debit and reconcile policy or start a fresh fenced epoch. State loss can reduce allowed work. |

Failed strict operations require an explicit error. The fallback uses eight
statically budgeted gateway slots, each with a separate 200/s refill and
40-token burst. This produces a fleet cap of 1,600/s sustained and 320
initial burst tokens, below the modeled cache reserve of 2,000/s and 400
tokens. A replacement must own its slot before it can serve. Untagged or
newly autoscaled gateways have no degraded-mode allowance. The aggregate
shape protects the cache. It makes no strict promise for a particular tenant
during fallback.

## Security and privacy

Authenticate clients before trusting their tenant, subject, route
entitlement, or access to private export data. Only trusted ingress metadata
may influence per-IP limits. Keep an edge per-IP limiter approximate and
separate from shared authenticated budgets, because address sharing makes
IP-based fairness imprecise. Delay creation of shared counter keys until
identity and entitlement checks succeed, and bound key lifetime and
cardinality.

Restrict gateway and enforcer communication to mutually authenticated
channels. Use datastore ACLs for designated bucket namespaces and operation
paths. Separate policy approval from data-plane access. Authenticate version
distribution and audit updates without giving a client the authority to set
its own cap or clock. Cache public immutable tiles by revision. Private
export status and content never use the public fallback cache.

Do not log credentials, request headers, raw IP addresses or private export
payloads by default. Sample coarse decision events with short retention
and restrict access to identity-linked diagnostic data. Treat approximate
edge identifiers as sensitive. Policy, entitlement and restricted
telemetry require their own access and retention controls.

## Operations and cost

Record latency distributions and admission availability independently of
known `429` rates. Track errors by checks, successful permits per pool,
hottest tenant and shard utilization, key cardinality and memory, eviction
alarms, policy version lag, ownership failures and degraded cache-served
traffic. Keep short request deadlines and bounded retries to avoid turning
limiter timeouts into synchronized demand on the renderer.

The model assigns six pairs of shard nodes a synthetic 30-day rate of
USD 140 per node. A 0.2% sample of average attempts yields around 14.93 GB
retained for 30 days at 320 bytes/event. At a hypothetical USD 0.10/GB
the modeled compute and sampled audit subtotal is USD 1,681.49. See
`modeled_period_cost` and `retained_sampled_audit` in the fixture.
Cross-region traffic, renderer and tile platform costs, control-plane
storage and high-priority audit events need separate estimates. Convert the
9 MB/s peak value into egress cost only after measuring average traffic
and identifying which transfers are chargeable.

## Alternatives and decisions

| Design | Benefit | Cost or trade-off |
| --- | --- | --- |
| Sharded shared token bucket | Compact state, configurable burst and steady rate, atomic tenant and subject decisions. | Ownership and time boundaries must be maintained. Strict admissions become unavailable when those boundaries are uncertain. |
| Fixed-window counter | Cheap integer accounting per interval. | Short-term burst can be larger across adjacent windows. |
| Exact rolling request log | Precise count for a specified moving interval within one authority. | State and cleanup grow with the number of admitted requests in the interval. This service needs bounded burst and steady budgets instead. |
| Leaky bucket with queueing | Smoother departure rate to a downstream resource. | Delays requests and must bound buffered work. The separate renderer queue already applies its own concurrency policy. |
| Independent local quotas | No network dependency for decisions at each gateway. | Aggregate behavior depends on placement and changing instance counts. Used here only with a static total budget for cached reads. |

Use shared token buckets per tenant and subject in normal operation.
Isolate strict export authority from cache-only degraded admissions.
If persistent strict latency or throughput needs make one authority
inadequate, compare consensus-backed counters with centrally allocated
leases that never exceed an issued shared budget.
[Decision record](../../docs/adr/0006-rate-limiting.md)

## Verification and limitations

Run `python -B -m studies calculate rate-limiting` to reproduce the sizing,
and `python -B -m studies validate` for scenario and documentation checks.
The model rejects an idle expiration shorter than the refill window and a
fallback budget larger than the reserve.

These are deterministic checks of a synthetic workload. The design has
no deployed gateway, limiter, queue or workload measurements. It proves
no real-world global clock, admitted rate under uncertain partitions,
security assurance or achieved latency. A pilot must exercise same-shard
atomic operations, policy downgrades, ambiguous failover, rollback,
hot-key saturation, short retry windows and unavailable-cache behavior.
[Sizing methodology](../../docs/SIZING_METHODOLOGY.md)

## Design review

1. Explain why five evenly loaded shards are insufficient for the assumed
   skew and why six still do not help an indivisible tenant at 25% of peak.
2. Derive the five-second 840-admission envelope. Which assumptions can
   break it and how would you detect them?
3. Decide what to do if a store timeout occurs after a possible debit.
   Compare a conservative denial with a retry and explain the client contract.
4. Explain the difference between failing open and allowing a limited set
   of cache hits. What must remain fenced for exports during recovery?
5. Consider a tighter per-tenant limit that overlaps a policy rollout.
   Which data state and version change together?

## References

- [RFC 6585, HTTP 429](https://www.rfc-editor.org/rfc/rfc6585.html#section-4)
- [RFC 9110, Retry-After](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.2.3)
- [Redis programmability and atomic execution](https://redis.io/docs/latest/develop/programmability/)
- [Redis cluster specification, replication and hash slots](https://redis.io/docs/latest/operate/oss_and_stack/reference/cluster-spec/)
