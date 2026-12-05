"""Evaluate deterministic findings on freshly generated synthetic DOCX files."""

import json
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.generate_benchmark import CASES, generate_benchmark
from src.editorial_pipeline.journal_config import load_journal_config
from src.editorial_pipeline.privacy_models import ProcessingRequest
from src.editorial_pipeline.screening.deterministic_engine import (
    DETERMINISTIC_ENGINE_VERSION,
    journal_config_digest,
)
from src.editorial_pipeline.screening_pipeline import ScreeningPipeline
from src.editorial_pipeline.secure_pipeline import PipelineStatus


class BenchmarkError(RuntimeError):
    """The corpus could not be evaluated completely."""


@dataclass(frozen=True)
class Counts:
    tp: int
    fp: int
    fn: int

    def metrics(self):
        return {
            "tp": self.tp,
            "fp": self.fp,
            "fn": self.fn,
            "precision": self.tp / (self.tp + self.fp) if self.tp + self.fp else None,
            "recall": self.tp / (self.tp + self.fn) if self.tp + self.fn else None,
            "f1": (
                2 * self.tp / (2 * self.tp + self.fp + self.fn)
                if 2 * self.tp + self.fp + self.fn
                else None
            ),
        }


def compare_findings(expected, observed):
    """Exact identifier matching within one document, not across documents."""
    expected_ids = set(expected)
    observed_ids = set(observed)
    tp = expected_ids & observed_ids
    fp = observed_ids - expected_ids
    fn = expected_ids - observed_ids
    return {
        **Counts(len(tp), len(fp), len(fn)).metrics(),
        "matched": sorted(tp),
        "unexpected": sorted(fp),
        "missed": sorted(fn),
    }


def evaluate_benchmark():
    config = load_journal_config()
    pipeline = ScreeningPipeline()
    cases = []
    with TemporaryDirectory(prefix="editorial_benchmark_") as directory:
        paths = generate_benchmark(Path(directory))
        for case, path in zip(CASES, paths, strict=True):
            result = pipeline.run(
                path,
                ProcessingRequest(classification="synthetic", mode="demo"),
                config,
            )
            if result.status != PipelineStatus.COMPLETED or result.report is None:
                raise BenchmarkError("Synthetic benchmark screening did not complete.")
            observed = [
                finding.finding_id
                for assessment in result.report.assessments
                for finding in assessment.findings
            ]
            cases.append(
                {
                    "case": case.filename,
                    **compare_findings(case.expected_findings, observed),
                    "seeded_scientific_issues_not_evaluated": len(
                        case.scientific_issues
                    ),
                }
            )

    total = Counts(
        sum(case["tp"] for case in cases),
        sum(case["fp"] for case in cases),
        sum(case["fn"] for case in cases),
    )
    return {
        "benchmark": "synthetic-v0.1",
        "engine_version": DETERMINISTIC_ENGINE_VERSION,
        "journal_config_sha256": journal_config_digest(config),
        "matching": "exact finding ID within each document; micro-averaged",
        "scientific_assessment": "not_assessed",
        "cases": cases,
        "overall": total.metrics(),
    }


def main():
    try:
        report = evaluate_benchmark()
    except Exception:
        # Never emit source content or an incomplete aggregate as a valid result.
        print("Synthetic benchmark failed; no metrics reported.")
        return 2
    print(json.dumps(report, indent=2))
    overall = report["overall"]
    return int(bool(overall["fp"] or overall["fn"]))


if __name__ == "__main__":
    raise SystemExit(main())
