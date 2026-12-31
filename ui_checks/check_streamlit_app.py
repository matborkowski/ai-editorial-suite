from io import BytesIO
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from examples.generate_benchmark import CASES, build_manuscript
from streamlit_app import ordered_findings

APP_PATH = Path(__file__).resolve().parents[1] / "streamlit_app.py"

# Case 04 has only table and figure inconsistencies.
TABLE_STATUSES = {
    "**Scope**": "Not assessed",
    "**Methodology**": "Not assessed",
    "**Statistics**": "Not assessed",
    "**Consistency**": "Issues detected",
    "**Completeness**": "No issues detected",
}

# The methodology fixture has only a title, methods and funding, with no tables.
SIMULATION_STATUSES = {
    "**Scope**": "Not assessed",
    "**Methodology**": "Not assessed",
    "**Statistics**": "Not assessed",
    "**Consistency**": "Insufficient information",
    "**Completeness**": "Issues detected",
}


def assert_overview(app, expected):
    statuses = [item.value.split("  \n") for item in app.main.markdown]
    assert len(statuses) == 5
    assert dict(statuses) == expected
    blocks = list(app.main.children.values())
    overview = next(
        block for block in blocks if block.type == "flex_container" and block.markdown
    )
    assert len(overview.markdown) == 5
    for item in app.main.expander:
        assert blocks.index(overview) < blocks.index(item)


def assert_finding_columns(item, source_label):
    description, source = item.columns
    assert description.caption[-1].value == "Recommended editorial action"
    assert len(description.text) == 2
    assert source.caption[0].value == source_label
    assert source.text


def assert_results_cleared(app):
    assert not app.exception
    assert not app.error
    assert not app.metric
    assert not app.expander
    assert not app.main.markdown
    assert not app.main.text
    assert not app.main.subheader
    assert [c.value for c in app.main.caption] == [
        "Scientific manuscript pre-desk review | Offline demo"
    ]
    assert not any("did not complete" in w.value for w in app.main.warning)


def synthetic_upload(case):
    stream = BytesIO()
    build_manuscript(case).save(stream)
    return (
        case.filename,
        stream.getvalue(),
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )


def test_stable_severity_order():
    findings = [
        {"id": index, "severity": severity}
        for index, severity in enumerate(
            ["info", "minor", "major", "critical", "major", "minor"]
        )
    ]
    assert [item["id"] for item in ordered_findings(findings)] == [3, 2, 4, 1, 5, 0]
    assert [item["id"] for item in findings] == list(range(6))


def test_synthetic_ui():
    app = AppTest.from_file(APP_PATH, default_timeout=10).run()
    assert not app.exception
    assert len(app.file_uploader) == 0
    assert app.sidebar.text[0].value.startswith("Journal: ")
    assert app.sidebar.radio[0].label == "Review mode"
    assert app.sidebar.checkbox
    assert any("Synthetic documents only" in w.value for w in app.main.warning)
    assert app.sidebar.warning[0].value == (
        "Synthetic DOCX only. Never upload real or confidential manuscripts."
    )
    controls = list(app.sidebar.children.values())
    assert controls.index(app.sidebar.warning[0]) < controls.index(
        app.sidebar.checkbox[0]
    )
    app.checkbox[0].check().run()
    assert not app.exception
    assert app.button[0].disabled
    assert app.sidebar.file_uploader
    assert app.sidebar.button[0].proto.type == "primary"
    controls = list(app.sidebar.children.values())
    assert controls.index(app.sidebar.warning[0]) < controls.index(
        app.sidebar.file_uploader[0]
    )
    app.file_uploader[0].set_value(synthetic_upload(CASES[3])).run()
    app.button[0].click().run()
    assert not app.exception
    assert not app.error
    assert app.metric[0].value == "4"
    assert app.metric[1].value == "Required"
    assert not app.expander
    assert not app.main.text
    assert_overview(app, TABLE_STATUSES)
    app.checkbox[0].uncheck().run()
    assert not app.metric
    assert not app.file_uploader
    assert not app.main.markdown


def test_upload_replacement_and_removal_clear_results():
    app = AppTest.from_file(APP_PATH, default_timeout=10).run()
    app.checkbox[0].check().run()
    app.file_uploader[0].set_value(synthetic_upload(CASES[3])).run()
    app.button[0].click().run()
    assert_overview(app, TABLE_STATUSES)
    app.file_uploader[0].set_value(synthetic_upload(CASES[0])).run()
    assert_results_cleared(app)
    assert not app.button[0].disabled
    app.button[0].click().run()
    assert app.metric[0].value == "0"
    assert_overview(app, {**TABLE_STATUSES, "**Consistency**": "No issues detected"})
    assert not app.expander
    assert not app.main.text
    app.file_uploader[0].set_value(None).run()
    assert_results_cleared(app)
    assert app.button[0].disabled


def test_builtin_detailed_review():
    app = AppTest.from_file(APP_PATH, default_timeout=10).run()
    app.radio[0].set_value("Built-in detailed review").run()
    assert app.sidebar.selectbox[0].label == "Benchmark manuscript"
    assert app.sidebar.button[0].proto.type == "primary"
    assert not app.file_uploader
    app.selectbox[0].select(CASES[3].filename).run()
    app.button[0].click().run()
    assert not app.exception
    assert not app.error
    assert [metric.value for metric in app.metric] == [
        "4",
        "Required",
        "0",
        "2",
        "2",
        "0",
    ]
    assert len(app.expander) == 4
    assert all(not item.proto.expanded for item in app.main.expander)
    assert [item.label.split(" | ")[0] for item in app.main.expander] == [
        "MAJOR",
        "MAJOR",
        "MINOR",
        "MINOR",
    ]
    assert_overview(app, TABLE_STATUSES)
    assert [metric.proto.icon for metric in app.metric[2:]] == ["🔴", "🟠", "🟡", "🔵"]
    assert [item.icon for item in app.expander] == ["🟠", "🟠", "🟡", "🟡"]
    for item in app.expander:
        assert_finding_columns(item, "Source evidence")
    # Case 04 cites Tables 1–3 and Figure 1 in the same paragraph.
    # Each table body occupies one block after its caption.
    citation = [
        "BLOCK-0010 | VERIFIED",
        "Results are presented in Tables 1–3 and Figure 1.",
    ]
    duplicates = [
        "BLOCK-0013 | VERIFIED",
        "Table 3. Precision.",
        "BLOCK-0015 | VERIFIED",
        "Table 3. Calibration.",
    ]
    assert {
        item.label.split(" | ")[1]: [t.value for t in item.columns[1].text]
        for item in app.expander
    } == {
        "CONS-005-2": citation,
        "CONS-006-1": citation,
        "CONS-001-3": duplicates,
        "CONS-003": ["BLOCK-0011 | VERIFIED", "Table 1. Recovery.", *duplicates],
    }
    app.radio[0].set_value("Upload DOCX").run()
    assert not app.expander
    assert not app.metric


def test_manuscript_change_clears_results():
    app = AppTest.from_file(APP_PATH, default_timeout=10).run()
    app.radio[0].set_value("Built-in detailed review").run()
    app.selectbox[0].select(CASES[3].filename).run()
    app.button[0].click().run()
    assert len(app.expander) == 4
    app.selectbox[0].select(CASES[0].filename).run()
    assert_results_cleared(app)


def test_builtin_methodology_simulation():
    app = AppTest.from_file(APP_PATH, default_timeout=10).run()
    app.radio[0].set_value("Built-in methodology simulation").run()
    assert app.sidebar.radio[1].label == "Methodology scenario"
    assert len(app.sidebar.radio[1].options) == 5
    assert (
        app.sidebar.radio[1].options[0]
        == "Methodological issue with a source reference"
    )
    assert app.sidebar.button[0].proto.type == "primary"
    assert not app.file_uploader
    app.button[0].click().run()
    assert not app.exception
    assert not app.error
    assert len(app.expander) == 2
    assert all(not item.proto.expanded for item in app.main.expander)
    assert_overview(app, {**SIMULATION_STATUSES, "**Methodology**": "Issues detected"})
    assert app.expander[0].label == "Assessment provenance"
    assert app.expander[1].icon == "🟠"
    assert_finding_columns(app.expander[1], "Source location (not a quotation)")
    assert app.expander[1].label == "MAJOR | LLM-METH-0001 | Possible pseudoreplication"
    # The second sentence of the methods paragraph spans characters [74, 147).
    assert [t.value for t in app.expander[1].columns[1].text] == [
        "BLOCK-0003 | 74–147 | VERIFIED",
        "Review this methodological passage.",
    ]
    assert [metric.value for metric in app.metric] == ["8", "1", "9"]
    assert any("Reported source coverage: 1 / 2 blocks" == t.value for t in app.text)
    assert any("Finding type: observed issue" == c.value for c in app.caption)
    assert any("VERIFIED" in item.value for item in app.text)
    assert any("provider_id: fake" == item.value for item in app.text)
    assert any("predefined" in item.value for item in app.warning)
    app.radio[0].set_value("Upload DOCX").run()
    assert not app.expander
    assert not app.metric


@pytest.mark.parametrize(
    ("scenario", "failure_code"),
    [("copied_source", "output_rejected"), ("invalid_offset", "invalid_response")],
)
def test_builtin_methodology_rejection(scenario, failure_code):
    app = AppTest.from_file(APP_PATH, default_timeout=10).run()
    app.radio[0].set_value("Built-in methodology simulation").run()
    app.button[0].click().run()
    assert len(app.expander) == 2
    app.sidebar.radio[1].set_value(scenario).run()
    assert_results_cleared(app)
    app.button[0].click().run()
    assert not app.exception
    assert not app.error
    assert not app.expander
    assert [metric.value for metric in app.metric] == ["8", "0", "8"]
    assert any(f"Failure code: {failure_code}" == item.value for item in app.text)
    assert any("Pipeline status: PARTIAL" == item.value for item in app.text)
    assert any("Deterministic results were preserved" in w.value for w in app.warning)
    assert_overview(app, SIMULATION_STATUSES)


def test_missing_information_then_no_issues():
    app = AppTest.from_file(APP_PATH, default_timeout=10).run()
    app.radio[0].set_value("Built-in methodology simulation").run()
    app.sidebar.radio[1].set_value("missing_information").run()
    app.button[0].click().run()
    assert not app.exception
    assert not app.error
    assert_overview(
        app, {**SIMULATION_STATUSES, "**Methodology**": "Insufficient information"}
    )
    assert [m.value for m in app.metric] == ["8", "1", "9"]
    provenance, finding = app.expander
    assert provenance.label == "Assessment provenance"
    assert finding.label == "MINOR | LLM-METH-0001 | Unclear study design"
    assert [t.value for t in finding.columns[1].text] == [
        "No specific source reference. Human verification required."
    ]
    assert any(c.value == "Finding type: missing information" for c in finding.caption)
    assert any(
        t.value == "The simulated response has no specific source pointer."
        for t in app.text
    )
    app.sidebar.radio[1].set_value("no_issues").run()
    assert_results_cleared(app)
    app.button[0].click().run()
    assert not app.exception
    assert not app.error
    assert_overview(
        app, {**SIMULATION_STATUSES, "**Methodology**": "No issues detected"}
    )
    assert [m.value for m in app.metric] == ["8", "0", "8"]
    assert [e.label for e in app.expander] == ["Assessment provenance"]
    assert any(t.value == "Reported source coverage: 2 / 2 blocks" for t in app.text)
    assert any(t.value == "Pipeline status: COMPLETED" for t in app.text)


def test_profile_switch_clears_deterministic_results():
    app = AppTest.from_file(APP_PATH, default_timeout=10).run()
    app.sidebar.radio[0].set_value("Built-in detailed review").run()
    app.button[0].click().run()
    assert app.metric
    assert app.sidebar.selectbox[1].value == "Research article"
    app.sidebar.selectbox[1].select("Narrative review").run()
    assert_results_cleared(app)
    app.button[0].click().run()
    assert app.metric and not app.exception
