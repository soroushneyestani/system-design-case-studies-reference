# System Design Case Studies

Five original designs for reviewing architecture under explicit workload,
reliability, consistency and cost constraints. Each study pairs its proposed
system with a sizing fixture, diagrams, failure analysis and a decision record.

| Study | Design question |
| --- | --- |
| [Survey Tile Object Store](case-studies/storage/README.md) | When is full-object replication worth its storage and repair cost? |
| [Calibration Report Work Queue](case-studies/queue/README.md) | Can workers absorb a burst and drain the backlog sustainably? |
| [Trailwork Activity Feed](case-studies/feed/README.md) | Where should a feed switch from materialized inboxes to read-time merges? |
| [Workshop Maintenance Sessions](case-studies/authentication/README.md) | What does rapid revocation cost when sessions are checked against shared state? |
| [Map Tile API Admission Control](case-studies/rate-limiting/README.md) | Which limits remain enforceable during a counter-store failure? |

## Reproduce the models

Run these commands from the source directory with CPython 3.13.

```sh
python -B -m studies calculate feed
python -B -m studies calculate feed --json
python -B -m studies validate
```

Full verification adds Node.js 24.19.0, npm 11.17.0 and the locked diagram
tooling.

```sh
npm ci --ignore-scripts --no-audit --no-fund
python -B scripts/verify.py
```

The numerical tool validates exact arithmetic, stated units and scenario
constraints. The full verifier also runs unit tests and parses the Mermaid
diagrams. The cases are proposals with synthetic workloads and illustrative
costs. The verified model results cover the stated assumptions. Real-system
capacity, failure recovery and security require separate evidence.

[Case-study index](docs/CASE_STUDY_INDEX.md) · [Documentation](docs/README.md) ·
[Persian learning guide](docs/LEARNING_FA.md) · [License](LICENSE)
