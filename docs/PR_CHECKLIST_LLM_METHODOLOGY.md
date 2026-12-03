# Pull Request Checklist — LLM Methodology Foundation

## Scope
- [ ] The change is limited to provider-neutral methodology assessment foundations.
- [ ] No real provider adapter or network call is introduced.
- [ ] Deterministic screening behavior remains unchanged.
- [ ] No confidential or real manuscript is used in tests or examples.

## Data minimization
- [ ] Context is built only from explicitly selected `TextBlock` objects.
- [ ] `ManuscriptData.full_text` is not passed implicitly.
- [ ] References, funding, acknowledgements and unrelated sections are excluded by default.
- [ ] Source block identifiers and document order are preserved.
- [ ] Extraction warnings are retained without copying source text into logs.

## LLM output and source traceability
- [ ] LLM findings do not contain verbatim manuscript quotations.
- [ ] LLM findings use `SourceReference` block IDs and character offsets.
- [ ] Every referenced block was included in the assessment context.
- [ ] Every offset range is valid for the referenced extracted block.
- [ ] The application, not the LLM, assigns finding identifiers.
- [ ] The application, not the LLM, assigns source-reference verification status.
- [ ] `VERIFIED` means only that the location exists; it does not validate scientific reasoning.
- [ ] Legacy deterministic `Evidence.quote` behavior is preserved and kept separate from LLM source references.

## Validation and failure handling
- [ ] Unexpected response fields are rejected.
- [ ] Invalid enums and malformed responses are rejected.
- [ ] Incompatible assessment statuses and findings are rejected.
- [ ] Unknown block IDs and invalid offset ranges are rejected.
- [ ] Provider failure cannot erase deterministic findings.
- [ ] Provider failure and validation errors do not expose manuscript text.
- [ ] Human verification remains mandatory.

## Tests and CI
- [ ] Full test suite passes locally.
- [ ] Deterministic demo completes successfully.
- [ ] New tests pass without network access or API credentials.
- [ ] GitHub Actions checks pass.
- [ ] No unrelated files or generated artifacts are included.

## Review
- [ ] Documentation matches the implemented behavior.
- [ ] Remaining limitations are documented.
- [ ] Branch is up to date with the intended base branch.