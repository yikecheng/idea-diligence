# Published Binder case

The read-only case presents a browser rehearsal of **Research Reproduction Triage**. The evidence comes from Binder's public documentation. The founder brief is fictional. The rehearsal recorded accepting the link and adopting a follow-up plan. It collected no participant observations.

The case record was assembled from two retained observations of the same workflow. A local browser export supplied the exact brief, original plan, accepted excerpt, recommendation, adopted plan, and chronological database events. A separate observation of deployment revision `b82348e8d290a97d5f21ecb9ffc23f2738e392ab` supplied the hosted Run trace labels and confirmed both plans and the download control were visible. The checked-in JSON includes only the public fixture fields, the single reviewed source, and the associated events. Its source-artifact hashes identify the original retained records.

## Verify and replay

From a clean checkout, install the project requirements and run:

```sh
python -m scripts.verify_published_case
```

The command checks the record digests, opens the checked-in demo, accepts the recorded Binder link, applies the recommendation, and compares the resulting plan and event order to the published record. It uses an isolated temporary database and makes zero provider calls. The replay checks behavior on this particular fixture. Its events have their own timestamps.

```sh
python -m scripts.verify_published_case --hashes-only
```

This verifies the frozen historical record independently of changes in the current decision policy. A replay that differs from the historical decision returns a nonzero exit code. The SHA-256 digests use UTF-8 JSON with sorted keys, unescaped Unicode, and compact separators. The payload digest covers every top-level field except `integrity`. The section digests cover `baseline`, `evidence`, `decision`, and `history`.

[Published JSON](../evidence/binder_browser_case.json) · [Recorded build](https://github.com/yikecheng/idea-diligence/commit/b82348e8d290a97d5f21ecb9ffc23f2738e392ab) · [Binder source](https://mybinder.readthedocs.io/en/latest/introduction.html)
