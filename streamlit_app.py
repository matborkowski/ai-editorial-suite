"""Local Streamlit demonstration for synthetic manuscripts only."""

import streamlit as st

from src.editorial_pipeline.journal_config import load_journal_config
from src.editorial_pipeline.ui_adapter import screen_synthetic_upload


def main():
    st.set_page_config(page_title="AI Editorial Suite", layout="centered")
    st.title("AI Editorial Suite")
    st.caption("Scientific manuscript pre-desk review | Deterministic demo")
    st.warning(
        "Synthetic documents only. Never upload real manuscripts, unpublished "
        "submissions or confidential data."
    )
    st.text("Journal: " + load_journal_config().journal_name)
    confirmed = st.checkbox("I confirm that this document is entirely synthetic.")
    if not confirmed:
        st.info("Confirm the document classification to enable upload.")
        return

    uploaded = st.file_uploader(
        "Upload manuscript (DOCX, 25 MiB maximum)", type=["docx"]
    )
    if not st.button("Run screening", disabled=uploaded is None):
        return
    if uploaded is None:
        return

    try:
        with st.spinner("Screening manuscript..."):
            summary = screen_synthetic_upload(uploaded.getvalue(), confirmed=confirmed)
    except Exception:
        st.error(
            "Screening failed. Check that the input is a supported synthetic DOCX."
        )
        return

    st.subheader("Screening results")
    left, right = st.columns(2)
    left.metric("Total findings", summary.total_findings)
    right.metric("Human verification", "Required")
    labels = {
        "no_issues_detected": "No issues detected",
        "issues_detected": "Issues detected",
        "not_assessed": "Not assessed",
        "not_applicable": "Not applicable",
        "insufficient_information": "Insufficient information",
    }
    for category, status in summary.assessment_statuses.items():
        name = category.value.replace("_", " ").capitalize()
        st.write(f"**{name}:** {labels[status.value]}")
    st.info(
        "Only deterministic checks were performed. Scope, methodology and statistics "
        "remain unassessed. Zero findings do not establish scientific validity."
    )
    st.caption("Aggregate results only. No external model calls or report export.")


if __name__ == "__main__":
    main()
