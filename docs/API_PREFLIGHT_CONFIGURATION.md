# AES API preflight configuration

Reviewed: 2026-12-08. Synthetic smoke test only; live dispatch is not yet approved.

## Reviewed configuration

- Provider: OpenAI direct Responses API.
- Model: `gpt-6.2-sol` (catalog ID; project access not verified).
- Standard processing: `service_tier="default"`.
- Reasoning effort: medium.
- Output cap: 4096 tokens, including billed reasoning tokens.
- Conservative input reservation: 20000 tokens.
- Standard short-context input: USD 2 / million tokens.
- Standard short-context output: USD 10 / million tokens.
- Effective budget conversion: PLN 5.50 / USD, an allowance rather than a market exchange rate.
- Total software budget: PLN 100.
- One reservation: PLN 0.445280; 181 calls including smoke: PLN 80.595680.

Sources (reviewed 2026-12-08):
- https://developers.openai.com/api/docs/models/gpt-6.2-sol
- https://developers.openai.com/api/docs/pricing
- https://developers.openai.com/api/docs/guides/model-selection
- https://nbp.pl/statystyka-i-sprawozdawczosc/kursy/tabela-a/ (2026-12-07: USD 4.0919 PLN)

## Local non-secret configuration

PowerShell (do not set live approval or execute the smoke test yet):

```powershell
$env:AES_OPENAI_MODEL = "gpt-6.2-sol"
$env:AES_INPUT_USD_PER_MILLION = "2"
$env:AES_OUTPUT_USD_PER_MILLION = "10"
$env:AES_USD_TO_PLN = "5.50"
python -m scientific_benchmark.api_smoke
```

This dry run does not validate account access or contact OpenAI. Keep API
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
Provider-side access, actual billing and schema acceptance remain untested.
