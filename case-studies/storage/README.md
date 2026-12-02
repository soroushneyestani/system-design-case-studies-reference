# Survey Tile Object Store

A fictional land-survey cooperative retains image tiles from field instruments.
Operators upload tiles and later retrieve exact bytes for a specific survey
version. Immutable payloads keep retry, repair and retention decisions separate
from the mutable metadata that controls visibility.

## Requirements and scope

- Accept a tenant-scoped upload, verify its digest and expose a committed version
  for download. Support bounded direct uploads and multipart uploads with the
  same commit contract.
- Retrieve committed versions and their metadata. Allow a tenant administrator
  to retire a version, and expire live versions after 30 days.
- Sustain the modeled peak requests without relaxing the placement rule. Aim
  for 99.9% monthly availability on eligible downloads and a 200 ms p95
  time-to-first-byte in the home region under the normal placement model.
  Measure upload and download availability separately.
- Share the exact requested bytes. The study does not design collaborative
  editing, tile transforms, public serving, listing snapshots or a global write
  API. Single-region placement limits the failure domains discussed here.

## Workload and sizing

The [synthetic sizing input](../../scenarios/storage.json) assumes 20 committed
uploads and 100 full-body downloads per second on average, with peaks of
120 and 480 respectively. Payload size is 2 MB on average. 30 contiguous days
at the mean load represent the live horizon. Three copies occupy different
zones, and the provisioned tier targets 80% fill. Units are decimal.

| Model result | Derivation | Estimate |
| --- | --- | ---: |
| `daily_objects` | 20/s × 86,400 s | 1,728,000 tiles/day |
| `daily_growth` | daily objects × 2 MB | 3.456 TB/day |
| `retained_objects` | daily objects × 30 | 51.84 million tiles |
| `live_logical` | retained objects × 2 MB | 103.68 TB |
| `live_replicated` | logical bytes × 3 | 311.04 TB |
| `provisioned_capacity` | replicated bytes ÷ 0.8 | 388.8 TB |
| `primary_metadata` | retained objects × 768 B | 39.81312 GB |
| `peak_ingress` | 120/s × 2 MB | 240 MB/s |
| `peak_replica_writes` | 3 × peak ingress | 720 MB/s aggregate |
| `peak_cross_zone` | 2 × peak ingress | 480 MB/s |
| `peak_download` | 480/s × 2 MB | 960 MB/s |
| `external_egress` | 100/s × 2 MB × 25% × 86,400 s × 30 | 129.6 TB per 30 days |

Cross-zone traffic assumes that the ingest gateway is in the zone receiving the
first copy and sends directly to the other two zones. The 25% external share
describes the billing boundary, not a cache hit assumption. Peak bandwidth
estimates count each request as a full mean body and omit retry, TLS, staging,
repair and control traffic. Primary metadata excludes replicas and indexes.
An estimate for mean bytes cannot be used as a p95 payload estimate.

Increasing live retention to 45 days raises model provisioned capacity to
583.2 TB (`alternate_provisioned`). Losing a full replica set creates a
103.68 TB copy deficit at the steady workload. At an effective 150 MB/s the
payload alone takes eight days to copy (`replica_set_restore`). Repairing the
same set in one day requires at least 1,200 MB/s
(`required_repair_throughput`) before verification and competing traffic.
This gap rules out a one-day replica-recovery promise with the base budget.

## Interfaces and data model

| Operation | Contract |
| --- | --- |
| `POST /surveys/{survey}/tile-uploads` | Validate tenant access, declared length and SHA-256. A tenant-scoped idempotency key starts or returns a session for the same declaration. Return `409` on a conflicting declaration. |
| `PUT /tile-uploads/{upload}/parts/{sequence}` | Accept one bounded part for an active upload owned by the tenant with a per-part checksum. A retried part with the same checksum is safe. A conflicting checksum returns `409`. One part can represent a small tile. |
| `POST /tile-uploads/{upload}/commit` | Accept a finalized part manifest. Return a committed version and digest after all checks and durable writes. A retry or a status lookup resolves an ambiguous timeout. |
| `GET /surveys/{survey}/tiles/{tile}/versions/{version}` | Resolve authorization and active version from metadata. Stream a readable replica with the committed digest in response metadata. Return `404` for unknown or inaccessible versions. |
| `DELETE /surveys/{survey}/tiles/{tile}/versions/{version}` | Tombstone the generation in metadata. Return `204` once invisible to new reads. Background purging covers physical bytes. |

`Upload` stores tenant and survey identifiers, upload ID, declared length and
digest, bound idempotency key, state, expiry and part manifest. A uniqueness
constraint on the tenant and key provides a retry boundary. `TileVersion`
stores the immutable generation ID, owning tenant and survey, logical tile key,
length, digest, placement IDs, state and expiry. `PurgeTask` records a
tombstoned generation and deletion progress per copy. Staged data uses an
upload-specific prefix. Committed data uses a generation-specific prefix and
retains no user-supplied path. The result of a successful commit is recorded in
the upload row in the same metadata transaction as its version.

## Architecture and flows

```mermaid
flowchart LR
    U["Field instrument or reader"] -->|"TLS upload and download"| A["Tenant gateway"]
    A -->|"Authorized lifecycle reads and commits"| M["Metadata SQL quorum"]
    A -->|"Streaming verified bytes"| Z1["Blob zone A"]
    A -->|"Second durable copy"| Z2["Blob zone B"]
    A -->|"Third durable copy"| Z3["Blob zone C"]
    M -->|"Repair and purge work"| W["Restricted background worker"]
    W -->|"Verify, repair, and purge"| Z1
    W -->|"Verify, repair, and purge"| Z2
    W -->|"Verify, repair, and purge"| Z3
    M -->|"Consistent snapshot manifest"| B["Isolated backup inventory"]
    W -->|"Backup bytes with independent credentials"| B
```

In the diagram, external callers cross the gateway trust boundary. The gateway
commits version metadata after the registry of copy confirmations is complete.
Background identities handle repair and purge. The backup inventory uses
separate access and retention controls.

```mermaid
sequenceDiagram
    participant C as Survey client
    participant G as Tenant gateway
    participant S as Blob replicas
    participant D as Metadata quorum
    C->>G: Start and upload parts
    G->>D: Persist active upload and declaration
    G->>S: Stage parts with digest validation
    C->>G: Commit ordered manifest
    G->>S: Verify assembled bytes and write three zone copies
    alt Every required copy is durable
        S-->>G: Placement confirmations
        G->>D: Commit version and upload result atomically
        D-->>G: Transaction committed
        G-->>C: Return committed version and digest
    else A required copy is unavailable
        G-->>C: Return retryable unavailable status
    end
```

The gateway can retry the same content-addressed part within an upload. During
commit it verifies full length and digest while streaming parts in order.
It serializes finalization per upload, and conditional writes reject a change
to already confirmed content. If the gateway loses its response after the SQL
commit, the next request returns the stored result.

## Consistency and scaling

Version visibility, commit and deletion go through linearizable operations on
the metadata leader. Bulk object placement uses immutable versions. A new
version becomes available after three durable copies and the metadata commit.
A tombstone hides the version for new reads. Streams that already resolved
authorization may finish. Cleanup waits for a bounded stream lease and observes
the generation so a delayed cleanup cannot delete an unrelated version.

Shard metadata by a hash of tenant and survey once a single SQL quorum becomes
the bottleneck. Route upload and version metadata to the same shard. Detect
per-tenant hot partitions before applying that split, since one survey can
dominate a shard. Notice impact of capacity and streaming concurrency, even
when request counts appear modest. A byte cache keyed by immutable generation
may help repeat reads. Access and tombstone checks stay on the metadata path,
so a cached body cannot independently authorize a read. The model omits cache
benefits.

## Failure and recovery

| Trigger | User-visible symptom and risk | Recovery, detection and remaining exposure |
| --- | --- | --- |
| Partial upload or lost commit response | An incomplete upload is invisible. The client may be uncertain whether finalization succeeded. | Retry the same key and manifest or read the recorded result. Reclaim expired staging entries after a reconciliation grace period. Alert on staging age and stalled commits. |
| Disk or node loss | A healthy committed replica can still serve reads. Repair runs with a reduced copy count. | Quarantine damaged placements and restore a verified copy to a healthy node within the missing zone. Alert on under-replicated bytes. Another failure during repair can exhaust copies. |
| Checksum mismatch on a stored copy | The affected read must fail or retry another copy. A bad copy must never be treated as repair input. | Compare with trusted metadata before using a replica for repair. Replace the corrupt copy from a verified one and record the digest mismatch. Common-mode corruption may invalidate every live copy. |
| One zone unavailable | New commits stop while a planned copy is unavailable. Reads continue where the remaining metadata quorum, permissions and replicas are reachable. | Fail commit with a bounded retry delay, preserve eligible staging and restore the missing placement. Alert on zone availability and under-replicated age. Full replica-set repair can last eight days at the modeled rate. |
| Metadata quorum unavailable | New authorization and metadata checks fail. Stale metadata could expose deleted or revoked data. | Reject new operations with `503`. Recover the quorum, or use an audited metadata restore and reconcile objects before enabling reads. Track election changes and error rate. |
| Accidental deletion or regional loss | Live replication propagates the deletion or shares a region failure. Recovery risks losing post-snapshot writes. | Restore from the last verified independent backup manifest and its associated bytes. Snapshot daily so a one-day RPO is a recovery target conditional on backup completion and verification. Exercise a restore to set a defensible RTO. |

The copy-count objective covers selected node and zone failures. Backups protect
against selected logical and region failures with a separate administrative
boundary. Replication, recoverability from retained backups and request
availability have different metrics. The model establishes no durability
percentage.

## Security and privacy

Authenticate producers and readers before granting tenant-scoped permissions.
Use bounded request sizes, per-tenant admission limits, TLS, encrypted storage
and controlled key rotation. Do not rely on an object name to authorize an
operation. The gateway is the only external data path. Grant workers narrowly
scoped repair, deletion or backup permissions and trace each action with a
tenant and generation without logging payloads or credentials.

Threats in this fictional design include cross-tenant access, checksum
mismatches, excess uploads and abuse of purge privileges. Authorization,
server-calculated digests, admission thresholds and audited work scopes address
these separately. A configured backup retention can outlast live deletion.
Document both lifecycles to the data owner and record a restore policy that
respects tombstones. This study assumes synthetic data and does not provide
regulatory retention advice.

## Operations and cost

Observe upload start versus commit rate, checksum rejection rate, replica lag
and age, bytes staged, occupied TB, ingress and egress rates, and audit results
from restore drills. Throttle background repairs by bandwidth while preserving
headroom for live work. Raising the repair cap helps recovery time and can
degrade p95 latency if the network is shared. Know which objective takes
priority before a zone fails.

The model uses hypothetical unit prices per 30-day period. Provisioning
388,800 GB at 0.019 USD/GB gives 7,387.20 USD (`storage_cost`). Exporting
129,600 GB at 0.06 USD/GB gives 7,776 USD (`egress_cost`). The 15,163.20 USD
subtotal (`modeled_subtotal`) excludes compute, database, inter-zone traffic,
temporary parts, backup storage and restore requests, observability and staff.
Longer retention adds storage and rebuild pressure. A managed store can remove
some operational tasks and introduce service limits and egress premiums.

## Alternatives and decisions

Three full copies permit simple one-copy reads and repair from a verified
source. An illustrative six-data, three-parity stripe uses 9/6 the logical
bytes, or 155.52 TB raw (`coded_raw_capacity`), before shard padding or
staging. It increases reconstruction IO and operational complexity for small
objects. Equivalent zone-failure and repair objectives need separate
validation for the actual shard placement. Explore erasure coding
if long-lived cold data and measured repair behavior justify it. An async
third copy could preserve more write availability with a weaker placement
guarantee at acknowledgment time. See the [placement ADR](../../docs/adr/0002-storage.md).

## Verification and limitations

Run `python -B -m studies calculate storage` to reproduce the arithmetic and
`python -B -m studies validate` for the casebook checks. The sizing constraint
rejects a target fill of zero before provisioning. The fixture and architecture
illustrate a single design. There is no storage service deployment, measured
latency, measured durability, observed cloud spend or validated recovery time.
Verify sizing assumptions against request skew, staging overhead, capacity per
zone and an actual restore drill before applying the architecture.
[Shared sizing method](../../docs/SIZING_METHODOLOGY.md)

## Design review

- Explain the commit acknowledgment boundary in three minutes. Identify the
  operator who can diagnose an orphan left between blob writes and SQL commit.
- Derive the modeled egress cost and explain how a cache and a change to the
  number of external downloads affect that result differently.
- Which commitments can remain during a zone outage? Describe what it would
  cost to return to three copies within one day.
- At ten times the current workload, name the limiting resources that need
  separate sizing before choosing erasure coding or a new sharding policy.

## References

- [NIST SP 800-209, Security Guidelines for Storage Infrastructure](https://csrc.nist.gov/pubs/sp/800/209/final) for isolation, protection and restoration assurance.
- [Amazon S3 multipart upload overview](https://docs.aws.amazon.com/AmazonS3/latest/userguide/mpuoverview.html) for a reference multipart upload lifecycle. The interface and placement guarantees here belong to this fictional design.
