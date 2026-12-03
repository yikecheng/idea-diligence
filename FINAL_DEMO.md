# Final demonstration

[Watch the final presentation](https://youtu.be/-xXWxKefw3w) · [View the slides](docs/Idea-Diligence-Final-Slides.pdf) · [Open the live app](https://idea-diligence.streamlit.app/) · [Open the saved case](https://idea-diligence.streamlit.app/?case=binder)

## Try the interactive Binder case

1. From **Workspace home**, open **New idea** to see the idea brief and assumption inputs.
2. Return to **Workspace home** and select **Open Research Reproduction Triage demo**. In **Overview**, scroll to **Review the next decision**.
3. Find **Binder · Get started** and use **Open original source** to inspect the public documentation. Compare it with the displayed passage.
4. Click **Confirm evidence**. The proposal makes a runnable setup available in both conditions when possible, so the experiment varies access to the failure report.
5. Choose **Use suggested follow-up** to adopt the suggestion. The app saves the follow-up as a separate version. Open **View experiment plans** to inspect both, or **Run trace** to see the review and adoption events.

The example demonstrates how a documented capability can change an experiment plan. The proposed experiment has no participant results. The read-only **Published case** includes the source, both protocols, the decision rule, the timeline, and a downloadable JSON record.

## Inspect the implementation

- [Architecture](ARCHITECTURE.md) describes the GPT and Tavily research engine and Python validation.
- [Experiment suggestion rules](idea_diligence/experiment_suggestions.py) produce a reviewable change from confirmed evidence.
- [Storage](idea_diligence/storage.py) preserves versions and records what the founder chose.
- [Validation](docs/FINAL_SUBMISSION_CHECKS.md) gives the local commands for the software checks, replay, and evaluation artifacts.

If Streamlit asks to wake the app, wait for **Workspace home**. The [local run instructions](README.md#run-locally) also reproduce the curated case without keys.
