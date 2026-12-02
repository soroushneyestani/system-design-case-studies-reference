# 0001. Keep design documents and sizing fixtures reviewable

- Status: Accepted
- Decision date: 2026-12-02

The deliverable is five independent design studies. The feed scenario must
connect the demand, hit ratio, backend load, storage and cache decision with
reproducible values. Every study must record trade-offs, diagrams and failures.

Use Markdown and Mermaid for the case studies, JSON for assumptions and
expected results, and CPython 3.13 for the calculator and unittest suite.
The calculator uses standard-library exact arithmetic and normalized units.
Keep Node.js 24.19.0 and npm 11.17.0 in the verification toolchain for
Mermaid 12.4.1 parsing and its DOM support from jsdom 31.0.1. Install the
lockfile as development dependencies with scripts disabled. The arithmetic
tool works without Node.js. Verify both tools on Windows and Ubuntu.

A spreadsheet makes hand exploration convenient. Versioned fixtures with
executable formulas make changes reviewable and produce comparable output
across runners. Modeling five live systems would introduce dependencies
and operating costs without proving those architectures at the proposed
scale. Keep observed evidence to exact arithmetic, document checks and
diagram parsing. Treat latency, durability, RPO, RTO, failure outcomes
and spending as assumptions or objectives pending implementation evidence.
Revisit the modeling scope if a proposed decision requires a measured
component prototype.

[System Design Primer](https://github.com/donnemartin/system-design-primer)
provides a reference for structuring design interviews and comparing design
options. This casebook uses its own fictional problem settings, traceable
formulas and failure matrices. It imports no Primer exercises, diagrams,
implementation or Anki cards. The original source candidate uses MIT.
