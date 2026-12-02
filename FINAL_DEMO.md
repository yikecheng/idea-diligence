# Idea Diligence final demo · 3:30

Open the [public app](https://idea-diligence.streamlit.app/) on **Workspace home** before you start recording. If Streamlit says the app is asleep, click **Yes, get this app back up!** and wait for **Open Research Reproduction Triage demo**. If the hosted build is still updating, run `python -m streamlit run streamlit_app.py --server.address 127.0.0.1` from the repository to record the same public workflow locally. Use a fresh session so the follow-up starts unsaved.

## 0:00–0:25 · The problem

**Screen** — Workspace home. Point to **Recorded decision**. It shows the public source and the experiment change you are about to replay.

“Hi, I’m Yike. I kept brainstorming startup ideas and finding out someone was already building them. I’d find the competitors and still wonder what to do next. So I built Idea Diligence to turn what you find into a test you can actually run.”

## 0:25–1:05 · Evidence behind a decision

**Clicks** — **Open Research Reproduction Triage demo** → stay in **Overview**. In **Review the next decision**, the Binder passage should be selected. Point to the Binder quote and **Decision rule** under the current test. Click **Confirm evidence**. Leave the optional review details closed.

“When the code from a paper fails, could a report help researchers figure out what to do next? We thought shareable execution might stand out. This quote shows that Binder already lets people share a runnable repository. So the question I still want to test is whether the report helps researchers troubleshoot.”

## 1:05–1:52 · Show the revised test

**Clicks** — On the right, point at **Refine the current experiment** and **Add to the procedure**. If there is time, open **Compare the full procedure**. Click **Use suggested follow-up** and point to **Active experiment · Follow-up 1**. **View experiment plans** opens the version menu. Both **Follow-up 1** and **Original** are available.

“As soon as I confirm that source, the app tells me exactly what it would change. Binder already has shareable execution. So give both groups that capability and vary whether they get the failure report. That way, a faster answer is more likely to come from the report itself. The success rule stays the same. I can save this as the next test, and I can still pull up the original.”

## 1:52–2:25 · Show a reason to keep the plan

**Clicks** — Return to **Overview** if you opened **Experiment**. In **Evidence to review**, select **ReproScout · Project README · A1**. Click **Confirm evidence**. Point to **Keep the current experiment** and **More evidence needed**. The active follow-up stays the same.

“I can also confirm a source and keep the plan. This page tells me that the product exists. I still need the comparison to know whether the report helps people choose the right next action. The reason stays visible next to the source.”

## 2:25–3:15 · Engineering and the record

**Clicks** — Open **Run trace**. Point to the evidence review, suggestion, and resolution events and to **Download run record (JSON)**. Then click **Published case** in the sidebar. Show **What changed in the experiment**, **Decision threshold preserved**, and **Download published case (JSON)**.

“The review and the adoption are two separate saves. The original plan stays available and the history tells you why the next one changed. This demo uses a curated case, so it makes zero model calls. The published case is the record of an earlier browser rehearsal. It shows the original plan, the quote, the follow-up, and the steps that got us there.”

## 3:15–3:30 · Handoff

**Screen** — Stay on **Published case**.

“The follow-up is ready to run. The next thing I want to learn is whether a real founder makes a better decision with this workflow.”

**Optional for an extended live demo.** After saving the follow-up, open **View experiment plans → Share the experiment** to show the protocol and version-bound scorecard. “I can send these to someone on the team. When they send back the results, the app checks them against the rule we agreed on.” The recorded import uses simulated rows. [Browser rehearsal](docs/INVESTOR_REVIEW.md)

The December 3 video is due by class. The repository is due by 6 p.m. Eastern. Test the video link as a signed-out viewer and submit the link alongside the repository through the class instructions. [Study protocol](docs/ONE_CASE_PROTOCOL.md)
