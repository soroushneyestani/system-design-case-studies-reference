# System Design Case Studies specification

Build a reviewable portfolio of five original designs, one each for storage,
queues, activity feeds, authentication and rate limiting. Each must define a
fictional workload, requirements, calculated sizing, an API and data model,
architecture and sequence diagrams, explicit invariants, failure handling,
security and privacy, operational cost, alternatives and design-review
questions. Document at least one decision per case.

The feed path is the required end-to-end verification example. Starting
from a versioned workload, derive request rates, retained storage and cache
miss load. Show how a different cache hit assumption or fan-out mix changes
the decision under stated capacity limits. Include a rejected inconsistent
or impossible scenario.

The CLI validates typed assumptions and expected formula results, then
checks corresponding documents, local cross-references, decisions and
diagram coverage. Independent tests cover formula math, bounds, negative
and structural cases. The full verifier uses Mermaid's parser, exercises
all five models and compares a source ZIP to the exact Git tree. Run the
same checks on Windows and Ubuntu for the public main branch and release tag.

Publishable documentation uses the standalone title. The designs use
fictional systems and costs and contain no operational credentials. Design
targets, estimates and failure policies are design evidence. Arithmetic
verification does not establish a deployed service's latency, correctness
under concurrency, durability or security.
