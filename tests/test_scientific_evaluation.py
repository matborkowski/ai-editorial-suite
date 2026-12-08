import unittest

from scientific_benchmark.evaluation import evaluate

TRUTH = [
    {"case_id": c, "split": "test", "expected_class": k, "human_verified": False}
    for c, k in [
        ("A", "observed_issue"),
        ("B", "missing_information"),
        ("C", "no_issue"),
    ]
]


def record(c, findings=(), status="completed", run=1):
    return {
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


if __name__ == "__main__":
    unittest.main()
