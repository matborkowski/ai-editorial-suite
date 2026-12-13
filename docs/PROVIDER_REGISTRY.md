# Trusted Provider Registry

## Purpose

The provider registry is an additional allowlist for outbound LLM requests. It
binds approval to an exact provider/model pair and a set of data classifications.
An empty registry denies every external provider.

The registry supplements, and does not replace, the journal-level external-AI
permission and the processing-policy decision.

## Current implementation

- `ProviderApproval` defines an exact provider ID, model ID, enabled state and
  allowed data classifications.
- `ProviderRegistry` rejects duplicate provider/model pairs and defaults to an
  empty approval list.
- `authorize_external_provider` re-evaluates the processing policy and then
  checks the exact registry entry at the external-call boundary.
- `ProcessingRequest.provider_approved` remains an additional policy gate.
  It is caller-supplied and is not sufficient to authorize a provider.

## Trust boundary

A registry is trusted only when it is constructed by application startup from
deployment-controlled configuration. Do not construct it from manuscript data,
HTTP request fields, user-editable journal metadata, or environment values
writable by an untrusted user.

The current module accepts a registry object as an argument so that policy can
be tested without network access. This API alone cannot prove who constructed
that object. The application composition root must own the registry and inject
the same trusted instance into the provider invocation service. Do not expose
registry construction or mutation as a user-facing operation.

Before production use, define:
- who can approve or revoke provider/model pairs;
- how approval changes are reviewed and audited;
- where the configuration is stored and how its integrity is protected;
- whether public and synthetic data are separately authorized;
- how provider terms, retention, data residency and contractual conditions
  are reviewed for the intended processing purpose.

## Explicit non-goals

This registry does not establish legal compliance, provider security, source
document classification, user consent, or safe processing of confidential
manuscripts. It is one technical control in a larger authorization boundary.

The [external methodology service](../src/editorial_pipeline/screening/external_methodology.py)
checks the exact provider, model and synthetic classification before budget
reservation and dispatch. The [OpenAI adapter](OPENAI_PROVIDER.md) completed
one authorized M001 smoke call. This grants no continuing permission.
Further dispatch requires fresh owner approval and [preflight checks](API_PREFLIGHT_CONFIGURATION.md).
