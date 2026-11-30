# Idea Diligence final demo · 3:30

Open the [public app](https://idea-diligence.streamlit.app/) on **Workspace home** before you start recording. If Streamlit says the app is asleep, click **Yes, get this app back up!** and wait for **Research Reproduction Triage**. If the hosted build is still updating, run `python -m streamlit run streamlit_app.py --server.address 127.0.0.1` from the repository to record the same public-session workflow locally. Keep `idea_diligence/engine.py` open at `_validated_links`. Use a fresh session so the requested follow-up starts unsaved.

## 0:00–0:25 · The problem

**Screen** — Workspace home.

“Hi, I’m Yike. I kept brainstorming startup ideas and finding out someone was already building them. I’d find the competitors and still wonder what to do next. So I built Idea Diligence to turn what you find into a test you can actually run.”

## 0:25–1:05 · Evidence behind a decision

**Clicks** — **Open Research Reproduction Triage demo** → point to **Current research priority** → **Evidence** → **A2 · Defensibility** → show the Binder and Code Ocean cards. Open Binder’s **Review this link** → **Your judgment** → **Accept link** → **Save evidence review**.

“When the code from a paper fails, could a report help researchers figure out what to do next? The example starts with the idea that shareable execution might stand out. Binder already shares runnable repositories by link. Code Ocean packages code and its environment together. I can read the passages and save my judgment. What’s still open is whether the report helps researchers troubleshoot.”

## 1:05–1:52 · Show the revised test

**Clicks** — **Experiment** → point to the original twelve-person plan → **Revised test from the internal comparison** → **Save the revised six-person test** → point to **Measure** and **Decision threshold**. If **View test plan** is present, choose **A1 · Time six researchers with and without the report**.

“The first proposed test needed twelve people. We revised it around the six the example founder planned to contact. Each person gets two comparable failures, the same kinds of logs and notes for both, and the report for one. Move forward if four of six are correct both times and save at least a minute with the report, with overall accuracy at least as high. Those sessions are still planned.”

## 1:52–2:43 · Show the result and its limits

**Clicks** — Sidebar **Evaluation lab** → **Show completed internal comparison** → point to the score columns → scroll to **Decision before and after** and **Proxy preference**.

“I froze the main question and the starting plan, which was to ask six researchers if a sample looked useful. All three methods got the same sources and word limit. The reviewer and founder proxy were AI. Idea Diligence got eight out of ten for experiment design versus seven for the standard answer. Both got full marks for source grounding. The standard answer scored two out of two on the original question and mine scored one. The proxy preferred the standard answer. So the revision measures speed and correctness separately.”

## 2:43–3:20 · Engineering and what remains

**Screen** — Switch to `_validated_links`. Point at the source ID check and the rule that keeps snippets contextual. Return to the saved case through **Saved analyses** if needed, then open **Run trace** to show the call counts and recorded evidence review.

“Python checks source IDs and keeps snippets as background. In Streamlit, reviews go into SQLite. This replay makes zero provider calls. Live research caps a run at two model calls and five searches. The audit can record estimated model cost, failures, and manual source checks. We tested live discussion search and ran the full pipeline with scripted providers. Live GPT and Tavily cost and quality remain unmeasured.”

## 3:20–3:30 · Handoff

**Screen** — **Overview** → point to **Download decision memo**.

“The next check is a real founder comparison. Download your memo before leaving the temporary browser session.”

The December 3 video is due by class. The repository is due by 6 p.m. Eastern. Test the video link as a signed-out viewer and submit the link alongside the repository through the class instructions. [Study protocol](docs/ONE_CASE_PROTOCOL.md)
