from pathlib import Path

import pytest

from examples.generate_benchmark import CASES, generate_benchmark, main
from src.editorial_pipeline.journal_config import load_journal_config
from src.editorial_pipeline.privacy_models import ProcessingRequest
from src.editorial_pipeline.screening_pipeline import ScreeningPipeline
from src.editorial_pipeline.screening_models import (
    AssessmentCategory,
    AssessmentStatus,
    EvidenceStatus,
)
from src.editorial_pipeline.secure_pipeline import PipelineStatus


@pytest.fixture(scope="module")
def benchmark_dir(tmp_path_factory):
    directory = tmp_path_factory.mktemp("synthetic_benchmark")
    generate_benchmark(directory)
    return directory


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.filename)
def test_benchmark_expectations(benchmark_dir: Path, case):
    result = ScreeningPipeline().run(
        benchmark_dir / case.filename,
        ProcessingRequest(classification="synthetic", mode="demo"),
        load_journal_config(),
    )
    assert result.status == PipelineStatus.COMPLETED
    assert result.report is not None
    report = result.report
    findings = [
        finding for assessment in report.assessments for finding in assessment.findings
    ]
    assert sorted(f.finding_id for f in findings) == sorted(case.expected_findings)
    assert report.human_verification_required is True
    assert all(
        evidence.status == EvidenceStatus.VERIFIED
        for finding in findings
        for evidence in finding.evidence
    )
    for assessment in report.assessments:
        if assessment.category in {
            AssessmentCategory.SCOPE,
            AssessmentCategory.METHODOLOGY,
            AssessmentCategory.STATISTICS,
        }:
            assert assessment.status == AssessmentStatus.NOT_ASSESSED
        elif assessment.findings:
            assert assessment.status == AssessmentStatus.ISSUES_DETECTED
        else:
            assert assessment.status == AssessmentStatus.NO_ISSUES_DETECTED


def test_generator_does_not_replace_files(tmp_path):
    original = tmp_path / CASES[-1].filename
    original.write_bytes(b"existing file")
    with pytest.raises(FileExistsError):
        generate_benchmark(tmp_path)
    assert original.read_bytes() == b"existing file"
    assert list(tmp_path.iterdir()) == [original]


def test_generator_cli(tmp_path, capsys):
    assert main(["--output-dir", str(tmp_path)]) == 0
    assert len(list(tmp_path.glob("*.docx"))) == len(CASES)
    assert "Generated 6 synthetic manuscripts" in capsys.readouterr().out
    assert main(["--output-dir", str(tmp_path)]) == 1
    assert "already exist" in capsys.readouterr().out
