# Verification guide

The casebook describes five proposed systems. Each scenario supplies workload
assumptions, units, formulas, constraints and expected sizing values. The
verification tools check those values and their supporting documents. Review the
formulas alongside the architecture and the stated failure boundaries.
[Case-study index](CASE_STUDY_INDEX.md)

## Reproduce the checks

Use CPython 3.13, Node.js 24.19.0 and npm 11.17.0 from the source directory. The
hosted workflow pins CPython 3.13.17. Mermaid 12.4.1 and jsdom 31.0.1 are pinned
by the npm lockfile.

```sh
npm ci --ignore-scripts --no-audit --no-fund
python -B -m studies calculate feed --json
python -B -m studies validate
python -B scripts/verify.py
```

The full verifier runs the tests, parses the Mermaid diagrams, rejects a
malformed diagram fixture, checks the installed diagram dependencies and
writes machine-readable sizing traces under `bin/verification/`. Use
`npm run verify:diagrams` to check only the diagram syntax. The hosted
workflow exercises the Windows and Ubuntu configurations, packages the exact
checkout, runs the history scan and checks the dependency advisory data.
[Testing instructions](TESTING.md)

## Compare the release with its source

Start with the versioned source ZIP and `SHA256SUMS.txt`. On Ubuntu, verify
the listed digest with `sha256sum -c SHA256SUMS.txt` in the download directory.
On Windows PowerShell, compare the digest from the following command with
that manifest.

```powershell
Get-FileHash -Algorithm SHA256 system-design-case-studies-v0.1.0-source.zip
```

To rebuild the ZIP from an exact Git checkout, pass the full commit ID from
`git rev-parse HEAD` to both packaging commands. The generated ZIP and its
checksum are written under `bin/release/v0.1.0/<commit-sha>/`.

```text
python -B scripts/release_source.py build <commit-sha>
python -B scripts/release_source.py verify <commit-sha>
```

The release attachments `PUBLIC_VERIFICATION.md` and `PUBLIC_VERIFICATION.json`
record the source commit, hosted run URLs, checks and archive digest. Review
those records for the verified release rather than inferring success from a
workflow definition.

## Interpret the results

Scenario outputs are analytical results under the stated assumptions.
Proposed capacity and recovery targets require separate evaluation before
use in a deployed system. The checks do not measure throughput, latency,
recovery time, availability, durability or operating cost. Mermaid parsing
checks syntax. A zero-finding scan is scoped to its files, tool and available
advisory data. No independent human design review is recorded.
[Design-review rubric](DESIGN_REVIEW_RUBRIC.md)
