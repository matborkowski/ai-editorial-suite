from io import BytesIO
from pathlib import Path

from streamlit.testing.v1 import AppTest

from examples.generate_benchmark import CASES, build_manuscript


def test_synthetic_ui():
    app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
    app = AppTest.from_file(app_path, default_timeout=10).run()
    assert not app.exception
    assert len(app.file_uploader) == 0
    app.checkbox[0].check().run()
    assert not app.exception
    assert app.button[0].disabled
    stream = BytesIO()
    build_manuscript(CASES[3]).save(stream)
    app.file_uploader[0].set_value(
        (
            CASES[3].filename,
            stream.getvalue(),
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )
    ).run()
    app.button[0].click().run()
    assert not app.exception
    assert not app.error
    assert app.metric[0].value == "4"
    assert app.metric[1].value == "Required"
    app.checkbox[0].uncheck().run()
    assert not app.metric
    assert not app.file_uploader


def test_builtin_detailed_review():
    app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
    app = AppTest.from_file(app_path, default_timeout=10).run()
    app.radio[0].set_value("Built-in detailed review").run()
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
    app.radio[0].set_value("Upload DOCX").run()
    assert not app.expander
    assert not app.metric


def test_builtin_methodology_simulation():
    app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
    app = AppTest.from_file(app_path, default_timeout=10).run()
    app.radio[0].set_value("Built-in methodology simulation").run()
    assert not app.file_uploader
    app.button[0].click().run()
    assert not app.exception
    assert not app.error
    assert len(app.expander) == 2
    assert [metric.value for metric in app.metric] == ["8", "1", "9"]
    assert any("Reported source coverage: 1 / 2 blocks" == t.value for t in app.text)
    assert any("Finding type: observed issue" == c.value for c in app.caption)
    assert any("VERIFIED" in item.value for item in app.text)
    assert any("provider_id: fake" == item.value for item in app.text)
    assert any("predefined" in item.value for item in app.warning)
    app.radio[0].set_value("Upload DOCX").run()
    assert not app.expander
    assert not app.metric


def test_builtin_methodology_rejection():
    app_path = Path(__file__).resolve().parents[1] / "streamlit_app.py"
    app = AppTest.from_file(app_path, default_timeout=10).run()
    app.radio[0].set_value("Built-in methodology simulation").run()
    app.selectbox[0].select("copied_source").run()
    app.button[0].click().run()
    assert not app.exception
    assert not app.error
    assert not app.expander
    assert [metric.value for metric in app.metric] == ["8", "0", "8"]
    assert any("Failure code: output_rejected" == item.value for item in app.text)
    assert any("Pipeline status: PARTIAL" == item.value for item in app.text)
    assert any("Deterministic results were preserved" in w.value for w in app.warning)
