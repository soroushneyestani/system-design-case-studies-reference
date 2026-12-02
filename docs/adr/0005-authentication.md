# Opaque browser sessions with authoritative revocation

Status: Accepted design decision.

## Context

Workshop staff use one first-party browser portal. A device revocation must
affect the next authorization after the identity authority acknowledges the
change. Workshop roles can change during a session. The design has one
writable identity authority in the home region, with a provisional peak of
1,340 transactions per second against a 1,600/s headroom budget. See the
[workload](../../case-studies/authentication/README.md#workload-and-sizing)
and [fixture](../../scenarios/authentication.json).

## Options

1. Use opaque session cookies and primary state checks.
2. Verify short-lived signed access tokens at resource services and rotate
   refresh credentials centrally.
3. Use a managed identity provider combined with first-party portal sessions.

Signed tokens shift work toward local verification but introduce a
permission and revocation lag for issued tokens unless each check consults
fresh state. Federation can transfer verifier and enrollment work, while
local role enforcement and local session revocation remain application
responsibilities.

## Decision

Issue random opaque browser sessions after password and registered
WebAuthn verification. Store the keyed handle digest and account epoch
in the authoritative identity dataset. Each new protected request checks
session and membership state at the primary. Route identity operations
and password verification through separate resource budgets. Use no positive
authorization cache across requests.

## Consequences

Acknowledged revocations apply to subsequent authorization decisions, but
do not retract decisions already granted. The design makes protected routes
unavailable during authority outages and briefly interrupts service during
fenced failover. Synchronous replication adds write cost to session issuance
and revocation. A single primary has a defined write and read ceiling.
The numerical model verifies only the stated capacity arithmetic.

## Revisit when

- Measured traffic approaches the transaction or replication-jitter budget.
- Mobile or third-party access requires a different token lifecycle.
- A new operating requirement favors offline verification or tolerates
  bounded staleness for low-risk endpoints.
- A federated identity system makes local password and factor operations
  disproportionate to the supported user population.

[Case study](../../case-studies/authentication/README.md)
