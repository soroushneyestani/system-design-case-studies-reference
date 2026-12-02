# Design-review rubric

Review a specific design revision and cite the work behind each assessment.
Use **supported**, **needs evidence** or **out of scope** for each dimension.
Separate what the author specified, what the calculator checked and what
would require an implemented prototype.

| Dimension | Evidence to examine |
| --- | --- |
| Requirements | Actors, use cases, exclusions and stated service objectives |
| Quantitative reasoning | Source inputs, units, retention, capacity decisions and sensitivity |
| Architecture | Interfaces, diagram edges, data ownership and request flow |
| Consistency | One invariant, the state that establishes it and behavior during a partition |
| Failure handling | Detection, user behavior, recovery sequence, retry limits and residual risk |
| Security and privacy | Trust boundary, minimum data scope, authorization and retention |
| Operations and cost | Dominant hypothetical cost, observable signals and response procedure |
| Trade-offs | Plausible alternatives, rejection reason and a measurable reconsideration trigger |
| Communication | Three-minute explanation with one quantified assumption and its weakest point |

Write a short defense before rereading the ADR. Identify the first bottleneck
under tenfold traffic and the change in requirements that would invalidate the
choice. Record notes with the design revision and reviewer role. A review of
the bundled material is AI-assisted project evidence. The repository makes no
claim of an external interview, independent human review or human score.
