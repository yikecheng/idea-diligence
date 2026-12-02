"""Display a public, read-only record of the Binder browser rehearsal."""

from collections.abc import Iterable
from hashlib import sha256
from html import escape
import json
from pathlib import Path

from .report import CHANGE_FIELDS, escape_markdown as plain


PUBLISHED_CASE_SLUG = "binder"
CASE_PATH = Path(__file__).resolve().parents[1] / "evidence" / "binder_browser_case.json"
HASHED_SECTIONS = ("baseline", "evidence", "decision", "history")
HISTORY_LABELS = {
    "evidence_review": "Accepted Binder's evidence link for A2",
    "experiment_suggestion": "Proposed a procedure refinement for A1",
    "followup_plan": "Saved follow-up 1 for A1",
    "suggestion_resolution": "Recorded adoption of the suggestion",
}


def _digest(value: dict) -> str:
    canonical = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return sha256(canonical.encode("utf-8")).hexdigest()


def load_published_case() -> dict:
    """Load the shipped record and check its canonical digests before rendering."""
    record = json.loads(CASE_PATH.read_text(encoding="utf-8"))
    if record["case_id"] != PUBLISHED_CASE_SLUG or record["schema_version"] != 1:
        raise ValueError("The published case has an unsupported version.")
    integrity = record["integrity"]
    payload = {key: value for key, value in record.items() if key != "integrity"}
    sections = {key: _digest(payload[key]) for key in HASHED_SECTIONS}
    if _digest(payload) != integrity["payload_sha256"] or sections != integrity["section_sha256"]:
        raise ValueError("The published case does not match its recorded digests.")
    return record


def show_published_case() -> None:
    import streamlit as st

    try:
        record = load_published_case()
    except (OSError, KeyError, ValueError):
        st.error("The published case record is unavailable.")
        return

    baseline = record["baseline"]
    evidence = record["evidence"]
    decision = record["decision"]
    provenance = record["provenance"]
    original = baseline["original_plan"]
    adopted = decision["adopted_plan"]
    target = baseline["test_assumption"]
    challenged = baseline["challenged_assumption"]

    st.caption("Published case · Read-only · Recorded browser rehearsal")
    st.html(f"""
        <header class="id-archive-intro">
          <h1 class="id-archive-title">{escape(record['title'])}</h1>
          <p class="id-archive-deck">Binder documents a way to share runnable environments.
            The revised experiment gives both groups that capability when available, so it can
            measure what the failure report adds.</p>
          <dl class="id-archive-facts">
            <div class="id-archive-fact id-archive-fact--source">
              <dt>Evidence reviewed</dt><dd>{escape(evidence['id'])} · Binder</dd>
            </div>
            <div class="id-archive-fact id-archive-fact--decision">
              <dt>Rehearsal decision</dt><dd>Adopted follow-up {decision['followup_id']}</dd>
            </div>
            <div class="id-archive-fact id-archive-fact--status">
              <dt>Experiment status</dt><dd>{escape(decision['experiment_status'].title())}</dd>
            </div>
          </dl>
          <p class="id-archive-scope">Fictional founder brief and real public evidence.
            No participants or experiment outcomes were recorded.</p>
        </header>
    """)
    with st.container(key="published-case-actions", horizontal=True, gap="small"):
        st.download_button(
            "Download published case (JSON)",
            data=json.dumps(record, ensure_ascii=False, indent=2) + "\n",
            file_name="idea-diligence-binder-case.json",
            mime="application/json",
            on_click="ignore",
        )
        st.link_button(
            "View the recorded build",
            "https://github.com/yikecheng/idea-diligence/commit/" + provenance["deployed_revision"],
        )

    st.html(f"""
        <section class="id-archive-brief" aria-labelledby="archive-brief-heading">
          <h2 id="archive-brief-heading">The decision before research</h2>
          <p>{escape(baseline['brief']['problem'])}</p>
          <div class="id-archive-clause id-archive-clause--decision">
            <strong class="id-archive-label id-archive-label--decision">{escape(target['id'])} · Test question</strong>
            <p>{escape(target['statement'])}</p>
          </div>
          <div class="id-archive-clause id-archive-clause--source">
            <strong class="id-archive-label id-archive-label--source">{escape(challenged['id'])} · Assumption challenged by the source</strong>
            <p>{escape(challenged['statement'])}</p>
          </div>
        </section>
    """)
    with st.container(key="published-case-source"):
        st.html(f"""
            <section class="id-archive-evidence" aria-labelledby="archive-evidence-heading">
              <h2 id="archive-evidence-heading">Evidence accepted in the rehearsal</h2>
              <p class="id-archive-label id-archive-label--source">{escape(evidence['id'])} · {escape(evidence['title'])}
                · Linked to {escape(evidence['assumption_id'])} · {escape(evidence['retrieved_at'])}</p>
              <blockquote class="id-archive-quote">{escape(evidence['passage'])}</blockquote>
              <p>{escape(evidence['link_reason'])} The report’s value to researchers remains an open question.</p>
            </section>
        """)
        st.link_button("Read the Binder documentation", evidence["url"])

    st.subheader("What changed in the experiment")
    st.html("""
        <div class="id-archive-compare">
          <article class="id-archive-plan id-archive-plan--original">
            <h3>Original comparison</h3>
            <p>Researchers choose a next action with a failure report or with raw logs and setup notes.</p>
          </article>
          <article class="id-archive-plan id-archive-plan--adopted">
            <h3>Adopted follow-up</h3>
            <p><strong>Give both conditions the shareable environment when available.</strong>
              Vary whether researchers receive the failure report.</p>
          </article>
        </div>
    """)
    if adopted["threshold"] == original["threshold"]:
        st.html(f"""
            <aside class="id-archive-threshold">
              <strong class="id-archive-label id-archive-label--decision">Decision threshold preserved</strong>
              <p>{escape(adopted['threshold'])}</p>
            </aside>
        """)

    with st.expander("Compare complete plans and decision rules"):
        st.markdown(plain(decision["reason"]))
        first, second = st.columns(2, gap="medium")
        with first:
            _show_plan("Original", original, tone="original")
        with second:
            _show_plan("Adopted", adopted, tone="decision")

    with st.expander("Inspect the run history"):
        local = record["history"]["local_browser_events"]
        hosted = record["history"]["hosted_browser_check"]
        _show_events("Local rehearsal export", (
            (event["created_at"], HISTORY_LABELS[event["kind"]]) for event in local
        ))
        _show_events("Separate hosted browser check", (
            (event["at_utc"], event["observation"]) for event in hosted["events"]
        ))
        if hosted["original_and_followup_visible"] and hosted["export_control_visible"]:
            st.caption("Both plans and the run-record download were visible on the deployed app.")
        st.caption(f"Hosted check · {hosted['observed_at_utc']} · Recorded policy · {decision['policy_version']}")
        st.caption(f"Model calls · {provenance['model_calls']} · Search calls · {provenance['search_calls']}")
        st.code(record["integrity"]["payload_sha256"], language=None)
        st.caption("SHA-256 of the published case payload. The download includes verification details.")


def _show_events(heading: str, events: Iterable[tuple[str, str]]) -> None:
    import streamlit as st

    rows = "".join(
        f'<li class="id-archive-event"><span>{escape(action)}</span><time>{escape(timestamp)}</time></li>'
        for timestamp, action in events
    )
    st.html(f'<h3>{escape(heading)}</h3><ol class="id-archive-history">{rows}</ol>')


def _show_plan(heading: str, plan: dict, *, tone: str) -> None:
    import streamlit as st

    st.html(
        f'<p class="id-archive-label id-archive-label--{escape(tone)}">'
        f'{escape(heading)} · {escape(plan["title"])}</p>'
    )
    for field in ("procedure", "metric", "threshold", "time", "cost"):
        st.markdown(f"**{CHANGE_FIELDS[field]}**")
        st.markdown(plain(plan[field]))
