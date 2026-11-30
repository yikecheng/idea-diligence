"""Display a public, read-only record of the Binder browser rehearsal."""

from hashlib import sha256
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
    st.title(record["title"])
    st.markdown(
        "Binder already offered a way to share runnable environments. "
        "The experiment was refined to give both groups that capability and measure what the failure report adds."
    )
    st.info("Fictional founder brief and a real public source. The rehearsal saved a plan. No participants or experiment outcomes were recorded.")

    st.subheader("The decision before research")
    st.markdown(plain(baseline["brief"]["problem"]))
    st.markdown(f"**{target['id']} · Test question**")
    st.markdown(plain(target["statement"]))
    st.markdown(f"**{challenged['id']} · Assumption challenged by the source**")
    st.markdown(plain(challenged["statement"]))

    with st.container(border=True):
        st.subheader("Evidence accepted in the rehearsal")
        st.caption(f"{evidence['id']} · {evidence['title']} · Linked to {evidence['assumption_id']}")
        st.markdown("> " + plain(evidence["passage"]))
        st.markdown(plain(evidence["link_reason"]))
        st.caption("The quote documents an existing capability. The value of the proposed report remains an open question.")
        st.link_button("Read the Binder documentation", evidence["url"])

    st.subheader("What changed in the experiment")
    before, after = st.columns(2, gap="medium")
    with before:
        st.markdown("**Original comparison**")
        st.markdown("Researchers choose a next action with a failure report or with raw logs and setup notes.")
    with after:
        st.markdown("**Adopted follow-up**")
        st.markdown("Give both conditions the shareable environment when available. Vary whether researchers receive the failure report.")
    st.markdown(plain(decision["reason"]))
    st.caption(f"Rehearsal decision · Saved as follow-up {decision['followup_id']} · Experiment status · Planned")

    with st.expander("Compare complete plans and decision rules"):
        first, second = st.columns(2, gap="medium")
        with first:
            _show_plan("Original", original)
        with second:
            _show_plan("Adopted", adopted)

    with st.expander("Inspect the run history"):
        st.markdown("**Local rehearsal export**")
        for event in record["history"]["local_browser_events"]:
            st.markdown(f"- {plain(event['created_at'])} · {plain(HISTORY_LABELS[event['kind']])}")
        hosted = record["history"]["hosted_browser_check"]
        st.markdown("**Separate hosted browser check**")
        for event in hosted["events"]:
            st.markdown(f"- {plain(event['at_utc'])} · {plain(event['observation'])}")
        st.caption("Both plans and the run-record download were visible on the deployed app.")
        st.caption(f"Hosted check · {hosted['observed_at_utc']} · Recorded policy · {decision['policy_version']}")
        st.caption(f"Model calls · {provenance['model_calls']} · Search calls · {provenance['search_calls']}")
        st.link_button(
            "View the recorded build",
            "https://github.com/yikecheng/idea-diligence/commit/" + provenance["deployed_revision"],
        )
        st.code(record["integrity"]["payload_sha256"], language=None)
        st.caption("SHA-256 of the published case payload. The download includes verification details.")

    st.download_button(
        "Download published case (JSON)",
        data=json.dumps(record, ensure_ascii=False, indent=2) + "\n",
        file_name="idea-diligence-binder-case.json",
        mime="application/json",
    )


def _show_plan(heading: str, plan: dict) -> None:
    import streamlit as st

    st.markdown(f"**{heading} · {plain(plan['title'])}**")
    for field in ("procedure", "metric", "threshold", "time", "cost"):
        st.markdown(f"**{CHANGE_FIELDS[field]}**")
        st.markdown(plain(plan[field]))
