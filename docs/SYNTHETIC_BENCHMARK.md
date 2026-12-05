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
