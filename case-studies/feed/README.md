# Trailwork Activity Feed

A fictional trail-maintenance cooperative wants volunteers to find recent
updates from the crews they follow. Some crews have a few dozen followers.
Regional coordinators can reach tens of thousands. The design precomputes inbox
pointers for ordinary posts and merges high-fan-out posts when a page is
assembled. Canonical policy checks govern which pointers can appear in the
response.

## Requirements and scope

- An eligible crew member can publish a text update, remove their own update,
  follow or unfollow a crew, and read an authenticated chronological feed.
- A follow starts at the time it is recorded. An unfollow removes that crew
  from subsequent pages. Deletions and access changes must take effect on reads
  that begin their authorization snapshot after the change commits.
- Deliver pages of up to 20 currently eligible updates from the past seven
  days, ordered newest first. Show a refresh action to retrieve newer updates.
  Preserve a deterministic tie order and suppress duplicate candidates.
- Set design targets of p95 at most 200 ms for successful feed-page requests,
  p95 at most 30 s from publish commit to ordinary pointer availability, and
  99.9% successful eligible page requests per 30-day observation window.
  Intentional client-side validation failures are outside that SLI. Origin
  throttling and timeouts count against it.
- Media serving, recommendation ranking, public anonymous access, editing,
  historical backfill and multi-region active writes are outside this design.
  The executable deliverable verifies the sizing model and case documents.

## Workload and sizing

The [feed fixture](../../scenarios/feed.json) uses decimal units. A GB is
10^9 bytes, and MB/s measures throughput. All inputs describe an invented
steady workload, with a fourfold peak factor and 50% provisioning headroom where
shown. A day has 86,400 seconds.

| Quantity | Inputs and calculation | Model output |
| --- | --- | ---: |
| Feed reads | 216,000 active viewers × 40 pages/day | `daily_reads` = 8.64 million/day |
| Publish requests | 432,000 accepted updates/day | `publish_average` = 5/s |
| Average and peak requests | Divide daily volume by 86,400 s, then multiply by four for peaks | reads 100/s then 400/s, publishes 5/s then 20/s |
| Read-to-write ratio | 100 read/s ÷ 5 publish/s | `read_write_ratio` = 20:1 |
| Candidate cache assembly | 400 reads/s × (1 − 80% effective hit fraction) | `peak_origin_assemblies` = 80/s, 120/s with headroom |
| Visibility verification | At most 60 candidate keys/page × 400 reads/s | `peak_policy_candidate_checks` ≤ 24,000 keys/s |
| Hybrid projection | 20 posts/s × 95% ordinary posts × 120 eligible recipients | `hybrid_inserts_peak` = 2,280 pointer inserts/s, 3,420/s with headroom |
| All-push projection | 20 posts/s × (95% × 120 + 5% × 30,000) | `all_push_inserts_peak` = 32,280/s, 48,420/s with headroom |
| Canonical retention | 432,000 updates/day × 30 days × 1,200 bytes | `posts_logical` = 15.552 GB, 46.656 GB at three copies |
| Inbox retention | 570 inserts/s × 86,400 s/day × 7 days × 64 bytes | `inbox_logical` = 22.063104 GB, 66.189312 GB at three copies |
| Cache payload | 216,000 × 25% resident viewers × (24 × 40 bytes + 256 bytes) | `cache_payload` = 65.664 MB, 98.496 MB with headroom |
| Response egress | 8 kB average body × 8.64 million pages/day or 400 pages/s | `daily_egress` = 69.12 GB/day, `peak_egress` = 3.2 MB/s |
| Monthly request-error budget | 8.64 million eligible reads/day × 30 days × (1 − 99.9%) | `read_failure_budget_month` = 259,200 failed eligible requests |

The assumed 80% hit fraction is across all eligible pages, including cursor
pages that bypass the first-page candidate cache. It counts only cache entries
usable for assembly. A 70% effective hit rate brings origin work to 120/s
before headroom, so the baseline already consumes the stated 120/s designed
assembly budget during that degraded peak. At 400 reads/s with a completely
cold cache, the budget leaves up to 280 requests/s without a fresh assembly
slot. It excludes the separate batch policy check required per served page.
At peak the API and policy path should be sized for 600 requests/s with
headroom. The fixture takes the budgets as hypotheses to test.

**Sizing walkthrough.** Run `python -B -m studies calculate feed` from the
repository root. Change a copy of the fixture's cache hit assumption or
ordinary follower count, recompute its reference values and recheck the
budget constraints. The useful acceptance path begins with page and publish
rates and ends with distinct storage, cache, origin and egress decisions.
[Model conventions](../../docs/SIZING_METHODOLOGY.md)

## Interfaces and data model

| Interface | Contract |
| --- | --- |
| `POST /v1/updates` | Authenticated eligible author submits crew, body and audience. Bound text size to 3 kB. Scope idempotency keys to caller and operation. Same key with a different payload yields 409. First success returns the committed update ID. |
| `DELETE /v1/updates/{id}` | Check ownership or delegated moderation on the canonical record. Commit a tombstone before returning success. Repeated authorized deletion is idempotent. Return 404 for an inaccessible or unknown ID. |
| `PUT /v1/follows/{crew}` | Atomically create an authorized edge with start time. Repeating an active follow preserves its start time. |
| `DELETE /v1/follows/{crew}` | Atomically deactivate the viewer's edge. A later follow starts a new visibility epoch. |
| `GET /v1/feed` | Use authenticated viewer and optional cursor. Return up to 20 currently visible items plus an optional continuation. Invalid, foreign or expired cursors return 400. If origin capacity or policy evaluation is unavailable, the response can be 503 with retry guidance. |

| Record | Key and owned invariant |
| --- | --- |
| `updates` | ID, author, crew, audience, immutable creation sort key, body and deletion marker. Canonical state is the visibility authority. |
| `follows` and `memberships` | Unique viewer/crew tuples, active flags and follow start. Policy reads use the primary and match the current follow epoch with the update's creation time. |
| `publication_receipts` | Unique author/operation/idempotency-key identity with payload digest and update ID. Retain the receipt at least as long as the documented client retry window. |
| `outbox` | Update ID, operation, fan-out mode and relay progress. Insert the publish or tombstone event in the same transaction as the canonical change. |
| `inbox` | Unique viewer/update pair with sort key and expiry. Worker upserts prevent duplicate pointers after delivery or acknowledgment loss. |
| `candidate_page` | Short-lived viewer-scoped cache record containing IDs and sort keys, never page bodies or authorization decisions. |

Keyset pagination uses a signed, expiring cursor bound to the viewer. Bind it
to the original upper sort bound and the last examined key. On the first page
the server selects an upper bound and never includes newer keys on continuation.
Within that range, it sorts by descending immutable `(created_at, id)`, removes
duplicate IDs, and stops when the page contains 20 items or the scan reaches
60 candidates. It advances beyond the last examined candidate. A page may be
short or empty with a continuation when ineligible items consume its scan
budget. Concurrent commits and newly arrived
projection rows can be missed if their key is above a passed boundary. A
refresh can see those rows. Revocation checks run on every page, even within
an existing cursor chain.

## Architecture and flows

```mermaid
flowchart LR
    Browser["Volunteer client"] -->|"TLS"| API["Feed and updates API"]
    subgraph Service["Private service boundary"]
        API -->|"Canonical writes and policy checks"| Truth["Primary updates, follows, membership and outbox"]
        API -->|"Read candidate keys"| Cache["Per-viewer candidate cache"]
        API -->|"Ordinary candidate range"| Inbox["Recipient inbox partitions"]
        API -->|"High-fan-out candidate range"| Truth
        Relay["Outbox relay"] -->|"Read committed outbox"| Truth
        Relay -->|"Publish at least once"| Jobs["Durable projection queue"]
        Jobs -->|"Deliver update IDs"| Worker["Projection workers"]
        Worker -->|"Check canonical audience and follow epoch"| Truth
        Worker -->|"Idempotent pointer upsert"| Inbox
    end
```

Clients contact an authenticated API over TLS. The primary stores updates,
audience state and the outbox. A relay reads committed events and delivers
them through a durable queue. Workers expand ordinary posts into inbox
pointers. High-fan-out posts remain in the canonical author index. The page
assembler uses the inbox, high-fan-out index and a viewer-local candidate
cache, then authorizes each candidate using primary state.

```mermaid
sequenceDiagram
    actor Author
    actor Viewer
    participant API as Feed API
    participant Primary as Canonical primary
    participant Job as Outbox relay and worker
    participant Read as Cache or inbox and author indexes
    Author->>API: Publish update with idempotency key
    API->>Primary: Commit update, receipt and outbox
    Primary-->>API: Committed update ID
    API-->>Author: Created
    Job->>Primary: Read committed event and active audience
    opt Ordinary fan-out
        Job->>Read: Upsert recipient pointers
    end
    Viewer->>API: Fetch first page or continue cursor
    API->>Read: Load bounded candidate keys
    Read-->>API: Candidate keys only
    API->>Primary: Batch hydrate and check current visibility
    Primary-->>API: Authorized bodies and sort keys
    API-->>Viewer: Items and optional next cursor
```

Publication acknowledgment follows the canonical transaction. Ordinary
materialization follows independently. A reader receives nothing solely on the
strength of a projection row or cache hit. The final primary query hydrates
eligible bodies against the viewer's current policy snapshot.

## Consistency and scaling

The publish transaction atomically creates the update, receipt and outbox
row. An acknowledged publish may be absent from a projection until the worker
catches up. An author can use the publish response for immediate feedback
instead of expecting their feed to read its own write. The relay checkpoints
only after durable queue acknowledgment. Multiple relay deliveries and
processing retries converge on the same unique inbox tuple. A delete or
privacy change is enforced by a primary snapshot that begins after its commit.
An in-flight read that already took a snapshot may return the earlier state.
The [PostgreSQL transaction isolation documentation](https://www.postgresql.org/docs/18/transaction-iso.html)
describes the statement-snapshot behavior used for a single primary gating
query under read committed.

Partition ordinary inboxes by viewer to keep a page scan local and expire
old pointers in time buckets. Index high-fan-out updates by crew, sort key
and fan-out mode so hot posts do not cause per-recipient writes. Choose mode
per post from the crew-recipient count estimate, for example use pull above
500 estimated recipients. Preserve the stored mode even when the crew later
changes class. During peak bursts, drain partitions with bounded concurrency
and fetch merged candidates under a request budget. A single recipient can
still develop an expensive inbox or follow many crews. Bound the follow
count operationally and track those tails before raising it. Replicas may
serve candidate indexes only. Canonical access and deletion checks use the
fenced current primary.

Cache the first page's candidate set for at most 30 seconds with jitter.
Key by viewer and selection context, and coalesce concurrent misses per key
where possible. Publish freshness can use this TTL. Follow or deletion events
may invalidate candidate sets opportunistically, while the primary gate handles
privacy immediately for new snapshots. If cache data is unusable, request a
fresh assembly when a budget slot is available. Expose pages with limited
scan depth and stable cursor continuation rather than continuously deepening
a scan under heavy filtering.

## Failure and recovery

| Trigger | User-visible outcome and state risk | Recovery and detection | Residual risk |
| --- | --- | --- | --- |
| Relay stops after commit or acknowledges twice | Ordinary post may be stale or duplicate candidates may be delivered | Resume durable outbox from checkpoint. Upsert by viewer/update. Alert on outbox age and duplicate insert ratio. | Delayed materialization consumes freshness budget. |
| Worker crashes mid-batch | Some viewers see the post later than others | Retry the event and replay recipient batches with cursor progress. Exit once canonical post is tombstoned. Monitor queue age. | Hot partitions can drain more slowly than the global average. |
| Candidate cache unavailable | Readers compete for fresh assembly slots | Apply the 120/s origin limit, cap concurrency, return 503 with bounded retry guidance and add jitter. Watch hit rate and quota rejects. | Approximately 280 peak reads/s may be shed under the modeled cold cache. |
| Primary or visibility check unavailable | Feed cannot safely hydrate previously cached candidates | Fail closed with 503. Promote only a fenced standby that can prove the acknowledged high-water mark. Watch replication health and policy failures. | Privacy-preserving outage while no safe primary is available. |
| One availability zone lost | Read/write interruption during promotion and reduced redundancy | Keep one primary and two standbys across zones. Require at least one synchronous standby on acknowledged canonical commits and verify recovery high-water mark. Rebuild projections as needed. | RPO zero for acknowledged canonical writes and RTO two minutes are design targets conditional on a safe surviving copy and fencing. |
| Region unavailable or a backup is stale | Region loses recent accepted writes at the modeled backup boundary | Restore encrypted backups and replay recoverable logs in a secondary region. Reconcile revocations and hold affected feeds closed until the policy state is trusted. Exercise both full restore and rollback. | A 15-minute RPO and two-hour RTO are regional objectives. Reconciliation may delay read reopening. |
| Invalid cursor or exhausted candidate budget | Caller must refresh or follow the returned cursor | Reject invalid cursor locally. Return a bounded page and explicit continuation on partial scans, and watch sparse-page rates. | There is no guaranteed full page for every cursor under concurrent policy changes. |

Deletion is two phases. Authoritative tombstoning immediately affects new
policy snapshots. Asynchronous cleanup expires pointers and cached candidate
keys, purges bodies for physically deleted records and ages retained backups
according to policy. Use restore-time scope checks before replaying or exposing
recovered data.

## Security and privacy

Authenticate callers before accepting a cursor, actor or resource boundary.
Apply crew and audience authorization as part of the earliest canonical write
or final read gate. Worker roles read only the source keys and membership data
needed for projection and write only derived pointers. Backup tools use
separate access. Encrypt transport, primary storage, queues and backups.
Set `Cache-Control: no-store` on personalized responses and keep the
short-lived server candidate cache separate from HTTP caching.
[HTTP Caching, RFC 9111](https://www.rfc-editor.org/rfc/rfc9111.html)

Treat cached IDs, cursor information and projection rows as personal data.
Limit TTL, avoid values in request traces, and scope troubleshooting to
opaque correlation IDs. Log who authorized a deletion by stable internal
identifier and reason code subject to retention policy. Alert on unusual
post/read rates and require separate authorization for moderation. Validate
text and timestamps at boundaries and apply per-viewer and per-crew quota
for API and worker access. The threat model covers accidental disclosure,
stale policy, spoofed caller identity and work amplification under misuse.
It is a design review of defensive controls.

## Operations and cost

Monitor eligible successful request fraction, latency histograms partitioned
by cache outcome, candidate and policy rejection counters, p95 pointer age,
queue wait time, duplicate upsert rate, worker utilization and tail followers
per crew. Set burn-rate alerts for the 99.9% request SLO and freshness
separately. Track restore-test timestamps, standby lag and replay completion.
Use bounded retries and back-pressure across ingest, relay and candidate
assembly to limit retry amplification.

The fixture prices replicated retained storage at a hypothetical $0.15 per
physical GB for a 30-day month and delivered data at $0.06 per GB. The
112.845312 GB of retained replicated records yields `storage_cost_month` of
about $16.93. At 69.12 GB/day, `egress_cost_month` is about $124.42. The
modeled subtotal is about $141.34 when rounded after summation. It leaves out
database compute, indexes, logs, metrics, inbox expiry work, backup and cache
capacity charges. In particular, three copies do not cap actual disk use.
Model storage overhead and peak query concurrency before requesting capacity.
Start with managed primary storage and independent worker scaling to lower
operational load, then revisit managed premiums and regional egress when
actual usage exists.

## Alternatives and decisions

**All push** improves candidate assembly locality but a single 30,000-recipient
update creates that many pointers. In the average peak mix it demands
32,280 inserts/s before margin. With a 6,000/s budget, 20 peak publishes/s
and 1.5× headroom, all push fits only up to 200 mean recipients per publish.
At the stated two cohort sizes this represents about 0.27% high-fan-out
posts. The fixture assumes 5%.

**All pull** removes recipient writes. Every uncached page would merge
recent posts from all followed crews. It becomes worth testing when most
viewers follow few crews, read volume declines, or projection costs dominate.
The model does not attach measured latency or per-merge cost to this option.

**Hybrid** retains ordinary reads locally and avoids high-fan-out writes.
It stays inside the stated budget at 3,420 inserts/s including headroom.
It adds a second read source, mode selection, deduplication and operational
complexity. Cache hits ease assembly, while the primary policy gate stays on
the critical path. Reconsider the follow threshold and split if census error,
tail fan-out, cold-cache behavior or all-pull read tests change the budget.
[Architecture decision](../../docs/adr/0004-feed.md)

## Verification and limitations

The fixture independently compares expected values against executable formulas
and rejects an origin budget below peak cache-miss work with headroom. It
models only counts, units, retained payloads and cost assumptions. Changing
the cache assumption from 80% to 70% raises origin demand from 80/s to 120/s
before headroom. Making a cache budget independent of policy checks is one
of the model's deliberate boundaries.

Design review scenarios include placement of a duplicate ordinary post,
a cursor retry after an unfollow, a publish followed by deletion before the
worker runs, a primary failover with ambiguous high-water mark, and a
cold-cache peak. Expected behavior appears in the failure matrix. The package
validates arithmetic and document structure. The availability, freshness,
pagination races, privacy and restoration objectives need implementation
tests on a real prototype. No service is deployed, no throughput is measured,
and no human review has been asserted.

## Design review

- In three minutes, explain why fetching candidate IDs and authorizing an
  eligible post are separate operations. State what survives a worker crash.
- Derive the minimum cache hit rate to preserve provisioning headroom. Explain
  which operations remain on a warm-hit request.
- Recalculate row pressure if ten percent of publishes are high fan-out.
  State the assumption that most affects the all-push breakpoint.
- Walk a continuation page after concurrent deletion and publication. Which
  rows can be omitted by keyset pagination? Why must a new authorization
  snapshot still suppress a revoked row?
- A single availability-zone failure leaves an uncertain replica watermark.
  Defend the decision to hold the feed closed while proving promotion safety.
- Explain the decision changes if read traffic grows tenfold at fixed write
  volume and the effective candidate hit rate drops.

## References

- [System Design Primer](https://github.com/donnemartin/system-design-primer)
  informed the decision to compare caching and scaling strategies. The
  Trailwork scenario, calculations, design and diagrams are original.
- [PostgreSQL 18 transaction isolation](https://www.postgresql.org/docs/18/transaction-iso.html)
  for statement snapshots and what read committed can observe.
- [HTTP Caching, RFC 9111](https://www.rfc-editor.org/rfc/rfc9111.html)
  for the intended distinction between application cache and HTTP cache
  semantics.
