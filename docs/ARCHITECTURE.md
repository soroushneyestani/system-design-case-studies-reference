# Repository architecture

The five case documents remain independently readable. Each owns a JSON
scenario, diagrams and one architecture decision record. The index connects
the case, fixture and decision. The tooling decision explains the choice of
Markdown, Mermaid and exact Python calculations.
[Tooling ADR](adr/0001-tooling-and-evidence.md) · [Study index](CASE_STUDY_INDEX.md)

The Python sizing layer normalizes inputs by scale and dimension. A restricted
expression interpreter reads previous names, integer constants, arithmetic and
bounded functions and evaluates scenario constraints. It does not evaluate
arbitrary Python code. The document layer checks inventories, required
sections, local references and diagram coverage. The Node verifier uses
Mermaid with an in-memory DOM to parse each diagram's grammar.

The verifier emits JSON traces and runs independent contract tests for the
models and document rules. Source packaging uses an explicit inventory, Git
blob bytes and a deterministic ZIP. The five case architectures are described
in the studies. The repository code supports verification of the casebook.
