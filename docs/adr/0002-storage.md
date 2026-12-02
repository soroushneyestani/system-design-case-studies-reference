# 0002. Commit survey tiles after verified zone placement

- Status: Accepted for the design study
- Study: [Survey Tile Object Store](../../case-studies/storage/README.md)

## Context

The design receives immutable survey tiles and lets clients resolve ambiguous
commit responses. The primary metadata path controls access and deletion.
At 30-day retention the fixture estimates 103.68 TB logical live data and
480 MB/s peak cross-zone ingest traffic. Eligible downloads should continue
through one zone loss where a metadata quorum survives.

## Options

1. Write three complete copies across zones before exposing a version.
2. Acknowledge after two copies and complete the third in the background.
3. Use erasure-coded stripes with metadata pointing to shard placements.

## Decision

Use the first option for the hot tier. Check each generation's full length and
digest and wait for durable placements in three zones. Linearize the visibility
decision with the metadata transaction. Retain the completed result by upload
session for compatible retry. Keep an independently controlled backup for
logical loss or regional disaster.

## Consequences

The replication factor gives 311.04 TB of stored bytes before overhead. The
provisioning model reserves capacity at a target fill of 80% for 388.8 TB.
Pay for the extra bytes and network traffic. A zone loss can keep existing
eligible reads available and pause commit acknowledgments. A missing blob
placement may lag the metadata transaction that retired a version, so purge
must honor the generation and stream leases.

Two-copy acknowledgment weakens the guarantee at acceptance. Erasure coding
increases placement, repair and read complexity that this small-object hot
tier has not validated. Neither option replaces the backup boundary.

## Revisit when

If prolonged write interruption violates the agreed availability objective,
measure the risk and cost of acknowledging a smaller replication quorum with
an explicit remaining-copy deadline. If cold retention grows, evaluate
erasure-code overhead across the actual fault domains and demonstrate its
repair time before deploying it. The model already shows that one-day repair
of a complete replica set needs at least 1,200 MB/s at the current footprint.
