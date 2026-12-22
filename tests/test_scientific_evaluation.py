import json
import runpy
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from scientific_benchmark import evaluation
from scientific_benchmark.evaluation import evaluate

TRUTH = [
    {"case_id": c, "split": "test", "expected_class": k, "human_verified": False}
    for c, k in [
        ("A", "observed_issue"),
        ("B", "missing_information"),
        ("C", "no_issue"),
    ]
]


def record(c, findings=(), status="completed", run=1, assessment=None):
    if status == "completed" and assessment is None:
        assessment = "issues_detected" if findings else "no_issues_detected"
    return {
        "assessment_status": assessment,
        "source_coverage": "full" if status == "completed" else None,
        "case_id": c,
        "run": run,
        "status": status,
        "schema_valid": True if status == "completed" else None,
        "source_locations_valid": True if status == "completed" else None,
        "fabricated_data": False if status == "completed" else None,
        "adjudicated": True,
        "findings": [{"kind": k, "outcome": o} for k, o in findings],
    }


class EvaluationTests(unittest.TestCase):
    def test_completed_requires_verified_locations(self):
        for value in (None, False, "missing"):
            row = record("A", [("observed_issue", "correct_detection")])
            if value == "missing":
                row.pop("source_locations_valid")
            else:
                row["source_locations_valid"] = value
            with self.assertRaisesRegex(ValueError, "location"):
                evaluate(TRUTH[:1], [row], repeats=1)

    def test_cluster_bootstrap(self):
        rows = [
            record("A", [("observed_issue", "correct_detection")]),
            record("A", status="provider_error", run=2),
            record("B", [("observed_issue", "incorrect_classification")]),
            record("B", status="not_run", run=2),
        ]
        report = evaluation.evaluate_with_bootstrap(TRUTH[:2], rows, repeats=2)
        b = report.pop("bootstrap")
        self.assertEqual(report, evaluate(TRUTH[:2], rows, repeats=2))
        self.assertEqual(b["replicates"], 10000)
        self.assertEqual(b["seed"], 42)
        intervals = b["intervals"]
        self.assertEqual(
            intervals["target_detection_end_to_end.recall"],
            dict(lower=0.5, upper=0.5, undefined=0),
        )
        self.assertEqual(
            intervals["target_strict_end_to_end.recall"],
            dict(lower=0, upper=0.5, undefined=0),
        )
        self.assertEqual(
            intervals["specificity_completed"],
            dict(lower=None, upper=None, undefined=10000),
        )
        self.assertEqual(
            b,
            evaluation.evaluate_with_bootstrap(TRUTH[:2][::-1], rows[::-1], repeats=2)[
                "bootstrap"
            ],
        )

    def test_bootstrap_undefined_by_metric(self):
        report = evaluation.evaluate_with_bootstrap(
            TRUTH[1:], [record("B"), record("C")], repeats=1
        )
        ci = report["bootstrap"]["intervals"]["target_detection_end_to_end.recall"]
        self.assertTrue(2300 < ci["undefined"] < 2700)
        self.assertEqual((ci["lower"], ci["upper"]), (0, 0))
        self.assertEqual(
            evaluation._interval([0, 1], 2), dict(lower=0.025, upper=0.975, undefined=0)
        )

    def test_incomplete_coverage_without_decisive_findings(self):
        for level in ("none", "partial"):
            rows = [dict(record(c), source_coverage=level) for c in "ABC"]
            report = evaluate(TRUTH, rows, repeats=1)
            self.assertEqual(report["counts"]["inconclusive_positive"], 2)
            self.assertEqual(report["counts"]["inconclusive_negative"], 1)
            self.assertIsNone(report["specificity_completed"])
            self.assertEqual(report["target_detection_completed"]["recall"], 0)
            self.assertEqual(report["incomplete_coverage_rate"], 1)
            self.assertEqual(report["inconclusive_assessment_rate"], 0)

    def test_partial_preserves_findings_and_class_penalty(self):
        rows = [
            record("A", [("observed_issue", "correct_detection")]),
            record("B", [("observed_issue", "incorrect_classification")]),
            record("C", [("observed_issue", "false_positive")]),
        ]
        report = evaluate(
            TRUTH, [dict(r, source_coverage="partial") for r in rows], repeats=1
        )
        self.assertEqual(report["specificity_completed"], 0)
        self.assertEqual(report["target_detection_completed"]["recall"], 1)
        self.assertEqual(report["target_strict_completed"]["recall"], 0.5)
        self.assertEqual(report["source_coverage_counts"]["partial"], 3)

    def test_invalid_coverage(self):
        row = record("A", [("observed_issue", "correct_detection")])
        del row["source_coverage"]
        for r in [row, *(dict(row, source_coverage=x) for x in (None, "bad", "none"))]:
            with self.assertRaises(ValueError):
                evaluate(TRUTH[:1], [r], repeats=1)

    def test_cli_writes_versioned_inconclusive_report(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            truth, records, output = (
                root / name for name in ("truth.json", "records.json", "report.json")
            )
            truth.write_text(json.dumps(TRUTH[2:]), encoding="utf-8")
            rows = [record("C", assessment="insufficient_information")]
            records.write_text(json.dumps(rows), encoding="utf-8")
            args = [
                evaluation.__file__,
                "--truth",
                str(truth),
                "--records",
                str(records),
                "--repeats",
                "1",
                "--output",
                str(output),
            ]
            with patch.object(sys, "argv", args):
                runpy.run_path(evaluation.__file__, run_name="__main__")
            report = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(report["evaluator_version"], "0.5")
            self.assertIsNone(report["specificity_completed"])
            self.assertEqual(report["counts"]["inconclusive_negative"], 1)

    def test_inconclusive_negative_is_never_clean(self):
        for status in ("insufficient_information", "not_assessed", "not_applicable"):
            with self.subTest(status=status):
                r = evaluate(TRUTH[2:], [record("C", assessment=status)], repeats=1)
                self.assertIsNone(r["specificity_completed"])
                self.assertEqual(r["clean_negative_rate_all_planned"], 0)
                self.assertEqual(r["counts"]["inconclusive_negative"], 1)
                self.assertEqual(r["target_outcome_matrix"][0]["outcome"], "IN")
                self.assertEqual(r["inconclusive_assessment_rate"], 1)

    def test_inconclusive_positive_and_conclusive_miss(self):
        r = evaluate(
            TRUTH[:2],
            [record("A", assessment="insufficient_information"), record("B")],
            repeats=1,
        )
        self.assertEqual(r["counts"]["inconclusive_positive"], 1)
        self.assertEqual(r["counts"]["missed_issue"], 1)
        self.assertEqual(r["target_detection_completed"]["fn"], 2)
        self.assertEqual(r["target_strict_end_to_end"]["recall"], 0)
        self.assertIsNone(r["clean_negative_rate_all_planned"])

    def test_inconclusive_findings_and_run_denominators(self):
        status = "insufficient_information"
        alarm = ("observed_issue", "false_positive")
        rs = [
            record("A", [("observed_issue", "correct_detection")], assessment=status),
            record("A", [alarm], run=2, assessment=status),
            record("A", status="provider_error", run=3),
            record(
                "B", [("observed_issue", "incorrect_classification")], assessment=status
            ),
            record("B", run=2),
            record("B", status="not_run", run=3),
            record("C", [alarm, alarm], assessment=status),
            record(
                "C",
                [("observed_issue", "additional_valid_issue")],
                run=2,
                assessment=status,
            ),
            record("C", run=3),
        ]
        r = evaluate(TRUTH, rs)
        self.assertEqual(r["specificity_completed"], 1 / 2)
        self.assertEqual(r["clean_negative_rate_all_planned"], 1 / 3)
        self.assertEqual(r["inconclusive_assessment_rate"], 5 / 7)
        self.assertEqual(r["counts"]["inconclusive_positive"], 1)
        self.assertEqual(r["counts"]["inconclusive_negative"], 1)
        self.assertEqual(r["counts"]["false_positive"], 3)
        self.assertEqual(r["counts"]["negative_false_alarm_runs"], 1)
        self.assertEqual(r["counts"]["additional_valid_issue"], 1)
        self.assertEqual(r["target_detection_completed"]["recall"], 2 / 4)
        self.assertEqual(r["target_detection_end_to_end"]["recall"], 2 / 6)
        self.assertEqual(r["target_strict_end_to_end"]["recall"], 1 / 6)
        self.assertEqual(r["target_strict_completed"]["fp"], 4)

    def test_repeat_inconclusive(self):
        rs = [record("C", run=i, assessment="not_assessed") for i in (1, 2)]
        self.assertEqual(
            evaluate(TRUTH[2:], rs, repeats=2)["repeat_target_agreement"], 1
        )
        rs[1] = record("C", run=2)
        self.assertEqual(
            evaluate(TRUTH[2:], rs, repeats=2)["repeat_target_agreement"], 0
        )

    def test_missing_or_invalid_assessment_rejected(self):
        row = record("C")
        del row["assessment_status"]
        with self.assertRaises(ValueError):
            evaluate(TRUTH[2:], [row], repeats=1)
        for value in (None, "other", "issues_detected", []):
            with self.assertRaises(ValueError):
                evaluate(TRUTH[2:], [dict(row, assessment_status=value)], repeats=1)
        row = record(
            "C", [("observed_issue", "false_positive")], assessment="not_assessed"
        )
        with self.assertRaises(ValueError):
            evaluate(TRUTH[2:], [row], repeats=1)

    def test_rejected_response_excluded_from_assessment_rate(self):
        rejected = record(
            "C", status="invalid_output", assessment="insufficient_information"
        )
        r = evaluate(TRUTH[2:], [rejected, record("C", run=2)], repeats=2)
        self.assertEqual(r["assessment_status_counts"], {"no_issues_detected": 1})
        self.assertEqual(r["inconclusive_assessment_rate"], 0)
        self.assertEqual(r["specificity_completed"], 1)
        self.assertEqual(r["clean_negative_rate_all_planned"], 0.5)
        self.assertIsNone(r["repeat_target_agreement"])

    def test_unusable_runs_without_assessment(self):
        rs = [
            record(c, status=s)
            for c, s in zip(
                "ABC", ("invalid_output", "provider_error", "not_run"), strict=True
            )
        ]
        for row in rs:
            del row["assessment_status"]
        r = evaluate(TRUTH, rs, repeats=1)
        self.assertIsNone(r["inconclusive_assessment_rate"])
        self.assertIsNone(r["specificity_completed"])
        self.assertEqual(r["target_detection_end_to_end"]["fn"], 2)
        self.assertEqual(r["counts"]["unusable_negative"], 1)
        self.assertEqual(r["counts"]["inconclusive_negative"], 0)

    def test_perfect(self):
        r = evaluate(
            TRUTH,
            [
                record("A", [("observed_issue", "correct_detection")]),
                record("B", [("missing_information", "correct_detection")]),
                record("C"),
            ],
            repeats=1,
        )
        self.assertEqual(r["target_strict_end_to_end"]["f1"], 1)
        self.assertEqual(r["specificity_completed"], 1)

    def test_wrong_class_extra_false_alarm(self):
        r = evaluate(
            TRUTH,
            [
                record("A", [("missing_information", "incorrect_classification")]),
                record("B"),
                record(
                    "C",
                    [
                        ("observed_issue", "additional_valid_issue"),
                        ("missing_information", "false_positive"),
                    ],
                ),
            ],
            repeats=1,
        )
        self.assertEqual(r["target_detection_completed"]["tp"], 1)
        self.assertEqual(r["target_strict_completed"]["tp"], 0)
        self.assertEqual(r["specificity_completed"], 0)
        self.assertEqual(r["adjudicated_finding_precision"], 2 / 3)

    def test_unavailable(self):
        r = evaluate(
            TRUTH,
            [
                record("A", status="provider_error"),
                record("B", [("missing_information", "correct_detection")]),
                record("C", status="invalid_output"),
            ],
            repeats=1,
        )
        self.assertEqual(r["target_detection_completed"]["recall"], 1)
        self.assertEqual(r["target_detection_end_to_end"]["recall"], 0.5)
        self.assertIsNone(r["specificity_completed"])
        self.assertEqual(r["clean_negative_rate_all_planned"], 0)

    def test_extra_not_false_alarm(self):
        r = evaluate(
            TRUTH,
            [
                record("A"),
                record("B"),
                record("C", [("observed_issue", "additional_valid_issue")]),
            ],
            repeats=1,
        )
        self.assertEqual(r["specificity_completed"], 1)

    def test_missing_duplicate(self):
        for records in (
            [record("A")],
            [record("A"), record("A"), record("B"), record("C")],
        ):
            with self.assertRaises(ValueError):
                evaluate(TRUTH, records, repeats=1)

    def test_invalid_classification(self):
        with self.assertRaises(ValueError):
            evaluate(
                TRUTH,
                [
                    record("A", [("missing_information", "correct_detection")]),
                    record("B"),
                    record("C"),
                ],
                repeats=1,
            )

    def test_repeat(self):
        rs = [record(c, run=i) for c in "ABC" for i in (1, 2)]
        self.assertEqual(evaluate(TRUTH, rs, repeats=2)["repeat_target_agreement"], 1)

    def test_unadjudicated(self):
        rs = [record(c) for c in "ABC"]
        rs[0]["adjudicated"] = False
        with self.assertRaises(ValueError):
            evaluate(TRUTH, rs, repeats=1)

    def test_technical_flags_by_status(self):
        for key in evaluation.TECH:
            for value in (True, False):
                with self.assertRaisesRegex(ValueError, "technical"):
                    evaluate(
                        TRUTH[:1],
                        [dict(record("A", status="not_run"), **{key: value})],
                        repeats=1,
                    )
        with self.assertRaisesRegex(ValueError, "fabrication"):
            evaluate(TRUTH[:1], [dict(record("A"), fabricated_data=None)], repeats=1)

    def test_documented_example_is_valid(self):
        doc = (
            Path(evaluation.__file__).with_name("README.md").read_text(encoding="utf-8")
        )
        row = json.loads(doc.split("```json", 1)[1].split("```", 1)[0])
        result = evaluate([dict(TRUTH[0], case_id="demo")], [row], repeats=1)
        self.assertEqual(result["counts"]["correct_detection"], 1)


if __name__ == "__main__":
    unittest.main()
