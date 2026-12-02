# 0003. Separate durable job acceptance from broker delivery

- Status: Accepted for the design study
- Study: [Calibration Report Work Queue](../../case-studies/queue/README.md)

## Context

The fictional queue registers tenant-scoped report jobs and makes their status
authoritative immediately after acceptance. At 198 offered attempts/s during a
burst, the base 32-slot pool can process 160/s. The design needs durable
acceptance, admission control and a retry boundary around the report result.

## Options

1. Keep jobs and worker scheduling in a single relational database.
2. Accept solely at a broker and materialize job metadata asynchronously.
3. Use a transactional outbox and a separate broker for at-least-once delivery.

## Decision

Choose the outbox and broker. Store the job and its dispatch intent in one
metadata transaction before acknowledging acceptance. Identify each job
durably across duplicate envelopes. Complete the job and publish the small
report in one transaction protected by a current lease generation and unique
job/report key. Acknowledge broker delivery after seeing a terminal result.

## Consequences

The broker absorbs a modeled two-minute burst and the fixed pool clears the
remaining 4,560 attempt equivalents in about 63 seconds after the burst.
Repeated work still consumes resources. At-least-once transport provides no
guarantee that an external effect happens once. The result uniqueness here
depends on the specified database transaction and immutable input references.
The relay adds another monitored component, and the admission gate must shed
load when broker outage threatens the bounded outbox.

A database-only design is simpler when claims and retries fit an available
capacity budget. Broker-only acceptance trades away immediate transactional
job status without another persistence protocol.

## Revisit when

If measured p95 queue delay exceeds the workload objective even after
backpressure tuning, reevaluate service-time tails before increasing
concurrency. If broker and relay incident cost dominates and measured SQL
scheduling fits the budget, compare the single-database option. Introducing
external side effects requires a new idempotency agreement with the sink and
end-to-end failure tests.
