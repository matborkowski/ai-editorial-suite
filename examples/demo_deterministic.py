
from pathlib import Path
from tempfile import TemporaryDirectory

from docx import Document

from src.editorial_pipeline.screening_models import (
    JournalConfig,
)

from src.editorial_pipeline.privacy_models import (
    ProcessingRequest,
)

from src.editorial_pipeline.screening_pipeline import (
    ScreeningPipeline,
)

from src.editorial_pipeline.secure_pipeline import (
    PipelineStatus,
)


def create_synthetic_manuscript(path: Path):

    doc = Document()

    doc.add_heading(
        "Evaluation of an ICP-MS Method for the "
        "Determination of Palladium in Pharmaceutical Products",
        level=0,
    )

    # --- ABSTRACT ---

    doc.add_heading("Abstract", level=1)

    doc.add_paragraph(
        "A new ICP-MS method was evaluated for "
        "palladium determination in pharmaceutical products. "
        "The method provided excellent analytical performance "
        "with a recovery of 99% and was considered suitable "
        "for routine pharmaceutical analysis."
    )

    doc.add_paragraph(
        "Keywords: ICP-MS; palladium; validation; ICP-MS"
    )

    # --- INTRODUCTION ---

    doc.add_heading("Introduction", level=1)

    doc.add_paragraph(
        "Elemental impurities in pharmaceutical products "
        "may affect product quality and patient safety. "
        "Palladium determination is therefore an important "
        "aspect of pharmaceutical quality control."
    )

    # --- MATERIALS AND METHODS ---

    doc.add_heading("Materials and Methods", level=1)

    doc.add_paragraph(
        "An ICP-MS instrument was used for all measurements. "
        "Pharmaceutical samples were dissolved in acid "
        "and subsequently analyzed."
    )

    doc.add_paragraph(
        "Three replicate measurements were performed. "
        "The analytical method was considered validated "
        "based on these measurements."
    )

    doc.add_paragraph(
        "Statistical differences were evaluated using "
        "Student's t-test."
    )

    # --- RESULTS ---

    doc.add_heading("Results", level=1)

    doc.add_paragraph(
        "The validation results are presented in Tables 1–3. "
        "Calibration data are presented in Figure 1."
    )

    doc.add_paragraph(
        "Table 1. Recovery results.",
        style="Caption",
    )

    table = doc.add_table(rows=3, cols=2)

    table.cell(0, 0).text = "Sample"
    table.cell(0, 1).text = "Recovery (%)"

    table.cell(1, 0).text = "Sample A"
    table.cell(1, 1).text = "82"

    table.cell(2, 0).text = "Sample B"
    table.cell(2, 1).text = "84"

    doc.add_paragraph(
        "Table 3. Precision results.",
        style="Caption",
    )

    table = doc.add_table(rows=2, cols=2)

    table.cell(0, 0).text = "Parameter"
    table.cell(0, 1).text = "Result"

    table.cell(1, 0).text = "RSD (%)"
    table.cell(1, 1).text = "12.5"

    doc.add_paragraph(
        "Table 3. Calibration results.",
        style="Caption",
    )

    table = doc.add_table(rows=2, cols=2)

    table.cell(0, 0).text = "Parameter"
    table.cell(0, 1).text = "Result"

    table.cell(1, 0).text = "R squared"
    table.cell(1, 1).text = "0.91"

    doc.add_paragraph(
        "The difference between the analytical methods "
        "was statistically significant (p = 0.18), "
        "using a significance level of 0.05."
    )

    # --- CONCLUSION ---

    doc.add_heading("Conclusion", level=1)

    doc.add_paragraph(
        "The developed method is suitable for the "
        "determination of palladium in all pharmaceutical "
        "products and can replace existing analytical "
        "methods without further validation."
    )

    doc.save(path)


def create_journal_config():

    return JournalConfig(
        journal_name="Synthetic Journal of Analytical Science",
        manuscript_type="research_article",
        abstract_required=True,
        min_abstract_words=100,
        max_abstract_words=250,
        max_title_words=12,
        keywords_required=True,
        min_keywords=3,
        max_keywords=6,
        unique_keywords_required=True,
        required_sections=[
            "introduction",
            "methods",
            "results",
            "discussion",
            "conclusion",
            "funding",
            "conflicts_of_interest",
        ],
        local_ai_allowed=False,
        external_ai_allowed=False,
    )


def print_report(report):

    print("\n" + "=" * 70)
    print("AI EDITORIAL SUITE")
    print("DETERMINISTIC SCREENING REPORT")
    print("=" * 70)

    print(f"\nJournal: {report.journal_name}")
    print(f"Manuscript: {report.manuscript_title}")

    print(f"\nTotal findings: {report.total_findings}")

    print(
        "Human verification required: "
        f"{report.human_verification_required}"
    )

    for assessment in report.assessments:

        print("\n" + "-" * 70)

        print(
            f"CATEGORY: "
            f"{assessment.category.value.upper()}"
        )

        print(
            f"STATUS: "
            f"{assessment.status.value.upper()}"
        )

        print(f"SUMMARY: {assessment.summary}")

        for finding in assessment.findings:

            print(
                f"\n[{finding.severity.value.upper()}] "
                f"{finding.finding_id}"
            )

            print(finding.title)
            print(finding.description)

            print(
                "Recommended action: "
                f"{finding.recommended_action}"
            )

            if finding.evidence:

                print("Evidence:")

                for evidence in finding.evidence:

                    print(
                        f"  {evidence.block_id}: "
                        f"{evidence.quote}"
                    )

            else:

                print(
                    "Evidence: absence-based finding; "
                    "human verification required."
                )

        if assessment.limitations:

            print("\nAssessment limitations:")

            for limitation in assessment.limitations:

                print(f"  - {limitation}")

    print("\n" + "=" * 70)

    print("REPORT LIMITATIONS")

    for limitation in report.limitations:

        print(f"- {limitation}")

    print("\n" + "=" * 70)


def main():

    with TemporaryDirectory(
        prefix="editorial_demo_"
    ) as temp_dir:

        path = (
            Path(temp_dir)
            / "synthetic_manuscript.docx"
        )

        create_synthetic_manuscript(path)

        config = create_journal_config()

        request = ProcessingRequest(
            classification="synthetic",
            mode="demo",
        )

        result = ScreeningPipeline().run(
            path,
            request,
            config,
        )

        if result.status != PipelineStatus.COMPLETED:

            print(
                f"Screening failed: "
                f"{result.status.value}"
            )

            return 1

        if result.report is None:

            print("Screening report unavailable.")

            return 1

        print_report(result.report)

        return 0


if __name__ == "__main__":
    raise SystemExit(main())
