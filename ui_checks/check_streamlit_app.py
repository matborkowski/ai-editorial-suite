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
