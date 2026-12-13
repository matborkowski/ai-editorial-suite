# AES API preflight configuration

Configuration reviewed on 2026-12-10. One authorized synthetic M001 smoke call completed. No additional live dispatch is approved. Verify all assumptions again before requesting approval.

## Reviewed configuration

- Provider: OpenAI direct Responses API.
- Model: `gpt-6.2-sol` (catalog ID; access demonstrated by M001).
- Standard processing: `service_tier="default"`.
- Reasoning effort: medium.
- Output cap: 4096 tokens, including billed reasoning tokens.
- Conservative input reservation: 20000 tokens.
- Standard short-context input: USD 2 / million tokens.
- Standard short-context output: USD 10 / million tokens.
- Cached input: USD 0.10 / million tokens.
- Cache write: USD 2.50 / million tokens.
- Prompt cache: implicit mode, minimum TTL 30 minutes.
- Effective budget conversion: PLN 5.50 / USD, an allowance rather than a market exchange rate.
- Total software budget: PLN 100.
- Cache-aware reservation: PLN 0.500280 per call.
- Planning estimate for 180 benchmark calls (60 development and 120 test) at these rates, PLN 90.050400. M001 is separate. This estimate does not establish available funds or authorize any calls.

Sources (reviewed 2026-12-08):
- https://developers.openai.com/api/docs/models/gpt-6.2-sol
- https://developers.openai.com/api/docs/pricing
- https://developers.openai.com/api/docs/guides/model-selection
- https://nbp.pl/statystyka-i-sprawozdawczosc/kursy/tabela-a/ (2026-12-07: USD 4.0919 PLN)

## Offline check

Run from the repository root without setting any live approval or credentials.

```powershell
python -m scientific_benchmark.api_smoke
```

The default command prints a fixed dry-run summary. It does not check the
environment, model, rates, ledger or prior attempt marker. M001 was a
one-shot test. Never clear or bypass its marker. For a separate proposed
experiment, first verify [benchmark prerequisites](../scientific_benchmark/README.md#readiness-and-remaining-prerequisites),
final review and CI for the intended revision, the call limit, remaining
shared budget and conservative maximum cost.
Obtain explicit owner approval for that scope and cost.

The historical smoke configuration uses `AES_OPENAI_MODEL`, `AES_USD_TO_PLN`,
`AES_INPUT_USD_PER_MILLION`, `AES_OUTPUT_USD_PER_MILLION`,
`AES_CACHED_INPUT_USD_PER_MILLION` and `AES_CACHE_WRITE_USD_PER_MILLION`.
These settings are unnecessary for the dry run. Keep API
credentials out of Git, shell history, chat, logs and CI. Before a live test,
confirm model access and billing in the API project, recheck prices, use a
dedicated project key, and confirm the remaining review gates. Do not delete
the shared budget ledger or attempt marker to circumvent safety controls.

## Limitations

The pricing assumptions are not a provider billing guarantee. Pricing may
change; taxes, cache-write charges and other billing dimensions can differ.
The effective conversion is a planning allowance, not a guarantee of taxes
or exchange rates. The input bound is not a certified tokenizer count.
A 4096-token output cap may truncate reasoning and structured output; do not
automatically retry or increase it without revisiting the budget. The model
catalog lists the alias, not a verified immutable snapshot. The current
smoke entry point trusts local environment configuration; the documented
rates must be reviewed before dispatch and must not be changed during a run.
M001 demonstrated model access and structured response acceptance. The original local estimate was PLN 0.047751 for 1271 input and 614 output tokens. Detailed cache usage was not recorded. Cache-aware billing reconciliation and explicit cache options remain unverified against a live response.

The smoke entry point rejects prices and conversion rates below the reviewed configuration. These static minimums are not a dynamic provider price guarantee. They are not automatically bound to the configured model ID. The selected model and applicable prices must be reviewed before any additional live experiment.
