# Case-study index

| Area | Study | Inputs and calculated outputs | Decision |
| --- | --- | --- | --- |
| Storage | [Survey Tile Object Store](../case-studies/storage/README.md) | [Storage fixture](../scenarios/storage.json) | [Storage ADR](adr/0002-storage.md) |
| Queues | [Calibration Report Work Queue](../case-studies/queue/README.md) | [Queue fixture](../scenarios/queue.json) | [Queue ADR](adr/0003-queue.md) |
| Feed | [Trailwork Activity Feed](../case-studies/feed/README.md) | [Feed fixture](../scenarios/feed.json) | [Feed ADR](adr/0004-feed.md) |
| Authentication | [Workshop Maintenance Sessions](../case-studies/authentication/README.md) | [Session fixture](../scenarios/authentication.json) | [Session ADR](adr/0005-authentication.md) |
| Rate limiting | [Map Tile API Admission Control](../case-studies/rate-limiting/README.md) | [Limiter fixture](../scenarios/rate-limiting.json) | [Admission ADR](adr/0006-rate-limiting.md) |

Start with Trailwork. Compare peak read load to the origin and inbox budgets.
Then review the constraint failures and the consistency guarantees. Use the
[review rubric](DESIGN_REVIEW_RUBRIC.md) to examine another case independently.
