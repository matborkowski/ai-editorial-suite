"""Independent verification of source quotations and non-quoting source pointers."""
from src.editorial_pipeline.screening_models import (
    Evidence, EvidenceStatus, ManuscriptData, ScreeningReport,
)


class EvidenceVerifier:
    """Check exact, case-sensitive substrings within the referenced block.

    A verified quote establishes textual presence, not scientific correctness.
    Never trust a status supplied by the screening engine or a future LLM.
    """

    def __init__(self, manuscript: ManuscriptData):
        self.manuscript_id = manuscript.manuscript_id
        self.blocks = {block.block_id: block.text for block in manuscript.text_blocks}
        if len(self.blocks) != len(manuscript.text_blocks):
            raise ValueError("Duplicate source block identifiers")

    def verify_evidence(self, evidence: Evidence) -> Evidence:
        source = self.blocks.get(evidence.block_id)
        verified = (
            source is not None
            and bool(evidence.quote.strip())
            and evidence.quote in source
        )
        return evidence.model_copy(update={
            "status": EvidenceStatus.VERIFIED if verified else EvidenceStatus.NOT_FOUND,
        })

    def verify_report(self, report: ScreeningReport) -> ScreeningReport:
        if report.manuscript_id != self.manuscript_id:
            raise ValueError("Report and manuscript identifiers do not match")

        result = report.model_copy(deep=True)
        invalid_source_references = 0
        for assessment in result.assessments:
            for finding in assessment.findings:
                finding.evidence = [
                    self.verify_evidence(item) for item in finding.evidence
                ]
                verified_references = []
                for reference in finding.source_references:
                    source = self.blocks.get(reference.block_id)
                    verified = (
                        source is not None
                        and reference.start_offset >= 0
                        and reference.end_offset <= len(source)
                        and reference.end_offset > reference.start_offset
                    )
                    if not verified:
                        invalid_source_references += 1
                    verified_references.append(reference.model_copy(update={
                        "status": (
                            EvidenceStatus.VERIFIED
                            if verified
                            else EvidenceStatus.NOT_FOUND
                        )
                    }))
                finding.source_references = verified_references

        limitations = [
            "Source references identify locations in extracted text; they do not reproduce manuscript wording or establish scientific correctness.",
            "Findings and source references require human review.",
        ]
        if invalid_source_references:
            limitations.append(
                "One or more source references point outside a valid extracted text range."
            )
        if any(
            item.status == EvidenceStatus.NOT_FOUND
            for assessment in result.assessments
            for finding in assessment.findings
            for item in finding.evidence
        ):
            limitations.append(
                "One or more legacy evidence quotations could not be verified; review flagged findings before relying on them."
            )
        result.limitations = list(dict.fromkeys(result.limitations + limitations))
        return result
