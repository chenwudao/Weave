---
name: weave-research-engineering
description: Reproducible experiment execution
---

# Reproducible experiment execution

Define the question, applicable inputs, environment and success criteria before execution. For a short, self-contained calculation with known inputs, combine computation, writing, and the needed verification in one command. Use its actual output as evidence. Register the completed run once, after that command succeeds, with measured metrics, actual logs, parameters and project-relative artifact paths. For long runs or uncertain inputs, record a planned or running experiment before execution and update the returned ID. Omit id when creating a new record. Place deliverables under outputs. Respect approval and permission boundaries, and report failures accurately.

On a sequence, use dependsOn for actual gates such as baseline completion before comparison. In a matrix, use category for the method or configuration and keep independent runs parallel. Use relatedIds for runs compared on the same metric where that link helps readers inspect the comparison.

Read relevant cards or run records when reusing, revising, or resolving a conflict in existing work. The fresh run receipt and its verified artifact are sufficient for a short standalone calculation. For the same run, check the configuration, data version, seed, metric units and status. Keep the registered run as the source for its logs, measurements and artifacts. Reference that run and retain a separate process draft only for distinct work such as a diagnostic step, an open discrepancy or a failed attempt with its own evidence. If a draft disagrees with verified metrics or run status, name the run, document the evidence and mark the discrepancy pending review before proposing any revision.
