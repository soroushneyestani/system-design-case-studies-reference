# Testing

Run `python -B -m studies validate` for fixture, coverage and local-link
checks. Run `python -B -m unittest discover -s tests -v` for independent
arithmetic, negative-input, CLI and document tests.

```sh
npm ci --ignore-scripts --no-audit --no-fund
npm run verify:diagrams
python -B scripts/verify.py
```

Mermaid parses the source of each diagram and rejects an invalid syntax
fixture. The parser verifies grammar and expected diagram types. Comparing
the arrows to the written architecture remains a design review activity.
The interpreter tests reject invalid dimensions, unexpected results and
impossible capacity or security assumptions. Feed tests include the modeled
origin budget and a monotonic payload-volume property.

Hosted CI runs the same verification on Windows and Ubuntu, with dependency
installation pinned by the npm lockfile. It validates archives from the
exact checkout SHA. The Ubuntu scanner checks the license, reports npm audit
status and scans reachable history with Gitleaks. Reporting records
observations at the checked revision.

An extracted source archive can run the numerical, document and syntax
checks with the listed toolchain. Building a new commit-bound ZIP requires a
Git checkout. None of these checks measure throughput, latency, recovery
time, production cost or security under real workload.
