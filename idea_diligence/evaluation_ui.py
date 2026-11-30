"""Streamlit workspace for the blinded comparison study."""

import json
from pathlib import Path

import streamlit as st

from .evaluation import (
    ACTION_CHANGES,
    ACTION_LIMIT,
    CASE_FIELDS,
    CONDITIONS,
    LABELS,
    LIMITATIONS,
    PROVENANCE_LIMIT,
    RUBRICS,
    SCORE_LABELS,
    STUDY_KINDS,
    attach_outputs,
    create_case,
    feedback_status,
    get_blind_packet,
    get_case,
    list_cases,
    record_founder_feedback,
    record_review,
    reveal_review,
    submitted_reviews,
)
from .storage import is_visitor_demo

FIELD_HINTS = {
    "known_alternatives": "What products, substitutes, or workarounds does the founder already know? Enter None if there are none.",
    "known_assumptions": "List the founder’s existing beliefs about the customer, problem, or approach.",
    "top_uncertainty": "Ask one question whose answer would change the founder’s next decision.",
    "planned_test": "Describe the concrete test the founder would run today. Enter ‘No test planned’ if they have none.",
    "budget": "Enter a common time or tool-call cap. Specify whether search, model calls, or human research are included.",
    "source_scope": "Specify the common documents, public access, geography, dates, and exclusions where applicable.",
}
COMPARISON_SAMPLE = Path(__file__).resolve().parents[1] / "evidence" / "repro_comparison.json"


def _register_case() -> None:
    with st.expander("Register a comparison case"):
        st.caption("Record what the founder already knows and match the research conditions before generating outputs.")
        with st.form("evaluation_case_setup"):
            fields = {"title": st.text_input("Case title", max_chars=CASE_FIELDS["title"][1])}
            fields["brief"] = st.text_area("Idea and target customer", max_chars=CASE_FIELDS["brief"][1], height=88)
            for column, keys in zip(st.columns(2), (
                ("top_uncertainty", "known_alternatives", "budget"),
                ("planned_test", "known_assumptions", "source_scope"),
            )):
                with column:
                    for key in keys:
                        label, limit = CASE_FIELDS[key]
                        fields[key] = st.text_area(label, max_chars=limit, help=FIELD_HINTS[key], height=88)
            kind_col, reviewer_col = st.columns(2)
            with kind_col:
                study_kind = st.selectbox(
                    "Study type", ("participant", "internal", "simulated"), index=None, format_func=STUDY_KINDS.__getitem__,
                    help="Choose participant review when the idea owner answers and another person independently scores. "
                         "Use an internal comparison for desk or proxy review and a simulated rehearsal for example inputs.",
                )
            with reviewer_col:
                required_reviews = st.selectbox("Rubric reviewers", (1, 2, 3), help="Register two to compare judgments on a subset of cases.")
            provenance = st.text_area(
                "Study provenance", max_chars=PROVENANCE_LIMIT, height=88,
                help="Identify who supplied the original question, gave the follow-up response, and scored the outputs. Use roles or aliases.",
            )
            if st.form_submit_button("Freeze comparison setup", type="primary"):
                try:
                    case_id = create_case(fields, required_reviews=required_reviews, study_kind=study_kind, provenance=provenance)
                except ValueError as error:
                    st.error(str(error))
                else:
                    st.session_state["evaluation_active_case"] = case_id
                    st.rerun()


def _show_context(case: dict) -> None:
    with st.expander("Frozen case and research constraints", expanded=case["packet_ready_at"] is None):
        for key, (label, _) in CASE_FIELDS.items():
            if key != "title" and case[key] is not None:
                if key == "known_assumptions" and case["planned_test"] is None:
                    label = "Known beliefs and planned test · historical combined entry"
                st.markdown(f"**{label}**")
                st.text(case[key])
        st.caption(f"Registered at {case['created_at']} · {case['required_reviews']} rubric reviewer(s)")


def _prepare_packet(case_id: int) -> None:
    st.subheader("Prepare the review packet")
    st.caption(
        "Run all three conditions from the frozen setup. Paste their complete outputs with source URLs. "
        "Remove the generating tool’s branding and headers. Keep competitor names and source URLs."
    )
    with st.form("evaluation_attach_outputs"):
        outputs = {
            key: st.text_area(label, max_chars=16_000, height=130, key=f"evaluation_output_{case_id}_{key}")
            for key, label in CONDITIONS.items()
        }
        if st.form_submit_button("Freeze and shuffle outputs", type="primary"):
            try:
                attach_outputs(case_id, outputs)
            except ValueError as error:
                st.error(str(error))
            else:
                st.rerun()


def _show_output(content: str) -> None:
    with st.container(height=300, border=True):
        st.text(content)


def _review(case: dict, packet: dict[str, str], status: dict) -> None:
    if status["review_count"] >= status["required_reviews"]:
        st.success("All registered reviewers have submitted.")
        return
    case_id = case["id"]
    st.caption("Score each output against the frozen brief. Verify the passages behind claims that could change the decision.")
    rubric = RUBRICS[case["rubric_version"]]
    with st.form(f"evaluation_reviewer_{case_id}", clear_on_submit=False):
        reviewer = st.text_input("Reviewer alias", max_chars=80, help="Use a distinct alias for each reviewer.")
        ratings, notes = {}, {}
        for label, tab in zip(LABELS, st.tabs([f"Output {label}" for label in LABELS])):
            with tab:
                _show_output(packet[label])
                ratings[label] = {}
                columns = st.columns(2)
                for index, (key, (name, guidance)) in enumerate(rubric.items()):
                    with columns[index % 2]:
                        ratings[label][key] = st.selectbox(
                            name, tuple(SCORE_LABELS), index=None, format_func=SCORE_LABELS.__getitem__,
                            help=guidance, key=f"evaluation_score_{case_id}_{label}_{key}",
                        )
                notes[label] = st.text_area(
                    "Reason for your scores", max_chars=2_000, height=88,
                    placeholder="Explain how the test answers the original question or cite the evidence behind a consequential claim.",
                    help="Required for a score of 2 on original-question fit, overlooked risk, or source grounding.",
                    key=f"evaluation_note_{case_id}_{label}",
                )
        if st.form_submit_button("Submit all three ratings", type="primary"):
            try:
                record_review(case_id, reviewer, ratings, notes)
            except ValueError as error:
                st.error(str(error))
            else:
                st.session_state["evaluation_reviewer_saved"] = case_id
                st.rerun()


def _founder_feedback(case: dict, packet: dict[str, str], status: dict) -> None:
    case_id = case["id"]
    proxy = case["study_kind"] in ("internal", "simulated")
    feedback_role = "Proxy" if proxy else "Founder"
    if status["founder_recorded"]:
        st.success(f"{feedback_role} feedback is recorded.")
        return
    if proxy:
        st.caption("Record your assessment for this comparison. The study type and provenance appear alongside the results.")
    else:
        st.caption("Compare each suggestion with what you knew before reading the outputs. Record your intended next step before the labels are revealed.")
    with st.form(f"evaluation_founder_{case_id}"):
        novelty = {}
        for label, tab in zip(LABELS, st.tabs([f"Output {label}" for label in LABELS])):
            with tab:
                _show_output(packet[label])
                novelty[label] = {
                    "competitor": st.text_input("New competitor or alternative (if any)", max_chars=1_000,
                                                key=f"evaluation_new_alternative_{case_id}_{label}"),
                    "risk": st.text_input("New critical belief or risk (if any)", max_chars=1_000,
                                          key=f"evaluation_new_risk_{case_id}_{label}"),
                }
        preference = st.radio(
            "Which output did you prefer?", (*LABELS, "tie"), index=None, horizontal=True,
            format_func=lambda value: "No preference" if value == "tie" else f"Output {value}",
        )
        action = {}
        if case["planned_test"] is not None:
            action["change"] = st.radio(
                "Did your plan change after reviewing the outputs?", tuple(ACTION_CHANGES), index=None, horizontal=True,
                format_func=ACTION_CHANGES.__getitem__,
            )
            action["next_action"] = st.text_area(
                "New test or next action (if the plan changed)", max_chars=ACTION_LIMIT, height=88,
                help="Name what you would do and what you would observe. If you kept the plan, the frozen test is recorded as your next action.",
            )
            action["change_reason"] = st.text_area(
                "Why did you change or keep the plan?", max_chars=ACTION_LIMIT, height=88,
                help="Name what changed or explain why the original plan is still the best next step.",
            )
        if st.form_submit_button(f"Submit {feedback_role.lower()} feedback", type="primary"):
            try:
                record_founder_feedback(case_id, preference, novelty, **action)
            except ValueError as error:
                st.error(str(error))
            else:
                st.rerun()


def _results(case: dict, status: dict) -> None:
    case_id = case["id"]
    feedback_role = "Proxy" if case["study_kind"] in ("internal", "simulated") else "Founder"
    if not status["can_reveal"]:
        st.info(f"The condition labels unlock once all rubric reviews and the {feedback_role.lower()} response are recorded.")
        return
    reviews = {review["id"]: review["reviewer"] for review in submitted_reviews(case_id)}
    review_id = st.selectbox("Rubric reviewer", tuple(reviews), format_func=reviews.__getitem__, key=f"evaluation_result_{case_id}")
    result = reveal_review(case_id, review_id)
    if result is None:
        st.warning("These scores are unavailable for comparison.")
        return
    show_completed_comparison(result)
    all_reviews = [reveal_review(case_id, prior_id) for prior_id in reviews]
    st.download_button(
        "Download case and all scores (JSON)", data=json.dumps(all_reviews, ensure_ascii=False, indent=2),
        file_name=f"idea-diligence-evaluation-{case_id}.json", mime="application/json",
    )


def show_completed_comparison(result: dict) -> None:
    """Render a revealed comparison without reading or changing a database."""
    case = result["case"]
    feedback_role = "Proxy" if case["study_kind"] in ("internal", "simulated") else "Founder"
    st.caption(STUDY_KINDS[case["study_kind"]])
    if result["case"]["provenance"]:
        with st.expander("Study provenance"):
            st.text(result["case"]["provenance"])
    st.table([
        {
            "ID": output["label"],
            "Condition": CONDITIONS[output["condition"]],
            "New critical risk / 2": output["scores"]["new_risk"],
            "Source grounding / 2": output["scores"]["grounding"],
            "Experiment design / 10": output["experiment_design_score"],
            **({"Answers original question / 2": output["scores"]["resolves_uncertainty"]}
               if "resolves_uncertainty" in result["rubric"] else {}),
        }
        for output in result["outputs"]
    ])
    founder = result["founder_feedback"]
    if founder["change"]:
        st.subheader("Decision before and after")
        st.markdown("**Original question**")
        st.text(case["top_uncertainty"])
        before, after = st.columns(2)
        with before:
            st.markdown("**Original planned test**")
            st.text(result["case"]["planned_test"])
        with after:
            st.markdown(f"**{ACTION_CHANGES[founder['change']]}**")
            st.text(founder["next_action"])
        st.markdown("**Reason for the next action**")
        st.text(founder["change_reason"])
    else:
        st.caption("This historical case has no separately recorded before-and-after action.")
    preference = founder["preference"]
    st.markdown(f"**{feedback_role} preference**")
    if preference == "tie":
        st.text("No preference")
    else:
        preferred_condition = next(output["condition"] for output in result["outputs"] if output["label"] == preference)
        st.text(f"Output {preference} · {CONDITIONS[preferred_condition]}")
    with st.expander("Detailed scores, notes, and reported discoveries"):
        details = {item["label"]: item for item in founder["novelty"]}
        for output in result["outputs"]:
            label = output["label"]
            st.markdown(f"**Output {label} · {CONDITIONS[output['condition']]}**")
            st.table([{"Criterion": item["name"], "Score / 2": output["scores"][key]}
                      for key, item in result["rubric"].items()])
            if output["reviewer_note"]:
                st.text(output["reviewer_note"])
            st.text(f"New alternative: {details[label]['competitor'] or 'None recorded'}")
            st.text(f"New risk: {details[label]['risk'] or 'None recorded'}")
    with st.expander("Compare the research outputs"):
        for output, tab in zip(result["outputs"], st.tabs([CONDITIONS[output["condition"]] for output in result["outputs"]])):
            with tab:
                _show_output(output["content"])
    st.caption(result.get("limitations", LIMITATIONS))


def _show_packaged_comparison() -> None:
    if not COMPARISON_SAMPLE.is_file() or not st.toggle("Show completed internal comparison"):
        return
    try:
        result = json.loads(COMPARISON_SAMPLE.read_text(encoding="utf-8"))
        if result["case"]["study_kind"] != "internal":
            raise ValueError("Expected an internal comparison.")
    except (OSError, ValueError, KeyError, TypeError):
        st.warning("The included internal comparison is unavailable.")
        return
    with st.container(border=True):
        st.subheader("Completed internal comparison")
        st.caption("Research reproduction triage · AI reviewer and founder proxy")
        show_completed_comparison(result)
        st.download_button(
            "Download internal comparison (JSON)", data=json.dumps(result, ensure_ascii=False, indent=2),
            file_name="idea-diligence-internal-comparison.json", mime="application/json",
        )


def show_evaluation() -> None:
    st.title("Evaluation Lab")
    st.caption("Compare a standard AI answer, a competitor report, and Idea Diligence using the same brief and budget.")
    if is_visitor_demo():
        st.caption("Download the masked packet and the completed results to keep them after this browser session.")
    _show_packaged_comparison()
    _register_case()
    cases = list_cases()
    if not cases:
        st.info("Register the first case to start a blinded comparison.")
        return
    choices = {case["id"]: f"{case['title']} · Case {case['id']}" for case in cases}
    active_case = st.session_state.get("evaluation_active_case")
    case_id = st.selectbox("Comparison case", tuple(choices), format_func=choices.__getitem__,
                           index=list(choices).index(active_case) if active_case in choices else 0)
    case = get_case(case_id)
    st.caption(STUDY_KINDS[case["study_kind"]])
    _show_context(case)
    if case["packet_ready_at"] is None:
        _prepare_packet(case_id)
        return
    packet = get_blind_packet(case_id)
    status = feedback_status(case_id)
    packet_sections = ["# Masked comparison", "",
                       "Return your scores and intended next action to the organizer before seeing the method labels.", ""]
    for field, (label, _) in CASE_FIELDS.items():
        if case.get(field):
            packet_sections.extend((f"## {label}", "", case[field], ""))
    for label, content in packet.items():
        packet_sections.extend((f"## Output {label}", "", content, ""))
    packet_sections.extend(("## Review criteria", "", "Score each item from 0 to 2."))
    packet_sections.extend(f"- {name} — {criterion}"
                           for name, criterion in RUBRICS[case["rubric_version"]].values())
    st.download_button("Download masked review packet", data="\n".join(packet_sections),
                       file_name="idea-diligence-masked-packet.md", mime="text/markdown",
                       key=f"evaluation_packet_{case_id}", on_click="ignore")
    if case["top_uncertainty"] is not None:
        question, planned = st.columns(2)
        with question:
            st.markdown("**Biggest uncertainty**")
            st.text(case["top_uncertainty"])
        with planned:
            st.markdown("**Originally planned test**")
            st.text(case["planned_test"])
    if st.session_state.pop("evaluation_reviewer_saved", None) == case_id:
        st.success("Reviewer scores saved.")
    review_name = "Independent review" if case["study_kind"] == "participant" else "Rubric review"
    founder_name = "Founder feedback" if case["study_kind"] in ("participant", "unrecorded") else "Proxy feedback"
    st.caption(f"Rubric reviews {status['review_count']}/{status['required_reviews']} · "
               f"{founder_name} {'recorded' if status['founder_recorded'] else 'pending'}")
    review_tab, founder_tab, result_tab = st.tabs([review_name, founder_name, "Results"])
    with review_tab:
        _review(case, packet, status)
    with founder_tab:
        _founder_feedback(case, packet, status)
    with result_tab:
        _results(case, status)
