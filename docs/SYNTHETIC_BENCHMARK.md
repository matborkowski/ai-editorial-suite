# Synthetic benchmark v0.1

This is a small, deliberately constructed deterministic regression corpus,
not an independent scientific performance benchmark. All text and results
are fictional. The expected rule identifiers are manually specified before
running the pipeline in `examples/generate_benchmark.py`.

| Case | Expected deterministic findings | Scientific evaluation |
| --- | --- | --- |
| 01 clean | None | Not assessed |
| 02 missing sections | COMP-006-DISCUSSION, COMP-006-FUNDING, COMP-006-CONFLICTS_OF_INTEREST | Not assessed |
| 03 formal requirements | COMP-003, FORM-001, FORM-002, FORM-004 | Not assessed |
| 04 table/figure errors | CONS-001-3, CONS-003, CONS-005-2, CONS-006-1 | Not assessed |
| 05 scientific errors | None | Three seeded scientific issues; not assessed |
| 06 complex structure | COMP-006-FUNDING, CONS-007-2 | Not assessed |

Case 05 seeds pseudoreplication, incorrect interpretation of a p-value,
and unsupported generalization. Zero deterministic findings must not be
interpreted as scientific validity. Case 06 uses an inline abstract,
numbered nested headings, a combined results/discussion section and a
table with no reference. Case 04 tests textual figure references, not
actual image analysis.

Generate the documents locally from the repository root:

```powershell
python -m examples.generate_benchmark
python -m pytest -q tests/test_synthetic_benchmark.py
python main_editorial.py --path samples/benchmark/04_table_figure_errors.docx --classification synthetic
```

Files are generated in the ignored `samples/benchmark/` directory.
The generator refuses to replace existing files; use a different
`--output-dir` to repeat generation. Tests generate their own temporary
copies and do not require network access or API credentials.

The fixed expectations apply to the bundled fictional journal profile
and current deterministic rules. Changes to the profile or rules require
review of the expected annotations, not automatic regeneration from
observed findings. Future evaluation needs diverse documents, independently
annotated issues, explicit matching criteria and held-out examples.
No confidential documents or reports should be committed.

## Deterministic evaluation

```powershell
python -m examples.evaluate_benchmark
```

The evaluator generates a fresh corpus in a temporary directory, invokes
the authorized demo pipeline, and emits JSON with per-case matches,
unexpected findings, missed findings and micro-averaged metrics. It does
not accept user-supplied documents, persist reports or call external APIs.

Matching is exact by finding identifier within each document. The same
identifier in two documents counts twice. All returned findings, including
informational findings, participate in this strict regression comparison.
TP, FP and FN are respectively the intersection, observed-only and
expected-only identifiers. Precision = TP/(TP+FP), recall = TP/(TP+FN),
and F1 = 2TP/(2TP+FP+FN). Undefined ratios are JSON null. True negatives,
accuracy and specificity are not defined because there is no enumerated
universe of negative findings. Overall metrics use summed counts, not
averages of per-document ratios.

Expected baseline: TP=13, FP=0, FN=0. Case 05's three scientific issues
are explicitly outside the deterministic denominator. Matching IDs does
not validate scientific correctness, severity, evidence or recommendations.
The companion regression tests verify evidence status separately.

Exit status: 0 = exact match, 1 = any FP or FN, 2 = evaluation failure
(no partial metrics). The output includes engine version and journal
profile digest. Perfect results on this small designed corpus establish
regression agreement only, not generalizable precision or recall.

## Manual UI acceptance test

On 2026-12-05, the owner supplied screenshots of all six upload cases
at commit `11ff9c7`. The observed finding counts were 0, 3, 4, 4, 0, 2,
matching the expected aggregate counts, with human verification required.
Scope, methodology and statistics were not assessed in every case.
This verifies the manual upload/display path on the owner's Windows
installation, not the scientific accuracy or security of the application.
