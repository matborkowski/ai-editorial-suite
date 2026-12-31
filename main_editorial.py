"""Supported CLI: deterministic screening only, no external transfer."""

import argparse
import json
from collections import Counter

from src.editorial_pipeline.journal_config import (
    PROFILE_PATHS,
    load_journal_config,
)
from src.editorial_pipeline.privacy_models import (
    DataClassification,
    ProcessingMode,
    ProcessingRequest,
)
from src.editorial_pipeline.screening_models import (
    AssessmentCategory,
    ScreeningReport,
    Severity,
)
from src.editorial_pipeline.screening_pipeline import ScreeningPipeline
from src.editorial_pipeline.secure_pipeline import PipelineStatus

# Fixed labels only: identifiers may have document- or configuration-derived suffixes.
_RULE_LABELS = {
    "CONS-001": "Duplicate table caption",
    "CONS-002": "Duplicate figure caption",
    "CONS-003": "Gap in table numbering",
    "CONS-004": "Gap in figure numbering",
    "CONS-005": "Table reference without identified caption",
    "CONS-006": "Figure reference without identified caption",
    "CONS-007": "Table caption without identified reference",
    "CONS-008": "Figure caption without identified reference",
    "COMP-001": "Title not identified",
    "COMP-002": "Abstract not identified",
    "COMP-003": "Abstract below minimum length",
    "COMP-004": "Abstract exceeds maximum length",
    "COMP-005": "Keywords not identified",
    "COMP-006": "Required section not identified",
    "COMP-007": "Required section has no extracted content",
    "COMP-008": "Document extraction limitation",
    "FORM-001": "Title exceeds maximum length",
    "FORM-002": "Keyword count below minimum",
    "FORM-003": "Keyword count exceeds maximum",
    "FORM-004": "Duplicate keywords identified",
}


def _diagnostic_counts(report: ScreeningReport) -> list[dict[str, str | int]]:
    """Aggregate fixed rule families; never serialize a finding or its text."""
    counts: Counter[tuple[str, str, str]] = Counter()
    for assessment in report.assessments:
        for finding in assessment.findings:
            family = "-".join(finding.finding_id.split("-", 2)[:2])
            if family not in _RULE_LABELS:
                family = "UNCLASSIFIED"
            category = AssessmentCategory(finding.category).value
            severity = Severity(finding.severity).value
            counts[family, category, severity] += 1
    return [
        {
            "rule_family": family,
            "category": category,
            "severity": severity,
            "label": _RULE_LABELS.get(family, "Unclassified rule family"),
            "count": count,
        }
        for (family, category, severity), count in sorted(counts.items())
    ]


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse errors can contain private paths or other user-supplied values.
        super().error("Invalid screening arguments. See --help.")


def main(argv=None):
    parser = _Parser(
        prog="main_editorial.py",
        description="AI Editorial Suite — deterministic demo",
        allow_abbrev=False,
    )
    parser.add_argument("--path", required=True)
    profiles = parser.add_mutually_exclusive_group()
    profiles.add_argument("--config")
    profiles.add_argument(
        "--profile", choices=tuple(PROFILE_PATHS), default="research_article"
    )
    parser.add_argument(
        "--classification",
        choices=["unknown", "synthetic", "public", "confidential"],
        default="unknown",
    )
    parser.add_argument(
        "--authorized",
        action="store_true",
        help="Confirm authorization for public documents or aggregate diagnostics",
    )
    parser.add_argument(
        "--diagnostics",
        action="store_true",
        help="Add aggregate rule counts for authorized public or synthetic input",
    )
    args = parser.parse_args(argv)
    if args.diagnostics and not (
        args.authorized and args.classification in {"public", "synthetic"}
    ):
        parser.exit(
            2,
            "--diagnostics requires --authorized and public or synthetic input.\n",
        )
    try:
        config = load_journal_config(
            args.config if args.config is not None else PROFILE_PATHS[args.profile]
        )
        request = ProcessingRequest(
            classification=DataClassification(args.classification),
            mode=ProcessingMode.DEMO,
            processing_authorized=args.authorized,
        )
        result = ScreeningPipeline().run(args.path, request, config)
    except Exception:
        print("Screening failed.")
        return 1
    if result.status != PipelineStatus.COMPLETED or result.report is None:
        print("Screening " + result.status.value + ".")
        return 2 if result.status == PipelineStatus.DENIED else 1
    # Ordinary output is unchanged. Diagnostics only add aggregate fixed labels.
    if args.diagnostics:
        try:
            summary = result.to_summary().model_dump(mode="json")
            summary["diagnostic_counts"] = _diagnostic_counts(result.report)
            output = json.dumps(summary, indent=2)
        except Exception:
            print("Diagnostics failed.")
            return 1
        print(output)
    else:
        print(result.to_summary().model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
