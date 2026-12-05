"""Generate synthetic DOCX cases with independently specified expectations."""

import argparse
from dataclasses import dataclass
from pathlib import Path

from docx import Document

DEFAULT_OUTPUT = Path("samples/benchmark")

ABSTRACT = (
    "This synthetic study illustrates the documentation of an instrumental "
    "method for palladium determination in model pharmaceutical samples. "
    "The experiment used independently prepared solutions and a calibration "
    "series covering the intended analytical range. Blank solutions were "
    "included to monitor background signals and possible contamination. "
    "Replicate preparations were measured to illustrate the evaluation of "
    "precision, while fortified samples were used to demonstrate recovery. "
    "The resulting values are entirely fictional and were created for "
    "editorial software testing rather than experimental research. "
    "The interpretation is restricted to the illustrative samples and "
    "does not establish the performance of a real analytical procedure. "
    "The document provides a controlled example of manuscript structure "
    "and reporting for reproducible screening."
)


@dataclass(frozen=True)
class BenchmarkCase:
    filename: str
    expected_findings: tuple[str, ...] = ()
    scientific_issues: tuple[str, ...] = ()


# Expectations are fixed before executing the screening pipeline.
CASES = (
    BenchmarkCase("01_clean_manuscript.docx"),
    BenchmarkCase(
        "02_missing_sections.docx",
        ("COMP-006-DISCUSSION", "COMP-006-FUNDING", "COMP-006-CONFLICTS_OF_INTEREST"),
    ),
    BenchmarkCase(
        "03_formal_requirements.docx",
        ("COMP-003", "FORM-001", "FORM-002", "FORM-004"),
    ),
    BenchmarkCase(
        "04_table_figure_errors.docx",
        ("CONS-001-3", "CONS-003", "CONS-005-2", "CONS-006-1"),
    ),
    BenchmarkCase(
        "05_scientific_errors.docx",
        scientific_issues=(
            "Technical replicates treated as independent experimental samples.",
            "A p-value of 0.18 declared significant at alpha = 0.05.",
            "Universal method applicability claimed from one sample.",
        ),
    ),
    BenchmarkCase(
        "06_complex_manuscript.docx",
        ("COMP-006-FUNDING", "CONS-007-2"),
    ),
)


def add_table(doc, number, label):
    doc.add_paragraph(f"Table {number}. {label}", style="Caption")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Parameter"
    table.cell(0, 1).text = "Illustrative result"
    table.cell(1, 0).text = "Recovery (%)"
    table.cell(1, 1).text = "98"


def build_manuscript(case: BenchmarkCase):
    doc = Document()
    doc.core_properties.author = "Synthetic benchmark"
    doc.core_properties.title = "Synthetic editorial benchmark"
    name = case.filename
    formal = name == "03_formal_requirements.docx"
    missing = name == "02_missing_sections.docx"
    structural = name == "04_table_figure_errors.docx"
    scientific = name == "05_scientific_errors.docx"
    complex_case = name == "06_complex_manuscript.docx"

    title = "Palladium Determination in Model Pharmaceutical Samples"
    if formal:
        title = (
            "Development and Evaluation of an Instrumental Analytical Method "
            "for the Determination of Palladium in Model Pharmaceutical Samples"
        )
    doc.add_heading(title, level=0)

    abstract = (
        "This fictional study illustrates palladium determination."
        if formal
        else ABSTRACT
    )
    if complex_case:
        doc.add_paragraph("Abstract: " + abstract)
    else:
        doc.add_heading("Abstract", level=1)
        doc.add_paragraph(abstract)
    keywords = "ICP-MS; ICP-MS" if formal else "ICP-MS; palladium; validation"
    doc.add_paragraph("Keywords: " + keywords)

    doc.add_heading("1. Introduction", level=1)
    doc.add_paragraph("This is an entirely synthetic manuscript for software testing.")
    doc.add_heading("2. Materials and Methods", level=1)
    if complex_case:
        doc.add_heading("2.1 Sample preparation", level=2)
    if scientific:
        doc.add_paragraph(
            "One sample was measured three times and the three technical "
            "replicates were treated as independent experimental samples."
        )
    else:
        doc.add_paragraph(
            "Six independent model samples were prepared and measured. "
            "Calibration blanks and fortified samples were included."
        )
    if complex_case:
        doc.add_heading("2.2 Instrumental conditions", level=2)
        doc.add_paragraph("The fictional calibration range was predefined.")

    doc.add_heading(
        "3. Results and Discussion" if complex_case else "3. Results", level=1
    )
    if structural:
        doc.add_paragraph("Results are presented in Tables 1–3 and Figure 1.")
        add_table(doc, 1, "Recovery.")
        add_table(doc, 3, "Precision.")
        add_table(doc, 3, "Calibration.")
    else:
        doc.add_paragraph("Illustrative recovery results are presented in Table 1.")
        add_table(doc, 1, "Recovery.")
        if complex_case:
            add_table(doc, 2, "Additional results.")
    if scientific:
        doc.add_paragraph("The result was significant (p = 0.18; alpha = 0.05).")

    if not missing:
        if complex_case:
            doc.add_heading("3.1 Interpretation", level=2)
        else:
            doc.add_heading("4. Discussion", level=1)
        doc.add_paragraph("The findings relate only to the illustrative experiment.")

    doc.add_heading("Conclusions", level=1)
    if scientific:
        doc.add_paragraph(
            "The method is valid for all pharmaceutical products without "
            "further validation, based on the single sample."
        )
    else:
        doc.add_paragraph("No claims about real analytical performance are made.")

    if not missing and not complex_case:
        doc.add_heading("Funding", level=1)
        doc.add_paragraph("No external funding was received.")
    if not missing:
        doc.add_heading("Conflicts of Interest", level=1)
        doc.add_paragraph("No conflicts of interest are declared.")
    return doc


def generate_benchmark(output_dir: Path) -> tuple[Path, ...]:
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = tuple(output_dir / case.filename for case in CASES)
    if any(path.exists() for path in paths):
        raise FileExistsError(
            "Benchmark files already exist; select a new output directory."
        )
    for case, path in zip(CASES, paths, strict=True):
        # Exclusive creation prevents accidental replacement of existing files.
        with path.open("xb") as stream:
            build_manuscript(case).save(stream)
    return paths


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    try:
        paths = generate_benchmark(args.output_dir)
    except FileExistsError:
        print("Benchmark files already exist; choose a different --output-dir.")
        return 1
    print(f"Generated {len(paths)} synthetic manuscripts.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
