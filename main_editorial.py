"""Supported CLI: deterministic screening only, no external transfer."""
import argparse
import json
from pathlib import Path

from src.editorial_pipeline.privacy_models import (
    DataClassification, ProcessingMode, ProcessingRequest,
)
from src.editorial_pipeline.screening_models import JournalConfig
from src.editorial_pipeline.screening_pipeline import ScreeningPipeline
from src.editorial_pipeline.secure_pipeline import PipelineStatus


def main(argv=None):
    parser = argparse.ArgumentParser(description="AI Editorial Suite — deterministic demo")
    parser.add_argument("--path", required=True)
    parser.add_argument("--config", default="src/editorial_pipeline/config/journal_config.json")
    parser.add_argument("--classification", choices=["unknown", "synthetic", "public", "confidential"], default="unknown")
    parser.add_argument("--authorized", action="store_true", help="Confirm authorization for public demo documents")
    args = parser.parse_args(argv)
    try:
        config = JournalConfig.model_validate_json(Path(args.config).read_text(encoding="utf-8-sig"))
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
    # Do not print or persist manuscript content by default.
    print(json.dumps({
        "status": result.status.value,
        "total_findings": result.report.total_findings,
        "human_verification_required": result.report.human_verification_required,
        "assessment_statuses": {a.category.value: a.status.value for a in result.report.assessments},
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
