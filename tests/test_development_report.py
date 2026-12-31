"""Offline scoring regression. No experiment data, provider or private ledger."""

from scientific_benchmark import evaluation, report


def synthetic_report():
    truth, records = [], []
    for i in range(20):
        case = f"synthetic-{i:02d}"
        target = (
            "observed_issue"
            if i < 8
            else "missing_information"
            if i < 12
            else "no_issue"
        )
        truth.append(
            {"case_id": case, "split": "development", "expected_class": target}
        )
        for run in range(1, 4):
            findings = []
            # Two consistently missed cases, one consistently misclassified.
            if i == 2:
                findings = [
                    {
                        "kind": "missing_information",
                        "outcome": "incorrect_classification",
                    }
                ]
            elif 3 <= i < 12:
                findings = [{"kind": target, "outcome": "correct_detection"}]
            elif 12 <= i < 15 and run == 3:
                findings = [{"kind": "observed_issue", "outcome": "false_positive"}]
            records.append(
                {
                    "case_id": case,
                    "run": run,
                    "status": "completed",
                    "assessment_status": "issues_detected"
                    if findings
                    else "no_issues_detected",
                    "source_coverage": "full",
                    "schema_valid": True,
                    "source_locations_valid": True,
                    "adjudicated": True,
                    "fabricated_data": False,
                    "findings": findings,
                }
            )
    return evaluation.evaluate_with_bootstrap(truth, records, split="development")


def test_synthetic_development_report():
    result = synthetic_report()
    assert result["inputs_verified"] is False
    assert result["human_verified_references"] == 0
    assert result["planned_runs"] == result["counts"]["completed"] == 60
    assert {
        (r["expected"], r["outcome"]): r["count"]
        for r in result["target_outcome_matrix"]
    } == {
        ("observed_issue", "observed_issue"): 15,
        ("observed_issue", "missing_information"): 3,
        ("observed_issue", "no_target_detected"): 6,
        ("missing_information", "missing_information"): 12,
        ("no_issue", "false_alarm"): 3,
        ("no_issue", "no_false_alarm"): 21,
    }
    for scope in ("completed", "end_to_end"):
        assert result[f"target_detection_{scope}"] == {
            "tp": 30,
            "fp": 3,
            "fn": 6,
            "precision": 30 / 33,
            "recall": 30 / 36,
            "f1": 60 / 69,
        }
        assert result[f"target_strict_{scope}"] == {
            "tp": 27,
            "fp": 6,
            "fn": 9,
            "precision": 27 / 33,
            "recall": 27 / 36,
            "f1": 54 / 69,
        }
    assert result["repeat_target_agreement"] == 17 / 20
    text = report.render(result)
    for row in (
        "End-to-end detection recall | 83.33%",
        "Detection end to end · precision | 90.91%",
        "Detection end to end · f1 | 86.96%",
        "Strict end to end · f1 | 78.26%",
        "repeat target agreement | 85.00%",
        "Offline inputs. Experiment and reference integrity unverified.",
    ):
        assert row in text
