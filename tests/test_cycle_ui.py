"""Exercise a founder's second visit through the Streamlit entry point."""

from pathlib import Path

from streamlit.testing.v1 import AppTest

from idea_diligence.storage import (
    list_experiment_suggestions, list_followup_experiments, load_research, load_run, load_workspace, recent_runs,
)


APP = Path(__file__).resolve().parents[1] / "app.py"


def widget(elements, label):
    return next(element for element in elements if element.label == label)


def run(app, *, allow_error=False):
    # AppTest serializes a segmented control's single value as a list of choices.
    if app.button_group and isinstance((control := app.button_group[0]).value, str):
        control.set_value([control.value])
    app.run()
    assert not app.exception
    if not allow_error:
        assert not app.error


def click(app, label, *, allow_error=False):
    widget(app.button, label).click()
    run(app, allow_error=allow_error)


def section(app, run_id, name):
    app.button_group(key=f"section-{run_id}").set_value([name])
    run(app)


def current_priority(app):
    return next(item.proto.body for item in app.get("html") if "CURRENT RESEARCH PRIORITY" in item.proto.body)


def test_publisher_candidate_from_empty_hn_can_be_attached_as_context(monkeypatch, tmp_path):
    database = tmp_path / "publisher.sqlite3"
    source_url = "https://library.example.edu/docs/room-booking"
    passage = "Reserve a study room online before your group arrives."
    monkeypatch.setenv("IDEA_DILIGENCE_DB", str(database))
    monkeypatch.setattr("idea_diligence.discovery.search_discussions", lambda _query: [])
    monkeypatch.setattr("idea_diligence.discovery._web_hits", lambda *_args: [
        {"url": source_url, "title": "Room booking | University Library"},
        {"url": "https://docs.google.com/forms/example", "title": "Room booking form"},
    ])
    monkeypatch.setattr("idea_diligence.discovery.fetch_source_excerpt", lambda url, query, **kwargs: {
        "url": url, "kind": "primary_source_candidate", "title": "Room booking",
        "passage": passage, "retrieved_at": "2026-11-30",
    })
    app = AppTest.from_file(str(APP)).run()
    click(app, "Open Catch Me Up on Anything demo")
    [(run_id, _, _, _)] = recent_runs(database)
    section(app, run_id, "Research")
    widget(app.text_input, "Public search terms").set_value("room booking")
    click(app, "Search and save round")
    [record] = load_research(run_id, database)["rounds"]
    assert record["result_count"] == 0
    assert record["discovery"]["fallback"]["reason"] == "no_discussion_results"
    assert len(record["discovery"]["candidates"]) == 1
    widget(app.selectbox, "Link to assumption").select("A1")
    click(app, "Attach this passage for review")
    research = load_research(run_id, database)
    assert research["sources"][0]["passage"] == passage
    assert research["sources"][0]["discovery_origin"]["passage_origin"] == "publisher_fetch"
    assert research["sources"][0]["discovery_origin"]["search_round"] == record["id"]
    assert research["links"][0]["stance"] == "context"
    assert not load_workspace(run_id, database)["reviews"]


def test_founder_revisits_a_saved_run_after_new_evidence(monkeypatch, tmp_path):
    database = tmp_path / "idea-diligence.sqlite3"
    monkeypatch.setenv("IDEA_DILIGENCE_DB", str(database))
    query = "audio briefings for founders"
    observed_queries = []

    def search(terms):
        observed_queries.append(terms)
        return [{"title": "Audio briefings for founders discussion", "url": "https://news.ycombinator.com/item?id=115500",
                 "passage": "Hacker News discussion · 2 comments", "retrieved_at": "2026-11-18"}]

    monkeypatch.setattr("idea_diligence.discovery.search_discussions", search)
    first_visit = AppTest.from_file(str(APP)).run()
    click(first_visit, "Open Catch Me Up on Anything demo")
    [(run_id, _, _, _)] = recent_runs(database)
    original = load_run(run_id, database)

    app = AppTest.from_file(str(APP)).run()
    app.selectbox[0].select(run_id).run()
    click(app, "Open saved analysis")
    assert "A1 · 25/25 risk" in current_priority(app)
    section(app, run_id, "Research")
    widget(app.text_input, "Public search terms").set_value(query)
    click(app, "Search and save round")
    assert observed_queries == [query]
    assert any(query in expander.label and "1 new" in expander.label for expander in app.expander)

    excerpt = "Five of six participants already requested another briefing."
    widget(app.selectbox, "Assumption").select("A1")
    widget(app.text_input, "Source title").set_value("Pilot interview notes")
    widget(app.text_input, "Source URL").set_value("https://example.org/briefing-pilot")
    widget(app.text_area, "Exact excerpt").set_value(excerpt)
    widget(app.selectbox, "Proposed relationship").select("supports")
    click(app, "Attach excerpt")

    section(app, run_id, "Evidence")
    assert widget(app.radio, "Choose an assumption").value == "A1"
    assert any(excerpt in item.proto.body for item in app.get("html"))
    widget(app.selectbox, "Your judgment").select("accept")
    widget(app.text_area, "Review note (optional)").set_value("Useful pilot context for repeat demand.")
    click(app, "Save evidence review")
    [review] = load_workspace(run_id, database)["reviews"]
    assert (review["assumption_id"], review["source_id"], review["verdict"]) == ("A1", "FS1", "accept")
    assert load_research(run_id, database)["links"][0]["stance"] == "context"

    section(app, run_id, "Overview")
    widget(app.selectbox, "Assumption to update").select("A1")
    run(app)
    widget(app.selectbox, "Uncertainty").select(2)
    widget(app.text_area, "What changed?").set_value("FS1 reduced uncertainty enough to test payment next.")
    click(app, "Save risk update")
    assert "A5 · 16/25 risk" in current_priority(app)

    section(app, run_id, "Experiment")
    assert widget(app.selectbox, "Assumption to test").value == "A5"
    widget(app.text_input, "Test name").set_value("Paid repeat briefing")
    widget(app.text_area, "Procedure").set_value("Offer a paid briefing to six recent repeat listeners.")
    widget(app.text_input, "Measure").set_value("Listeners who pay")
    widget(app.text_area, "Decision threshold").set_value("At least three of six listeners pay.")
    widget(app.text_input, "Time").set_value("One week")
    widget(app.text_input, "Estimated cost").set_value("$15")
    widget(app.number_input, "Minimum observations").set_value(6)
    widget(app.number_input, "Minimum meeting the criterion").set_value(3)
    click(app, "Save follow-up test")
    [test] = list_followup_experiments(run_id, database)
    assert widget(app.selectbox, "View test plan").value == test["id"]
    widget(app.selectbox, "Test status").select("completed")
    widget(app.number_input, "Total observed").set_value(6)
    widget(app.number_input, "Met criterion").set_value(2)
    widget(app.selectbox, "Founder decision").select("revise")
    click(app, "Save experiment outcome", allow_error=True)
    assert any("Label these results" in item.value for item in app.error)
    widget(app.selectbox, "Outcome provenance").select("simulated")
    click(app, "Save experiment outcome")
    [test] = list_followup_experiments(run_id, database)
    assert test["outcome"]["decision"] == "revise" and test["outcome"]["qualifying"] == 2
    assert test["outcome"]["provenance"] == "simulated"
    assert test["plan"]["count_rule"] == {"minimum_observations": 6, "minimum_qualifying": 3}
    assert test["plan"]["threshold"] == "At least three of six listeners pay."
    assert load_workspace(run_id, database)["outcome"] is None
    assert load_run(run_id, database) == original

    section(app, run_id, "Run trace")
    assert any("A1 · 25/25 → 10/25" in caption.value for caption in app.caption)
    assert any("Follow-up outcome · A5" in caption.value for caption in app.caption)


def test_reviewing_binder_explains_a_suggestion_and_saves_only_on_adoption(monkeypatch, tmp_path):
    database = tmp_path / "suggestion.sqlite3"
    monkeypatch.setenv("IDEA_DILIGENCE_DB", str(database))
    app = AppTest.from_file(str(APP)).run()
    click(app, "Open Research Reproduction Triage demo")
    [(run_id, _, _, _)] = recent_runs(database)
    original = load_run(run_id, database)["experiment"]
    section(app, run_id, "Evidence")
    widget(app.radio, "Choose an assumption").set_value("A2")
    run(app)
    widget(app.selectbox, "Your judgment").select("accept")
    click(app, "Save evidence review")

    [item] = list_experiment_suggestions(run_id, database)
    assert item["action"] == "refine" and item["status"] == "proposed"
    assert item["evidence"]["source_id"] == "S2"
    assert item["before"] == original and item["after"]["threshold"] == original["threshold"]
    assert [change["field"] for change in item["changes"]] == ["procedure"]
    assert any("What would change" in element.value for element in app.markdown)
    assert not list_followup_experiments(run_id, database)

    click(app, "Use suggested follow-up")
    [followup] = list_followup_experiments(run_id, database)
    [item] = list_experiment_suggestions(run_id, database)
    assert item["status"] == "applied" and item["followup_id"] == followup["id"]
    assert followup["plan"] == item["after"] and followup["outcome"] is None
    assert load_run(run_id, database)["experiment"] == original
    section(app, run_id, "Run trace")
    assert any("Suggestion 1" in caption.value for caption in app.caption)
    assert app.get("download_button")[0].proto.label == "Download run record (JSON)"


def test_overview_reviews_binder_and_shows_the_active_followup(monkeypatch, tmp_path):
    database = tmp_path / "overview.sqlite3"
    monkeypatch.setenv("IDEA_DILIGENCE_DB", str(database))
    app = AppTest.from_file(str(APP)).run()
    click(app, "Open Research Reproduction Triage demo")
    [(run_id, _, _, _)] = recent_runs(database)
    original = load_run(run_id, database)["experiment"]
    assert widget(app.selectbox, "Evidence to review").value == ("A2", "S2")
    assert "Original · A1 · Planned" in current_priority(app)
    click(app, "Confirm evidence")
    [proposal] = list_experiment_suggestions(run_id, database)
    assert proposal["status"] == "proposed" and proposal["evidence"]["source_id"] == "S2"
    assert not list_followup_experiments(run_id, database)
    assert any("Add to the procedure" in item.value for item in app.markdown)
    click(app, "Use suggested follow-up")
    [saved] = list_followup_experiments(run_id, database)
    assert saved["plan"] == proposal["after"] and saved["outcome"] is None
    assert "Follow-up 1 · A1 · Planned" in current_priority(app)
    assert widget(app.selectbox, "Evidence to review").value == ("A2", "S2")
    click(app, "View experiment plans")
    assert widget(app.selectbox, "View test plan").value == saved["id"]
    assert load_run(run_id, database)["experiment"] == original


def test_overview_acknowledges_wrong_context_without_recommending_change(monkeypatch, tmp_path):
    database = tmp_path / "wrong_context.sqlite3"
    monkeypatch.setenv("IDEA_DILIGENCE_DB", str(database))
    app = AppTest.from_file(str(APP)).run()
    click(app, "Open Research Reproduction Triage demo")
    [(run_id, _, _, _)] = recent_runs(database)
    widget(app.selectbox, "Fit to this experiment").select("different_context")
    click(app, "Confirm evidence")
    [proposal] = list_experiment_suggestions(run_id, database)
    [review] = load_workspace(run_id, database)["reviews"]
    assert review["evidence_fit"] == "different_context"
    assert proposal["reason_code"] == "evidence_out_of_scope" and proposal["status"] == "kept"
    assert any("Outside this test" in item.proto.body for item in app.get("html"))
    assert not list_followup_experiments(run_id, database)
    assert all(button.label != "Use suggested follow-up" for button in app.button)
