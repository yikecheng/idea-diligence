# Idea Diligence

Idea Diligence helps early-stage founders and product teams decide what to test before building. Describe an idea, inspect and review the evidence behind its assumptions, then record the experiment outcome and the decision it informs.

MIT 1.125 Agentic Engineering · Fall 2026 · EK (Yike) Cheng · Founder workspace

[Open the live website](https://idea-diligence.streamlit.app/) · [Inspect the published Binder case](https://idea-diligence.streamlit.app/?case=binder) · [Final demo walkthrough](FINAL_DEMO.md)

## Try it

Use Python 3.12. From this repository:

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
streamlit run app.py --server.address 127.0.0.1
```

Open the local URL printed by Streamlit. Choose **Open Research Reproduction Triage demo**. In **Overview**, review Binder's original passage, click **Confirm evidence**, and compare the proposed change. **Use suggested follow-up** saves it and updates **Active experiment**. **View experiment plans** shows the original and the follow-up. The audio briefing and return deadline examples appear under **Explore another case**. These examples use curated public excerpts without provider requests.

**View published case** opens a read-only record of the Binder browser rehearsal. It includes the public source, exact original and adopted plans, chronological history, and a JSON download. The founder brief is fictional and the case records plan adoption. [Verify and replay the published case](docs/PUBLISHED_BINDER_CASE.md)

The public deployment entry point is `streamlit_app.py`. It keeps analyses and evaluation records in a separate temporary SQLite workspace for each browser session. Visitors can use the curated cases and public discussion search without API credentials. Download a memo or comparison result before leaving the session. The local entry point, `app.py`, supports persistent saved analyses and optional credentialed research.

1. **Overview** shows the current research priority and active experiment. Review evidence, decide whether to adopt a suggested change, or record a change in assumption risk.
2. **Research** saves public discussion searches and lets you attach a source excerpt to a specific assumption.
3. **Evidence** shows source passages and lets you accept, question, or exclude a link. A founder-supplied excerpt contributes context, and your proposed interpretation stays visible.
4. **Experiment** records a measurable test, result provenance, and a decision to continue, revise, or stop. **Share the experiment** downloads the saved protocol and, for count rules, a version-bound CSV template. After running the test, return the anonymous scorecard to check it against the saved minimums. Earlier plans and outcomes remain available.
5. **Run trace** records the initial analysis and subsequent changes. **Overview** exports a decision memo with the risk revisions, sources, and test history. Open the HTML memo in a browser to print or save it as PDF.

Analyses and study records are stored in SQLite on this device. Earlier midpoint databases gain the additional tables when they open.

### Start a new idea without credentials

Select **New idea → Local evidence review**. Enter one to five assumptions and optionally attach your own source excerpts. The workspace ranks your scores and keeps the founder-supplied excerpts as context. You can save a test plan in the intake or add one later from **Experiment**. The initial analysis and test threshold remain inspectable after results are entered.

**Find public sources** sends the public keywords you enter to Hacker News Search. If no discussion title matches the main topic, the app looks for publisher pages with Mwmbl. It tries focused query variations and shows each attempt. It labels pages with a retrieved passage or a link only. Open a link-only result to verify and attach the original passage. The saved source carries the search-round ID and how its text was obtained. [Hacker News Search API](https://hn.algolia.com/api) · [Mwmbl developer API](https://developer.mwmbl.org/)

**Confirm evidence** records the review and creates a recommendation to keep, refine, or redirect the active planned experiment. The key-free policy shows the source, reasons, and each changed field. A recommendation to keep identifies the reason, such as insufficient evidence, conflicting evidence, or a plan that already addresses the finding. Optional fields record how closely the page matches the audience and workflow, a verified finding, and the recruitment limit. **Use suggested follow-up** saves a separate plan. **Keep current plan** records your decision. Earlier plans, outcomes, and suggestions remain in the history.

**Run trace → Download run record (JSON)** exports the brief, searches (including empty or failed attempts), source and review history, experiment versions, suggestion decisions, and trial records. Download it before leaving the temporary public session.

A supplied excerpt without an applicability review stays available as context. Select **Fit to this experiment** before accepting a directional finding as a basis for a protocol change. Confirm only the audience and workflow overlap supported by the passage.

### Live AI research

Live mode uses an OpenAI-compatible endpoint and Tavily search. Copy `.env.example` to `.env`, fill in your own keys locally, and run `source .env` in the shell that starts Streamlit. `OPENAI_MODEL` and `OPENAI_BASE_URL` are optional overrides. In the idea brief, consent to external processing and select **Run live analysis**. The model gets the brief and relevant retrieved evidence. Tavily gets queries derived from the brief. Use public or fictional ideas when recording and keep API keys, private briefs, and local databases outside Git.

## What to look for

- **Assumption ranking.** Each assumption expresses something that needs to be true. Impact and uncertainty determine which open question merits early attention.
- **Traceable claims.** Follow an evidence link from an assumption to a passage and its original source. A source can support, challenge, or contextualize an assumption. A missing or irrelevant source leaves the assumption open.
- **A falsifiable next step.** The experiment describes the participants or inputs, procedure, measurable threshold, and what to do if the result goes either way.

Product documentation can establish that a competing feature exists. Customer interviews and observed behavior are needed to learn whether the proposed audience has a recurring problem, switches, or pays. The experiment is a recommendation and remains for the founder to run.

## Evaluate a class idea

Open **Evaluation Lab** and choose **Show completed internal comparison** to see one masked comparison carried through from the starting test to a revised action. The case was inspired by the public ReproScout project. A model gave the reviewer assessment and a separate model played the founder. This supplies no classmate feedback or participant outcomes. [Read the complete comparison](evidence/repro_comparison.json)

For a participant comparison, freeze the founder’s biggest uncertainty and the test they would run today. Run the three methods within the frozen budget, remove recognizable method names, and paste the outputs. Share the **Download masked review packet** export with the reviewer and founder. Record whether the test would answer the original question, what action the founder would now take, and which output they preferred. The lab reveals the conditions once the submissions are complete. [One-case protocol](docs/ONE_CASE_PROTOCOL.md)

## Capture a live research run

Use `python -m scripts.live_audit check --case stage-cue-handoffs` to check credential availability without requests. With both keys loaded locally, run `python -m scripts.live_audit run --case stage-cue-handoffs --allow-external`. The audit uses a new fictional brief and retains the run, failures, usage, estimated model cost when available, and source-review queue. The receipt command exports usage and review totals. [Provider audit instructions](docs/LIVE_PROVIDER_AUDIT.md) · [Validation record](VALIDATION.md)

## Reproduce and inspect

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m scripts.benchmark_workflow
python -m scripts.verify_published_case
```

- [Architecture and engineering decisions](ARCHITECTURE.md)
- [Validation and final evaluation plan](VALIDATION.md)
- [Investor review and browser rehearsal records](docs/INVESTOR_REVIEW.md)
- [Professor and founder review with engineering benchmark](docs/REVIEW_AND_BENCHMARK.md)
- [Midpoint rehearsal and recording script](MIDPOINT_WALKTHROUGH.md)
- [Startup pitch walkthrough](PITCH_WALKTHROUGH.md)
- [Live demo steps and fallback](LIVE_DEMO_RUNBOOK.md)
- [Proposal submission](https://github.com/onexi/ps06/pull/33) and [Abel’s proposal feedback](https://github.com/onexi/ps06/blob/main/yikecheng/feedback_abel.md)

Yinuo Zhao’s legal research prototype was a benchmark for inspectable evidence, bounded research, and reporting the limits of verification. Idea Diligence’s workflow and implementation were developed separately with Codex assistance. [Benchmark repository](https://github.com/inorrr/agentic-legal-research)
