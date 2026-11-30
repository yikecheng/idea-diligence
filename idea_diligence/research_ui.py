"""Continue evidence collection on a saved analysis."""

import streamlit as st

from .discovery import FALLBACK_REASONS, discover_public_sources
from .public_search import PublicSearchError
from .report import escape_markdown as plain
from .storage import MAX_RESEARCH_ROUNDS, add_founder_evidence, append_research_round


LEAD_RELEVANCE = {"topic_match": "Topic match", "adjacent": "Related terms", "off_topic": "Low title match"}


def show_discovery(discovery: dict, key: str, *, run_id: int | None = None, assumptions=(), save=None,
                   discovery_ref=None) -> None:
    fallback = discovery["fallback"]
    if not fallback["triggered"]:
        st.caption(FALLBACK_REASONS[fallback["reason"]])
        return
    st.caption(FALLBACK_REASONS[fallback["reason"]] + " Looked for publisher pages through Mwmbl.")
    if error := fallback.get("discussion_error"):
        st.caption(error)
    for attempt in fallback["attempts"]:
        if attempt.get("error"):
            st.caption(f'{attempt["query"]} · {attempt["error"]}')
        else:
            st.caption(f'{attempt["query"]} · {attempt["returned"]} listings'
                       + (f' · {attempt["retained"]} candidates so far' if "retained" in attempt else ""))
    candidates = discovery["candidates"]
    if not candidates:
        st.info("No suitable publisher page surfaced. Try the agency or product name, or search for one specific capability. You can also attach a passage you checked.")
        return
    st.markdown("**Publisher page candidates**")
    st.caption("Check the publisher and the passage before connecting it to an assumption.")
    for index, candidate in enumerate(candidates):
        with st.container(border=True):
            st.markdown(f"**{plain(candidate['title'])}**")
            st.caption(candidate["publisher_hint"])
            st.link_button("Open publisher page", candidate["url"])
            passage = candidate.get("passage", "")
            if passage:
                st.caption("Passage retrieved from the page")
                st.text(passage)
            else:
                st.caption("Link only. Open the publisher page and copy the relevant text to attach it for review.")
            if run_id is not None and assumptions:
                with st.form(f"{key}-{index}-attach"):
                    target = st.selectbox("Link to assumption", [row["id"] for row in assumptions])
                    exact = st.text_area("Passage to review", value=passage, max_chars=1200)
                    stance = st.selectbox("How it relates", ("context", "supports", "challenges"),
                                          format_func={"context": "Adds context", "supports": "Supports",
                                                       "challenges": "Challenges"}.get)
                    if st.form_submit_button("Attach this passage for review"):
                        save(add_founder_evidence, run_id, target, candidate["title"], candidate["url"], exact,
                             stance, "Found through public web search. Review the source and its relevance.",
                             discovery_ref=discovery_ref)


def show_research(
    report: dict, research: dict, run_id: int | None, save, show_source,
) -> None:
    st.subheader("Research rounds")
    st.caption("Return with a public search or an excerpt you want to review against an assumption.")
    if run_id is None:
        st.info("Save an analysis to keep a research history.")
        return

    rounds = research["rounds"]
    left, right = st.columns(2, gap="large")
    with left, st.container(border=True):
        st.markdown("### Find public sources")
        st.caption("Search Hacker News first. When results are absent or weak, the same public keywords go to Mwmbl to find publisher pages.")
        if len(rounds) >= MAX_RESEARCH_ROUNDS:
            st.info("This analysis has reached its limit of public search rounds.")
        else:
            with st.form(f"research-search-{run_id}", clear_on_submit=False):
                query = st.text_input("Public search terms", max_chars=120,
                                      placeholder="e.g. AI research podcast")
                search = st.form_submit_button("Search and save round", type="primary")
            if search:
                try:
                    with st.spinner("Searching public discussions and looking for publisher pages if needed…"):
                        discovery = discover_public_sources(query)
                except PublicSearchError as error:
                    st.error(str(error))
                else:
                    save(append_research_round, run_id, discovery["query"], discovery["leads"], discovery=discovery)
    with right, st.container(border=True):
        st.markdown("### Attach an excerpt")
        st.caption("Paste the relevant passage and its URL. Review it in Evidence before making a judgment.")
        assumptions = {row["id"]: row for row in report["assumptions"]}
        if assumptions:
            with st.form(f"research-source-{run_id}-{len(research['links'])}"):
                assumption = st.selectbox(
                    "Assumption", list(assumptions),
                    format_func=lambda aid: f'{aid} · {assumptions[aid]["category"].title()}',
                )
                title = st.text_input("Source title", max_chars=160)
                url = st.text_input("Source URL", max_chars=2000, placeholder="https://…")
                passage = st.text_area("Exact excerpt", max_chars=1200)
                relationship = st.selectbox("Proposed relationship", ("context", "supports", "challenges"),
                                            format_func={"context": "Adds context", "supports": "Supports",
                                                         "challenges": "Challenges"}.get)
                reason = st.text_input("Why it matters (optional)", max_chars=350)
                if st.form_submit_button("Attach excerpt"):
                    save(add_founder_evidence, run_id, assumption, title, url, passage, relationship, reason)
        else:
            st.info("An assumption map is required to attach excerpts.")

    st.subheader("Search history")
    if intake := report.get("intake_discovery"):
        with st.expander(f'{intake["query"]} · Search during intake'):
            show_discovery(intake, f"initial-{run_id}", run_id=run_id, assumptions=report["assumptions"], save=save,
                           discovery_ref="intake")
    if not (rounds or intake):
        st.caption("Your new searches will appear here, including searches with zero results.")
    for index, round_ in enumerate(rounds):
        summary = f'{round_["query"]} · {round_["result_count"]} results · {round_["added_count"]} new'
        with st.expander(summary, expanded=index == 0):
            st.caption(f'{round_["created_at"]} · Hacker News Search')
            if not round_["results"]:
                st.caption("No Hacker News discussions returned.")
            discovered = round_.get("discovery")
            checks = {row["url"]: row["relevance"] for row in discovered["lead_checks"]} if discovered else {}
            for source in round_["results"]:
                st.markdown(f"**{plain(source['title'])}**")
                if source["url"] in checks:
                    st.caption(LEAD_RELEVANCE[checks[source["url"]]])
                show_source(source)
            if discovered:
                show_discovery(discovered, f'{run_id}-{round_["id"]}', run_id=run_id,
                               assumptions=report["assumptions"], save=save, discovery_ref=round_["id"])
