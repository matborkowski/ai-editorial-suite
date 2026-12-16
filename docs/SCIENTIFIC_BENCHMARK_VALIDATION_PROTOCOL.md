# Scientific Benchmark – Single-Expert Validation Protocol v1.0

**Status** — The owner approved Variant B and the M08 rules. Reference review, experimental evaluation and independent validation remain pending.

## 1. Purpose and scope

### Owner decision of 2026-12-13 (Variant B)

The owner permits single-expert exploratory scoring before independent reference review and scientific validation. The owner must review every scientific reference and assess intra-reviewer consistency under Section 9. Reassess selected cases at least seven days after the first assessment without access to earlier decisions. Document and resolve all discrepancies before freezing the dataset. Freeze the benchmark, scoring rules and experimental configuration before test execution. Label all results **single-expert exploratory evaluation**. Claims of independently validated scientific performance require both independent reference review and independent scientific validation. This decision authorizes no live API calls.

### Scope of each activity

- **Technical verification** checks software behavior using synthetic fixtures, mocked providers and offline tests. The separate M001 smoke call demonstrated access and structured output only.
- **Single-expert reference review** assesses the scientific quality of all cases, labels, evidence and rationales before exploratory evaluation.
- **Single-expert exploratory evaluation** measures model behavior against the reviewed references. After execution the owner adjudicates each original finding against the excerpt and reference. Identify this adjudication as single-expert review.
- **Independent scientific validation** requires independent review of all references before formal independent scoring and independent scientific evaluation. Owner review, reassessment and exploratory results cannot fulfill these requirements.

Follow the [benchmark prerequisites](../scientific_benchmark/README.md#readiness-and-remaining-prerequisites) for the applicable evaluation. All privacy, security, budget and authorization controls remain in force. This protocol grants no deployment approval.

## 2. Benchmark structure

The starting dataset contains 60 synthetic English-language excerpts, with 20 development cases and 40 test cases. Each case has one source block with a case-local identifier. A separate reference specifies the target class and scientific rationale. The unit of review is the case.

## 3. Expert qualifications and responsibilities

AES is an individual project. The owner is the sole reviewing expert, holds a PhD in analytical chemistry and has experience in scientific research and peer review. The owner assesses the evidence, documents uncertainty and takes responsibility for each decision. AI tools may assist with documentation and technical infrastructure. They cannot approve scientific references.

## 4. Independence and prior exposure limitations

Record the owner's role in case design, prior access to excerpts, labels or model outputs, and the [AI-assisted review](../scientific_benchmark/REVIEW.md). Document unknown exposure and any limits on masking. Withholding earlier decisions cannot eliminate recall or establish independent blinding.

## 5. Reference annotation review procedure

1. Record the dataset version, split, case ID, reviewer and review date.
2. Read the excerpt alone. Record the apparent target, provisional class, evidence location, missing information and plausible alternative interpretations.
3. Inspect the proposed annotation and rationale. Compare them with the provisional judgment using Section 6. Explain any disagreement.
4. Verify that the adapted model input preserves the relevant content and source identifier without exposing the reference.
5. Record a provisional disposition and reasons. Preserve the original material and both review records separately.

## 6. Scientific acceptance criteria

| Criterion | Question for the reviewer |
|---|---|
| Scientific correctness | Are the facts, units, comparisons and methodological assumptions mutually consistent apart from any intended defect? |
| Reference class | Does the evidence support the assigned class under the definitions below? |
| Rationale | Does the reasoning connect the supplied evidence to the conclusion without assuming unreported facts? |
| Clarity | Can the target be distinguished from competing interpretations and unrelated issues? |
| Evidence availability | Can the reviewer locate the supporting observation or identify the assessed area and the specific information needed? |

Use `observed_issue` for a problem demonstrated by the excerpt. Use `missing_information` when relevant information is absent from the supplied material. This does not establish that a procedure was omitted. Use `no_issue` when the excerpt supports the absence of the target problem within the assessed scope. An unassessed target cannot be cleared.

## 7. Ambiguous cases and additional valid findings

Document competing interpretations, their supporting evidence and what would resolve the ambiguity. Keep unresolved cases open. Record distinct, justified findings outside the target separately. During model adjudication, preserve every original finding and distinguish additional valid issues from duplicate findings, false positives and target classification errors under the existing benchmark rules.

## 8. Acceptance, correction and exclusion of cases

- **Accept** when the criteria are met and discrepancies are resolved.
- **Correct** a documented scientific or annotation defect. Preserve the original, explain the change and review the revised material before acceptance.
- **Exclude** a case that cannot support a defensible assessment. Record the reason and impact on the split and class counts.

### M10 - Exclusion without replacement (option A, approved 2026-12-16)

If a defect cannot be corrected unambiguously and prevents a defensible
assessment, exclude the case before freezing. Preserve the original case
and ID in the review record. Do not replace it or move cases between splits.
Report original and retained counts by split and class. Use only retained
cases to plan runs and calculate scoring denominators. A missing or failed
run for a retained case is not a case exclusion.

The owner must approve and date each final disposition. Never change cases, labels or scoring rules to improve model results.

## 9. Intra-reviewer consistency assessment

Repeat the assessment at least seven days after the first assessment of each selected case. Use the same source version and criteria, with no access to earlier decisions, notes or proposed corrections. Save the second judgment before reopening the first.

Compare the class, rationale, evidence and disposition. Log every discrepancy, both judgments, the resolution, its scientific basis and the date. Resolve all discrepancies before freezing. Report the cases reassessed and the observed differences. Agreement measures consistency within one reviewer.

## 10. Development and test separation

Use development cases for refinement. Keep test reference review separate from development and optimization. Never use test cases or results to tune prompts, model selection, generation settings or evaluation criteria. Never send reference labels, `scientific_benchmark/ground_truth.json`, expected answers or reviewer notes to a provider.

## 11. Dataset freezing and SHA-256 integrity verification

After reconciliation, assign a dataset version and record the freeze date, code revision, protocol version, split membership and final counts. Compute SHA-256 over the exact bytes of each file separately. Store each repository-relative path and digest in a protected, versioned manifest.

- `scientific_benchmark/development_cases.json`
- `scientific_benchmark/test_cases.json`
- `scientific_benchmark/ground_truth.json`

Before test execution, link the frozen benchmark to the fixed scoring rules and experimental configuration. Record the evaluator and code versions, model, prompt, schema, generation settings, repetitions, cache policy and pricing assumptions.

Before evaluation, recompute every digest and verify membership against the manifest. Stop on any mismatch and document the investigation. Preserve the frozen version. Review and version any subsequent correction before reuse. A runner checkpoint digest of serialized cases cannot verify the reference file.

## 12. Documentation and reporting requirements

Keep review records, adjudication notes, checkpoints and generated reports private and outside version control. Report dispositions by split, corrections, exclusions, reassessment dates, discrepancies, exposure, deviations, integrity checks and outstanding decisions. State the independent review status separately.

For later experiments, link the manifest to the code, model identifiers, prompt and schema versions, generation settings, cache policy and pricing assumptions. Report invalid outputs, provider failures and unexecuted runs separately. Preserve documented denominators and undefined metrics. Treat repeated runs of a case as correlated.

### Approved M08 decisions for evaluator v0.4

These decisions govern subsequent model evaluation. They do not establish
that reference review or evaluation has taken place.

| Decision | Rule |
|---|---|
| M08-01 | Record `IN` as an inconclusive target outcome. Keep all three reference classes unchanged. |
| M08-02 | Preserve the original `assessment_status` from the checkpoint through review and evaluation. Reject changes during review. A completed record requires the original status. |
| M08-03 | Conditional specificity is TN / (TN + negative runs with false alarms). Exclude unresolved negatives. Multiple alarms in one negative run count once in this denominator. |
| M08-04 | A positive case without target detection reduces recall whether the outcome is a conclusive miss or IN. End-to-end recall also counts unusable and unexecuted positives as missed. Divide clean negatives by all planned negatives for the end-to-end negative rate. |
| M08-05 | Adjudicate every concrete finding, including those in `insufficient_information`. A target match determines the positive outcome. Any false alarm determines the negative outcome. Preserve classification penalties and distinguish additional valid issues from false alarms. |
| M08-06 | Report inconclusive assessments over completed runs, even when findings resolve the target. Count IN outcomes separately for positive and negative cases. Report invalid outputs, provider errors and unexecuted runs separately. |
| M08-07 | Treat `not_assessed` and `not_applicable` as inconclusive alongside `insufficient_information`. Without a target match on a positive case or a false alarm on a negative case, these statuses yield IN. |

Use the adjudicated outcome, including IN, for the outcome matrix and repeat
agreement. Preserve the [evaluator's denominator rules](../scientific_benchmark/README.md#outcomes-and-denominators)
and report undefined metrics as null.

### M09 — Declared source coverage (approved 2026-12-16, evaluator v0.5)

Compare declared assessed block IDs with all supplied block IDs for each
completed run. Record full, partial or no coverage separately from the
original assessment status. Preserve checkpoint responses unchanged.

Apply M08 to fully covered runs. With partial or absent coverage, retain
target matches and classification penalties on positives and any false
alarm on negatives. Otherwise assign IN. Count unresolved positives against
recall and exclude unresolved negatives from conditional specificity.
Keep finding-level penalties and all planned denominators unchanged.

Report counts by coverage level and the proportion of completed runs with
partial or absent coverage. Do not infer semantic completeness from block IDs.
A single-block fixture permits only full or absent declared coverage.

### M11 - Primary outcome (option A, approved 2026-12-16)

Recall is the primary outcome. Report the other recall estimates,
precision and F1 as secondary outcomes.

### M12 - End-to-end detection recall (option C, approved 2026-12-16)

Use the recall field of `target_detection_end_to_end` as the primary metric.
Divide positive runs with an adjudicated target match, including matches
with an incorrect class, by all planned positive runs after M10 exclusions.
Count each run at most once. Unresolved positives without a match, unusable
outputs, provider failures and unexecuted positives remain in the denominator
and contribute no detections. Report strict end-to-end recall separately.

The runner coordinates API calls. The evaluator scores adjudicated results.
The editor retains sole responsibility for editorial decisions.

### M13 - Case-level bootstrap (option C, approved 2026-12-16)

Report point estimates with 95% case-level bootstrap confidence intervals.
Within each evaluated split, sample retained case IDs with replacement,
drawing as many IDs as there are retained cases. For every draw, include
all planned runs of that case together, preserving repeated draws and
the M12 denominator rules. Recompute each metric for each resample.
Do not resample individual runs independently. Interpret intervals as
conditional on the empirical case mix of this synthetic benchmark.

### M14 - Bootstrap parameters (approved 2026-12-16)

Use 10,000 case-level resamples per split with seed 42. For each metric,
report the 2.5th and 97.5th percentiles as the 95% confidence interval.
Omit undefined estimates only from that metric's percentile calculation
and report their count out of 10,000. Do not redraw them. If none are
defined, report the interval as unavailable.

### M15 - Exploratory evaluation without thresholds (option A, approved 2026-12-16)

Report performance estimates and uncertainty without pass/fail thresholds
for this single-expert exploratory benchmark. Results do not establish
readiness for deployment. AES supports editorial review. The editor alone
decides how to act on findings and makes the manuscript decision.

## 13. Scientific limitations

Single-expert review cannot establish inter-reviewer agreement. Synthetic single-block excerpts cannot establish performance on full manuscripts, cross-block reasoning or real editorial submissions. Valid source locations alone cannot establish scientific correctness.

## 14. Completion criteria

**Owner decisions required before the relevant step**

- Before reassessment, specify coverage and selection of cases, including corrected cases.

Complete the single-expert review only after accounting for every case, completing the agreed reassessment, resolving discrepancies, verifying the freeze manifest and recording dated owner approval of the report. List any remaining evaluation decisions as pending. Report completion as **single-expert reference review**. Independent validation remains a separate requirement.
