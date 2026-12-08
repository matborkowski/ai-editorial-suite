from decimal import Decimal
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class AssessmentCategory(str, Enum):
    SCOPE = "scope"
    METHODOLOGY = "methodology"
    STATISTICS = "statistics"
    CONSISTENCY = "consistency"
    COMPLETENESS = "completeness"


class Severity(str, Enum):
    CRITICAL = "critical"
    MAJOR = "major"
    MINOR = "minor"
    INFO = "info"


class AssessmentStatus(str, Enum):
    NO_ISSUES_DETECTED = "no_issues_detected"
    ISSUES_DETECTED = "issues_detected"
    NOT_ASSESSED = "not_assessed"
    NOT_APPLICABLE = "not_applicable"
    INSUFFICIENT_INFORMATION = "insufficient_information"


class EvidenceStatus(str, Enum):
    NOT_VERIFIED = "not_verified"
    VERIFIED = "verified"
    NOT_FOUND = "not_found"
    NOT_APPLICABLE = "not_applicable"


class BlockType(str, Enum):
    PARAGRAPH = "paragraph"
    TITLE = "title"
    HEADING = "heading"
    TABLE = "table"
    TABLE_CAPTION = "table_caption"
    FIGURE_CAPTION = "figure_caption"
    UNKNOWN = "unknown"


class TextBlock(BaseModel):
    block_type: BlockType = BlockType.UNKNOWN
    block_id: str = Field(min_length=1)
    text: str = Field(min_length=1)
    section: str | None = None
    page: int | None = Field(default=None, ge=1)
    paragraph: int | None = Field(default=None, ge=1)


class Evidence(BaseModel):
    block_id: str = Field(min_length=1)
    quote: str = Field(min_length=1)
    status: EvidenceStatus = EvidenceStatus.NOT_VERIFIED


class SourceReference(BaseModel):
    """Pointer to a source location without reproducing manuscript text."""

    block_id: str = Field(min_length=1)
    start_offset: int = Field(ge=0)
    end_offset: int = Field(gt=0)
    rationale: str = Field(min_length=1)
    status: EvidenceStatus = EvidenceStatus.NOT_VERIFIED

    @model_validator(mode="after")
    def validate_span(self):
        if self.end_offset <= self.start_offset:
            raise ValueError("Source reference end must exceed start")
        return self


class Finding(BaseModel):
    finding_id: str = Field(min_length=1)
    category: AssessmentCategory
    severity: Severity
    title: str = Field(min_length=1)
    description: str = Field(min_length=1)
    evidence: list[Evidence] = Field(default_factory=list)
    source_references: list[SourceReference] = Field(default_factory=list)
    recommended_action: str = Field(min_length=1)
    finding_kind: Literal["observed_issue", "missing_information"] | None = None


class ManuscriptData(BaseModel):
    manuscript_id: str = Field(min_length=1)
    title: str = ""
    abstract: str = ""
    keywords: list[str] = Field(default_factory=list)
    sections: dict[str, str] = Field(default_factory=dict)
    text_blocks: list[TextBlock] = Field(default_factory=list)
    full_text: str = ""
    source_format: str = ""
    extraction_warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_block_ids(self):
        block_ids = [block.block_id for block in self.text_blocks]

        if len(block_ids) != len(set(block_ids)):
            raise ValueError("Duplicate text block identifiers")

        return self


class AssessmentProvenance(BaseModel):
    """Application-assigned metadata for the supported offline simulation."""

    model_config = ConfigDict(
        extra="forbid", strict=True, frozen=True, revalidate_instances="always"
    )

    method: Literal["simulated"] = "simulated"
    provider_id: Literal["fake"] = "fake"
    model_id: Literal["predefined-response"] = "predefined-response"
    prompt_version: str = Field(min_length=1, max_length=128)
    response_schema_version: str = Field(min_length=1, max_length=128)
    supplied_block_count: int = Field(gt=0)
    assessed_block_count: int = Field(ge=0)

    @model_validator(mode="after")
    def validate_counts(self):
        if self.assessed_block_count > self.supplied_block_count:
            raise ValueError("Assessed block count exceeds supplied block count")
        return self


class LLMProvenance(BaseModel):
    """Application-assigned metadata for a budgeted external assessment."""

    model_config = ConfigDict(
        extra="forbid", strict=True, frozen=True, revalidate_instances="always"
    )

    method: Literal["llm"] = "llm"
    provider_id: Literal["openai"] = "openai"
    model_id: str = Field(min_length=1, max_length=128)
    prompt_version: str = Field(min_length=1, max_length=128)
    response_schema_version: str = Field(min_length=1, max_length=128)
    supplied_block_count: int = Field(gt=0)
    assessed_block_count: int = Field(ge=0)
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    estimated_cost_pln: Decimal = Field(ge=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def validate_counts(self):
        if self.assessed_block_count > self.supplied_block_count:
            raise ValueError("Assessed block count exceeds supplied block count")
        return self


class CategoryAssessment(BaseModel):
    category: AssessmentCategory
    status: AssessmentStatus = AssessmentStatus.NOT_ASSESSED
    summary: str = ""
    findings: list[Finding] = Field(default_factory=list)
    assessed_block_ids: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    provenance: AssessmentProvenance | LLMProvenance | None = None

    @model_validator(mode="after")
    def validate_assessment(self):
        if self.provenance is not None:
            if self.category != AssessmentCategory.METHODOLOGY:
                raise ValueError("Simulation provenance requires methodology category")
            if self.provenance.assessed_block_count != len(self.assessed_block_ids):
                raise ValueError("Provenance does not match assessed block count")

        for finding in self.findings:
            if finding.category != self.category:
                raise ValueError("Finding category must match assessment category")

        if self.status == AssessmentStatus.ISSUES_DETECTED:
            if not self.findings:
                raise ValueError("Issues detected status requires findings")

        incompatible_statuses = {
            AssessmentStatus.NO_ISSUES_DETECTED,
            AssessmentStatus.NOT_ASSESSED,
            AssessmentStatus.NOT_APPLICABLE,
        }

        if self.status in incompatible_statuses and self.findings:
            raise ValueError("Assessment status is incompatible with findings")

        if len(self.assessed_block_ids) != len(set(self.assessed_block_ids)):
            raise ValueError("Duplicate assessed block identifiers")

        return self


class ReportProvenance(BaseModel):
    """Versioned deterministic rules and a canonical journal-profile digest."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    engine_version: str = Field(min_length=1)
    journal_config_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class ScreeningReport(BaseModel):
    report_id: str = Field(min_length=1)
    manuscript_id: str = Field(min_length=1)
    manuscript_title: str = ""
    journal_name: str = ""
    provenance: ReportProvenance | None = None
    assessments: list[CategoryAssessment] = Field(default_factory=list)
    summary: str = ""
    limitations: list[str] = Field(default_factory=list)
    human_verification_required: Literal[True] = True

    @model_validator(mode="after")
    def validate_report(self):
        categories = [assessment.category for assessment in self.assessments]

        if len(categories) != len(set(categories)):
            raise ValueError("Duplicate assessment categories")

        finding_ids = [
            finding.finding_id
            for assessment in self.assessments
            for finding in assessment.findings
        ]

        if len(finding_ids) != len(set(finding_ids)):
            raise ValueError("Duplicate finding identifiers")

        return self

    @property
    def total_findings(self) -> int:
        return sum(len(assessment.findings) for assessment in self.assessments)

    @property
    def severity_counts(self) -> dict[str, int]:
        counts = {severity.value: 0 for severity in Severity}

        for assessment in self.assessments:
            for finding in assessment.findings:
                counts[finding.severity.value] += 1

        return counts


class JournalConfig(BaseModel):
    """Validated, immutable journal profile; permissions default to denied."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        revalidate_instances="always",
    )

    @model_validator(mode="after")
    def validate_keyword_limits(self):
        if (
            self.min_keywords is not None
            and self.max_keywords is not None
            and self.min_keywords > self.max_keywords
        ):
            raise ValueError("Minimum keyword count exceeds maximum")

        return self

    @model_validator(mode="after")
    def validate_required_metadata(self):

        required = {
            section.strip().casefold().replace("_", " ")
            for section in self.required_sections
        }

        if not self.abstract_required and "abstract" in required:
            raise ValueError("Abstract cannot be both optional and required")

        if not self.keywords_required and required.intersection(
            {"keywords", "key words"}
        ):
            raise ValueError("Keywords cannot be both optional and required")

        if self.keywords_required and self.max_keywords == 0:
            raise ValueError("Required keywords cannot have a maximum count of zero")

        return self

    max_title_words: int | None = Field(default=None, ge=1, strict=True)

    min_keywords: int | None = Field(default=None, ge=0, strict=True)

    max_keywords: int | None = Field(default=None, ge=0, strict=True)

    abstract_required: bool = Field(default=True, strict=True)
    keywords_required: bool = Field(default=True, strict=True)
    unique_keywords_required: bool = Field(default=False, strict=True)

    journal_name: str = Field(min_length=1)
    scope_description: str = ""
    scope_keywords: tuple[str, ...] = ()
    manuscript_type: str = "research_article"
    min_abstract_words: int | None = Field(default=None, ge=0, strict=True)
    max_abstract_words: int | None = Field(default=None, ge=1, strict=True)
    required_sections: tuple[str, ...] = ()
    language: str = "english"
    external_ai_allowed: bool = Field(default=False, strict=True)
    local_ai_allowed: bool = Field(default=False, strict=True)

    @model_validator(mode="after")
    def validate_abstract_limits(self):
        if (
            self.min_abstract_words is not None
            and self.max_abstract_words is not None
            and self.min_abstract_words > self.max_abstract_words
        ):
            raise ValueError("Minimum abstract length cannot exceed maximum length")

        return self
