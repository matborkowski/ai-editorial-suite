# Real-document pilot protocol v0.2

**Original protocol date** 2026-12-25

**Amended** 2026-12-29
**Status** Exploratory pilot in progress. RM001b eligibility unresolved.

**Scope:** Authorized public DOCX inputs, deterministic CLI only.

## 1. Purpose

Evaluate whether the AES MVP can ingest and deterministically screen full-length
scientific documents representative of research and review articles. Explore
differences between a public preprint and an eligible later version of the
same research when both inputs qualify. This is a feasibility pilot, separate from the frozen synthetic
scientific benchmark. It establishes neither scientific validation nor deployment
readiness.

## 2. Registered document set

| ID | Type and version | Bibliographic title | Identifier |
| --- | --- | --- | --- |
| RM001a | Research article, preprint | Antioxidant Properties of Rapeseed Pomace and Selected Edible Oils Measured by Direct Electrochemical Methods | [10.2139/ssrn.5369111](https://doi.org/10.2139/ssrn.5369111) |
| RM001b | Author manuscript candidate, exact version unverified. DOI identifies the related Molecules article only | Tocopherols and Antioxidant Potential of Rapeseed Pomace: A Multi-Method Evaluation for Food and Feed Applications | [10.3390/molecules30224405](https://doi.org/10.3390/molecules30224405) |
| RM002 | Review article, version of record, Polimery (2025) | Antioxidants in biodegradable food packaging polymer materials – a review | [10.14314/polimery.2025.7.1](https://doi.org/10.14314/polimery.2025.7.1) |

The owner confirmed RM001a and RM001b are versions of the same research and
agreed to include all three documents on 2026-12-25. They represent two distinct
works, one of which has paired versions. Bibliographic metadata do not establish
access to a matching DOCX file or processing permission.

### Version correction for RM001b

The local author manuscript uses an Antioxidants review template. Its author
list differs from the [publisher record](https://www.mdpi.com/1420-3049/30/22/4405)
and [PubMed record](https://pubmed.ncbi.nlm.nih.gov/41302463/). The comparison
does not establish which scientific content changed or why. Do not describe
the file as the version of record or assume that only formatting changed.

Record RM001b as blocked for further screening and paired analysis pending
evidence of public release of that version, authorization and the checks in
section 3. Keep prior runs in the private deviation log as development
observations only. Identify the revisions informed by those observations.
Do not count those runs as eligible pilot outcomes or independent validation.
If a different eligible document replaces it, assign a separate input revision,
preserve the original record and repeat the applicable checks and runs.
Report the pair as not assessed if no eligible later version is available.

## 3. Inputs and authorization

- Obtain the corresponding authorized DOCX files from the author. Verify the
  actual version against the DOI record. Use only material publicly released
  in that version and authorized for this purpose; check comments, tracked
  changes, hidden text and embedded material for restricted content.
- Record the input version, provenance, permission, date, exact file SHA-256,
  file size and any format conversion or other modifications. Preserve originals
  unmodified. If only a PDF is available, defer rather than silently convert it.
  Any authorized conversion must be recorded as a separate derived input and its
  layout and extraction limitations must be assessed.
- Use classification `public` and explicit authorization in the supported local
  DEMO CLI. Never classify real documents as synthetic. Keep the documents, hashes,
  review notes and detailed results in a protected local directory outside Git.
  Do not upload manuscripts or raw results to CI, the synthetic-only UI,
  external AI providers or public issue trackers.
- The owner is a coauthor of all three documents. Record prior exposure, and
  declare the pilot as owner-only exploratory assessment. Obtain appropriate
  processing permissions before ingestion; document selection alone grants no
  permission to process restricted material.

## 4. Procedure

1. Record the clean checkout revision, deterministic engine version, journal
   configuration provenance and SHA-256, runtime and date. Use the same
   configuration for both RM001 versions. The existing fictional journal profile
   is a demonstration policy and does not represent the publication requirements
   of either real journal. Mark profile-dependent findings accordingly.
2. Before inspecting AES output, review each authorized input manually and record
   the expected detectable structural or formal issues, ambiguous cases and
   the applicable rule identifiers/categories where available. Do not treat
   peer-reviewed or published text as necessarily issue-free. Do not alter the
   manuscript to meet application assumptions.
3. Run each authorized DOCX independently in the offline CLI from a clean
   checkout. Repeat on the same input/configuration once to check the consistency
   of deterministic aggregate summaries. Use the actual authorized local file
   path and keep all output outside Git. Example (PowerShell):

   ```powershell
   python main_editorial.py --path "$path" --classification public --authorized
   ```

   The command exposes an allowlisted aggregate summary, not a detailed
   manuscript report. Record exit status, completion, category statuses, total
   finding count and the human-verification flag. Compare expected categories
   and count summaries with explicit limitations. The existing CLI cannot
   support a finding-level manual adjudication or extraction completeness audit
   from its summary alone. Report those as not assessed unless a separately
   reviewed, authorized local inspection procedure becomes available; never
   serialize raw pipeline results to bypass the boundary.
4. For an eligible RM001 pair compare the two authorized versions manually before viewing AES
   results. Record each relevant difference with section/locations, direction
   and category (editorial or formatting change; reporting clarification;
   methodological or statistical correction supported by evidence; other or
   uncertain). Do not attribute changes to peer review unless documented.
   Record whether a difference is within the implemented deterministic rules.
   Compare aggregate outcomes descriptively. A decrease or increase in finding
   count alone does not establish that AES detected a particular correction.
5. For RM002 account for review-specific structure. Do not penalize the absence
   of experimental methods or original results solely because it is a review.
   Distinguish application/profile limitations from document defects. Record
   unexpected or potentially inappropriate category results for human review.

## 5. Private result record

One record per input and run: ID/version, local input hash, authorization
status, runtime/revision, rules/configuration identification where available,
completion/exit status, finding count, category statuses, human-verification
flag, repeated-run agreement, limitations and owner disposition. Preserve raw
allowlisted summaries privately and retain an independent human comparison log.

A future, separately approved local detailed inspection may add verified
finding-to-reference matches, false alarms, missed expected issues and
unassessed regions. Do not infer these from summary counts and do not compute
precision or recall from them. Use explicit `not_assessed`, `unresolved` or
`not_applicable` where appropriate instead of treating absent information
as success.

## 6. Technical completion and reporting

Report each input as completed, blocked, failed or not run. Successful
ingestion and deterministic summary agreement are evidence of software
feasibility on those inputs only. Record profile mismatch, import/section
coverage limitations and all observed failures; do not silently exclude
documents. If deterministic results differ between identical runs, investigate
before interpreting them. Actual finding-level usefulness and methodology
assessment are separate, currently unassessed outcomes.

Report the disposition of all three registered inputs and the two underlying
works, including any blocked comparison and prior exposure to the outputs. No pooled accuracy estimate, independent validation
claim, confidence interval or deployment decision follows from this pilot.
Do not use the corpus to tune or replace the frozen development/test cases
or to reinterpret their metrics. Maintain separate versions and records.

## 7. Restrictions and outstanding prerequisites

The current CLI allows appropriately authorized public documents for
deterministic DEMO screening. The synthetic-only UI and external methodology
service remain unchanged. The deterministic engine does not assess scope,
scientific methodology or statistics. A future real-document LLM experiment
would require separately approved scope, privacy and authorization review,
provider permissions, experimental protocol and cost approval. This protocol
does not authorize any API call or new data-processing capability.

Before execution: verify the authorized matching DOCX inputs, record the
input manifest privately, verify the intended clean checkout and confirm
the applicable review and technical prerequisites. The original protocol preceded execution. This amendment records a
version discrepancy without publishing private run data.

See [privacy policy](PRIVACY_POLICY.md), [MVP specification](MVP_SPECIFICATION.md)
and [scientific benchmark protocol](SCIENTIFIC_BENCHMARK_VALIDATION_PROTOCOL.md).

## 8. Optional local diagnostic aggregates (RMP-05)

For an explicitly authorized public or synthetic DOCX, the local deterministic
CLI may add aggregate counts by fixed rule family, category and severity:

```powershell
python main_editorial.py --path "$path" --classification public --authorized --diagnostics
```

The ordinary summary remains unchanged. The diagnostic output uses static
labels, never full finding identifiers or document-derived suffixes, free-form
finding text, source locations, evidence, file paths or manuscript content.
Unknown rule families are counted as `UNCLASSIFIED`. The output is not a
finding-level report and cannot establish individual matches, false alarms,
recall or extraction completeness. The CLI has no new report persistence,
network activity, input classification or provider authorization. Retain all
real-document results privately outside Git. The same authorization and
processing restrictions apply.


## 9. Extraction warning review (RMP-19)

For eligible inputs, keep the original COMP-008 total and record warning
families separately in the private review log. Distinguish inferred metadata,
paragraphs containing drawing objects, unresolved heading structure and other
extraction limits. A warning counts an extraction event, not an editorial
defect or a distinct figure. If only the aggregate is known, leave the current
breakdown unresolved. Do not transfer a prior breakdown across code revisions.
Keep ambiguous branches outside methodology context. Use synthetic fixtures
to check heading behavior without processing blocked inputs.
