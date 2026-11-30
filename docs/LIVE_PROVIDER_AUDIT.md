# Run a fresh provider audit

The Stage Cue Change Handoffs brief is fictional. It contains no personal data, customer observations or prerecorded sources. It is separate from the curated browser demonstrations and the ten earlier cases.

## Check and run

From a project shell with the dependencies installed:

```sh
python -m scripts.live_audit check --case stage-cue-handoffs
```

The check prints credential presence and the workflow budget. It makes zero provider requests. The shell reads `OPENAI_API_KEY` and `TAVILY_API_KEY`. The existing `.env.example` is a template for loading these values locally.

With both variables loaded:

```sh
python -m scripts.live_audit run --case stage-cue-handoffs --allow-external
```

The command sends the fictional brief and relevant excerpts to the configured model. Tavily receives the model's public search queries. The production workflow allows two model calls, five searches and a 75-second run window. The private `.local/live-audit/` path printed by the command contains an immutable `run.json` and a `review-queue.txt`. Treat the capture and individual source reviews as local records. A partial result retains the completed stages, source records, warnings and usage that the providers returned. Rerunning creates a separate bundle.

## Review and share

Open the original pages from the review queue and check two things for each linked source. First, verify that the captured words appear on the page. Then assess whether they warrant the stated relationship to the assumption. A product description can establish what a vendor advertises. Its relevance to actual theater operators remains a question for the experiment.

Substitute the printed capture path and the actual assumption and source IDs. Use verdicts that reflect what you checked.

```sh
AUDIT_CAPTURE="/path/printed/by/run.json"
python -m scripts.live_audit review "$AUDIT_CAPTURE" A1 S1 \
  --passage located --inference unclear --reviewer 'Reviewer initials' \
  --reviewer-type human --note 'The feature appears on the page; applicability to the target group is unclear.'
python -m scripts.live_audit status "$AUDIT_CAPTURE"
python -m scripts.live_audit receipt "$AUDIT_CAPTURE"
```

Use `--reviewer-type ai-assisted` when the source check is performed with AI assistance. The shareable receipt includes the capture digest, numeric usage, stage counts, status, and source check coverage. The detailed URLs, excerpts, search queries, and review notes are in the private bundle. Model cost in the report is estimated at listed rates when supported; billed Tavily cost is unknown. Run status describes software execution. Review status separately describes source coverage and which inferences were warranted.

## Verify the failure path offline

```sh
python -m pytest -q tests/test_live_audit.py tests/test_provider_integration.py
```

These tests script provider responses. They cover a rate-limited Tavily query, incomplete evidence assessment, credential and consent checks, partial capture, and receipt sanitization. They make zero external requests and produce no live cost or quality measurements.
