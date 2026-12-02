# Enforce shared tenant quotas and isolate cached-read degradation

Status: Accepted design decision.

## Context

The map tile API has separate cached-read and export routes. Export overload
threatens the render queue, while a bounded budget of cached public tiles can
keep reads useful without origin traffic. The modeled workload peaks at
45,000 decisions/s. Even distribution would require five shards, but the
five-shard placement assumption places 9,900/s on one shard at a 9,100/s
utilization budget.
[Workload and sizing](../../case-studies/rate-limiting/README.md#workload-and-sizing) ·
[Fixture](../../scenarios/rate-limiting.json)

## Options

1. Keep only local edge counters and coordinate policy configuration.
2. Use shared sharded counters with an atomic admission operation.
3. Allocate disjoint quota leases from a shared authority to gateways.

An uncoordinated local policy cannot preserve a strict aggregate budget when
gateway count changes. Quota leases can bound cross-gateway rapid decisions
but add revocation and expiry work. At this scale a healthy shared authority
provides a straightforward atomic decision path.

## Decision

Use shared token buckets on six tenant-affine primary shards, each with a
recovery copy. Co-locate the tenant and subject buckets so a single
authoritative atomic operation verifies and charges both. Keep strict
export admissions unavailable when a shard's ownership or state is
uncertain. Only preallocated gateways may serve degraded cached public
reads, with an independent fleet capacity limit and no origin fallback.

## Consequences

The healthy-authority envelope covers burst and steady admissions with one
counter decision per attempt. It depends on one owner, one effective policy,
reliable elapsed time and bounded token parameters. An asynchronous replica
cannot attest the exact debit history. Recovery requires fencing and verified
state or a conservative empty start. Cached public reads may lose per-tenant
fairness in fallback. The approach adds one store-call latency component
and cannot split an indivisible hot tenant counter across shards.

## Revisit when

- A tenant exceeds the per-shard headroom budget even on an isolated shard.
- Export availability requirements justify consensus-backed state,
  allocation of revocable quota leases or another explicit coordination
  model.
- Replica recovery regularly needs a cold restart or the cache reserve
  cannot carry the allowed degraded read traffic.
- Policy changes require weighted costs or strict multi-region behavior.

[Case study](../../case-studies/rate-limiting/README.md)
