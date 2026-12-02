# System Design Case Studies

A useful design makes it possible to disagree with a decision. A reviewer
should be able to trace a capacity number to its inputs, identify what can go
stale, and see what the user experiences when a dependency fails. These five
case studies give architects, interview candidates and reviewers a common
way to examine those decisions.

The scenarios describe fictional services and deliberately chosen workloads.
Each contains API and storage contracts, architecture and sequence diagrams,
a failure matrix, a quantitative fixture and a decision record. The executable
code checks the models and documents. The service components remain designs.

## Five decisions under load

| Study | Capacity result | Design choice and boundary |
| --- | --- | --- |
| Survey Tile Object Store | 103.68 TB logical at 30 days, 311.04 TB triplicated and 388.8 TB provisioned at 80% fill | Replication across three zones with a separately recoverable metadata catalog. Quorum loss prevents mutations. A replica set rebuild at 150 MB/s needs about eight days under the model. |
| Calibration Report Work Queue | 32 slots at 0.2 s give 160 attempts/s. The modeled burst accumulates 4,560 attempts of backlog and drains in 63⅓ s | Use leases, delayed retry and a dead-letter queue. A durable idempotency record, rather than the lease duration, prevents repeating committed business effects. Concurrency trades downstream pressure against queue age. |
| Trailwork Activity Feed | At peak 400 pages/s and 20 publications/s. Hybrid fan-out writes 2,280 inbox rows/s versus 32,280 for full push | Materialize ordinary updates and merge hot publishers during reads. Check canonical visibility for each served item, even on a candidate-cache hit. |
| Workshop Maintenance Sessions | 16 hashing slots are needed at 80 login attempts/s, 125 ms and 65% target utilization. Three zones with eight slots each retain 16 after one zone fails | Shared opaque sessions support revocation and device management. Reads that require freshness depend on the session authority and stop when it is unavailable. |
| Map Tile API Admission Control | A modeled 19% peak hotspot carries 8,550 of 45,000 attempts/s, under the 9,100/s shard target | The shared authority handles strict policies with atomic token buckets. Bounded local fallback shapes designated cached reads. Strict work closes on store failure. |

## Follow the Feed numbers

The synthetic network has 216,000 active viewers reading 40 candidate pages
per day and 432,000 daily updates. Divide 8.64 million daily reads and 432,000
writes by 86,400 seconds. The averages are 100 and 5 per second. A fourfold
peak gives 400 page reads and 20 publications per second.

After an 80% effective candidate-cache hit rate, 20% of reads require origin
assembly. Peak assembly demand is 80/s, or 120/s with a factor of 1.5. That
uses the nominal budget. At 70% hits, 120 fresh assemblies/s become 180/s
planned, so provisioning for the original assumptions no longer fits. To test
the normal capacity constraint, copy the fixture, set the origin budget to
100/s and rerun the model. The verifier rejects the proposal.

The full push projection would write about 32,280 inbox rows/s at peak in this
mix. Materializing only ordinary authors, averaging 120 receivers per
ordinary update, lowers it to 2,280/s before headroom. Reading a high-fan-out
author's updates adds merge work and variance on the read path. Retained
post records take 46.656 GB triplicated. The seven-day materialized inbox
uses another 66.189312 GB triplicated. These amounts exclude indexes and
other physical overhead. The model's storage and egress subtotal uses
fictional unit prices.

Cache entries contain viewer-scoped candidate IDs. The serving path checks
current authorization and deletion state against canonical data before
including a card. A stable time-and-ID cursor and deduplication make retries
and page boundaries predictable within the documented visibility and
freshness rules. Cache staleness can reduce the number of items on a page,
while an unavailable authority causes results to be withheld. The design
accepts lag in projection to keep audience decisions explicit.
[Feed case and sizing inputs](../case-studies/feed/README.md)

## Reproduce the reasoning

```sh
python -B -m studies calculate feed
python -B -m studies validate
npm ci --ignore-scripts --no-audit --no-fund
python -B scripts/verify.py
```

Fixtures name each input, value, unit, formula and expected result.
Normalization keeps daily volume separate from throughput and logical bytes
separate from replica bytes. Exact rational arithmetic avoids rounding away
a threshold violation. The calculator rejects a dimensional mismatch and
invalid proposals, such as a queue that cannot drain after a burst. The
documentation checker verifies coverage and links. Mermaid's parser checks
the architecture and sequence syntax, while tests exercise arithmetic,
invalid input and the command interface.

These are reproducible checks on a versioned design. They establish neither
latency percentiles nor recovery outcomes in a running service. A cost
subtotal omits provider contracts, staffing and infrastructure beyond its
declared terms. Results from a synthetic model still help prioritize what
to measure in a future prototype.

## Review a trade-off

Ask which budget breaks first if load grows tenfold. The object store may
need faster repair before it needs more capacity. The queue's ability to
drain depends on worker service time and dependency headroom. A feed may
trade inbox writes for read fan-out, while an authentication design trades
fresh revocation against the availability of its shared authority. For
admission control, separate steady rate, burst allowance and any guarantee
that relies on a reachable shared authority.

For each claim, cite its contract, formula, diagram or failure response. Then
explain what new evidence could change the decision. The rubric provides a
repeatable framework for this technical discussion. It records no external
review or interview score.

[Case-study index](CASE_STUDY_INDEX.md) · [Sizing methodology](SIZING_METHODOLOGY.md) ·
[Design-review rubric](DESIGN_REVIEW_RUBRIC.md) · [Verification instructions](TESTING.md)
