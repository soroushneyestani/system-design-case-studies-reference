# Calibration Report Work Queue

A fictional laboratory network submits small, repeatable calibration-report
jobs. The intake API acknowledges durable acceptance before a worker builds
the report. The design keeps event delivery, result publication and job status
separate enough to explain why an interrupted worker cannot publish two results.

## Requirements and scope

- Accept a tenant-scoped job, return a stable ID on a compatible retry and
  expose state and a result reference. Validate a reference to a tenant-owned
  immutable input and attach a version of the report contract.
- Dispatch asynchronously with at-least-once delivery. Retry transient work
  with jitter, retain a failure record and isolate poison messages. Apply
  backpressure to a tenant without stopping every producer.
- Aim for 200 ms p95 acceptance latency and five seconds p95 job-start delay
  under steady load with dependencies available. An accepted response means
  the intent is committed, while completion depends on asynchronous processing.
  Track those objectives separately from recovery.
- Support a single region with a three-zone broker and quorum-backed metadata.
  This design excludes arbitrary user code, cancellation of active work,
  large result payloads, global order, and external side effects.

## Workload and sizing

The [synthetic sizing input](../../scenarios/queue.json) has 80 jobs/s steady
and 180 jobs/s during a 120-second burst. Mean processing occupies one slot
for 0.2 s, and 32 slots run concurrently. An amplification factor of 1.1
models retry and repeated work. For a first approximation, apply that factor
immediately to each arrival interval. The backlog numbers are fluid estimates
of attempt-equivalent work with an initially empty ready queue.

| Model result | Derivation | Estimate |
| --- | --- | ---: |
| `steady_attempt_rate` | 80 × 1.1 | 88 attempts/s |
| `burst_attempt_rate` | 180 × 1.1 | 198 attempts/s |
| `worker_capacity` | 32 ÷ 0.2 s | 160 attempts/s |
| `steady_utilization` | 88 ÷ 160 | 55% |
| `burst_backlog` | max(198 − 160, 0) × 120 s | 4,560 attempt equivalents |
| `drain_capacity` | 160 − 88 | 72 attempts/s |
| `drain_duration` | 4,560 ÷ 72 | 63⅓ s after the burst |
| `peak_slots` | ceiling of 198/s × 0.2 s | 40 slots |
| `peak_slots_with_headroom` | ceiling of 39.6 ÷ 0.8 | 50 slots |
| `daily_jobs` | 80/s × 86,400 s | 6.912 million jobs/day |
| `broker_replicated_storage` | daily jobs × 2 kB × 2 days × 3 copies | 82.944 GB |
| `worker_delivery_volume` | 88/s × 2 kB × 86,400 s | 15.2064 GB/day |
| `primary_status_storage` | daily jobs × 1 kB × 7 days | 48.384 GB |

Durable broker sizing conservatively counts the full original-message
retention window. It excludes extra published envelopes, protocol overhead
and DLQ copies. The separate delivery-volume figure includes the same 10%
attempt amplification, counts bytes delivered to workers and does not
describe persisted storage. The status estimate excludes indexes, replicas
and report bodies. MB and kB are decimal.

At 0.25 s per attempt, the same pool sustains 128 attempts/s
(`slower_capacity`). The burst leaves 8,400 attempts of work
(`slower_backlog`), and the post-burst drain takes 210 s (`slower_drain`).
A 60-second broker dispatch interruption at the steady input accumulates
5,280 attempt equivalents (`outage_backlog`). It takes about 73.3 s to
drain after capacity returns (`outage_drain`). Burst overlap, effects of
jitter, backoff timing, lock contention and heavy-tailed handler durations
are outside these calculations. If sustained offered work meets or exceeds
processing capacity, the modeled backlog cannot drain.

## Interfaces and data model

| Interface | Contract |
| --- | --- |
| `POST /report-jobs` | Validate input identity, generation and report options. Require a tenant-scoped idempotency key. Return `202` with a job ID after committing the job and outbox intent. Return `409` when the same key changes the request fingerprint. |
| `GET /report-jobs/{id}` | Return committed state, result reference if complete, or a coarse terminal-failure reason. Authorization binds the ID to the requesting tenant. |
| Dispatch envelope | Carry schema version, tenant ID, job ID and outbox event ID. The worker retrieves authorized input from the recorded job. User-supplied arbitrary URLs never enter the envelope. |
| Worker receive and acknowledge | The broker issues a renewable receipt with bounded visibility. Acknowledge after observing a durably committed terminal state, or defer to retry policy. |
| Operator redrive | For authorized remediation, schedule a new linked job with its own audited key. Preserve the prior terminal result and failure record. |

`Job` holds tenant, ID, fingerprint, input generation, schema version, state,
timestamp, cumulative attempt count, lease generation and terminal reason.
`OutboxEvent` carries a durable dispatch intent or terminal diagnostic keyed
by job and event generation. `Report` uses a unique tenant-and-job key and
stores a small result and its content digest. Report publication and the job
success state share a relational transaction. Normal diagnostic logs use
IDs and bounded reason codes rather than raw inputs.

## Architecture and flows

```mermaid
flowchart LR
    P["Authorized producer"] -->|"TLS accept and status"| A["Tenant job API"]
    A -->|"Job and outbox transaction"| D["Metadata SQL quorum"]
    D -->|"Committed dispatch intents"| R["Outbox relay"]
    R -->|"Durable publication"| Q["Three-zone broker"]
    Q -->|"At-least-once delivery"| W["Bounded worker pool"]
    W -->|"Verify referenced generation"| I["Tenant input catalog"]
    W -->|"Lease claim and terminal transaction"| D
    W -->|"Acknowledge terminal work"| Q
    R -->|"Dispatch terminal diagnostics"| L["Restricted dead-letter lane"]
    O["Authorized operator"] -->|"Inspect and redrive"| L
```

Producer access ends at the job API. The relay publishes committed dispatch
intents to the broker. Workers retrieve a verified input through their own
restricted identity, store a result, and then acknowledge delivery. Terminal
diagnostic records reach an operator through a separate restricted lane.

```mermaid
sequenceDiagram
    participant P as Producer
    participant A as Job API
    participant D as SQL metadata
    participant R as Outbox relay
    participant B as Broker
    participant W as Worker
    P->>A: Submit job with idempotency key
    A->>D: Commit job and dispatch intent
    D-->>A: Durable commit
    A-->>P: Accepted with stable job ID
    R->>D: Read unpublished dispatch intent
    R->>B: Publish envelope and await durable acknowledgment
    R->>D: Mark dispatched
    B->>W: Deliver envelope and lease
    W->>D: Claim current attempt generation
    W->>D: Commit unique report and success state
    W->>B: Acknowledge terminal execution
```

A relay crash after broker publication but before marking completion can
produce another envelope. Both carry the same job ID. Report status is
readable from the metadata leader after the accepting transaction. Broker
eventual progress is separate from that authoritative status.

## Consistency and scaling

There is no global completion order. Jobs use independent input generations,
so brokers can partition by job ID while the dispatcher applies per-tenant
concurrency quotas. Multiple workers can observe the same job, but a short SQL
claim sets a new lease generation only when the preceding claim is expired.
The commit checks that generation and atomically inserts the unique report,
sets terminal status and ends the claim. An expired worker cannot commit a
stale generation. A duplicate after terminal publication reads the committed
state and acknowledges without publishing another report.

Choose a 20-second initial broker visibility interval and renew it only while
processing under a bounded worker deadline. Use server-side expiry on job
claims to avoid conflicting client clocks. Align the application claim and
broker renewal windows so a retry can safely claim an expired job. Do not
acknowledge a non-terminal duplicate merely because a different worker has
a valid claim. Defer that delivery so loss of the current worker can still
recover.

The small report and job tables can shard by tenant if measured SQL work
requires it, keeping a job's status, uniqueness, result, outbox and claim on
the same shard. A tenant can saturate its assigned lane, so schedule each
tenant with a quota as well as an overall cap. An optional short-lived cache
may help display non-authoritative progress, but strict read-after-accept and
authorization use the metadata leader. The model assumes no caching.

## Failure and recovery

| Trigger | User-visible symptom and risk | Recovery, detection and remaining exposure |
| --- | --- | --- |
| Producer times out after acceptance | The producer is unsure whether the job exists. Unrestricted retry could create repeated jobs. | Retry the same key and request body, or return the original result from the intake transaction. Measure conflicting submission and duplicate-request rates. |
| Relay loses broker acknowledgment | A job can appear queued while a duplicate envelope is delivered. | Retry the same dispatch intent. Deduplicate effects in the job/result transaction. Alert on age of undispatched intents. |
| Worker disappears before commit | The job remains leased until expiry; completed compute may be wasted. | Expiry makes work eligible again. The new lease generation prevents stale commits. Watch lease age, redelivery and claim-failure rates. |
| Worker disappears after commit | A successful job may be delivered again. | Duplicate delivery observes the terminal state and acknowledges without another result. Monitor this case separately from failed execution. |
| Repeated deterministic failure | Unbounded retry displaces healthy work. | Record capped attempts at the job, retry transient failures with bounded exponential delay and jitter, and commit a terminal failure plus diagnostic outbox event. Alert on dead-letter age. |
| Broker cannot dispatch | Accepted intents accumulate in SQL until admission thresholds, after which the API returns `429` or `503` with retry guidance. | Restore quorum and meter replay to avoid a new burst. A 60-second interruption creates 5,280 attempt equivalents under the base load. The model then allows roughly 73.3 seconds of drain time. |
| Metadata quorum unavailable | Intake cannot promise acceptance. A worker cannot publish authoritative results. | Fail acceptance with `503` and leave dispatch acknowledgments pending when status cannot be checked. Restore quorum and replay retained intents. Alert on status errors, undispatched age and uncommitted retries. |
| One broker zone is lost | Latency may rise while a quorum can remain available. | Reassign broker leadership and rebuild the missing replica. The intended RPO for accepted job intents is zero during one-zone loss with the SQL quorum durable. Total regional loss is outside that claim. |

Set a hypothetical dispatch restoration objective of 60 seconds under the
modeled single-broker interruption. Dispatch recovery precedes clearing the
backlog. Neither requires claiming an experimentally measured RTO. Preserve
status and idempotency records for seven days, beyond the ordinary replay window,
and reconcile overdue non-terminal jobs before any replay when retention
limits have elapsed.

## Security and privacy

All paths use synthetic job and tenant identifiers. Enforce tenant checks on
submission, status and input reads. Intake credentials authorize dispatch
intent but do not grant worker permissions. Restrict publish, receive,
report-write and redrive identities separately. TLS and encrypted stores
reduce transport and storage exposures. Rotate secrets through their
management boundary and test that rotation is visible in the relevant
operational checks.

Limit accepted envelope size, worker time and per-tenant backlog so bad inputs
cannot monopolize slots. Validate schema version and tenant ownership instead of
dereferencing caller-controlled URLs. Dead letters carry diagnostic codes,
bounded IDs and failure generation. Do not log full inputs, secrets or
user-supplied error text. Age out status during the seven-day live window and
coordinate diagnostic retention with the documented replay and backup policy.

## Operations and cost

Monitor arrival and acceptance rates, completion throughput, oldest ready age,
age of unpublished outbox intents, attempts per job, in-flight jobs, terminal
failure count and queue wait percentiles. Use a high watermark on oldest
ready age to drive scale-up and shedding. Track measured processing time before
raising pool size, since an overloaded SQL dependency can make each attempt
slower as worker concurrency increases. Recover cold workers gradually so a
replay does not flood the dependency or block newer tenants.

The 30-day model reserves 32 worker slots continuously. At a hypothetical
0.00002 USD per slot-second, the modeled worker cost is
`32 × 30 × 86,400 × 0.00002 = 1,658.88 USD` (`worker_period_cost`).
Treat broker replication and operations, database, network, result bytes,
monitoring and on-call response as separate cost terms. Reserve enough slots
for steady work and scale on sustained backlog, or reserve 50 for peak
headroom at 2,592 USD for the same period (`peak_worker_period_cost`).
The model prices no vendor service.

## Alternatives and decisions

A database-only queue would remove the relay and broker and may suffice
at a smaller volume. Frequent claiming and retry scans would compete with
status and active transactions. Broker-only acceptance would need a separate
strategy for authoritative status and atomic idempotent publication. A
durable outbox plus broker smooths producer bursts with extra storage and
operational work. See the [delivery ADR](../../docs/adr/0003-queue.md).

## Verification and limitations

Run `python -B -m studies calculate queue` to reproduce the sizing table and
`python -B -m studies validate` for the casebook checks. If steady arrival
increases to 150 jobs/s with other baseline inputs fixed, the capacity
constraint rejects it because 165 attempts/s cannot drain at 160 attempts/s.
Neither arithmetic nor diagram validation demonstrates delivery behavior in a
real broker, SQL engine, network or deployment. Test lease races, persistence,
duplicates, tail latency, service distribution and the end-to-end redrive
policy before using this design in practice.
[Shared sizing method](../../docs/SIZING_METHODOLOGY.md)

## Design review

- In three minutes, explain why a successful response can precede broker
  publication and what happens if the relay times out.
- Show how a worker crash after committing changes the delivery count and why
  the committed result still has one logical identity.
- Derive the number of slots needed to sustain the modeled burst with 20%
  capacity unoccupied.
- Which policy changes when handler runtime rises, retries become correlated
  or many tenants hand their first burst to a cold worker pool?

## References

- [Amazon SQS standard queue delivery semantics](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/standard-queues.html) as an example of at-least-once delivery and potential reordering.
- [Amazon SQS visibility timeout](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-visibility-timeout.html) as a reference for receive leases, redelivery and dead-letter handling.
