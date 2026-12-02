# Workshop Maintenance Sessions

A fictional network of equipment workshops needs a browser portal for
maintenance schedules and approvals. A person may access multiple workshops
under different roles. A supervisor must be able to revoke a device session
without forcing every technician to sign out. Shift changes concentrate
password verification even when request volume rises only modestly.

The design uses an opaque browser session, a bounded password-verification
pool, and a single authority for account state. The problem is deciding how
much availability to trade for prompt revocation and dependable authorization.

## Requirements and scope

- Invite technicians through an approved workshop administrator, activate an
  account, and enroll a WebAuthn authenticator. Sign-in requires a password
  and that registered factor. A valid session must never bypass tenant and
  action checks on the target resource.
- Show active sessions with user-chosen device labels. Revoke one session or
  sign out all others. Require recent verified factors for identity changes
  and high-impact approvals. Recovery requires separate staff authorization
  and revokes existing sessions.
- Target p95 latency of 110 ms for eligible protected reads and 400 ms for
  one server-side sign-in step during the modeled peak, excluding browser
  network variability and human factor entry. Target 99.9% monthly
  availability for protected reads within the home region. These are design
  objectives.
- Authorization after an acknowledged revocation must see the current
  authority. Actions already authorized or completed may finish. An outage
  at the session authority must produce an explicit unavailable response.
- Scope is a first-party browser portal in one home region. Third-party
  federation, mobile OAuth flows, cross-region active-active writes,
  enterprise identity proofing, and production compliance are out of scope.

## Workload and sizing

The numbers below describe a synthetic workshop network. Versioned inputs and
exact formulas are in [the scenario fixture](../../scenarios/authentication.json).
Storage values use decimal MB unless explicitly marked MiB.

| Input | Assumption |
| --- | ---: |
| Registered accounts; live sessions | 180,000; 96,000 |
| Logical bytes per account with membership and credential data; per live session | 1,400; 512 |
| Protected checks per second, average and peak | 220; 1,100 |
| Sign-in attempts per second, average and peak | 4; 80 |
| Mean hash time; memory per occupied hash slot | 125 ms; 64 MiB |
| Hash pool utilization target; slots per node | 65%; 8 |
| Database transactions per login; sustainable primary transaction rate assumed | 3; 2,000/s |
| Zones; failure scenario | Three; one zone lost |

| Output | Derivation | Estimate |
| --- | --- | ---: |
| `daily_protected_requests` | 220 × 86,400 | 19,008,000/day |
| `daily_login_attempts` | 4 × 86,400 | 345,600/day |
| `logical_auth_storage` | 180,000 × 1,400 + 96,000 × 512 bytes | 301.152 MB |
| `physical_auth_storage` | 301.152 MB × 3 copies | 903.456 MB |
| `needed_hash_slots` | ceil(80/s × 0.125 s ÷ 0.65) | 16 |
| `hash_pool_memory_per_node` | 8 × 67,108,864 bytes | 536.870912 MB, or 512 MiB |
| `peak_db_transactions` | 1,100/s + 3 × 80/s | 1,340/s |
| `target_db_transactions` | 2,000/s × 0.8 | 1,600/s |

Allocate one eight-slot worker node per zone. The 16 slots that survive a
zone outage budget 83.2 login attempts/s at the chosen occupancy target.
The cap applies to all password-verification work, including failed attempts.
At 160 login attempts/s the model needs 31 slots. Two nodes per zone would
leave 32 slots after losing a zone. Hash memory excludes the API, runtime,
and network buffers, and simultaneous hashes can contend for memory
bandwidth. The modeled service time is a starting point for measurement,
especially in the near-saturation failure case.

The transaction estimate gives three committed transactions to every sign-in
attempt to budget the account read, challenge issuance and session commit.
Factor enrollment, recovery, audit delivery, database indexes, write-ahead
log (WAL), and expired sessions are outside the base estimate. The 260/s
margin between 1,340/s and 1,600/s is provisional. It must absorb actual
maintenance and administrative traffic or trigger another sizing pass.

## Interfaces and data model

| Interface | Contract |
| --- | --- |
| `POST /accounts/activate` | Consume a permitted invitation and enroll credentials before enabling the account. |
| `POST /sessions/start` | Verify a password in the bounded pool and issue a one-time MFA challenge. Generic failure messages avoid exposing account state. |
| `POST /sessions/complete` | Verify the challenge and registered factor. Consume challenge and record a new session atomically, then issue a host-scoped cookie. |
| `GET /sessions` | List minimal device metadata for the current identity. Require a live session. |
| `DELETE /sessions/{sessionId}` | Revoke only a session belonging to the caller. An already revoked session leaves the same state. Require recent verification to revoke other devices. |
| `POST /sessions/revoke-others` | Require fresh factors. Revoke other sessions in one transaction. |
| Protected portal endpoints | Return `401` for expired or absent sessions, `403` for insufficient permission, or `503` if authoritative state is unavailable. Unauthorized requests never reach the domain operation. |

`Account(account_id, credential_version, session_epoch, status)` owns the
authentication lifecycle. `Membership(account_id, workshop_id, role, status)`
governs authorization. An account can belong to several workshops, so a client
workshop identifier never grants membership. `Credential(account_id, factor_id,
verifier_or_public_key, status)` stores a versioned password verifier or a
WebAuthn public key. Short-lived `Challenge` state records the account version,
expiry and consumption status. A `Session` row records the account, random
handle digest and key ID, sign-in time, idle and absolute expiries, session
epoch and revocation state. A separate public session identifier is exposed in
the list, never the cookie handle. Time-sensitive fields use server time.

A security audit event and an outbox row for notification are committed with
identity changes. Audit delivery can lag and its consumer deduplicates by
event identifier. Account recovery state has its own approval and expiration
records.

## Architecture and flows

```mermaid
flowchart LR
    Browser["Workshop browser"]
    subgraph Portal["Application boundary"]
        Gateway["Same-origin portal gateway"]
        Identity["Session and authorization service"]
        Hash["Bounded password verification pool"]
        Domain["Maintenance operations"]
        Audit["Audit delivery worker"]
    end
    subgraph Data["Restricted identity data boundary"]
        DB[("PostgreSQL primary")]
        Replicas[("Synchronous eligible standby and second standby")]
        Archive[("Encrypted recovery backups")]
        Keys["Managed key service"]
    end
    Browser -->|"HTTPS"| Gateway
    Gateway -->|"Check current session and permission"| Identity
    Identity -->|"Password verification work"| Hash
    Identity -->|"Read and commit state"| DB
    Identity -->|"Runtime key access"| Keys
    Gateway -->|"Authorized operation only"| Domain
    DB -->|"WAL replication"| Replicas
    DB -.->|"Backup and WAL archive"| Archive
    DB -.->|"Outbox and audit metadata"| Audit
```

The browser reaches only the portal gateway. The session service coordinates
bounded credential verification and authoritative session checks. The domain
service receives identity context from the gateway and checks the target
workshop before applying the operation. Replication, recovery storage and
outbox delivery are separate paths behind the identity data boundary.

```mermaid
sequenceDiagram
    participant B as Browser
    participant G as Portal gateway
    participant I as Session service
    participant H as Hash worker
    participant D as Identity primary
    B->>G: Start sign-in
    G->>I: Forward allowed request
    I->>D: Read current verifier and account version
    I->>H: Verify password within pool limit
    H-->>I: Verification outcome
    I->>D: Record short lived one time challenge
    I-->>G: Return a WebAuthn challenge
    G-->>B: Request registered WebAuthn factor
    B->>G: Complete challenge
    G->>I: Validate factor response
    I->>D: Check version and consume challenge in session transaction
    D-->>I: Commit acknowledged
    I-->>G: Return new opaque session state
    G-->>B: Issue new opaque session cookie
    B->>G: Request workshop schedule
    G->>I: Check session and workshop membership
    I->>D: Read authoritative account and session state
    I-->>G: Decision with workshop scoped identity
    G-->>B: Authorized response or explicit error
```

The MFA completion transaction checks that the account version still matches
the challenge before issuing a cookie. A password change or recovery that
commits in the meantime makes the challenge invalid. The browser request
later takes a separate authorization path using current membership and
session state.

## Consistency and scaling

One writer serves each identity dataset in the home region. The session
service checks validity, epoch and current membership against the primary
with a consistent view of the records. Session revocation marks the row.
Account-wide invalidation increments the epoch. Each new decision after an
acknowledged revocation reads the change. Operations authorized before that
commit may finish. For selected identity writes, compare the account version
again in the same commit that changes identity state.

One-time challenges and enrollment invitations use atomic consume operations.
An ambiguous response after authentication may leave an active session the
browser never received. Start a fresh challenge and expire the unused session
within the defined lifetime. Duplicate completion attempts cannot create a
second session from the same challenge. Revocation is idempotent.

Use the gateway and pool as stateless replicas. Keep password verification
separate from ordinary protected checks so a sign-in surge cannot starve the
session path. Session inactivity is 30 minutes and absolute lifetime is eight
hours. A protected request may extend inactivity within that absolute limit.
Coalesce activity writes to at most one extension per minute per session.
Apply an extension only if the session is still valid, within the same
primary transaction used for authorization. The transaction count stays
the same, but the capacity assumption must account for the added write cost.
Use authoritative expiry even if this means a user must sign in slightly
earlier than a strict last-activity clock would imply.

The authorization path has no cross-request positive cache. Public static
content can use a separate cache. Protected responses use `Cache-Control:
no-store`. Size the first deployment for one writable database. If transaction
pressure warrants partitioning, co-locate sessions and credentials with the
account. Cross-workshop membership updates would then need an explicit
transaction protocol or changed consistency promises. Review the design
first.

## Failure and recovery

| Trigger and signal | User-visible behavior | Risk and recovery |
| --- | --- | --- |
| Hash pool saturation, growing queue and rejected sign-ins | Bounded `503` with retry guidance on service saturation. Existing authorized traffic retains separate capacity. | No session is created for rejected attempts. Shed work promptly, and add workers after checking CPU and memory bandwidth. |
| Primary unavailable, health checks or authoritative reads fail | Protected routes and session mutations return `503`. Public assets still serve. | Freeze writes and fence the old primary. Promote a standby confirmed to hold the acknowledged WAL before reopening the authority. Never serve stale positive authorizations. |
| One zone lost, member and replication status drop | Brief interruption during fencing and promotion. Sign-ins continue only when two healthy zones and verified pool capacity remain. | Require acknowledged WAL on the promoted node. If that cannot be established, retain outage rather than promote stale permissions or sessions. |
| Enrollment or refresh of factors interrupted, repeated challenge failure | Restart the interrupted sign-in or enrollment. Recovery requires a separate authorized workflow. | Challenges expire and repeat completion cannot issue a second session. Record failures without storing credentials or factor secrets. |
| Key service unavailable, key-use errors rise | A process with a healthy, still-valid key lease can finish checks. Uninitialized or expired leases fail closed. | Limit cached key lifetime and rotate keys through the managed service. Use explicit invalidation for emergency key retirement. |
| Home-region loss, backup restore requires regional intervention | Portal remains unavailable while identity state and privileged accounts are reconciled. Everyone must sign in after recovery. | Restore encrypted base backup and archived WAL, fence the former authority, start with fresh session keys and invalidate prior sessions. Reconcile approval, credential and revocation gaps before reopening sensitive workflows. |

The one-zone design targets no loss of acknowledged identity records when a
standby with durable acknowledged WAL survives and the old writer is fenced.
The failover RTO objective is five minutes. Regional backup objectives are a
15-minute RPO and four-hour RTO, contingent on archive lag, verified restore
and identity reconciliation. They are separate from steady-state availability.
No failover or restore time was measured. PostgreSQL synchronous replication
is a mechanism for limiting committed-data loss, with write latency and
availability costs. [PostgreSQL synchronous replication](https://www.postgresql.org/docs/19/warm-standby.html#SYNCHRONOUS-REPLICATION)

## Security and privacy

Authentication establishes the account, session management carries that
identity across requests and authorization evaluates a specific role, tenant
and action. Require TLS to the gateway and authenticated restricted transport
to identity services. Grant the maintenance service no access to password
verifiers or raw session state. Database and backup access use separate
roles. Keys remain under a dedicated key-service role.

Use a maintained Argon2id implementation, unique salts and stored algorithm
parameters. The modeled memory cost needs production-hardware validation
and subject-matter review. Argon2id itself is not a guarantee of
credential protection. Use WebAuthn challenge verification tied to the
expected origin, relying party and registered key, with the appropriate
user-verification policy. Apply sign-in throttles before expensive work.
[RFC 9106](https://www.rfc-editor.org/rfc/rfc9106.html) ·
[W3C Web Authentication](https://www.w3.org/TR/webauthn-3/)

Issue a new cryptographically random session secret on successful
authentication. Store only a keyed digest of the handle, separate from the
server-supplied device ID. Use a host-only cookie with `Secure`, `HttpOnly`
and an explicit same-site policy. Validate origin and a session-bound CSRF
token for state changes. Rotate handles on reauthentication and privilege
changes. Never put session secrets in URLs, local storage, error reports or
telemetry. Short expiration and device revocation reduce exposure from a
lost device. A browser cookie remains bearer state, so compromise of the
browser can still expose authorized actions before revocation.
[NIST session management](https://pages.nist.gov/800-63-4/sp800-63b/session/)

Recovery requires independent workshop authorization and account-owner
notification. Enroll a new MFA factor only after completing recovery and
invalidate existing session epochs. Keep device labels minimal and optional.
Purge expired session data after its operational retention window. Limit
audit access, redact user secrets and keep audit retention independently
configurable for investigation and privacy duties.

## Operations and cost

Track protected-route p95 and error-budget burn separately from sign-in
latency and rate. Monitor hash pool occupancy and queue rejection,
transaction-pool wait, sync standby health, archive freshness, challenge
expiration, revocation processing and auth errors by coarse category.
Alert on sustained breach of the survivor hash cap or any promotion that
cannot confirm the acknowledged WAL position.

The 30-day model provisions three hash nodes at synthetic USD 180 each and
three database compute nodes at synthetic USD 150 each. It allocates 30 GB
per database copy at synthetic USD 0.12 per GB, plus 30 GB of backups at
USD 0.03 per GB. The fixture derives `db_provisioned_storage` as 90 GB and
`modeled_period_cost` as USD 1,001.70. These prices are invented budgeting
inputs. WAL growth, database write and transfer fees, diagnostics, key
service, labor and headroom outside the modeled nodes need separate budgeting.
If actual hash nodes use a larger instance class, replace both their unit
price and measured service time in the model.

## Alternatives and decisions

| Design | Benefit | Cost or trade-off |
| --- | --- | --- |
| Opaque stateful session and primary state check | Precise revocation visibility at the next new authorization check and little client state. | One primary dependency per protected request. Regional outages interrupt protected work. |
| Short-lived signed access tokens and rotating refresh credentials | A resource service can verify acceptable access claims locally and reduce primary read pressure. | Revocation and permission changes can lag for an already issued access token. Refresh replay detection, rotation, audience restrictions and key lifecycle raise operational cost. |
| Managed identity provider with a first-party portal session | Reduces ownership of password handling and factor enrollment. | Introduces provider availability and federation behavior. The application still owns workshop authorization and local session revocation. |

Choose the opaque first-party session for prompt revocation and the
single-region browser scope. The token comparison draws on OAuth security
practice. This case does not define an OAuth server or refresh protocol.
[Decision record](../../docs/adr/0005-authentication.md) ·
[OAuth security BCP](https://www.rfc-editor.org/rfc/rfc9700.html)

## Verification and limitations

Run `python -B -m studies calculate authentication` for the arithmetic
and `python -B -m studies validate` for documentation and scenario checks.
The fixture guards shorter idle than absolute lifetime, positive hash
capacity and provisioned transaction headroom. It explores the effect of
losing one zone and doubling the peak sign-in traffic.

The calculators verify units, equations and synthetic constraints. This
study supplies no authentication server, credentials, database failover test,
latency measurement or security certification. Validate platform crypto
parameters, backup recovery, slow-factor behavior, revocation semantics and
membership isolation before deployment.
[Sizing methodology](../../docs/SIZING_METHODOLOGY.md)

## Design review

1. Explain which writes must survive a zone outage to prevent permission
   rollback, and which read paths therefore have to wait for authority.
2. Derive the 16 slots and show where the hash pool fails under a double peak.
   Explain which service classes keep separate queues.
3. Consider a revocation that races a write already approved by the gateway.
   Which operation needs a fresh identity-state check in its commit path?
4. Sketch a federated option, including how the portal's session expires
   when upstream and downstream sessions have different lifetimes.
5. Estimate the checkpoint and restore work required before accepting
   administrative approvals after a regional loss.

## References

- [NIST SP 800-63B-4, session management](https://pages.nist.gov/800-63-4/sp800-63b/session/)
- [RFC 9106, Argon2](https://www.rfc-editor.org/rfc/rfc9106.html)
- [W3C Web Authentication Level 3](https://www.w3.org/TR/webauthn-3/)
- [RFC 9700, OAuth 2.0 Security Best Current Practice](https://www.rfc-editor.org/rfc/rfc9700.html)
- [PostgreSQL 19, synchronous replication](https://www.postgresql.org/docs/19/warm-standby.html#SYNCHRONOUS-REPLICATION)
