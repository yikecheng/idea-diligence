"""Idea Diligence workspace. Start with python -m streamlit run app.py."""

import html
import json
import sqlite3
from pathlib import Path
from urllib.parse import urlsplit

import streamlit as st

from idea_diligence.decision import (
    EVIDENCE_VERDICTS, OUTCOME_DECISIONS, OUTCOME_PROVENANCE_LABELS, OUTCOME_STATUSES,
    count_rule_text, outcome_assessment,
)
from idea_diligence.discovery import FALLBACK_REASONS
from idea_diligence.engine import list_demo_cases, load_demo_brief, run_analysis
from idea_diligence.evaluation_ui import show_evaluation
from idea_diligence.experiment_suggestions import FINDING_LIMIT
from idea_diligence.intake import experiment_form_fields, idea_intake
from idea_diligence.priorities import current_assumptions, load_priority_updates, next_priority, save_priority_update
from idea_diligence.report import (
    CHANGE_FIELDS, EVIDENCE_SCOPE_LABELS, SUGGESTION_ACTIONS, SUGGESTION_STATUSES, display_plan_value,
    escape_markdown as plain, render_html, render_markdown,
)
from idea_diligence.research_ui import show_research
from idea_diligence.scorecard import MAX_BYTES, experiment_handoff, parse_scorecard, scorecard_template
from idea_diligence.storage import (
    is_visitor_demo, list_experiment_suggestions, list_followup_experiments, load_research, load_run, load_workspace,
    recent_runs, resolve_experiment_suggestion, save_evidence_review, save_experiment_outcome,
    save_followup_experiment, save_followup_outcome,
    save_founder_plan, save_run,
)

h = html.escape
STATUS = {"open": "Open", "supported": "Supported", "challenged": "Challenged",
          "context": "Context only", "mixed": "Mixed"}
STANCE = {"supports": "Supports", "challenges": "Challenges", "context": "Context only"}
REVIEW = {"accept": "Accept link", "question": "Needs review", "exclude": "Exclude from review"}
DECISION = {"undecided": "Undecided", "continue": "Continue", "revise": "Revise", "stop": "Stop"}
MODES = {"demo": "Curated demo", "live": "AI research", "local": "Local evidence review"}
TEST_EFFECTS = {
    "auto": "Let the workspace assess the linked evidence",
    "comparable_workflow": "An existing workflow belongs in the comparison",
    "measurement_detail": "This tells me what to measure or classify",
    "counterexample": "This undermines the assumption the current test targets",
    "context": "Background only",
}
EVIDENCE_FIT = {
    "unassessed": "Use the linked context",
    **EVIDENCE_SCOPE_LABELS,
}
KEEP_LABELS = {
    "plan_already_answers": ("Current test covers this", "supported"),
    "insufficient_evidence": ("More evidence needed", "open"),
    "evidence_fit_needed": ("Check the source’s fit", "open"),
    "conflicting_evidence": ("Evidence conflicts", "mixed"),
    "evidence_out_of_scope": ("Outside this test’s scope", "open"),
    "recruitment_limit": ("Recruitment limit", "open"),
    "trial_started": ("Test already in progress or finished", ""),
    "no_plan": ("No experiment to revise yet", ""),
    "missing_assumption": ("Experiment needs an assumption", "open"),
    "plan_needs_manual_edit": ("Review the plan manually", "open"),
}


def pill(label: str, tone: str = "") -> str:
    return f'<span class="id-pill {h(tone)}">{h(label)}</span>'


def count_label(count: int, noun: str) -> str:
    suffix = "" if count == 1 else "es" if noun.endswith("ch") else "s"
    return f"{count} {noun}{suffix}"


def change_page(page: str) -> None:
    st.session_state.screen = page
    if page == "published":
        from idea_diligence.published_case import PUBLISHED_CASE_SLUG

        st.query_params["case"] = PUBLISHED_CASE_SLUG
    elif "case" in st.query_params:
        del st.query_params["case"]


def change_section(run_id: int | None, section: str) -> None:
    st.session_state[f"section-{run_id}"] = section


def open_analysis(report: dict, run_id: int | None) -> None:
    st.session_state.report = report
    st.session_state.run_id = run_id
    change_page("analysis")


def finish_run(brief: dict, mode: str, *, demo_slug: str | None = None, consent: bool = False) -> None:
    with st.spinner("Preparing your evidence and decision brief…"):
        try:
            if demo_slug:
                report = run_analysis(brief, mode, demo_slug=demo_slug)
            else:
                report = run_analysis(brief, mode, allow_external=consent)
        except (ValueError, RuntimeError) as error:
            st.error(str(error))
            return
    persist_analysis(report)


def persist_analysis(report: dict) -> None:
    try:
        run_id = save_run(report)
    except (sqlite3.Error, OSError):
        run_id = None
        st.session_state.flash = "The run is open, but local storage was unavailable. Exports still work."
    open_analysis(report, run_id)
    st.rerun()


def sidebar(screen: str) -> None:
    with st.sidebar:
        st.html("""
          <div class="id-brand"><span class="id-logo" aria-hidden="true">◈</span>
            <div><strong>Idea Diligence</strong><small>Decision workspace</small></div>
          </div>""")
        destinations = (
            ("Workspace home", "home", ":material/space_dashboard:"),
            ("New idea", "brief", ":material/add:"),
            ("Published case", "published", ":material/fact_check:"),
            ("Evaluation lab", "evaluation", ":material/science:"),
        )
        for label, page, icon in destinations:
            st.button(label, key=f"navigate-{page}", icon=icon, width="stretch",
                      type="primary" if screen == page else "secondary", on_click=change_page, args=(page,))
        st.divider()
        st.markdown("**Saved analyses**")
        try:
            history = recent_runs()
            if history:
                options = {row[0]: row[2] for row in history}
                selected = st.selectbox("Saved analysis", list(options), format_func=options.get,
                                        label_visibility="collapsed", index=None, placeholder="Choose an analysis")
                if selected is not None and st.button("Open saved analysis", width="stretch"):
                    if report := load_run(selected):
                        open_analysis(report, selected)
            else:
                st.caption("Completed and partial runs appear here.")
        except (sqlite3.Error, OSError):
            st.warning("Saved analyses are unavailable.")
        st.divider()
        if is_visitor_demo():
            st.caption("Public demo · Your work is kept for this browser session. Download a memo to keep it.")
        else:
            st.caption("Analyses, decisions, and evaluation records are saved on this device.")


def home() -> None:
    demos = {case["slug"]: case for case in list_demo_cases()}
    live_demo = demos.pop("repro-triage")
    with st.container(key="launch"):
        left, right = st.columns([1.15, 1], gap="large", vertical_alignment="center")
        with left:
            st.html("""
              <section class="id-launch-copy">
                <p class="id-eyebrow">Founder research workspace</p>
                <h1>Know what to test <span>before you build.</span></h1>
                <p>Review what the market already offers and turn your biggest unknown into an experiment your team can run.</p>
              </section>""")
            with st.container(horizontal=True, key="launch-actions"):
                if st.button(f'Open {live_demo["title"]} demo', key=live_demo["slug"], type="primary",
                             icon=":material/arrow_forward:"):
                    finish_run(load_demo_brief(live_demo["slug"]), "demo", demo_slug=live_demo["slug"])
                st.button("View published case", on_click=change_page, args=("published",))
            st.caption("No account or API key needed to try a case.")
        with right:
            st.html("""
              <aside class="id-landing-specimen" aria-label="Example decision from the published Binder case">
                <div class="id-specimen-header"><span>Recorded decision</span><span>Binder case</span></div>
                <div class="id-specimen-row id-specimen-evidence">
                  <span class="id-specimen-label">Source evidence</span>
                  <strong>Binder already offers shareable execution.</strong>
                </div>
                <div class="id-specimen-row id-specimen-decision">
                  <span class="id-specimen-label">Protocol update</span>
                  <strong>Hold the execution environment constant.</strong>
                  <p>Vary access to the failure report so the test measures what it adds.</p>
                </div>
                <div class="id-specimen-footer">
                  <span>Rehearsal · Test planned</span>
                  <a href="https://mybinder.readthedocs.io/en/latest/introduction.html">Read Binder docs</a>
                </div>
              </aside>""")
    st.html("""
      <ol class="id-flow" aria-label="How Idea Diligence works">
        <li><span class="id-flow-step" aria-hidden="true">01</span><div><strong>Map the risks</strong><p>Rank what needs to be true.</p></div></li>
        <li><span class="id-flow-step" aria-hidden="true">02</span><div><strong>Review the evidence</strong><p>Trace a claim back to its source.</p></div></li>
        <li><span class="id-flow-step" aria-hidden="true">03</span><div><strong>Run the next test</strong><p>Share the protocol and record results.</p></div></li>
      </ol>""")
    with st.container(key="practice-cases"):
        st.subheader("Explore another case")
        for column, case in zip(st.columns(len(demos), gap="medium"), demos.values()):
            with column, st.container(border=True, key=f'practice-case-{case["slug"]}'):
                st.markdown(f"#### {plain(case['title'])}")
                st.caption(case["description"])
                if st.button(f'Open {case["title"]} demo', key=case["slug"], icon=":material/arrow_forward:"):
                    finish_run(load_demo_brief(case["slug"]), "demo", demo_slug=case["slug"])


def edit_priority(assumptions: list[dict], run_id: int) -> None:
    by_id = {row["id"]: row for row in assumptions}
    with st.expander("Update a risk score"):
        st.caption("Impact is the consequence if an assumption is wrong. Uncertainty is how much is still unknown.")
        key = f"risk-target-{run_id}"
        st.session_state.setdefault(key, assumptions[0]["id"])
        aid = st.selectbox("Assumption to update", sorted(by_id),
                           format_func=lambda key: f'{key} · {by_id[key]["category"].title()}',
                           key=key)
        row = by_id[aid]
        st.markdown(plain(row["statement"]))
        with st.form(f"risk-score-{run_id}-{aid}"):
            col_impact, col_uncertainty = st.columns(2)
            scores = (1, 2, 3, 4, 5)
            impact = col_impact.selectbox("Impact", scores, index=row["current_impact"] - 1)
            uncertainty = col_uncertainty.selectbox("Uncertainty", scores, index=row["current_uncertainty"] - 1)
            reason = st.text_area("What changed?", max_chars=500,
                                  placeholder="Reference an excerpt, an experiment result, or a revised judgment.")
            if st.form_submit_button("Save risk update", type="primary"):
                save_and_refresh(save_priority_update, run_id, aid, impact, uncertainty, reason)


def show_overview(report: dict, assumptions: list[dict], workspace: dict, run_id: int | None) -> None:
    latest = workspace["followups"][0] if workspace["followups"] else None
    experiment = latest["plan"] if latest else report.get("experiment") or workspace.get("plan")
    outcome = (latest["outcome"] if latest else workspace.get("outcome")) or {}
    target = workspace["priority"]
    if target or experiment:
        focus = (f'{target["id"]} · {target["current_risk"]}/25 risk · {STATUS[target["current_status"]]}'
                 if target else "Review the strength and relevance of the linked evidence.")
        statement = target["statement"] if target else "Review the evidence before running your test."
        if experiment:
            version = f'Follow-up {latest["id"]}' if latest else "Original"
            plan_status = f'{version} · {experiment["assumption_id"]} · {outcome.get("status", "planned").title()}'
        else:
            plan_status = "Plan your first test"
        st.html(f"""
          <div class="id-brief"><div>
            <small>CURRENT RESEARCH PRIORITY</small>
            <h2>{h(statement)}</h2>
            <p>{h(focus)}</p>
            </div><div class="id-brief-side id-active">
            <small>ACTIVE EXPERIMENT</small><strong>{h(experiment['title']) if experiment else "Awaiting plan"}</strong>
            <span>{h(plan_status)}</span>
          </div></div>""")
    if run_id is not None and assumptions:
        show_decision_review(report, assumptions, workspace, run_id, experiment)
    left, right = st.columns([1.65, 1], gap="large")
    with left:
        st.subheader("Assumption map")
        st.caption("Impact × uncertainty ranks all risks. The focus above is the highest-ranked question still open for research.")
        for row in assumptions:
            status = row["current_status"]
            subtitle = f'{row["id"]} · Impact {row["current_impact"]}/5 · Uncertainty {row["current_uncertainty"]}/5'
            if row["pending_addition"]:
                subtitle += " · New excerpt to review"
            elif row["questioned_count"]:
                subtitle += " · Evidence questioned"
            if (update := row["priority_update"]) is not None:
                subtitle += f' · Initially {row["risk"]}/25'
            note = f'<small>{h(update["reason"])}</small>' if update else ""
            focus_badge = pill("Research priority") if target and row["id"] == target["id"] else ""
            st.html(f"""
              <div class="id-assumption"><div class="id-risk"><strong>{row["current_risk"]}</strong><span>/ 25</span></div>
                <div class="id-assumption-body"><div class="id-row-meta">
                  <span>{h(row["category"].title())}</span>{pill(STATUS[status], status)}{focus_badge}
                </div><p>{h(row["statement"])}</p><small>{h(subtitle)}</small>{note}</div>
              </div>""")
        if not assumptions:
            st.info("This run stopped before producing an assumption map. See Run trace for details.")
        elif run_id is not None:
            edit_priority(assumptions, run_id)
    with right:
        st.subheader("Decision brief")
        with st.container(border=True):
            st.markdown("**Target customer**")
            st.markdown(plain(report["brief"]["customer"]))
            st.markdown("**Problem**")
            st.markdown(plain(report["brief"]["problem"]))
            st.markdown("**Proposed solution**")
            st.markdown(plain(report["brief"]["solution"]))
            if report["brief"].get("known"):
                st.markdown("**What we know**")
                st.markdown(plain(report["brief"]["known"]))
        if is_visitor_demo():
            st.caption("Download a copy to keep your evidence and decisions after this session.")
        st.download_button("Download decision memo", render_html(report, workspace),
                           "idea-diligence-memo.html", "text/html", on_click="ignore", width="stretch")
        st.download_button("Download Markdown", render_markdown(report, workspace),
                           "idea-diligence-report.md", "text/markdown", on_click="ignore", width="stretch")


def source_passage(source: dict) -> None:
    if source["kind"] == "discussion_lead":
        st.caption(source["passage"])
    else:
        st.html(f'<blockquote class="id-source-quote">{h(source["passage"])}</blockquote>')
    link = urlsplit(source["url"])
    origin_label = (link.hostname or "").removeprefix("www.")
    metadata = " · ".join(filter(None, (origin_label, source["id"],
                         source["kind"].replace("_", " ").capitalize(), source["retrieved_at"])))
    st.html(f'<p class="id-evidence-meta">{h(metadata)}</p>')
    if origin := source.get("discovery_origin"):
        label = "Page excerpt retrieved" if origin["passage_origin"] == "publisher_fetch" else "Passage supplied after opening the page"
        round_label = "Search during intake" if origin["search_round"] == "intake" else f'Search round {origin["search_round"]}'
        st.caption(f'{round_label} · {origin["provider"]} · {label}')
    if link.scheme in ("https", "http"):
        st.link_button("Open original source", source["url"])


def save_and_refresh(operation, *args, **kwargs) -> None:
    try:
        operation(*args, **kwargs)
    except ValueError as error:
        st.error(str(error))
    except (sqlite3.Error, OSError):
        st.error("Local storage is unavailable. Try saving again.")
    else:
        st.session_state.flash = "Saved to this analysis."
        st.rerun()


def show_experiment_suggestion(item: dict, run_id: int, location: str, *, compact: bool = False) -> None:
    evidence = item["evidence"]
    with st.container(border=True, key=f"decision-pane-{location}-{run_id}-{item['id']}"):
        if compact:
            st.html('<p class="id-eyebrow">Recommendation</p>')
        st.markdown(f"#### {SUGGESTION_ACTIONS[item['action']]}")
        st.caption(f"Suggestion {item['id']} · {SUGGESTION_STATUSES[item['status']]}")
        if label := KEEP_LABELS.get(item.get("reason_code")):
            st.html(pill(*label))
        st.markdown(plain(item["reason"]))
        if not compact:
            st.caption(f"Evidence · {evidence['assumption_id']} · {evidence['source_id']} · {evidence['title']}")
            if urlsplit(evidence["url"]).scheme in ("https", "http"):
                st.link_button("Open cited evidence", evidence["url"])
        if finding := evidence.get("confirmed_finding"):
            st.markdown(f"**Confirmed finding** — {plain(finding)}")
        if item["changes"]:
            st.markdown("**What would change**")
        for change in item["changes"]:
            field = change["field"]
            before = display_plan_value(field, change["before"])
            after = display_plan_value(field, change["after"])
            field_name = CHANGE_FIELDS[field]
            if compact and field == "procedure" and after.endswith(f"\n\n{before}"):
                added = after.removesuffix(f"\n\n{before}")
                if passage := evidence.get("passage"):
                    added = added.replace(f' “{passage}”', "", 1)
                st.markdown("**Add to the procedure**")
                st.html(f'<div class="id-protocol"><p>{h(added)}</p></div>')
                with st.expander("Compare the full procedure"):
                    st.html(f'<div class="id-compare"><div><small>Current</small><p>{h(before)}</p></div>'
                            f'<div><small>Suggested</small><p>{h(after)}</p></div></div>')
            elif compact:
                st.markdown(f"**{field_name}**")
                st.caption("Current")
                st.markdown(plain(before))
                st.caption("Suggested")
                st.markdown(plain(after))
            else:
                st.markdown(f"**{field_name}**")
                left, right = st.columns(2)
                with left:
                    st.caption("Current")
                    st.markdown(plain(before))
                with right:
                    st.caption("Suggested")
                    st.markdown(plain(after))
            st.caption(f"Why · {change['reason']}")
        if item["changes"] and item.get("before") and item.get("after"):
            if item["before"]["threshold"] == item["after"]["threshold"]:
                st.caption("The decision threshold is unchanged.")
        if item["resolution_reason"]:
            st.caption(item["resolution_reason"])
        if item["status"] == "applied":
            st.caption(f"Follow-up {item['followup_id']} is available under Experiment.")
        if item["status"] == "proposed":
            use, keep = st.columns(2)
            with use:
                if st.button("Use suggested follow-up", type="primary", key=f"use-{location}-{run_id}-{item['id']}"):
                    save_and_refresh(resolve_experiment_suggestion, run_id, item["id"], "apply")
            with keep:
                if st.button("Keep current plan", key=f"keep-{location}-{run_id}-{item['id']}"):
                    save_and_refresh(resolve_experiment_suggestion, run_id, item["id"], "dismiss")


def evidence_fit_field(values: dict) -> str:
    return st.selectbox("Fit to this experiment", list(EVIDENCE_FIT),
                        index=list(EVIDENCE_FIT).index(values.get("evidence_fit", "unassessed")),
                        format_func=EVIDENCE_FIT.get,
                        help="Check that the source describes a comparable audience and workflow before applying it.")


def evidence_review_fields(review: dict | None, suggestion: dict | None, *, show_fit: bool = True) -> dict:
    values = suggestion["review_input"] if suggestion else {}
    note = st.text_area("Review note (optional)", value=review["note"] if review else "", max_chars=2000)
    fit = evidence_fit_field(values) if show_fit else None
    effect = st.selectbox("Effect on the experiment (optional)", list(TEST_EFFECTS),
                          index=list(TEST_EFFECTS).index(values.get("effect", "auto")), format_func=TEST_EFFECTS.get)
    finding = st.text_input("Verified finding (optional)", value=values.get("finding", ""), max_chars=FINDING_LIMIT,
                            placeholder="The specific fact you verified on the page")
    participant_limit = st.number_input("Participants you can recruit (optional)", min_value=1, max_value=1_000_000,
                                        value=values.get("participant_limit"), step=1)
    return {"note": note, "evidence_fit": fit, "effect": effect, "finding": finding,
            "participant_limit": participant_limit}


def show_decision_review(report: dict, assumptions: list[dict], workspace: dict, run_id: int,
                         experiment: dict | None) -> None:
    sources = {row["id"]: row for row in report["sources"]}
    by_assumption = {row["id"]: row for row in assumptions}
    links = {(row["assumption_id"], row["source_id"]): row for row in report["links"]
             if row["assumption_id"] in by_assumption and row["source_id"] in sources}
    if not links:
        with st.container(border=True):
            st.markdown("### Review the next decision")
            st.markdown("Find or attach a source that could change an experiment.")
            st.button("Find or attach evidence", key=f"next-find-evidence-{run_id}", on_click=change_section,
                      args=(run_id, "Research"))
        return
    reviews = {(row["assumption_id"], row["source_id"]): row for row in workspace["reviews"]}
    suggestions = {}
    for row in workspace["suggestions"]:
        evidence = row["evidence"]
        suggestions.setdefault((evidence["assumption_id"], evidence["source_id"]), row)
    latest_review = next(iter(suggestions), None)
    ranked = sorted(links, key=lambda pair: (
        pair not in suggestions or suggestions[pair]["status"] != "proposed",
        not by_assumption[pair[0]]["pending_addition"] or pair in reviews, pair != latest_review,
        pair in reviews, sources[pair[1]]["kind"] != "page_excerpt", links[pair]["stance"] != "challenges",
        -by_assumption[pair[0]]["current_risk"],
    ))
    st.html("""<div class="id-section-lead"><h2>Review the next decision</h2>
      <p>Read the source, then decide what it changes about the test.</p></div>""")
    key = f"decision-source-{run_id}"
    if st.session_state.get(key) not in links:
        st.session_state[key] = ranked[0]
    selection = st.selectbox("Evidence to review", list(links), key=key,
                             format_func=lambda pair: f'{sources[pair[1]]["title"]} · {pair[0]}') if len(links) > 1 else ranked[0]
    aid, sid = selection
    row, source, link = by_assumption[aid], sources[sid], links[selection]
    review, suggestion = reviews.get(selection), suggestions.get(selection)
    proof, decision = st.columns([1, 1], gap="large")
    with proof, st.container(border=True, key=f"evidence-pane-{run_id}-{aid}-{sid}"):
        st.html('<p class="id-eyebrow">Source evidence</p>')
        st.markdown(f'#### {plain(source["title"])}')
        status = REVIEW[review["verdict"]] if review else "Awaiting review"
        label = f'{aid} · {row["category"].title()}'
        st.html(f'<div class="id-card-meta">{pill(label)}{pill(status)}</div>')
        st.caption(row["statement"])
        source_passage(source)
        if link.get("reason"):
            st.markdown(f'**Why this was linked** — {plain(link["reason"])}')
        if row["category"] == "defensibility":
            st.caption("An existing feature can challenge novelty. Customer preference and demand still need their own test.")
        with st.form(f"decision-review-{run_id}-{aid}-{sid}"):
            check_fit = link.get("proposed_stance", link["stance"]) != "context" and (
                source["kind"] != "page_excerpt" or report["mode"] != "demo"
            )
            values = suggestion["review_input"] if suggestion else review or {}
            if check_fit:
                fit = evidence_fit_field(values)
            with st.expander("Review details (optional)"):
                options = evidence_review_fields(review, suggestion, show_fit=not check_fit)
            if check_fit:
                options["evidence_fit"] = fit
            confirm, question, exclude = st.columns([1.4, 1, 1])
            if confirm.form_submit_button("Confirm evidence", type="primary" if not review else "secondary"):
                save_and_refresh(save_evidence_review, run_id, aid, sid, "accept", **options)
            if question.form_submit_button("Question link"):
                save_and_refresh(save_evidence_review, run_id, aid, sid, "question", options["note"])
            if exclude.form_submit_button("Exclude link"):
                save_and_refresh(save_evidence_review, run_id, aid, sid, "exclude", options["note"])
    with decision:
        if suggestion and review and review["verdict"] == "accept":
            show_experiment_suggestion(suggestion, run_id, "overview", compact=True)
        else:
            with st.container(border=True, key=f"decision-pane-initial-{run_id}"):
                st.html('<p class="id-eyebrow">Current test</p>')
                st.markdown("#### Experiment recommendation")
                st.markdown("Confirm the passage on the left to see whether it changes the current test.")
                if experiment:
                    st.html(f'<div class="id-protocol"><dl><div><dt>Measures</dt><dd>{h(experiment["metric"])}</dd></div>'
                            f'<div><dt>Decision rule</dt><dd>{h(experiment["threshold"])}</dd></div></dl></div>')
                st.caption("You choose whether to save a new plan.")
        st.button("View experiment plans", key=f"decision-experiment-{run_id}", on_click=change_section,
                  args=(run_id, "Experiment"))


def show_evidence(report: dict, assumptions: list[dict], workspace: dict, run_id: int | None) -> None:
    st.subheader("Evidence review")
    st.caption("Review each passage against the assumption it is linked to. You can revisit the original assessment in the trace.")
    if not assumptions:
        st.info("An assumption plan is required before evidence can be reviewed.")
        return
    left, right = st.columns([0.92, 1.73], gap="large")
    lookup = {row["id"]: row for row in assumptions}
    source_by_id = {source["id"]: source for source in report["sources"]}
    candidates = sorted(assumptions, key=lambda row: (not row["pending_addition"], not any(
        link["assumption_id"] == row["id"] and link["stance"] == "challenges" for link in report["links"]
    ), -row["current_risk"]))
    with left:
        key = f"evidence-choice-{run_id}"
        st.session_state.setdefault(key, candidates[0]["id"])
        selected = st.radio("Choose an assumption", sorted(lookup),
                            format_func=lambda aid: f'{aid} · {lookup[aid]["category"].title()}',
                            key=key)
        row = lookup[selected]
        st.markdown(f"**{plain(row['statement'])}**")
        st.caption(f"{STATUS[row['current_status']]} · Impact {row['current_impact']}/5 · Uncertainty {row['current_uncertainty']}/5")
        st.markdown(plain(row["reason"]))
    with right:
        links = [item for item in report["links"] if item["assumption_id"] == selected]
        links.sort(key=lambda item: "proposed_stance" not in item)
        if not links:
            st.info("No passage is linked to this assumption. It remains an open research question.")
        for link in links:
            source = source_by_id[link["source_id"]]
            source_id = source["id"]
            key = f"{run_id}-{selected}-{source_id}"
            review = next((item for item in workspace["reviews"]
                           if item["assumption_id"] == selected and item["source_id"] == source_id), None)
            suggestion = next((item for item in workspace["suggestions"]
                               if item["evidence"]["assumption_id"] == selected and item["evidence"]["source_id"] == source_id),
                              None)
            with st.container(border=True):
                st.html(f'<div class="id-card-meta">{pill(STANCE[link["stance"]], link["stance"])}'
                        f'{pill(REVIEW[review["verdict"]] if review else "Awaiting review")}</div>')
                st.markdown(f"#### {plain(source['title'])}")
                if proposed := link.get("proposed_stance"):
                    st.caption(f"Founder proposal · {STANCE[proposed]}. Founder excerpts contribute context. Record any change in judgment on the assumption map.")
                if link["reason"]:
                    st.markdown(plain(link["reason"]))
                source_passage(source)
                if run_id is not None:
                    with st.expander("Review this link"):
                        with st.form(f"review-{key}"):
                            verdict = st.selectbox("Your judgment", EVIDENCE_VERDICTS,
                                                   index=EVIDENCE_VERDICTS.index(review["verdict"]) if review else None,
                                                   format_func=REVIEW.get, placeholder="Choose a judgment")
                            st.caption("Accepting the link checks whether the next experiment should change.")
                            options = evidence_review_fields(review, suggestion)
                            if st.form_submit_button("Save evidence review", type="primary"):
                                save_and_refresh(save_evidence_review, run_id, selected, source_id, verdict, **options)
            if run_id is not None and suggestion and review and review["verdict"] == "accept":
                show_experiment_suggestion(suggestion, run_id, "evidence")
    linked_ids = {link["source_id"] for link in report["links"]}
    leads = [source for source in report["sources"] if source["id"] not in linked_ids]
    if leads:
        with st.expander(f"Unlinked research leads · {len(leads)}"):
            st.caption("Open these leads to investigate them. They do not change the assumption’s status.")
            for source in leads:
                st.markdown(f"**{plain(source['title'])}**")
                source_passage(source)


def upload_scorecard(exp: dict, key: str) -> tuple[bytes | None, dict | None]:
    upload = st.file_uploader("Upload observation scorecard (CSV)", type=["csv"], key=f"scorecard-{key}",
                              help="Use codes such as P01 or T01. Keep the first two rows from the template.")
    st.caption("Use the saved template and up to 2,000 anonymous observation codes.")
    if upload is None:
        return None, None
    if upload.size > MAX_BYTES:
        st.error("The scorecard is too large. Use up to 2,000 observations.")
        return None, None
    data = upload.getvalue()
    try:
        card = parse_scorecard(exp, data)
    except ValueError as error:
        st.error(str(error))
        return None, None
    st.caption(f"{card['qualifying']:,} of {card['participants']:,} met the measure.")
    st.markdown(f"**Count check** · {outcome_assessment(exp, {**card, 'status': 'completed'})}")
    return data, card


def show_test_and_outcome(exp: dict, outcome: dict, run_id: int | None, experiment_id: int | None = None) -> None:
    key = f"{run_id}-{experiment_id}"
    count_rule = count_rule_text(exp)
    left, right = st.columns([1.07, 1.0], gap="large")
    with left, st.container(border=True):
        st.markdown(f"### {plain(exp['title'])}")
        st.caption(f"Tests assumption {exp['assumption_id']}")
        for label, field in (("Procedure", "procedure"), ("Measure", "metric"),
                             ("Decision threshold", "threshold")):
            st.markdown(f"**{label}**")
            st.markdown(plain(exp[field]))
        if count_rule:
            st.caption(count_rule)
        st.caption(f"Time · {exp['time']}  |  Estimated cost · {exp['cost']}")
        with st.expander("Share the experiment"):
            version = f"Follow-up {experiment_id}" if experiment_id else "Original plan"
            st.caption("Give a teammate the saved procedure and decision rule.")
            st.download_button("Download experiment protocol", experiment_handoff(exp, version),
                               "idea-diligence-experiment.md", "text/markdown", on_click="ignore", key=f"handoff-{key}")
            if count_rule:
                st.download_button("Download scorecard template", scorecard_template(exp),
                                   "idea-diligence-scorecard.csv", "text/csv", on_click="ignore", key=f"template-{key}")
    with right, st.container(border=True):
        st.markdown("### Record the outcome")
        st.caption("Run the test outside Idea Diligence. Record your observations and your decision here.")
        if outcome:
            st.markdown(f"**{OUTCOME_PROVENANCE_LABELS[outcome.get('provenance')]}**")
            if assessment := outcome_assessment(exp, outcome):
                st.caption(assessment)
        saved_card = outcome.get("scorecard")
        if saved_card:
            st.caption(f"Saved scorecard · {saved_card['participants']:,} coded observations")
        if run_id is None:
            st.info("Save the analysis before recording outcomes.")
            return
        csv_mode = bool(count_rule) and st.radio("Result entry", ("Enter counts", "Upload scorecard"),
                                                 horizontal=True, key=f"entry-{key}") == "Upload scorecard"
        scorecard_csv, card = upload_scorecard(exp, key) if csv_mode else (None, None)
        with st.form(f"outcome-{key}"):
            status = st.selectbox("Test status", OUTCOME_STATUSES, format_func=str.title,
                                  index=OUTCOME_STATUSES.index(outcome.get("status", "planned")))
            provenance_options = (None, "observed", "simulated")
            provenance = st.selectbox(
                "Outcome provenance", provenance_options,
                index=provenance_options.index(outcome.get("provenance")),
                format_func=lambda value: OUTCOME_PROVENANCE_LABELS[value] if value else "Choose how results were obtained",
                disabled=bool(saved_card and not csv_mode),
            )
            if csv_mode:
                observed = card["participants"] if card else None
                qualifying = card["qualifying"] if card else None
            else:
                a, b = st.columns(2)
                with a:
                    observed = st.number_input("Total observed", min_value=0, max_value=1_000_000,
                                               value=outcome.get("participants"), step=1, disabled=bool(saved_card))
                with b:
                    qualifying = st.number_input("Met criterion", min_value=0, max_value=1_000_000,
                                                 value=outcome.get("qualifying"), step=1, disabled=bool(saved_card))
            notes = st.text_area("Observations", value=outcome.get("notes", ""), max_chars=4000)
            decision = st.selectbox("Founder decision", OUTCOME_DECISIONS, format_func=DECISION.get,
                                    index=OUTCOME_DECISIONS.index(outcome.get("decision", "undecided")))
            replacing = bool(saved_card and csv_mode and card)
            replace_confirmed = not replacing or st.checkbox(
                "Replace the saved scorecard", help="The earlier scorecard stays in the run history.",
            )
            if st.form_submit_button("Save experiment outcome", type="primary", disabled=csv_mode and card is None):
                if not replace_confirmed:
                    st.error("Confirm the replacement before saving a new scorecard.")
                elif provenance is None and (status == "completed" or observed is not None
                                           or qualifying is not None or notes.strip() or decision != "undecided"):
                    st.error("Label these results as observed or simulated before saving.")
                elif experiment_id is None:
                    save_and_refresh(save_experiment_outcome, run_id, status, observed, qualifying, notes, decision,
                                     provenance=provenance, scorecard_csv=scorecard_csv)
                else:
                    save_and_refresh(save_followup_outcome, run_id, experiment_id, status, observed, qualifying, notes,
                                     decision, provenance=provenance, scorecard_csv=scorecard_csv)


def show_experiment(report: dict, workspace: dict, run_id: int | None) -> None:
    st.subheader("Experiments")
    original = report.get("experiment") or workspace.get("plan")
    priority = workspace["priority"]
    ids = [row["id"] for row in report["assumptions"]]
    suggested = priority["id"] if priority else ids[0] if ids else None
    if run_id is not None and (suggestions := workspace["suggestions"]):
        latest = suggestions[0]
        label = SUGGESTION_ACTIONS[latest["action"]]
        with st.expander(f"Evidence recommendation · {label}", expanded=latest["status"] == "proposed"):
            show_experiment_suggestion(latest, run_id, "experiment")
        if len(suggestions) > 1:
            with st.expander(f"Earlier recommendations · {len(suggestions) - 1}"):
                for item in suggestions[1:]:
                    show_experiment_suggestion(item, run_id, "earlier")
    if not original:
        if run_id is not None and ids:
            st.caption("Choose a measurable threshold before collecting observations.")
            with st.form(f"later-plan-{run_id}"):
                plan = experiment_form_fields(f"later-plan-{run_id}", ids, suggested)
                if st.form_submit_button("Save test plan", type="primary"):
                    save_and_refresh(save_founder_plan, run_id, plan)
        else:
            st.info("Save an analysis with at least one assumption to plan a test.")
        return
    followups = {row["id"]: row for row in workspace["followups"]}
    if priority:
        st.caption(f'Current research priority · {priority["id"]} · {priority["statement"]}')
    if followups:
        def plan_label(key: int) -> str:
            return (f'Follow-up {key} · {followups[key]["plan"]["assumption_id"]} · {followups[key]["plan"]["title"]}'
                    if key else f'Original · {original["title"]}')

        selected = st.selectbox("View test plan", [*followups, 0], format_func=plan_label,
                                key=f"test-selection-{run_id}")
    else:
        selected = 0
    record = followups[selected] if selected else {"plan": original, "outcome": workspace.get("outcome")}
    show_test_and_outcome(record["plan"], record["outcome"] or {}, run_id, selected or None)
    if run_id is not None and ids:
        revised = report.get("comparison_followup")
        if revised and not any(row["plan"]["title"] == revised["title"] for row in followups.values()):
            with st.expander("Revised test from the internal comparison"):
                st.markdown(f"**{plain(revised['title'])}**")
                st.caption("The masked rehearsal favoured a narrower pilot. Keep the original test and add this revision as a follow-up.")
                st.markdown(plain(revised["procedure"]))
                if st.button("Save the revised six-person test", key=f"review-followup-{run_id}"):
                    save_and_refresh(save_followup_experiment, run_id, revised)
        with st.expander("Plan a follow-up test"):
            st.caption("Save a new procedure and threshold. You can return to view any earlier plan and outcome.")
            with st.form(f"followup-{run_id}"):
                plan = experiment_form_fields(f"followup-{run_id}", ids, suggested)
                if st.form_submit_button("Save follow-up test", type="primary"):
                    save_and_refresh(save_followup_experiment, run_id, plan)


def show_trace(report: dict, workspace: dict) -> None:
    st.subheader("Run trace")
    package = {"schema_version": 1, "run": report, "workspace": workspace}
    st.download_button("Download run record (JSON)", json.dumps(package, ensure_ascii=False, indent=2),
                       file_name="idea-diligence-run-record.json", mime="application/json")
    usage = report["usage"]
    a, b, c, d = st.columns(4)
    a.metric("Model calls", usage["model_calls"])
    b.metric("Search submissions" if report["mode"] == "local" else "Search calls", usage["search_calls"])
    c.metric("Source records", len(report["sources"]))
    d.metric("Duration", f"{usage['elapsed_seconds']:.2f}s")
    if usage.get("model"):
        st.caption(f'{usage["model"]} · {usage["input_tokens"]:,} input tokens · {usage["output_tokens"]:,} output tokens')
    if (cost := usage.get("estimated_model_cost_usd")) is not None:
        st.caption(f"Estimated model cost · ${cost:.4f} USD, excluding search")
    if (credits := usage.get("tavily_credits_reported")) is not None:
        st.caption(f'Tavily reported {credits} API credits across {usage["tavily_credit_responses"]}'
                   f' of {usage["search_calls"]} attempted searches.')
    for event in report["trace"]:
        st.markdown(f"**{plain(event['stage'])}** · {plain(event['detail'])}")
    for warning in report["warnings"]:
        st.warning(warning)
    if workspace["rounds"]:
        st.caption(count_label(len(workspace["rounds"]), "completed follow-up search"))
    searches = [item["discovery"] for item in workspace["rounds"] if item.get("discovery")]
    if initial := report.get("intake_discovery"):
        searches.append(initial)
    for search in searches:
        if search["fallback"]["triggered"]:
            count = count_label(len(search["candidates"]), "publisher candidate")
            st.caption(f'Mwmbl lookup · {FALLBACK_REASONS[search["fallback"]["reason"]]} · {count}')
    if workspace["reviews"] or workspace["outcome"] or workspace.get("plan"):
        st.markdown("**Founder activity**")
        if plan := workspace.get("plan"):
            st.caption(f'{plan["assumption_id"]} · Test plan added · {plan["title"]}')
        for review in workspace["reviews"]:
            st.caption(f'{review["assumption_id"]} · {review["source_id"]} · {REVIEW[review["verdict"]]} · {review["updated_at"]}')
        if outcome := workspace["outcome"]:
            provenance = OUTCOME_PROVENANCE_LABELS[outcome.get("provenance")]
            st.caption(f'{outcome["assumption_id"]} · {outcome["status"].title()} · {DECISION[outcome["decision"]]}'
                       f' · {provenance} · {outcome["updated_at"]}')
    if workspace["priority_updates"]:
        st.markdown("**Risk revisions**")
        previous = {row["id"]: row["risk"] for row in report["assumptions"]}
        for row in workspace["priority_updates"]:
            aid = row["assumption_id"]
            updated_risk = row["impact"] * row["uncertainty"]
            st.caption(f'{aid} · {previous[aid]}/25 → {updated_risk}/25 · {row["created_at"]}')
            st.text(row["reason"])
            previous[aid] = updated_risk
    if workspace["activity"]:
        with st.expander("Workspace change log", expanded=True):
            for event in workspace["activity"]:
                detail = event["detail"]
                label = event["kind"].replace("_", " ").replace("followup", "follow-up").capitalize()
                ref = detail.get("assumption_id") or (
                    f'Round {detail["round_id"]}' if "round_id" in detail else "Workspace")
                suffix = ""
                if detail.get("source_id"):
                    suffix = f' · {detail["source_id"]}'
                if detail.get("verdict"):
                    suffix += f' · {REVIEW[detail["verdict"]]}'
                    if detail.get("previous_verdict") and detail["previous_verdict"] != detail["verdict"]:
                        suffix += f' (was {REVIEW[detail["previous_verdict"]]})'
                if detail.get("experiment_id"):
                    suffix += f' · Test {detail["experiment_id"]}'
                if detail.get("decision"):
                    suffix += f' · {DECISION[detail["decision"]]}'
                if "provenance" in detail:
                    suffix += f' · {OUTCOME_PROVENANCE_LABELS[detail["provenance"]]}'
                if card := detail.get("scorecard"):
                    suffix += f' · Scorecard · {card["qualifying"]}/{card["participants"]} met the measure'
                if detail.get("suggestion_id"):
                    suffix += f' · Suggestion {detail["suggestion_id"]} · {SUGGESTION_STATUSES[detail["status"]]}'
                st.caption(f'{event["created_at"]} · {label} · {ref}{suffix}')


def analysis_page(report: dict, run_id: int | None) -> None:
    workspace = {"reviews": [], "outcome": None, "plan": None, "priority_updates": [], "followups": [], "suggestions": []}
    research = {"sources": [], "links": [], "rounds": [], "activity": []}
    if run_id is not None:
        try:
            workspace.update(load_workspace(run_id))
            research = load_research(run_id)
            workspace["priority_updates"] = load_priority_updates(run_id)
            workspace["followups"] = list_followup_experiments(run_id)
            workspace["suggestions"] = list_experiment_suggestions(run_id)
        except (sqlite3.Error, OSError):
            st.warning("Some saved workspace activity is unavailable.")
    report = {**report, "sources": [*report["sources"], *research["sources"]],
              "links": [*report["links"], *research["links"]]}
    assumptions = current_assumptions(report, workspace["reviews"], workspace["priority_updates"])
    workspace.update(priority=next_priority(assumptions), rounds=research["rounds"], activity=research["activity"])
    mode = MODES.get(report["mode"], "Research")
    linked_ids = {link["source_id"] for link in report["links"]}
    counts = [count_label(len(assumptions), "assumption"), count_label(len(linked_ids), "linked source")]
    if unlinked := len(report["sources"]) - len(linked_ids):
        counts.append(count_label(unlinked, "research lead"))
    counts.append(count_label(len(workspace["reviews"]), "evidence review"))
    stage = "Replay ready" if report["mode"] == "demo" else report["status"].title()
    st.html(f'<div class="id-case-head id-workspace-title"><div class="id-row-meta">{pill(mode)}'
            f'{pill(stage, report["status"])}</div>'
            f'<h1>{h(report["brief"]["title"])}</h1>'
            f'<p>{h(" · ".join(counts))}</p></div>')
    if report["status"] == "partial":
        st.warning("This run stopped early. The available evidence and the reason are saved in Run trace.")
    view = st.segmented_control("Analysis section", ["Overview", "Research", "Evidence", "Experiment", "Run trace"],
                                default="Overview", key=f"section-{run_id}", label_visibility="collapsed")
    if view == "Research":
        show_research(report, research, run_id, save_and_refresh, source_passage)
    elif view == "Evidence":
        show_evidence(report, assumptions, workspace, run_id)
    elif view == "Experiment":
        show_experiment(report, workspace, run_id)
    elif view == "Run trace":
        show_trace(report, workspace)
    else:
        show_overview(report, assumptions, workspace, run_id)


def main() -> None:
    st.set_page_config(page_title="Idea Diligence", page_icon="◈", layout="wide")
    st.html(Path(__file__).with_name("style.css").read_text(encoding="utf-8"))
    from idea_diligence.published_case import PUBLISHED_CASE_SLUG, show_published_case

    default_screen = "published" if st.query_params.get("case") == PUBLISHED_CASE_SLUG else "home"
    sidebar(st.session_state.get("screen", default_screen))
    if flash := st.session_state.pop("flash", None):
        st.toast(flash)
    screen = st.session_state.get("screen", default_screen)
    if screen == "analysis" and (report := st.session_state.get("report")):
        analysis_page(report, st.session_state.get("run_id"))
    elif screen == "brief":
        idea_intake(persist_analysis, lambda brief: finish_run(brief, "live", consent=True),
                    visitor_demo=is_visitor_demo())
    elif screen == "evaluation":
        show_evaluation()
    elif screen == "published":
        show_published_case()
    else:
        home()


if __name__ == "__main__":
    main()
