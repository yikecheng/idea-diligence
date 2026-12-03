# Idea Diligence

Idea Diligence helps founders decide what to test before building. It connects assumptions to source passages, proposes changes to the next experiment, and preserves the founder’s decisions as the evidence changes.

MIT 1.125 Agentic Engineering, Fall 2026 · EK (Yike) Cheng

| Final deliverable | Open |
| --- | --- |
| Final presentation video | [Watch on YouTube](https://youtu.be/-xXWxKefw3w) |
| Final presentation slides | [View or download slides (PDF)](docs/Idea-Diligence-Final-Slides.pdf) |
| Interactive demo | [Open Idea Diligence](https://idea-diligence.streamlit.app/) · [Published Binder case](https://idea-diligence.streamlit.app/?case=binder) |
| Engineering and evaluation | [Architecture](ARCHITECTURE.md) · [Validation](VALIDATION.md) · [Evidence index](evidence/README.md) · [Documentation index](docs/README.md) |

## Try the demo

The public site runs without API keys. From **Workspace home**, choose **Open Research Reproduction Triage demo**. In **Overview → Review the next decision**, find the Binder passage and click **Confirm evidence**. Review the proposal, then click **Use suggested follow-up** to save it as a separate version. **View experiment plans** shows the original and follow-up. **Run trace** records why the plan changed.

Binder already lets researchers share a runnable repository. The follow-up makes a runnable setup available in both conditions when possible, then varies access to the failure report. The experiment is planned. **Published case** shows the saved source and both plans from the browser rehearsal. [Replay the published case](docs/PUBLISHED_BINDER_CASE.md)

## Run locally

Use Python 3.12 from the repository root.

    python3.12 -m venv .venv
    source .venv/bin/activate
    python -m pip install -r requirements.txt
    python -m streamlit run app.py --server.address 127.0.0.1

Open the URL printed by Streamlit. The local app persists analyses in SQLite. Run the hosted entry point to reproduce the public visitor experience.

    python -m streamlit run streamlit_app.py --server.address 127.0.0.1

The hosted app isolates records by browser session. Download the decision memo or JSON run record to keep it. In **New idea**, enter your own assumptions and sources. **Find public sources** can use Hacker News Search and Mwmbl without model keys.

### Optional live AI research

Copy the [.env.example](.env.example) template to **.env**, fill in **OPENAI_API_KEY** and **TAVILY_API_KEY**, and run **source .env** before starting **app.py**. Open **New idea → AI research**, enter a public or fictional brief, and confirm external processing. The run sends the brief and selected passages to the configured model and sends focused queries to Tavily. [Provider audit and key setup](docs/LIVE_PROVIDER_AUDIT.md)

## How the agent works

1. GPT drafts assumptions and focused search queries. Python ranks the assumptions by impact and uncertainty.
2. Tavily retrieves public passages. GPT links the passages to assumptions and drafts a test.
3. Python checks the source links and the test target. The founder reviews the evidence and decides whether to save a follow-up. SQLite preserves versions and the activity trace.

The configured agent allows up to two model calls and five searches per run. The published demo reads a saved case. [Architecture and design decisions](ARCHITECTURE.md)

## Reproduce and inspect

    python -m pip install -r requirements-dev.txt
    python -m pytest -q
    python -m scripts.benchmark_workflow
    python -m scripts.verify_published_case
    python -m zipfile -e evidence/search-study.zip evidence
    python evidence/search-study/verify.py

| Check | Observed result |
| --- | --- |
| Automated tests | **163 passed.** Covers evidence and outcome validation, plan revisions, persistence, session isolation, and scripted provider failures. |
| Offline benchmark | **8 of 8** fixture cases passed with scripted providers. |
| Binder rehearsal and replay | The follow-up preserved the original plan and trace. Offline verification reproduced the saved record without provider calls. |
| Paired search | Across the same **10** simulated founder scenarios, ideas with usable evidence rose from **6 of 10 to 7 of 10**. Source usefulness was reviewed with AI assistance. |
| One masked comparison | The workspace scored **8/10** and the standard prompt **7/10** on experiment design. The prompt fit the starting question better and was the AI founder proxy’s preference. |
| Provider audit | Readiness and scripted failure paths were checked. Live model and search cost, latency, and quality still need a credentialed run. |

[Verification commands and results](docs/FINAL_SUBMISSION_CHECKS.md) · [Paired search results and artifacts](evidence/search-study-summary.md) · [Masked comparison record](evidence/repro_comparison.json)

These results show how the software behaves. The next step is to recruit founders, interview and observe how they work, and measure what they learn when they run the proposed experiments. [Participant evaluation plan](docs/ONE_CASE_PROTOCOL.md)

## Repository guide

| Path | Contents |
| --- | --- |
| **app.py**, **streamlit_app.py** | Local and hosted Streamlit entry points |
| **idea_diligence/** | Research orchestration, evidence and decision rules, storage, and exports |
| **fixtures/**, **evidence/** | Demo inputs, paired search records, Binder replay, and evaluation artifacts |
| **tests/**, **scripts/** | Automated tests, offline benchmark and replay, and provider audit |
| **docs/** | [Documentation index](docs/README.md), evaluation methods, and final slides |

[Yinuo Zhao’s Casework](https://github.com/inorrr/agentic-legal-research) informed the submission’s documentation layout and emphasis on inspectable evidence. [Original project proposal and discussion](https://github.com/onexi/ps06/pull/33)
