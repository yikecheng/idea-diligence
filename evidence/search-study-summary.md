# Ten-case paired search study

[Download all case notes, paired capture receipts, comparison ratings, and the offline verifier](search-study.zip).

This evidence pack documents an observed engineering evaluation. The search paths ran against public services on November 30, 2026 UTC. The project presentation identifies PM Never Sleep as the inspiration for the ten ideas. The study used simulated founder briefs, roles, decisions, and test plans. No customer experiments or founder interviews were conducted in this study.

## Results

| Measure | Previous search | Improved search |
| --- | ---: | ---: |
| Ideas with at least one usable source | 6 of 10 | 7 of 10 |
| Usable sources | 9 | 11 |
| Off-topic sources | 10 | 7 |
| Leads that still need verification | 10 | 15 |
| Cases that fell back to public web search | 8 of 10 | 8 of 10 |
| Fallback queries | 18 | 26 |

Accepting a source link alone changed the proposed plan in **0 of 10** cases between versions. Providing a checked finding and its effect changed a plan in **1 of 10** cases. The new podcast-caption source documented SRT and plain-text exports. Its explicit evidence review led the app to add an export-format observation to the existing experiment and retain the original outcome measure and threshold. The evidence bundle includes individual case notes and a machine-readable comparison.

## Method

1. The two arms shared the same ten briefs, original plans, queries, and captured Hacker News responses. Each arm then ran its own fallback policy and preserved the attempts and retained candidates. The previous arm used the code at `ffa97dbaa2f4205aa0393f858e6fb89580edc353`. Captured module hashes and start time are available in the revision receipt.
2. Two AI-assisted desk reviews inspected public pages. They marked a candidate **usable** when it supported a specific assumption or experimental choice, a **lead** when it needed more verification, or **off-topic** when it had no useful bearing on the brief. Source links and page content were visible during review.
3. The review phase applied the current recommendation policy to both arms. We compared accepting a link alone with giving an explicit finding and its intended effect. This holds the recommendation policy fixed while comparing retrieval.
4. A separate offline replay exercised the approval path on archived passages. All ten recorded checks passed. Each of two simulated approvals created exactly one follow-up, and one simulated rejection created none. See the retained replay decisions.

These measurements describe the captured ten cases. Search rankings and pages can change. Three cases still had no usable automatically retrieved evidence after the change. A separate public-source follow-up investigated those three gaps and was excluded from the totals. The search study used Hacker News and public web and publisher retrieval. The separate [masked one-case comparison](repro_comparison.json) tested the plan-review workflow with AI reviewers. The [provider audit](../docs/LIVE_PROVIDER_AUDIT.md) describes the credentialed GPT and Tavily path and its remaining validation gap.

## Case files

| Case | Usable sources before | Usable sources after | Finding |
| --- | ---: | ---: | --- |
| 01 · Invoice follow-ups | 3 | 3 | Shared sources and unchanged plan. |
| 02 · Clothing repair | 0 | 0 | Found leads but no evidence for faster photo triage. |
| 03 · Café food waste | 1 | 1 | Kept the campus process example and removed off-topic household data. |
| 04 · Podcast captions | 0 | 1 | A documented export format improved the guided procedure. |
| 05 · Repo onboarding | 1 | 1 | Both arms preserved the same tool evidence and plan. |
| 06 · Office hours | 2 | 2 | Preserved useful Penn and Submitty evidence and removed weak results. |
| 07 · Museum access | 1 | 1 | Kept the venue access source and excluded taxi-related pages. |
| 08 · Tool lending | 1 | 2 | Added the LA County Library workflow. The planned test remained open. |
| 09 · Food truck closures | 0 | 0 | A city directory did not identify closure segments and times. |
| 10 · Cold-case energy | 0 | 0 | Removed an irrelevant paper. Device specifications needed manual review. |

## Inspect and verify

From the repository root, extract the archive and run the verifier:

    python -m zipfile -e evidence/search-study.zip evidence
    python evidence/search-study/verify.py

The archive contains the original ten briefs and plans, query history and source receipts for both arms, ten case reviews, before-and-after ratings, decision replay receipts, one separately tracked manual follow-up, and the offline verifier. The archive’s index links to each artifact. The verifier recomputes the measured counts and checks the saved approval records without network requests. [Application verification](../docs/FINAL_SUBMISSION_CHECKS.md)
